"""
Change Engine Policy Persistence Store (CE-SEC-003)

Site-isolated persistence, revision tracking and audit logging for runtime policies.

Security properties:
- The site comes only from `frappe.local.site` under Frappe; a different caller-supplied site
  is refused.
- Every database read or write error raises PolicyStoreError; nothing falls back to an empty
  list, so enforcement denies instead of skipping persisted policies (fail closed).
- The tables are created by the migration patch `change_engine.patches.ce_sec_003_create_policy_tables`,
  never from a request or validate hook (DDL would commit the open transaction).
- The revision is read with SELECT ... FOR UPDATE in the same transaction as the write.
- The audit table is append-only in this code (no update or delete path). The database does
  not enforce immutability; that would need grants or triggers and is not claimed here.
- ERP-022: each site has its own database, so rows under another site id mean the database was
  restored, cloned or renamed from another site. Reads that need a stored rule then raise
  PolicySiteMismatchError instead of returning nothing, until an operator runs
  `rekey_site_policies` (never at migrate, never from a request).
"""

import copy
import datetime
import hashlib
import json
import logging
import os
import stat
import sys
import uuid
from typing import Any, Dict, List, Optional, Tuple, Union

try:
    import frappe
except ImportError:
    frappe = None

from .policy_enforcer import PolicyType, RuntimePolicy, normalize_stage


def _db_datetime(value: Optional[str]) -> Optional[str]:
    """An ISO timestamp as a naive UTC 'YYYY-MM-DD HH:MM:SS.ffffff' string for a DATETIME(6) column."""
    if not value:
        return None
    parsed = datetime.datetime.fromisoformat(str(value))
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return parsed.strftime("%Y-%m-%d %H:%M:%S.%f")


class PolicyStoreError(RuntimeError):
    """The policy store could not be read or written. Callers must deny, never skip."""


_LOG = logging.getLogger(__name__)
# ERP-022 (#1052 seam 8): first make sure the database is this company's; the command refuses when another site
# folder on this bench (the old site's too) has a settings file naming this same database, which the run book's case
# covers. Both founders' rule (run book, that case, step 6): rules move into a database that holds another company's
# data only when both founders say yes. This text does not state it to the operator; the command does not enforce it.
_REKEY_HINT = ("first make sure this database belongs to this company (run book adapter-recovery-required, case: "
               "another tenant's copy, step 6); "
               "then bench --site <this site> execute change_engine.guarded_apply.policy_store.rekey_site_policies_command "
               "--kwargs \"{'from_site': '<old site>', 'actor': '<your name>'}\"")
# The rule itself, compared when a restored row and this site's row share a policy id.
_RULE_FIELDS = ("doctype", "policy_type", "target_field", "governance_tier", "condition_expr", "required_role",
                "error_message", "active", "stage")
# Who and when: carried whole into the audit rows of a re-key so a deleted row can be put back, never compared.
_PROVENANCE_FIELDS = ("created_by", "created_at", "updated_by", "updated_at")


class PolicySiteMismatchError(PolicyStoreError):
    """ERP-022: stored rules in this database belong to another site name (restore, clone or rename).

    The message may reach a user, so it names neither the other site nor the repair command (ADR-0016);
    `foreign_sites` and the log line do.
    """

    def __init__(self, site: str, foreign_sites: Dict[str, int]):
        self.site = site
        self.foreign_sites = dict(foreign_sites)
        super().__init__("Stored rules belong to another site name; changes that need them are refused until an "
                         "operator re-keys them.")


def _frappe_site() -> Optional[str]:
    """The request's site from Frappe (or the test double installed on the endpoints module)."""
    if frappe is not None:
        try:
            site = getattr(frappe.local, "site", None)
        except Exception:
            site = None
        if site:
            return str(site)
    try:
        from change_engine.api import endpoints
        fake = getattr(endpoints, "frappe", None)
        site = getattr(getattr(fake, "local", None), "site", None) if fake is not None else None
        if site:
            return str(site)
    except Exception:
        pass
    return None


def get_current_site_id(explicit_site: Optional[str] = None) -> str:
    """The current site. Under Frappe only `frappe.local.site` counts.

    An explicit site is accepted only in standalone tests (no Frappe site) or when it equals
    the Frappe site; anything else is refused, so one tenant cannot address another.
    """
    site = _frappe_site()
    if site:
        if explicit_site and explicit_site != site:
            raise PermissionError("Site mismatch: the site comes from the request context only")
        return site
    if frappe is not None and getattr(frappe, "db", None) is not None:
        raise PermissionError("No site in the request context")
    return explicit_site or "default"


class PolicyStore:
    """Durable per-site storage for runtime policies with revision and audit trail.

    Supports live Frappe database runtime and standalone test runtime with
    deterministic site isolation.
    """

    POLICY_TABLE = "tabChange Engine Policy"
    AUDIT_TABLE = "tabChange Engine Policy Audit"

    def __init__(self, frappe_module: Any = None):
        self._frappe = frappe_module if frappe_module is not None else frappe
        # Standalone per-site in-memory stores: site_id -> {policy_id: RuntimePolicy}
        self._sites: Dict[str, Dict[str, RuntimePolicy]] = {}
        # Standalone per-site audit journals: site_id -> [audit_record]
        self._audits: Dict[str, List[Dict[str, Any]]] = {}
        # Standalone per-site revision history: site_id -> {policy_id: [snapshot_dict]}
        self._revisions: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}

    @property
    def is_live_frappe(self) -> bool:
        return (
            self._frappe is not None
            and hasattr(self._frappe, "db")
            and getattr(self._frappe.db, "sql", None) is not None
        )

    def _require_backend(self) -> None:
        """Use the in-memory store only when explicitly standalone (no Frappe request context).

        Inside a Frappe runtime (a request site exists) a missing database interface is a
        failure, never a reason to fall back to memory and skip persisted policies.
        """
        if self.is_live_frappe or self._frappe is None:
            return
        try:
            site = getattr(getattr(self._frappe, "local", None), "site", None)
        except Exception:
            site = "unknown"
        if site:
            raise PolicyStoreError("Frappe runtime without a usable database interface (fail closed)")

    def _foreign_sites(self, site: str, doctype: Optional[str] = None, policy_id: Optional[str] = None) -> Dict[str, int]:
        """Row counts per other site id (all rows, active or not), narrowed to the doctype or policy id when given."""
        query = f"SELECT site_id, COUNT(*) AS n FROM `{self.POLICY_TABLE}` WHERE site_id <> %s"
        params: List[Any] = [site]
        if doctype:
            query += " AND doctype = %s"
            params.append(doctype)
        if policy_id:
            query += " AND policy_id = %s"
            params.append(policy_id)
        try:
            rows = self._frappe.db.sql(query + " GROUP BY site_id", tuple(params), as_dict=True) or []
            return {str(r["site_id"]): int(r["n"]) for r in rows}
        except Exception as exc:
            raise PolicyStoreError(f"Policy read failed: {exc}") from exc

    def _refuse_foreign_rows(self, site: str, doctype: Optional[str] = None, policy_id: Optional[str] = None) -> None:
        foreign = self._foreign_sites(site, doctype=doctype, policy_id=policy_id)
        if foreign:
            _LOG.error("ERP-022: site %s holds stored rules under other site ids %s; refused until re-keyed: %s",
                       site, sorted(foreign), _REKEY_HINT)
            raise PolicySiteMismatchError(site, foreign)

    def get_policy(
        self, policy_id: str, site_id: Optional[str] = None, for_update: bool = False
    ) -> Optional[RuntimePolicy]:
        """Retrieves a single policy by ID for the site. Raises PolicyStoreError on a read error."""
        self._require_backend()
        site = get_current_site_id(site_id)
        if self.is_live_frappe:
            self._refuse_foreign_rows(site, policy_id=policy_id)
            lock = " FOR UPDATE" if for_update else ""
            try:
                res = self._frappe.db.sql(
                    f"""
                    SELECT policy_id, doctype, policy_type, target_field,
                           governance_tier, condition_expr, required_role,
                           error_message, active, stage, revision,
                           created_by, created_at, updated_by, updated_at
                    FROM `{self.POLICY_TABLE}`
                    WHERE site_id = %s AND policy_id = %s
                    LIMIT 1""" + lock,
                    (site, policy_id),
                    as_dict=True,
                )
                if res and len(res) > 0:
                    row = res[0]
                    return RuntimePolicy(
                        policy_id=row["policy_id"],
                        doctype=row["doctype"],
                        policy_type=row["policy_type"],
                        target_field=row["target_field"],
                        governance_tier=int(row["governance_tier"] or 1),
                        condition_expr=row["condition_expr"],
                        required_role=row["required_role"],
                        error_message=row["error_message"] or "",
                        active=bool(row["active"]),
                        stage=row["stage"],
                        revision=int(row["revision"] or 1),
                        created_by=row.get("created_by"),
                        created_at=str(row["created_at"]) if row.get("created_at") else None,
                        updated_by=row.get("updated_by"),
                        updated_at=str(row["updated_at"]) if row.get("updated_at") else None,
                    )
            except Exception as exc:
                raise PolicyStoreError(f"Policy read failed: {exc}") from exc
            return None

        # Standalone in-memory fallback
        site_store = self._sites.get(site, {})
        policy = site_store.get(policy_id)
        return copy.deepcopy(policy) if policy else None

    def get_policies(
        self,
        doctype: Optional[str] = None,
        stage: Optional[str] = None,
        active_only: bool = True,
        site_id: Optional[str] = None,
    ) -> List[RuntimePolicy]:
        """Retrieves policies for a site with optional doctype, stage, and active filters."""
        self._require_backend()
        site = get_current_site_id(site_id)
        norm_stage = normalize_stage(stage)

        if self.is_live_frappe:
            self._refuse_foreign_rows(site, doctype=doctype)
            try:
                query = f"""
                    SELECT policy_id, doctype, policy_type, target_field,
                           governance_tier, condition_expr, required_role,
                           error_message, active, stage, revision,
                           created_by, created_at, updated_by, updated_at
                    FROM `{self.POLICY_TABLE}`
                    WHERE site_id = %s
                """
                params: List[Any] = [site]
                if doctype:
                    query += " AND doctype = %s"
                    params.append(doctype)
                if active_only:
                    query += " AND active = 1"

                rows = self._frappe.db.sql(query, tuple(params), as_dict=True) or []
                policies: List[RuntimePolicy] = []
                for row in rows:
                    pol = RuntimePolicy(
                        policy_id=row["policy_id"],
                        doctype=row["doctype"],
                        policy_type=row["policy_type"],
                        target_field=row["target_field"],
                        governance_tier=int(row["governance_tier"] or 1),
                        condition_expr=row["condition_expr"],
                        required_role=row["required_role"],
                        error_message=row["error_message"] or "",
                        active=bool(row["active"]),
                        stage=row["stage"],
                        revision=int(row["revision"] or 1),
                        created_by=row.get("created_by"),
                        created_at=str(row["created_at"]) if row.get("created_at") else None,
                        updated_by=row.get("updated_by"),
                        updated_at=str(row["updated_at"]) if row.get("updated_at") else None,
                    )
                    from .policy_enforcer import is_policy_applicable_to_stage
                    if not stage or is_policy_applicable_to_stage(pol, norm_stage):
                        policies.append(pol)
                return policies
            except Exception as exc:
                raise PolicyStoreError(f"Policy read failed: {exc}") from exc

        # Standalone in-memory fallback
        site_store = self._sites.get(site, {})
        from .policy_enforcer import is_policy_applicable_to_stage
        matched = []
        for pol in site_store.values():
            if doctype and pol.doctype != doctype:
                continue
            if active_only and not pol.active:
                continue
            if stage and not is_policy_applicable_to_stage(pol, norm_stage):
                continue
            matched.append(copy.deepcopy(pol))
        return matched

    def save_policy(
        self,
        policy: RuntimePolicy,
        actor: str = "System",
        site_id: Optional[str] = None,
    ) -> Tuple[RuntimePolicy, Dict[str, Any]]:
        """Saves (creates or updates) a policy for the site, incrementing revision and logging audit."""
        if policy.policy_id.upper().startswith("TIER0_") or policy.governance_tier != 1:
            raise PermissionError("Only Tier 1 policies are stored; Tier 0 invariants are built in")
        self._require_backend()
        site = get_current_site_id(site_id)
        now_dt = datetime.datetime.now(datetime.timezone.utc)
        now_iso = now_dt.isoformat()

        # Locks the row (live database) so two writers cannot both compute the same revision.
        existing = self.get_policy(policy.policy_id, site_id=site, for_update=True)
        payload_before = existing.to_dict() if existing else None

        if existing:
            revision = (existing.revision or 1) + 1
            created_at = existing.created_at or now_iso
            created_by = existing.created_by or actor
            action = "DEACTIVATED" if (existing.active and not policy.active) else "UPDATED"
        else:
            revision = 1
            created_at = now_iso
            created_by = actor
            action = "CREATED"

        saved_policy = RuntimePolicy(
            policy_id=policy.policy_id,
            doctype=policy.doctype,
            policy_type=policy.policy_type,
            target_field=policy.target_field,
            governance_tier=policy.governance_tier,
            condition_expr=policy.condition_expr,
            required_role=policy.required_role,
            error_message=policy.error_message,
            active=policy.active,
            stage=policy.stage,
            revision=revision,
            created_by=created_by,
            created_at=created_at,
            updated_by=actor,
            updated_at=now_iso,
        )

        audit_id = f"aud_pol_{uuid.uuid4().hex[:12]}"
        audit_record = {
            "audit_id": audit_id,
            "site_id": site,
            "policy_id": saved_policy.policy_id,
            "doctype": saved_policy.doctype,
            "revision": revision,
            "action": action,
            "changed_by": actor,
            "payload_before": payload_before,
            "payload_after": saved_policy.to_dict(),
            "timestamp": now_iso,
        }

        if self.is_live_frappe:
            name = f"{site}::{saved_policy.policy_id}"
            try:
                self._frappe.db.sql(
                    f"""
                    INSERT INTO `{self.POLICY_TABLE}` (
                        name, policy_id, site_id, doctype, policy_type,
                        target_field, governance_tier, condition_expr,
                        required_role, error_message, stage, active, revision,
                        created_by, created_at, updated_by, updated_at
                    ) VALUES (
                        %s, %s, %s, %s, %s,
                        %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s
                    )
                    """ + ("""
                    ON DUPLICATE KEY UPDATE
                        doctype = VALUES(doctype),
                        policy_type = VALUES(policy_type),
                        target_field = VALUES(target_field),
                        governance_tier = VALUES(governance_tier),
                        condition_expr = VALUES(condition_expr),
                        required_role = VALUES(required_role),
                        error_message = VALUES(error_message),
                        stage = VALUES(stage),
                        active = VALUES(active),
                        revision = VALUES(revision),
                        updated_by = VALUES(updated_by),
                        updated_at = VALUES(updated_at)
                    """ if existing else ""),
                    (
                        name,
                        saved_policy.policy_id,
                        site,
                        saved_policy.doctype,
                        saved_policy.policy_type,
                        saved_policy.target_field,
                        saved_policy.governance_tier,
                        saved_policy.condition_expr,
                        saved_policy.required_role,
                        saved_policy.error_message,
                        saved_policy.stage,
                        1 if saved_policy.active else 0,
                        saved_policy.revision,
                        saved_policy.created_by,
                        _db_datetime(saved_policy.created_at),
                        saved_policy.updated_by,
                        _db_datetime(saved_policy.updated_at),
                    ),
                )
                audit_name = f"{site}::{audit_id}"
                self._frappe.db.sql(
                    f"""
                    INSERT INTO `{self.AUDIT_TABLE}` (
                        name, audit_id, site_id, policy_id, doctype, revision,
                        action, changed_by, payload_before, payload_after, timestamp
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        audit_name,
                        audit_id,
                        site,
                        saved_policy.policy_id,
                        saved_policy.doctype,
                        revision,
                        action,
                        actor,
                        json.dumps(payload_before) if payload_before else None,
                        json.dumps(saved_policy.to_dict()),
                        now_dt.strftime("%Y-%m-%d %H:%M:%S.%f"),
                    ),
                )
            except Exception as e:
                raise PolicyStoreError(f"Database policy persistence failed: {e}") from e
            return saved_policy, audit_record

        # Standalone in-memory fallback
        site_store = self._sites.setdefault(site, {})
        site_store[saved_policy.policy_id] = copy.deepcopy(saved_policy)

        audits = self._audits.setdefault(site, [])
        audits.append(audit_record)

        rev_hist = self._revisions.setdefault(site, {}).setdefault(saved_policy.policy_id, [])
        rev_hist.append(saved_policy.to_dict())

        return saved_policy, audit_record

    def delete_policy(
        self,
        policy_id: str,
        actor: str = "System",
        site_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Deletes a policy from site storage and records an audit record. Tier 0 ids are refused."""
        if policy_id.upper().startswith("TIER0_"):
            raise PermissionError("Tier 0 invariants cannot be deleted")
        self._require_backend()
        site = get_current_site_id(site_id)
        existing = self.get_policy(policy_id, site_id=site, for_update=True)
        if not existing:
            return None

        now_dt = datetime.datetime.now(datetime.timezone.utc)
        now_iso = now_dt.isoformat()
        audit_id = f"aud_pol_{uuid.uuid4().hex[:12]}"
        audit_record = {
            "audit_id": audit_id,
            "site_id": site,
            "policy_id": policy_id,
            "doctype": existing.doctype,
            "revision": existing.revision,
            "action": "DELETED",
            "changed_by": actor,
            "payload_before": existing.to_dict(),
            "payload_after": None,
            "timestamp": now_iso,
        }

        if self.is_live_frappe:
            try:
                self._frappe.db.sql(
                    f"DELETE FROM `{self.POLICY_TABLE}` WHERE site_id = %s AND policy_id = %s",
                    (site, policy_id),
                )
                audit_name = f"{site}::{audit_id}"
                self._frappe.db.sql(
                    f"""
                    INSERT INTO `{self.AUDIT_TABLE}` (
                        name, audit_id, site_id, policy_id, doctype, revision,
                        action, changed_by, payload_before, payload_after, timestamp
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        audit_name,
                        audit_id,
                        site,
                        policy_id,
                        existing.doctype,
                        existing.revision,
                        "DELETED",
                        actor,
                        json.dumps(existing.to_dict()),
                        None,
                        now_dt.strftime("%Y-%m-%d %H:%M:%S.%f"),
                    ),
                )
            except Exception as e:
                raise PolicyStoreError(f"Database policy deletion failed: {e}") from e
            return audit_record

        # Standalone in-memory fallback
        site_store = self._sites.get(site, {})
        site_store.pop(policy_id, None)

        audits = self._audits.setdefault(site, [])
        audits.append(audit_record)

        rev_hist = self._revisions.setdefault(site, {}).setdefault(policy_id, [])
        deleted_marker = copy.deepcopy(existing.to_dict())
        deleted_marker["deleted"] = True
        rev_hist.append(deleted_marker)

        return audit_record

    def get_audit_trail(
        self,
        policy_id: Optional[str] = None,
        doctype: Optional[str] = None,
        site_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Returns the audit trail for policies on a site."""
        self._require_backend()
        site = get_current_site_id(site_id)
        if self.is_live_frappe:
            try:
                query = f"""
                    SELECT audit_id, site_id, policy_id, doctype, revision,
                           action, changed_by, payload_before, payload_after, timestamp
                    FROM `{self.AUDIT_TABLE}`
                    WHERE site_id = %s
                """
                params: List[Any] = [site]
                if policy_id:
                    query += " AND policy_id = %s"
                    params.append(policy_id)
                if doctype:
                    query += " AND doctype = %s"
                    params.append(doctype)
                query += " ORDER BY timestamp ASC"

                rows = self._frappe.db.sql(query, tuple(params), as_dict=True) or []
                res = []
                for r in rows:
                    rec = dict(r)
                    if isinstance(rec.get("payload_before"), str):
                        try:
                            rec["payload_before"] = json.loads(rec["payload_before"])
                        except Exception:
                            pass
                    if isinstance(rec.get("payload_after"), str):
                        try:
                            rec["payload_after"] = json.loads(rec["payload_after"])
                        except Exception:
                            pass
                    rec["timestamp"] = str(rec["timestamp"])
                    res.append(rec)
                return res
            except Exception as exc:
                raise PolicyStoreError(f"Audit read failed: {exc}") from exc

        site_audits = self._audits.get(site, [])
        matched = []
        for a in site_audits:
            if policy_id and a["policy_id"] != policy_id:
                continue
            if doctype and a["doctype"] != doctype:
                continue
            matched.append(copy.deepcopy(a))
        return matched

    def get_policy_revisions(self, policy_id: str, site_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Returns the historical revisions of a policy."""
        site = get_current_site_id(site_id)
        audits = self.get_audit_trail(policy_id=policy_id, site_id=site)
        revisions = []
        for a in audits:
            if a.get("payload_after"):
                revisions.append(a["payload_after"])
        return revisions

    def reset_store(self, site_id: Optional[str] = None) -> None:
        """Resets in-memory storage (used in test fixtures)."""
        if site_id:
            self._sites.pop(site_id, None)
            self._audits.pop(site_id, None)
            self._revisions.pop(site_id, None)
        else:
            self._sites.clear()
            self._audits.clear()
            self._revisions.clear()


# Default singleton instance
policy_store = PolicyStore()


def _conflict_code(conflicts: List[Tuple[Dict[str, Any], Dict[str, Any]]], moved_as_is: List[Dict[str, Any]]) -> str:
    """A short code over both sides of every differing conflict and over the restored rules that move in as they are
    (rule fields and revision). The operator copies it from the refusal into `confirm`, so a choice is made only after
    all of it was shown, and a row that changed since makes the code stale."""
    keep = _RULE_FIELDS + ("revision",)
    data = sorted([r["policy_id"], {f: str(r[f]) for f in keep}, {f: str(c[f]) for f in keep}] for r, c in conflicts)
    data += sorted([r["policy_id"], {f: str(r[f]) for f in keep}] for r in moved_as_is)
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def _invalid_restored_rule(row: Dict[str, Any]) -> Optional[str]:
    """The reason a restored row could not be registered as a new rule today (the same checks), or None."""
    from .policy_enforcer import policy_catalog
    try:
        policy = RuntimePolicy(
            policy_id=row["policy_id"], doctype=row["doctype"], policy_type=row["policy_type"],
            target_field=row["target_field"],
            governance_tier=1 if row["governance_tier"] is None else int(row["governance_tier"]),
            condition_expr=row["condition_expr"], required_role=row["required_role"],
            error_message=row["error_message"] or "", active=bool(row["active"]), stage=row["stage"])
        policy_catalog.validate_registrable(policy)
    except Exception as exc:
        return f"{row['policy_id']!r}: {exc}"
    return None


# ERP-022 (#1130 read F8): bounds of the look at the bench's site folders; over a bound the move refuses.
_MAX_SITE_ENTRIES = 10000
_MAX_SETTINGS_BYTES = 1024 * 1024


def _db_named_in(conf_path: str) -> Optional[str]:
    """The `db_name` in one site_config.json when it is a non-empty text. Raises when the file is not a regular file
    (a pipe would make open() wait), is larger than the bound, or cannot be read as a JSON object."""
    if not os.path.isfile(conf_path) or os.path.getsize(conf_path) > _MAX_SETTINGS_BYTES:
        raise ValueError("not a regular file of a sane size")
    with open(conf_path, encoding="utf-8") as fh:
        name = json.loads(fh.read(_MAX_SETTINGS_BYTES + 1)).get("db_name")
    return name if isinstance(name, str) and name else None


def _site_db(sites_path: str, site: str) -> Optional[str]:
    """The `db_name` in `<sites_path>/<site>/site_config.json` when it is a non-empty text; raises when it cannot be read."""
    return _db_named_in(os.path.join(sites_path, site, "site_config.json"))


def _no_site_lost_and_found(name: str, path: str) -> bool:
    """ERP-022 (review 6530812409 Low 1a): True only for the folder that making an ext file system leaves at its top,
    when the sites folder is such a top: named exactly `lost+found`, a real folder (not a link) owned by root. The
    caller passes it only when looking inside it is refused (the bench user may not read it); a readable one is looked
    at like any other folder. Why this is certain enough: a `+` cannot be in a host name (RFC 1123), the setup script
    refuses such a site name (`validate_site_name`), and a folder the bench user cannot read is no site this bench
    serves. Any other folder that cannot be looked at still refuses, whatever its name or owner."""
    if name != "lost+found":
        return False
    try:
        st = os.lstat(path)
    except Exception:
        return False
    return stat.S_ISDIR(st.st_mode) and st.st_uid == 0


def _this_sites_own_folder(sites_path: str, site: str) -> Optional[os.stat_result]:
    """The stat of this site's own folder when it is a real folder (not a link), else None. Then no link counts as an
    alias of this site: with `<site>` a link to company A's folder, A's own folder would otherwise look like this one."""
    own = os.lstat(os.path.join(sites_path, site))
    return own if stat.S_ISDIR(own.st_mode) else None


def _other_site_on_this_database(sites_path: str, site: str, this_db: str, cannot: str) -> None:
    """ERP-022 (#1130 read F8): refuse when any other folder in the sites folder has a site_config.json that names this
    database (compared without case, as the setup script's look does): a live company here may use it. A folder
    without a site_config.json is no site (`assets`) and is passed; a dangling link, a settings file that is not a
    regular file, too large, unreadable, not an object or without a database name is a refusal naming the folder.
    Two harmless layouts are passed (review 6530812409 Low 1): a root-owned `lost+found` the bench user may not read
    (`_no_site_lost_and_found`), and a link (a domain alias) that resolves to this site's own folder, told by device
    and inode, never by name, and only while this site's own folder is a real folder. A link to another site's
    folder, a link to nothing and every real folder are looked at as before.
    Bounded in entries and bytes; no file text ever reaches a message."""
    try:
        own = _this_sites_own_folder(sites_path, site)
        with os.scandir(sites_path) as entries:
            for count, entry in enumerate(entries, 1):
                if count > _MAX_SITE_ENTRIES:
                    raise PolicyStoreError(f"More than {_MAX_SITE_ENTRIES} entries in the sites folder: {cannot}")
                if entry.name == site:
                    continue
                shown = repr(entry.name[:100])
                strange = (f"{shown} in the sites folder is a site whose settings file cannot be read or is not as "
                           f"expected: {cannot}")
                path = os.path.join(sites_path, entry.name)
                if entry.is_symlink() and not os.path.exists(path):
                    raise PolicyStoreError(f"{shown} in the sites folder is a link to nothing: {cannot}")
                if not entry.is_dir():
                    continue  # common_site_config.json, apps.txt and other plain files
                if own is not None and entry.is_symlink() and os.path.samestat(os.stat(path), own):
                    continue  # a domain alias: this site's own folder and settings file
                conf_path = os.path.join(path, "site_config.json")
                try:
                    os.lstat(conf_path)
                except FileNotFoundError:
                    continue  # no site (assets); only a certain "no such file" passes, any other error refuses
                except PermissionError:
                    if _no_site_lost_and_found(entry.name, path):
                        continue
                    raise PolicyStoreError(strange) from None
                except Exception:
                    raise PolicyStoreError(strange) from None
                try:
                    named = _db_named_in(conf_path)
                except Exception:
                    raise PolicyStoreError(strange) from None
                if named is None:
                    raise PolicyStoreError(strange)
                if named.lower() == this_db.lower():
                    raise PolicyStoreError(
                        f"{shown} is another site here and its settings file names this same database: it may be "
                        "that company's live database and these its live rules. Nothing was changed; do not move them: "
                        "both founders decide (run book adapter-recovery-required, case: another tenant's copy)")
    except PolicyStoreError:
        raise
    except Exception:
        raise PolicyStoreError(cannot) from None


def _refuse_a_live_old_site_on_this_database(site: str, from_site: str) -> None:
    """ERP-022 (#1033 finding 3): an old site that is still on this bench and whose own site_config.json names this
    same database is a live company (this site's settings file is a copy): its rules are not moved. Only an old site
    whose folder is not there (renamed) or whose file names another database (restored into a new one) goes on, and
    then only when no other site folder here names this database either (#1130 read F8: company A renamed, its file
    names this database, and this site's file is a copy of it). Fail closed when it cannot be told: this site's own
    file must be found through the same sites folder and name this database; an old folder without a readable file
    with a database name is a refusal (half a restore). An old site id that is a link to this site's own folder (an
    alias) is refused here as well: requests under that name may still read the old id's rows.

    It cannot see a site on another bench, nor a live company whose folder is not in this sites folder while this
    site's settings file names that company's database (review 6530812409 Low 4). No sign in the database tells that
    case apart for certain: the rows that hold a site name or a tenant id (these rules and their audit rows, the state
    copy, the adapter's own tables) and their times are carried over whole by a restore or a copy, so no stored row
    shows which copy is live; and another tenant's state copy is also what a right move into a new tenant after a
    restore finds (ADR-0155). So nothing here refuses on it. The run book carries it as a rule both founders set:
    rules move into a database that holds another company's data only when both founders say yes."""
    local = getattr(policy_store._frappe, "local", None)
    sites_path, conf = getattr(local, "sites_path", None), getattr(local, "conf", None)
    this_db = getattr(conf, "db_name", None) if conf is not None else None
    cannot = "Cannot tell whose database this is; nothing was changed"
    if not sites_path or not this_db or from_site in (".", "..") or any(c in from_site for c in ("/", "\\", "\0")):
        raise PolicyStoreError(cannot)
    try:
        own_db = _site_db(sites_path, site)
    except Exception:
        raise PolicyStoreError(cannot) from None
    if own_db != this_db:
        raise PolicyStoreError(cannot)
    try:
        os.lstat(os.path.join(sites_path, from_site))
        old_folder = True
    except FileNotFoundError:
        old_folder = False
    except Exception:
        raise PolicyStoreError(cannot) from None
    if old_folder:
        try:
            other_db = _site_db(sites_path, from_site)
        except Exception:
            raise PolicyStoreError(f"{from_site!r} is still a folder here but its settings file cannot be read; "
                                   "nothing was changed") from None
        if other_db is None or other_db.lower() == this_db.lower():
            raise PolicyStoreError(
                f"{from_site!r} is still a site here and its settings file names this same database (or none): these "
                "may be that company's live rules. Nothing was changed; do not move them: both founders decide (run "
                "book adapter-recovery-required, case: another tenant's copy)")
    _other_site_on_this_database(sites_path, site, this_db, cannot)


def rekey_site_policies_command(**kwargs: Any) -> Dict[str, Any]:
    """The operator's entry for `bench execute`. A refusal is printed and ends the run with exit code 1, so it is the
    last line on the screen: on any exception `bench execute` tries the method name as an expression and ends with an
    unrelated NameError (pinned engine, `frappe/commands/utils.py` `execute`)."""
    try:
        return rekey_site_policies(**kwargs)
    except PolicyStoreError as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        raise SystemExit(1) from None


def rekey_site_policies(
    from_site: Optional[str] = None, actor: Optional[str] = None, on_conflict: str = "refuse",
    confirm: Optional[str] = None,
) -> Dict[str, Any]:
    """ERP-022 operator command: move stored rules restored under `from_site` to this site, in one transaction.

    Run it by hand with `bench --site <this site> execute ...` (it is not whitelisted and nothing calls it at
    migrate or from a request; it refuses inside a web request, and does not detect a background job). Without
    `from_site` it only reports the other site ids and their row counts. Where this site already holds a rule with
    the same id: an identical restored copy is dropped; differing ones are refused, with each differing field and
    both values, the restored rules this site lacks (they move in as they are) and a code over all of it, unless the operator chooses `on_conflict="keep_restored"` or `"keep_current"` (one
    choice for all of them) and passes that code as `confirm`. Every restored rule that would survive must pass the
    checks a new rule passes. All of this is checked before the first write. Every row changed gets an audit row
    naming the operator and the old site, with whole rows (who and when included); old audit rows stay as they are.
    Each moved rule gets its own row name `<this site>::<policy id>`; the report names other old site ids still left.
    """
    store = policy_store
    if not store.is_live_frappe:
        raise PolicyStoreError("Re-keying needs a site database: run it with bench --site <site> execute")
    if getattr(getattr(store._frappe, "local", None), "request", None) is not None:
        raise PolicyStoreError("Re-keying is refused inside a web request; run it by hand with bench execute")
    site = get_current_site_id()
    foreign = store._foreign_sites(site)
    if from_site is None:
        return {"site": site, "foreign_sites": foreign, "changed": False}
    if not isinstance(actor, str) or not actor.strip():
        raise PolicyStoreError("Name the operator who re-keys: actor='<your name>'")
    if from_site == site or from_site not in foreign:
        raise PolicyStoreError(f"No stored rules under {from_site!r} in this database; found {sorted(foreign)}")
    if on_conflict not in ("refuse", "keep_restored", "keep_current"):
        raise PolicyStoreError("on_conflict must be 'refuse', 'keep_restored' or 'keep_current'")
    _refuse_a_live_old_site_on_this_database(site, from_site)
    actor = actor.strip()
    db = store._frappe.db
    table = store.POLICY_TABLE
    cols = "name, policy_id, revision, " + ", ".join(_RULE_FIELDS + _PROVENANCE_FIELDS)
    report: Dict[str, Any] = {"site": site, "from_site": from_site, "changed": True, "rekeyed": [],
                              "dropped_identical": [], "replaced_current": [], "dropped_restored": [],
                              "inactive_after": [], "differing": {}, "other_sites_left": {}}
    try:
        restored = db.sql(f"SELECT {cols} FROM `{table}` WHERE site_id = %s ORDER BY policy_id FOR UPDATE",
                          (from_site,), as_dict=True) or []
        current = {r["policy_id"]: r for r in db.sql(
            f"SELECT {cols} FROM `{table}` WHERE site_id = %s FOR UPDATE", (site,), as_dict=True) or []}

        if not restored:  # a second operator who waited on the lock: the first one already moved them
            raise PolicyStoreError(f"No stored rules under {from_site!r} any more; nothing was changed")

        # Plan every row first; nothing is written until every check below has passed.
        def diff(row: Dict[str, Any]) -> List[str]:
            return [f for f in _RULE_FIELDS if str(row[f]) != str(current[row["policy_id"]][f])]

        conflicts = [(r, current[r["policy_id"]]) for r in restored if r["policy_id"] in current and diff(r)]
        moved_as_is = [r for r in restored if r["policy_id"] not in current]
        report["differing"] = {r["policy_id"]: diff(r) for r, _ in conflicts}
        if conflicts:
            code = _conflict_code(conflicts, moved_as_is)
            if on_conflict == "refuse" or confirm != code:
                shown = "; ".join(f"{r['policy_id']!r}: " + ", ".join(
                    f"{f} restored={r[f]!r} current={c[f]!r}" for f in diff(r)) for r, c in conflicts)
                only = ", ".join(repr(r["policy_id"]) for r in moved_as_is) or "none"
                raise PolicyStoreError(
                    f"Restored rules differ from this site's rules with the same id: {shown}. Restored rules this "
                    f"site does not have, which move in as they are: {only}. Nothing was changed. "
                    f"To choose for all of them, run again with on_conflict='keep_restored' or "
                    f"on_conflict='keep_current' and confirm='{code}'.")
        plan: List[Tuple[Dict[str, Any], str, str]] = []
        problems: List[str] = []
        for row in restored:
            pid = row["policy_id"]
            name = f"{site}::{pid}"  # the row's own name (the primary key); a save later writes exactly this name
            if pid in current and not diff(row):
                key = "dropped_identical"
            elif pid in current and on_conflict == "keep_current":
                key = "dropped_restored"
            else:
                key = "replaced_current" if pid in current else "rekeyed"
                bad = _invalid_restored_rule(row)
                if bad:
                    problems.append(bad)
                if len(name) > 140:
                    problems.append(f"{pid!r}: the re-keyed row name is longer than 140 characters")
            plan.append((row, key, name))
        if problems:
            raise PolicyStoreError("Restored rules that would not pass as a new rule today: "
                                   f"{'; '.join(problems)}; nothing was changed.")

        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")
        where = "WHERE site_id = %s AND policy_id = %s"
        actions = {"dropped_identical": "REKEY_DROPPED_DUPLICATE", "dropped_restored": "REKEY_DROPPED_RESTORED",
                   "replaced_current": "REKEY_REPLACED_CURRENT", "rekeyed": "REKEYED"}
        for row, key, name in plan:
            pid = row["policy_id"]
            as_restored = row
            if key.startswith("dropped"):
                db.sql(f"DELETE FROM `{table}` {where}", (from_site, pid))
            else:
                if key == "replaced_current":
                    db.sql(f"DELETE FROM `{table}` {where}", (site, pid))
                    # The surviving rule's revision moves past both, so revision numbers never repeat or go back.
                    row = {**row, "revision": max(int(row["revision"] or 1), int(current[pid]["revision"] or 1)) + 1}
                db.sql(f"UPDATE `{table}` SET site_id = %s, name = %s, revision = %s {where}",
                       (site, name, int(row["revision"] or 1), from_site, pid))
            # payload_after is the surviving rule (get_policy_revisions reads it as a snapshot). Every deleted row is
            # kept whole (name, who and when included) so it can be put back by hand: the restored row in
            # payload_before, and a replaced rule of this site in payload_before["replaced_current"].
            kept = current[pid] if key.startswith("dropped") else row
            if str(kept["active"]) in ("0", "False"):
                report["inactive_after"].append(pid)
            replaced = {"replaced_current": {**current[pid], "site_id": site}} if key == "replaced_current" else {}
            audit_id = f"aud_pol_{uuid.uuid4().hex[:12]}"
            db.sql(
                f"""
                INSERT INTO `{store.AUDIT_TABLE}` (
                    name, audit_id, site_id, policy_id, doctype, revision,
                    action, changed_by, payload_before, payload_after, timestamp
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (f"{site}::{audit_id}", audit_id, site, pid, row["doctype"], int(kept["revision"] or 1), actions[key],
                 actor, json.dumps({**as_restored, "site_id": from_site, **replaced}, default=str),
                 json.dumps({**kept, "site_id": site, "name": name}, default=str), now),
            )
            report[key].append(pid)
        # Rows under any other old site id stay refused; name them, so one run does not read as the whole repair.
        report["other_sites_left"] = store._foreign_sites(site)
        db.commit()
    except Exception as exc:
        db.rollback()
        if isinstance(exc, PolicyStoreError):
            raise
        raise PolicyStoreError(f"Re-keying failed; nothing was changed: {exc}") from exc
    _LOG.warning("ERP-022: %s re-keyed stored rules from %s to %s: %s", actor, from_site, site, report)
    return report
