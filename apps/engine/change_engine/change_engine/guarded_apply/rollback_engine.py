"""
Change engine 1-Click Soft-Rollback & Field Quarantine Engine
Implements ADR-001 (Rev 2.3) Section 8, Section 9, and Section 9.1:
- Role Authorization: strictly verifies caller roles (System Manager, Finance Director, Operations Director).
- Reversible Property Setters: restores baseline property value captured before mutation,
  or deletes the Property Setter if no baseline existed. Marks audit status ROLLED_BACK.
- Quarantinable Custom Fields (§9.1): ADR-001 forbids physical DROP COLUMN in Phase 1 & 2 to prevent data loss.
  Soft-quarantines the field by creating Property Setters with hidden = 1 and reqd = 0. Marks audit status QUARANTINED.
- Clears DocType cache and records durable recovery audit trail.
"""

import json
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Union

try:
    import frappe
except ImportError:
    frappe = None

from .property_setter_engine import FIELD_ORDER_PROPERTY, _refuse_options_on_virtual_field
from .report_engine import (
    ReportChangedSinceCheck, ReportWriteNotStarted, readers_open, report_fingerprint, signed_in_user)
from .safety_guardrails import TIER_1_GOVERNANCE_ROLES
from .schema_reconciler import (
    TIMEOUT_NOT_EFFECTIVE,
    acquire_scoped_locks,
    begin_fresh_read_view_checked,
    blocked_response,
    engine_refusal,
    read_apply_target,
    release_scoped_locks,
    set_lock_wait_timeout_checked,
    settle_apply,
    target_unchanged,
)

logger = logging.getLogger(__name__)

AUTHORIZED_ROLLBACK_ROLES: Set[str] = {
    "System Manager",
    "Finance Director",
    "Operations Director",
}  # Q-962 (both founders, option 1): Sales Manager may not take a change back


# Only a deployment that took effect can be reverted. A FAILED_CLEAN, REJECTED or unknown one changed nothing, and its
# "revert" would undo what was there before it (for a property setter: delete the live one), so it is refused (CE-SEC-016).
REVERTIBLE_STATUSES = frozenset({"APPLIED"})

# What the revert reads from the record, kept in its hold so the held row still says what it was (CE-SEC-016).
_REVERT_CONTEXT_KEYS = ("deployment_type", "fieldname", "property_name", "property_type", "baseline_value",
                        "baseline_snapshot", "report_name", "workflow_name", "written_report",
                        "requested_by", "failed_revert", "earlier_failed_reverts")  # slices E and F: who, in the hold
# Slice F (#1127 Low 4): the lines of failed reverts a deployment keeps, its latest one included; the oldest is dropped.
_FAILED_REVERT_LINES = 5

_HELD_REASONS = {
    "revert_in_progress": "A revert of this deployment started and did not finish; it is held for recovery.",
    "revert_failed": "The revert failed and its effect could not be ruled out; the deployment is held for recovery.",
    "finalization_failed": "The revert ran but its outcome could not be recorded; the deployment is held for recovery.",
    "session_discarded": "The database session was discarded during the revert; the deployment is held for recovery.",
    "revert_hold_unconfirmed": "The revert hold could not be confirmed: its write failed and the deployment could not "
                               "be read back, so it may be held for recovery. Nothing was reverted.",
}

# Slice F (item 4): the hold's own write raised and the session is then gone (rolled back or discarded, or its lock
# lost), so the row cannot be read again here: the hold may have landed. Nothing was reverted.
HOLD_MAY_HAVE_LANDED: Dict[str, Any] = {
    "status": "REJECTED",
    "stage": "PREPARE",
    "reason_code": "engine_unavailable",
    "reason": "Fail-closed: the revert hold could not be confirmed and the session was lost, so the deployment may be "
              "held for recovery; nothing was reverted. Read its record before sending the revert again.",
}

HOLD_NOT_RECORDED: Dict[str, Any] = {
    "status": "REJECTED",
    "stage": "PREPARE",
    "reason_code": "engine_unavailable",
    "reason": "Fail-closed: the revert hold could not be recorded; nothing was reverted.",
}

HOLD_NOT_CONFIRMED: Dict[str, Any] = {
    **HOLD_NOT_RECORDED,
    "reason": "Fail-closed: the revert hold could not be recorded; nothing was reverted. If its write went through "
              "after all, the deployment is held for recovery: read its record before sending the revert again.",
}


# The guarded adapter writes each revert kind needs; an adapter without them is refused before the hold, never routed
# around through direct Frappe writes that skip the lock check (CE-SEC-016 review).
_REVERT_MUTATORS = {
    "report": ("apply_report", "set_report_disabled"),
    "workflow": ("set_workflow_active",),
    "property_setter": ("apply_property_setter", "delete_property_setter"),
    "custom_field": ("apply_property_setter",),
}

MUTATOR_MISSING: Dict[str, Any] = {
    "status": "REJECTED",
    "stage": "PREPARE",
    "reason_code": "engine_unavailable",
    "reason": "Fail-closed: the adapter has no guarded write for this revert; nothing was reverted.",
}


# #979 M3: the ids the adapter gives its deployments (`FrappeRuntimeBackend._next_id`): `<prefix>_<32 hex>` since
# 049c349cc, `<prefix>_<8 digits>` before. The direct endpoints' own default is 12 hex, so it never matches, and they refuse
# a caller-picked id of this shape before any work (#1042 round 1, Low 3). Case-insensitive: the audit table's lookup by
# id may be too.
_ADAPTER_ID = re.compile(r"dep_(?:cf|ps|wf|rep|fo)_(?:[0-9a-f]{32}|[0-9]{8})", re.IGNORECASE)


def adapter_made(deployment_id: Any) -> bool:
    """True when the id has the shape of one the adapter made (`_ADAPTER_ID`)."""
    return isinstance(deployment_id, str) and _ADAPTER_ID.fullmatch(deployment_id.strip()) is not None


def adapter_only_here(in_engine: Optional[bool] = None) -> bool:
    """BPL-050: True where the direct field, property and workflow endpoints (deploy and revert) are closed, so such a
    change on this site goes only through the adapter. Inside the engine (a Frappe session or site; `in_engine` when the
    caller already knows) they run only on a dev or test machine (`is_production`: unset or unknown counts as
    production). Outside the engine (unit tests, no HTTP surface) they run. Anything that cannot be read closes them."""
    try:
        if in_engine is None:
            in_engine = frappe is not None and bool(getattr(getattr(frappe, "session", None), "user", None)
                                                    or getattr(getattr(frappe, "local", None), "site", None))
        if not in_engine:
            return False
        from change_engine.adapter.store_api import is_production

        return is_production(False) is not False
    except Exception:  # noqa: BLE001 - fail closed
        return True


def inspection_failed(deployment_id: Any, start_time: float) -> Dict[str, Any]:
    """The fixed answer for a revert that failed before its first write: no exception text (CE-SEC-016 review)."""
    return {
        "deployment_id": deployment_id if isinstance(deployment_id, str) and "#" not in deployment_id else None,
        "status": "REJECTED",
        "success": False,
        "stage": "INSPECT",
        "disposition": "ENGINE_UNAVAILABLE",
        "reason_code": "engine_unavailable",
        "reason": "The deployment record could not be read; the rollback was not attempted.",
        "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
    }


def _revert_hold(record: Dict[str, Any], reason_code: str, named: bool = False) -> Dict[str, Any]:
    """The RECOVERY_REQUIRED outcome that holds a deployment whose revert started: fixed text and the record's own
    revert inputs only, never an exception's text. ``named`` (a report revert; slice E, #1120 point 1): it also names the
    signed-in user who started it (`revert_started_by`), so a hold left by a failure or a crash says who."""
    prior = record.get("outcome") if isinstance(record.get("outcome"), dict) else {}
    kept = {k: record[k] for k in _REVERT_CONTEXT_KEYS if record.get(k) is not None}
    return {**prior, **kept, "status": "RECOVERY_REQUIRED", "success": False, "stage": "REVERT", "disposition": "REVERT_HELD",
            "reason_code": reason_code, "reason": _HELD_REASONS[reason_code],
            "held_from_status": record.get("status"), **({"revert_started_by": _session_user()} if named else {})}


def _report_name(record: Dict[str, Any]) -> Any:
    baseline = record.get("baseline_snapshot") or {}
    outcome = record.get("outcome") if isinstance(record.get("outcome"), dict) else {}
    return record.get("report_name") or baseline.get("deployed_report_name") or outcome.get("report_name")


def _report_restore_refusal(db: Any, record: Dict[str, Any], deployment_id: str, doctype: str, site_id: str,
                            start_time: float) -> Optional[Dict[str, Any]]:
    """BPL-033 slice 5 A: before the hold of a report revert, in this order (slice D: the later deployments first, for
    an older version as for a new report): no report step of a plan on the site may be held without naming its report
    (ADR-0161, `recovery_hold`); no later deployment of the same report may be applied or held (#979 M2, also when it
    wrote the same content or is on another type, `report_newer_deployment`); the deployment must have recorded what it
    wrote and, unless it made the report (`had_existing_report` exactly False), the version before it (#979 Low 16,
    else `report_unverifiable`); the report must still be that row, Custom Role readers included (`get_report_state`,
    `report_fingerprint`; else `report_changed`); the report and its earlier version on the deployment's own type
    (ADR-0161, `report_other_record_type`: the lock and the hold check cover that type only); every link of the old
    version still on the engine (#979 M1: `report_role_missing`, `report_link_missing`). ``site_id`` is the canonical
    identity, so rows under the legacy host name count too (#979 Low 4). Nothing is written and no hold is left. A
    failed, missing or unclear read raises (the caller answers `inspection_failed`), never "go on"; ``None`` when the
    revert may go on."""
    baseline = record.get("baseline_snapshot") or {}
    previous = baseline.get("previous_report_data")
    new = baseline.get("had_existing_report") is False
    outcome = record.get("outcome") if isinstance(record.get("outcome"), dict) else {}
    written = record.get("written_report") or outcome.get("written_report")
    name = _report_name(record)
    unnamed = db.adapter_report_held_unnamed(site_id)
    if unnamed is not True and unnamed is not False:
        raise LookupError("the held plan step lookup gave no clear answer")
    newer = not unnamed and db.later_report_deployments(site_id, name, deployment_id)
    unverifiable = not isinstance(written, dict) or not (new or (isinstance(previous, dict) and previous))
    current = None if unnamed or newer or unverifiable else db.get_report_state(name)
    if unnamed:
        code, disposition = "recovery_hold", "PLAN_REPORT_STEP_HELD"
        reason = ("A report step of a plan on this site is in progress or held and its record names no report; "
                  "nothing was reverted. Try again when it has finished or been recovered.")
    elif newer and getattr(db, "report_names_not_compared", False) is True:
        # #1167 L4: counted only because the store could not compare the report names; same code, a true text
        code, disposition = "report_newer_deployment", "NEWER_REPORT_DEPLOYMENT_APPLIED"
        reason = ("The report names could not be compared with the later deployments just now, so nothing was "
                  "reverted; try again in a moment.")
    elif newer:
        code, disposition = "report_newer_deployment", "NEWER_REPORT_DEPLOYMENT_APPLIED"
        reason = ("A later deployment of this report is still applied or held; revert or recover that one first. "
                  "Nothing was reverted.")
    elif unverifiable:
        code, disposition = "report_unverifiable", "REPORT_NOT_VERIFIABLE"
        reason = ("The deployment did not record the report it wrote or the version before it, so the revert cannot "
                  "be checked; nothing was reverted.")
    elif current is None or report_fingerprint(current) != written:
        code, disposition = "report_changed", "REPORT_CHANGED_SINCE_DEPLOYMENT"
        reason = "The report was changed after this deployment wrote it; it was left as it is and nothing was reverted."
    elif written.get("ref_doctype") != doctype or (not new and previous.get("ref_doctype") != doctype):
        code, disposition = "report_other_record_type", "REPORT_OTHER_RECORD_TYPE"
        reason = "The report or its earlier version is on another record type than its deployment; nothing was reverted."
    elif not new and (gone := db.missing_report_links(previous)):
        if "roles" in gone:
            code, disposition = "report_role_missing", "REPORT_ROLE_MISSING"
            reason = "A reader role of the earlier report no longer exists; nothing was reverted."
        else:
            code, disposition = "report_link_missing", "REPORT_LINK_MISSING"
            reason = "A record the earlier report links to no longer exists; nothing was reverted."
    else:
        return None
    # #979 L4: a refusal before the hold leaves the deployment's audit row as it was (like the other refusals before the
    # hold); this fixed line, with no report content, is its trace.
    logger.warning("revert of %s refused before any write: %s (%s)", deployment_id, code, doctype)
    return {
        "deployment_id": deployment_id,
        "status": "REJECTED",
        "success": False,
        "stage": "INSPECT",
        "disposition": disposition,
        "reason_code": code,
        "reason": reason,
        "doctype": doctype,
        "report_name": name,
        "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
    }


def _session_user() -> Optional[str]:
    """The signed-in user of the server session, or ``None`` (#979 Low 15). Never taken from the request."""
    return signed_in_user(frappe)


def _stored_outcome(record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The deployment's stored outcome as read under the lock (its text column, else the in-memory dict), or None."""
    original = record.get("outcome_json")
    try:
        original = json.loads(original) if isinstance(original, str) else record.get("outcome")
    except ValueError:
        original = None
    return original if isinstance(original, dict) else None


def _give_back(persist: Any, record: Dict[str, Any], deployment_id: str, code: str, named: bool = True) -> bool:
    """Slice D2: write the deployment's stored outcome back over its revert hold with the guarded write, as it was read
    under the lock (an APPLIED one only) plus one durable line of this failed revert (`failed_revert`: who, when, the
    answer's code; #1127 Low 3), so the deployment is applied and revertible again and its record type is no longer
    held. Slice F (#1127 Low 4): an earlier line moves to `earlier_failed_reverts`, oldest first, at most
    `_FAILED_REVERT_LINES` lines in all (the oldest dropped). ``named`` False (slice F, #979 M1: a workflow, property or
    field undo, whose apply engines replay the stored outcome as it is): the outcome goes back exactly as read, with no
    line, so a replay never shows a user; the try is in the server log. ``False`` (the hold stays) when the stored
    outcome is not an applied one or the write fails. Only for a hold whose revert wrote nothing."""
    original = _stored_outcome(record)
    if not isinstance(original, dict) or original.get("status") != "APPLIED" or record.get("status") != "APPLIED":
        return False
    earlier = [line for line in (original.get("earlier_failed_reverts") or []) if isinstance(line, dict)] + (
        [original["failed_revert"]] if isinstance(original.get("failed_revert"), dict) else [])
    put_back: Dict[str, Any] = {"outcome": {
        **original, **({"earlier_failed_reverts": earlier[-(_FAILED_REVERT_LINES - 1):]} if earlier else {}),
        "failed_revert": {"by": _session_user(), "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                          "code": code}} if named else dict(original)}
    if record.get("payload_hash"):
        put_back["payload_hash"] = record["payload_hash"]  # the in-memory idempotency store keeps it with the outcome
    try:
        persist(deployment_id, put_back)
    except Exception:
        logger.exception("could not give back the revert hold of %s", deployment_id)
        return False
    return True


def _landed_hold_given_back(db: Any, persist: Any, record: Dict[str, Any], deployment_id: str,
                            named: bool = True) -> Optional[bool]:
    """Slice D2: the hold's own write raised, and its commit may still have gone through (no revert write was tried).
    After the rollback, read the row again: still applied, nothing to give back; held by this revert (reason
    `revert_in_progress` and held from the status read under the lock; #1127 Low 4), give it back. ``False`` when the
    row is held otherwise or cannot be given back (the answer then says held); ``None`` when the row cannot be read
    (slice F, #1127 Low 3: the answer then says it may be held). Slice F: every kind of undo; ``named`` as for
    `_give_back` (a report undo's line)."""
    try:
        now = _read_record(db, deployment_id)
    except Exception:
        logger.exception("the row of %s could not be read after its hold failed", deployment_id)
        return None
    if not isinstance(now, dict):
        return None
    if now.get("status") == "APPLIED":
        return True
    held = now.get("outcome") if isinstance(now.get("outcome"), dict) else now
    return (now.get("status") == "RECOVERY_REQUIRED" and held.get("reason_code") == "revert_in_progress"
            and held.get("held_from_status") == record.get("status")
            and _give_back(persist, record, deployment_id, HOLD_NOT_RECORDED["reason_code"], named))


def _still_written(db: Any, record: Dict[str, Any]) -> bool:
    """#1127 Low 1: the report's content reads back as the row this deployment wrote (`report_fingerprint` of
    `get_report_state`, as `_report_restore_refusal` compares it). ``False`` when it differs, is gone or cannot be read
    (never "unchanged")."""
    outcome = record.get("outcome") if isinstance(record.get("outcome"), dict) else {}
    written = record.get("written_report") or outcome.get("written_report")
    try:
        current = db.get_report_state(_report_name(record))
    except Exception:
        logger.exception("the report could not be read back after its failed revert")
        return False
    return isinstance(written, dict) and isinstance(current, dict) and report_fingerprint(current) == written


def _workflow_name(record: Dict[str, Any]) -> Any:
    baseline = record.get("baseline_snapshot") or {}
    return (record.get("workflow_name") or baseline.get("deployed_workflow_name")
            or (record.get("outcome") or {}).get("workflow_name"))


def _property_name(record: Dict[str, Any]) -> Any:
    outcome = record.get("outcome") if isinstance(record.get("outcome"), dict) else {}
    return record.get("property_name") or outcome.get("property_name")


def _undo_target(db: Any, record: Dict[str, Any], kind: str, doctype: str) -> Any:
    """Slice F (#979 M1): what the FIRST write of a workflow, property or field undo writes, as committed now
    (`read_apply_target`: its rows and their `modified`; ``None`` when it cannot be read, never "unchanged"). The first
    write is enough: a second one runs only after the first returned, and then the undo stays held."""
    if kind == "workflow":
        return read_apply_target(db, "workflow", doctype, _workflow_name(record))
    property_name = _property_name(record) if kind == "property_setter" else "hidden"  # a quarantine: hidden first
    return read_apply_target(db, "property_setter", doctype, None, record.get("fieldname", ""), property_name)


def _clear_hold(db: Any, persist: Any, record: Dict[str, Any], deployment_id: str, exc: Exception,
                target_before: Any, doctype: str, start_time: float, kind: str = "report") -> Optional[Dict[str, Any]]:
    """Slice D2 (#979 M1; CE-SEC-016 stays: a revert that may have written is held): an undo whose write stopped
    BEFORE it wrote anything gives its hold back, so the record type is not held for good. Called only after the failed
    write was rolled back (`settle_apply`) and only while its first write call had not returned. Proof that nothing
    was written, for a report: the write's own `ReportWriteNotStarted` (raised before any write: the row lock failed or
    timed out, or `ReportChangedSinceCheck`), else the report reads back exactly as before the hold
    (`read_apply_target`: its row, `disabled` and `modified`) AND its content is still the row this deployment wrote
    (`report_fingerprint`, the compare of the checks before the hold; #1127 Low 1: a write that landed with the same
    `modified` is held). Slice F, a workflow, property or field undo (``kind``): its first write's target reads back
    exactly as before the hold (`_undo_target`, read under the same lock). The stored outcome (APPLIED, as read under
    the lock) is written back with the guarded write (`_give_back`), so the deployment is applied and revertible again.
    ``None`` (the hold stays) when there is no proof, the stored outcome is not an applied one, or the write back
    fails."""
    if kind != "report":
        if not target_unchanged(target_before, _undo_target(db, record, kind, doctype)):
            return None
        code = "revert_failed_clean"
        if not _give_back(persist, record, deployment_id, code, named=False):
            return None
        return _given_back_answer(deployment_id, code, doctype, start_time)
    before_write = isinstance(exc, ReportWriteNotStarted)
    if not (before_write or (target_unchanged(target_before,
                                              read_apply_target(db, "report", doctype, _report_name(record)))
                             and _still_written(db, record))):
        return None
    code = ("report_changed" if isinstance(exc, ReportChangedSinceCheck)
            else "report_reread_failed" if before_write else "revert_failed_clean")
    if not _give_back(persist, record, deployment_id, code):
        return None
    return _given_back_answer(deployment_id, code, doctype, start_time)


_clear_report_hold = _clear_hold  # the name slice D2's tests import


def _given_back_answer(deployment_id: str, code: str, doctype: str, start_time: float) -> Dict[str, Any]:
    logger.warning("revert of %s stopped before any write (%s); its hold was given back", deployment_id, code)
    return {
        "deployment_id": deployment_id,
        "status": "FAILED_CLEAN",
        "success": False,
        "stage": "REVERT",
        "disposition": "REVERT_FAILED_CLEAN",
        "reason_code": code,
        "reason": {
            "report_changed": "The report changed after the revert checked it; it was left as it is and nothing was "
                              "reverted. The deployment is still applied.",
            "report_reread_failed": "The report could not be read under its lock; nothing was reverted. The "
                                    "deployment is still applied; the revert can be sent again.",
            "revert_failed_clean": "The revert failed before anything was written; nothing was reverted. The "
                                   "deployment is still applied; the revert can be sent again.",
        }[code],
        "doctype": doctype,
        "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
    }


def _read_record(db: Any, deployment_id: str) -> Optional[Dict[str, Any]]:
    if hasattr(db, "get_deployment_record") and callable(getattr(db, "get_deployment_record", None)):
        return db.get_deployment_record(deployment_id)
    if hasattr(db, "audit_journal") and isinstance(db.audit_journal, dict):
        return db.audit_journal.get(deployment_id)
    return None


def _already_finished(record: Dict[str, Any], deployment_id: str, start_time: float) -> Optional[Dict[str, Any]]:
    """The answer for a deployment that is already rolled back or quarantined, else ``None``."""
    status = record.get("status")
    if status not in ("ROLLED_BACK", "QUARANTINED"):
        return None
    done = "rolled back" if status == "ROLLED_BACK" else "quarantined"
    stored = record.get("outcome") if isinstance(record.get("outcome"), dict) else record
    opened = stored.get("open_to_everyone")  # slice F (M2 of the slice E read): a replay says it again
    return {
        **({"open_to_everyone": opened} if isinstance(opened, bool) else {}),
        "deployment_id": deployment_id,
        "status": status,
        "success": True,
        "disposition": f"ALREADY_{status}",
        "message": f"Deployment '{deployment_id}' is already {done}.",
        "doctype": record.get("doctype"),
        "fieldname": record.get("fieldname"),
        "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
    }


def execute_rollback(
    deployment_id: str,
    caller_roles: Optional[Union[List[str], Set[str]]] = None,
    db: Any = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """
    Executes a 1-click rollback or quarantine according to ADR-001 Rev 2.3 (§5, §8, §9.1).

    1. Strictly verifies role authorization: only System Manager, Finance Director,
       Operations Director can revert.
    2. Retrieves deployment record from tabChange Engine Audit (or db audit store).
    3. Reversible Property Setters:
       - Restores the baseline property value captured before mutation. If no baseline
         existed, removes the Property Setter.
       - Marks audit status ROLLED_BACK.
    4. Quarantinable Custom Fields (§9.1):
       - ADR-001 forbids physical DROP COLUMN in Phase 1 & 2 to prevent data loss.
       - Soft-quarantines the field by creating Property Setters with hidden = 1 and reqd = 0.
       - Marks audit status QUARANTINED.
    5. Clears DocType cache and returns structured outcome.
    """
    start_time = time.perf_counter()

    # Step 1: Strictly verifies role authorization (§5, §10).
    # Fails closed (CE-SEC-002): a missing session user or a failed lookup means no roles.
    if caller_roles is None:
        caller_roles = []
        try:
            user = getattr(getattr(frappe, "session", None), "user", None) if frappe else None
            if user:
                caller_roles = list(frappe.get_roles(user))
        except Exception:
            caller_roles = []

    caller_role_set = set(caller_roles)
    if not caller_role_set.intersection(AUTHORIZED_ROLLBACK_ROLES):
        execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
        if kwargs.get("raise_on_unauthorized"):
            if frappe and hasattr(frappe, "PermissionError"):
                raise frappe.PermissionError(
                    f"Unauthorized: Role {sorted(caller_role_set)} lacks rollback authority {sorted(AUTHORIZED_ROLLBACK_ROLES)}."
                )
            raise PermissionError(
                f"Unauthorized: Role {sorted(caller_role_set)} lacks rollback authority {sorted(AUTHORIZED_ROLLBACK_ROLES)}."
            )
        return {
            "deployment_id": deployment_id,
            "status": "REJECTED",
            "success": False,
            "stage": "AUTHORIZATION",
            "disposition": "UNAUTHORIZED_ROLE",
            "reason": (
                f"User roles {sorted(caller_role_set)} lack required rollback authority. "
                f"Required one of: {sorted(AUTHORIZED_ROLLBACK_ROLES)}."
            ),
            "execution_time_ms": execution_time_ms,
        }

    # Steps 2 and 3 write nothing; any error in them is answered with a fixed code, never raised (CE-SEC-016 review).
    try:
        # Step 2: Resolve database adapter
        if db is None:
            from change_engine.api.endpoints import FrappeDeploymentAdapter
            db = FrappeDeploymentAdapter()

        # Step 3: Retrieves deployment record from tabChange Engine Audit (or db audit store). A fresh view first:
        # the read's audit-table check (CREATE TABLE IF NOT EXISTS) commits implicitly, so it must never run over a
        # caller's pending writes; with writes pending the view refuses and nothing is read (CE-SEC-011 review).
        failed_view = begin_fresh_read_view_checked(db)
        if failed_view:
            return engine_refusal(blocked_response(failed_view), deployment_id, "ENGINE_UNAVAILABLE", start_time)
        record = _read_record(db, deployment_id)
        # ``None`` alone means "no such deployment"; anything else that is not a non-empty mapping (an empty list,
        # tuple or dict) is a malformed read, refused, never reported as missing (CE-SEC-016 review round 2).
        if record is not None and (not isinstance(record, dict) or not record):
            raise TypeError("the deployment record is not a mapping")
    except Exception:
        logger.exception("rollback lookup failed for %s", deployment_id)
        return inspection_failed(deployment_id, start_time)

    if record is None:
        execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
        return {
            "deployment_id": deployment_id,
            "status": "REJECTED",
            "success": False,
            "stage": "INSPECT",
            "disposition": "DEPLOYMENT_NOT_FOUND",
            "reason": f"Deployment record '{deployment_id}' was not found in audit store.",
            "execution_time_ms": execution_time_ms,
        }

    finished = _already_finished(record, deployment_id, start_time)
    if finished is not None:
        return finished

    # The recorded identity may be the tenant site's host name (a legacy row). The lock and the hold lookup use the
    # authoritative identity, the scope of every current operation; the recorded one only checks that the locked
    # reread is still the same row (CE-SEC-016 review round 2).
    site_id = record.get("site_id") or "default"
    try:
        from change_engine.api.endpoints import canonical_site_id
        lock_site_id = canonical_site_id(site_id, getattr(db, "_frappe", None), getattr(db, "site_resolver", None))
    except Exception:
        logger.exception("the site identity of %s could not be resolved", deployment_id)
        return inspection_failed(deployment_id, start_time)
    doctype = record.get("doctype", "")
    fieldname = record.get("fieldname", "")

    # Step 4: The target lock (<= 64 chars, §7.2), then a fresh read view, then the record and its hold are read
    # AGAIN under the lock (CE-SEC-011): the unlocked read above only finds which target to lock.
    held: List[str] = []
    # Slice D2: the target as committed before the hold, and whether an undo write call was sent ("started") or
    # returned ("done"); slice F: for every kind (#979 M1).
    is_report, kind, target_before, write = False, "", None, "none"
    # M1 of the slice F read: once a report undo's restore write returned, whether the readers it put back leave the
    # report readable by everybody; a held answer and its hold row then say so too (None: no such write returned).
    opened: Optional[bool] = None
    # "inspect" until the hold is committed, "revert" while the revert writes run, "finalize" for the final outcome.
    progress = "inspect"
    try:
        lock_wait_seconds = int(kwargs.get("lock_wait_seconds", 5))
        locked = acquire_scoped_locks(db, held, lock_site_id, doctype, None, lock_wait_seconds)
        if locked is not None:
            code, reason = locked
            execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
            return {
                "deployment_id": deployment_id,
                "status": "REJECTED",
                "success": False,
                "stage": "ACQUIRE",
                "disposition": "LOCK_CONTENTION_OR_TIMEOUT",
                "reason_code": code,
                "reason": reason.replace("MariaDB GET_LOCK", "MariaDB GET_LOCK for rollback"),
                "doctype": doctype,
                "fieldname": fieldname,
                "execution_time_ms": execution_time_ms,
            }

        failed_view = begin_fresh_read_view_checked(db)
        if failed_view:
            return engine_refusal(blocked_response(failed_view), deployment_id, "ENGINE_UNAVAILABLE", start_time,
                                  doctype=doctype)
        fresh = _read_record(db, deployment_id)
        # A deployment that is still PREPARED or RECOVERY_REQUIRED is a hold: an ordinary revert must not clear it
        # (the locked recovery path is CE-SEC-009). The same record, the same row, now seen under the lock.
        if isinstance(fresh, dict) and fresh.get("status") in ("PREPARED", "RECOVERY_REQUIRED"):
            # M1 of the slice F read: a hold left after the restore landed says again whether everybody can read it.
            told_again = (_stored_outcome(fresh) or {}).get("open_to_everyone")
            return {
                **({"open_to_everyone": told_again} if isinstance(told_again, bool) else {}),
                "deployment_id": deployment_id,
                "status": "REJECTED",
                "success": False,
                "stage": "INSPECT",
                "disposition": "DEPLOYMENT_ON_HOLD",
                "reason_code": "recovery_hold",
                "reason": "The deployment is held for recovery; it cannot be reverted until it is recovered.",
                "doctype": fresh.get("doctype"),
                "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
            }
        if (not isinstance(fresh, dict) or fresh.get("doctype", "") != doctype
                or (fresh.get("site_id") or "default") != site_id):
            # The record vanished or is not the one whose target was locked: nothing is done.
            return engine_refusal(blocked_response("deployment record"), deployment_id, "ENGINE_UNAVAILABLE",
                                  start_time, doctype=doctype)
        finished = _already_finished(fresh, deployment_id, start_time)  # a concurrent revert finished first
        if finished is not None:
            return finished
        if fresh.get("status") not in REVERTIBLE_STATUSES:
            return {
                "deployment_id": deployment_id,
                "status": "REJECTED",
                "success": False,
                "stage": "INSPECT",
                "disposition": "DEPLOYMENT_NOT_REVERTIBLE",
                "reason_code": "not_revertible",
                "reason": "Only an applied deployment can be reverted; this one did not take effect.",
                "doctype": doctype,
                "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
            }
        # Everything below acts on the record as seen under the lock: a copy, because the hold rewrites the stored one.
        record = dict(fresh)
        if (str(deployment_id).startswith("dep_fo_") or adapter_made(deployment_id)
                or adapter_made(record.get("deployment_id"))
                or record.get("property_name") == FIELD_ORDER_PROPERTY):
            # BPL-033 slice 5 B, and #979 M3 (Eldon, 2026-12-24, option 1): a change the adapter made (field, property,
            # workflow, report, field order) goes back only by the adapter's own rollback, which asks for approval and
            # keeps its record right; never by this endpoint. One rule for every kind, refused before any hold.
            return {
                "deployment_id": deployment_id,
                "status": "REJECTED",
                "success": False,
                "stage": "INSPECT",
                "disposition": "DEPLOYMENT_NOT_REVERTIBLE",
                "reason_code": "adapter_rollback_only",
                "reason": "A change the adapter made is taken back by the change's own rollback, not by this endpoint.",
                "doctype": doctype,
                "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
            }

        # Step 5: Classify deployment type (Report vs Workflow vs Property Setter vs Custom Field)
        is_report = (
            record.get("deployment_type") == "report"
            or bool(record.get("report_name"))
            or (isinstance(record.get("outcome"), dict) and record["outcome"].get("disposition") == "REPORT_BUILDER_DEPLOYED")
            or (isinstance(record.get("baseline_snapshot"), dict) and "deployed_report_name" in record["baseline_snapshot"])
        )

        is_workflow = (
            record.get("deployment_type") == "workflow"
            or bool(record.get("workflow_name"))
            or (isinstance(record.get("outcome"), dict) and record["outcome"].get("disposition") == "WORKFLOW_STATE_MACHINE_ACTIVATED")
            or (isinstance(record.get("baseline_snapshot"), dict) and "deployed_workflow_name" in record["baseline_snapshot"])
        )

        is_property_setter = (
            record.get("deployment_type") == "property_setter"
            or bool(record.get("property_name"))
            or (isinstance(record.get("outcome"), dict) and record["outcome"].get("disposition") == "PROPERTY_SETTER_APPLIED")
            or (isinstance(record.get("baseline_snapshot"), dict) and "had_existing_property_setter" in record["baseline_snapshot"])
        )

        kind = ("report" if is_report else "workflow" if is_workflow
                else "property_setter" if is_property_setter else "custom_field")
        if kind != "report" and adapter_only_here():
            # BPL-050: the direct field, property and workflow endpoints are closed on a site that is not a dev or test
            # machine, and so is the revert of what they made; deployments the adapter made were refused above
            # (`adapter_rollback_only`), so only a direct one reaches here. A report goes back by its own checks below.
            workflow = kind == "workflow"
            return {
                "deployment_id": deployment_id,
                "status": "REJECTED",
                "success": False,
                "stage": "INSPECT",
                "disposition": "DIRECT_WORKFLOW_CLOSED" if workflow else "DIRECT_CHANGE_CLOSED",
                "reason_code": "direct_workflow_revert_closed" if workflow else "direct_change_revert_closed",
                "reason": ("The direct workflow endpoints are closed on this site, so this revert is refused." if workflow
                           else "The direct field and property endpoints are closed on this site, so this revert is "
                                "refused."),
                "doctype": doctype,
                "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
            }
        if not all(callable(getattr(db, name, None)) for name in _REVERT_MUTATORS[kind]):
            return engine_refusal(MUTATOR_MISSING, deployment_id, "ENGINE_UNAVAILABLE", start_time, doctype=doctype)

        # A hold on ANY deployment of this site and DocType blocks the revert, like it blocks an apply: another
        # revert may be partly applied there (CE-SEC-016 review). Read under the same lock; a failed or missing
        # lookup blocks, it is never read as "not held".
        lookup = getattr(db, "is_target_in_recovery_required", None)
        try:
            if not callable(lookup):
                raise LookupError("the adapter has no recovery lookup")
            target_held = lookup(lock_site_id, doctype)
        except Exception:
            logger.exception("durable recovery lookup failed for %s", deployment_id)
            return engine_refusal(blocked_response("recovery"), deployment_id, "ENGINE_UNAVAILABLE", start_time,
                                  doctype=doctype)
        if target_held is not False:
            return {
                "deployment_id": deployment_id,
                "status": "REJECTED",
                "success": False,
                "stage": "INSPECT",
                "disposition": "TARGET_IN_RECOVERY_REQUIRED",
                "reason_code": "recovery_hold",
                "reason": "Another deployment of this target is held for recovery; nothing can be reverted until "
                          "it is recovered.",
                "doctype": doctype,
                "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
            }

        if is_report:
            refused = _report_restore_refusal(db, record, deployment_id, doctype, lock_site_id, start_time)
            if refused is not None:
                return refused
            target_before = read_apply_target(db, "report", doctype, _report_name(record))
        else:
            target_before = _undo_target(db, record, kind, doctype)  # slice F: under the lock, before the hold

        # CE-SEC-016: the hold is committed BEFORE the first revert write, under the lock, like a deployment's
        # intent. A revert that fails part way (also when a lost lock discards the session, and nothing more can be
        # written) leaves it, so the deployment stays held; only a finished revert replaces it. Slice D2: a report
        # revert that provably wrote nothing gives it back (`_clear_hold`; slice F: every kind).
        # Slice F (item 4): the session's lock-wait time, set and read back before the hold, as the report engine does
        # (CE-SEC-008); not effective: refused with nothing held. It bounds metadata-lock waits only: a row lock waits
        # for the server's `innodb_lock_wait_timeout`, and when it is not granted the write raises before writing and
        # the hold is given back (`_clear_hold`).
        # The value is kept from 1 to 60 s (the adapter's range), so a wait this undo took before (0, or a long
        # one) is never refused for it.
        if not set_lock_wait_timeout_checked(db, min(max(lock_wait_seconds, 1), 60)):
            return engine_refusal(TIMEOUT_NOT_EFFECTIVE, deployment_id, "LOCK_TIMEOUT_NOT_EFFECTIVE", start_time,
                                  doctype=doctype)
        persist = getattr(db, "persist_guarded_outcome", None)
        if not callable(persist):
            return engine_refusal(HOLD_NOT_RECORDED, deployment_id, "ENGINE_UNAVAILABLE", start_time, doctype=doctype)
        try:
            persist(deployment_id, {"outcome": _revert_hold(record, "revert_in_progress", is_report)})
        except Exception:
            logger.exception("could not record the revert hold for %s", deployment_id)
            if not settle_apply(db, failed=True):
                # Slice F (item 4): the session is gone, so the row cannot be read again: the hold may have landed.
                return engine_refusal(HOLD_MAY_HAVE_LANDED, deployment_id, "ENGINE_UNAVAILABLE", start_time,
                                      doctype=doctype)
            landed = _landed_hold_given_back(db, persist, record, deployment_id, is_report)  # slice F: every kind
            if landed is False or (landed is None and is_report):
                # Slice D2: the hold may have landed and could not be given back: say so, never "not recorded"; slice F
                # (#1127 Low 3): "held" when the row shows it, "may be held" when the row could not be read.
                code = "revert_in_progress" if landed is False else "revert_hold_unconfirmed"
                return {"deployment_id": deployment_id, "status": "RECOVERY_REQUIRED", "success": False,
                        "stage": "REVERT", "disposition": "REVERT_HELD", "reason_code": code,
                        "reason": _HELD_REASONS[code], "doctype": doctype,
                        "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2)}
            # Slice F (item 4): the row read back applied (or given back): not recorded; a workflow, property or field
            # undo whose row could not be read names that its hold may have landed.
            return engine_refusal(HOLD_NOT_RECORDED if landed is True else HOLD_NOT_CONFIRMED, deployment_id,
                                  "ENGINE_UNAVAILABLE", start_time, doctype=doctype)
        progress = "revert"

        if is_report:
            # --- REPORT BUILDER ROLLBACK FLOW (PRD-001, ADR-001 Rev 2.3 §10, ADR-006) ---
            baseline_snapshot = record.get("baseline_snapshot") or {}
            deployed_report_name = _report_name(record)
            previous_report_data = baseline_snapshot.get("previous_report_data")
            # BPL-033 slice 5 A and slice D2: either write (the earlier version back, or a new report switched off)
            # runs only over the row this deployment wrote, as checked above, read again under the report's row lock.
            # A change that lands between the hold and that lock raises `ReportChangedSinceCheck` before any write,
            # and the hold is given back (below). Slice D: a new report only when the record says so
            # (`had_existing_report` exactly False), as the check above reads it.
            written = record.get("written_report") or (record.get("outcome") or {}).get("written_report")
            write = "started"
            if baseline_snapshot.get("had_existing_report") is False:
                db.set_report_disabled(deployed_report_name, 1, expected=written)  # a new report is switched off
                disposition = "REPORT_DISABLED"
                restored_report = None
            else:
                db.apply_report(deployed_report_name, previous_report_data, expected=written)
                disposition = "PREVIOUS_REPORT_RESTORED"
                restored_report = deployed_report_name
            write = "done"
            opened = restored_report is not None and readers_open(
                (previous_report_data or {}).get("roles") if isinstance(previous_report_data, dict) else None)

            # Clear DocType cache
            if hasattr(db, "clear_doctype_cache") and callable(getattr(db, "clear_doctype_cache", None)):
                db.clear_doctype_cache(doctype)
            if frappe and hasattr(frappe, "clear_cache"):
                frappe.clear_cache(doctype=doctype)

            execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
            outcome = {
                "deployment_id": deployment_id,
                "status": "ROLLED_BACK",
                "success": True,
                "disposition": disposition,
                "doctype": doctype,
                "report_name": deployed_report_name,
                "restored_report": restored_report,
                # Slice F (M2 of the slice E read; the partner's answer): the undo puts back exactly what was there, and
                # says when that leaves the report readable by everybody ("All", "Guest" or no reader); a switched-off
                # report is read by nobody.
                "open_to_everyone": opened,
                "execution_time_ms": execution_time_ms,
            }

            # Marks audit status ROLLED_BACK. #1042 round 2: the stored outcome of a disabling undo keeps what the
            # deployment wrote, so the direct endpoint can tell our switched-off report from a person's
            # (`report_differs_from_last_write`); the answer stays as it was. #979 Low 15: every stored report revert
            # keeps the version it took back and the signed-in user who did it (never a caller's value).
            progress = "finalize"
            stored = {**outcome, "written_report": written} if disposition == "REPORT_DISABLED" and written else outcome
            # Slice E: it also keeps who made the change; slice F: the lines of failed reverts before it (#1127 Low 4).
            kept = {k: v for k, v in (_stored_outcome(record) or {}).items()
                    if k in ("requested_by", "failed_revert", "earlier_failed_reverts")}
            persist(deployment_id, {"outcome": {**stored, **kept, "taken_back_report": written,
                                                "reverted_by": _session_user()}})

            return outcome

        elif is_workflow:
            # --- WORKFLOW ROLLBACK FLOW (ADR-001 Rev 2.3 §10, ADR-006) ---
            baseline_snapshot = record.get("baseline_snapshot") or {}
            deployed_workflow_name = _workflow_name(record)
            had_previous = baseline_snapshot.get("had_active_workflow", False)
            previous_workflow_name = baseline_snapshot.get("previous_workflow_name")

            if had_previous and previous_workflow_name:
                # 1. Deactivate deployed workflow, 2. reactivate the previously active one (each write guarded and
                # committed by the adapter)
                write = "started"
                db.set_workflow_active(deployed_workflow_name, 0)
                write = "done"
                db.set_workflow_active(previous_workflow_name, 1)

                disposition = "PREVIOUS_WORKFLOW_RESTORED"
                restored_workflow = previous_workflow_name
            else:
                # No previous workflow existed, cleanly deactivate deployed workflow
                write = "started"
                db.set_workflow_active(deployed_workflow_name, 0)
                write = "done"

                disposition = "WORKFLOW_DEACTIVATED"
                restored_workflow = None

            # Clear DocType cache
            if hasattr(db, "clear_doctype_cache") and callable(getattr(db, "clear_doctype_cache", None)):
                db.clear_doctype_cache(doctype)
            if frappe and hasattr(frappe, "clear_cache"):
                frappe.clear_cache(doctype=doctype)

            execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
            outcome = {
                "deployment_id": deployment_id,
                "status": "ROLLED_BACK",
                "success": True,
                "disposition": disposition,
                "doctype": doctype,
                "workflow_name": deployed_workflow_name,
                "restored_workflow": restored_workflow,
                "execution_time_ms": execution_time_ms,
            }

            # Marks audit status ROLLED_BACK
            progress = "finalize"
            persist(deployment_id, {"outcome": outcome})

            return outcome

        elif is_property_setter:
            # --- REVERSIBLE PROPERTY SETTER FLOW ---
            property_name = _property_name(record)

            baseline_snapshot = record.get("baseline_snapshot") or {}
            had_existing = baseline_snapshot.get("had_existing_property_setter", False)
            baseline_value = record.get("baseline_value")
            if baseline_value is None and "baseline_value" in baseline_snapshot:
                baseline_value = baseline_snapshot.get("baseline_value")

            property_type = record.get("property_type") or baseline_snapshot.get("property_type", "Data")

            if had_existing and baseline_value is not None:
                if property_name == "options":
                    # SEC-021 round 10: the same check as the apply (ADR-0099 D3); a virtual field holds the revert.
                    _refuse_options_on_virtual_field(db, doctype, fieldname)
                # Restores the baseline property value captured before mutation (slice F: the refusal above is before
                # the first write and stays held, as SEC-021 round 10 asks)
                write = "started"
                db.apply_property_setter(
                    doctype=doctype,
                    fieldname=fieldname,
                    property_name=property_name,
                    value=baseline_value,
                    property_type=property_type,
                )
                write = "done"
                disposition = "PROPERTY_SETTER_RESTORED_BASELINE"
            else:
                # If no baseline existed, removes the Property Setter (a failed delete raises and holds)
                write = "started"
                db.delete_property_setter(doctype=doctype, fieldname=fieldname, property_name=property_name)
                write = "done"
                disposition = "PROPERTY_SETTER_REMOVED"

            # Clear DocType cache
            if hasattr(db, "clear_doctype_cache") and callable(getattr(db, "clear_doctype_cache", None)):
                db.clear_doctype_cache(doctype)
            if frappe and hasattr(frappe, "clear_cache"):
                frappe.clear_cache(doctype=doctype)

            execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
            outcome = {
                "deployment_id": deployment_id,
                "status": "ROLLED_BACK",
                "success": True,
                "disposition": disposition,
                "doctype": doctype,
                "fieldname": fieldname,
                "property_name": property_name,
                "restored_value": baseline_value,
                "removed_setter": not had_existing,
                "execution_time_ms": execution_time_ms,
            }

            # Marks audit status ROLLED_BACK
            progress = "finalize"
            persist(deployment_id, {"outcome": outcome})

            return outcome

        else:
            # --- QUARANTINABLE CUSTOM FIELD FLOW (§9.1) ---
            # ADR-001 forbids physical DROP COLUMN in Phase 1 & 2 to prevent data loss.
            # Soft-quarantines the field by creating Property Setters with hidden = 1 and reqd = 0.

            # 1. Soft-quarantine: hidden = 1
            write = "started"
            db.apply_property_setter(
                doctype=doctype,
                fieldname=fieldname,
                property_name="hidden",
                value=1,
                property_type="Check",
            )
            write = "done"

            # 2. Soft-quarantine: reqd = 0
            db.apply_property_setter(
                doctype=doctype,
                fieldname=fieldname,
                property_name="reqd",
                value=0,
                property_type="Check",
            )

            # 3. Clear DocType cache
            if hasattr(db, "clear_doctype_cache") and callable(getattr(db, "clear_doctype_cache", None)):
                db.clear_doctype_cache(doctype)
            if frappe and hasattr(frappe, "clear_cache"):
                frappe.clear_cache(doctype=doctype)

            execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
            outcome = {
                "deployment_id": deployment_id,
                "status": "QUARANTINED",
                "success": True,
                "disposition": "CUSTOM_FIELD_QUARANTINED",
                "doctype": doctype,
                "fieldname": fieldname,
                "actions": [
                    {"property": "hidden", "value": 1, "property_type": "Check"},
                    {"property": "reqd", "value": 0, "property_type": "Check"},
                ],
                "physical_column_dropped": False,
                "execution_time_ms": execution_time_ms,
            }

            # Marks audit status QUARANTINED
            progress = "finalize"
            persist(deployment_id, {"outcome": outcome})

            return outcome

    except Exception as exc:
        if progress == "inspect":
            # Nothing was written: a fixed answer, never the error (CE-SEC-011 shape, CE-SEC-016 review).
            logger.exception("rollback inspection failed for %s", deployment_id)
            return inspection_failed(deployment_id, start_time)
        # CE-SEC-016: the raw error stays in the log. Whatever the failed write left uncommitted is rolled back first,
        # then the hold is updated with the reason when the session can still be relied on; when it cannot, the hold
        # committed before the first write already holds the deployment. Slice D2: a report revert whose write call
        # had not returned and provably wrote nothing gives the hold back instead (`_clear_hold`); slice F: every kind,
        # only while its first write call had not returned (a later one means an earlier write was committed).
        logger.exception("revert of %s failed during %s", deployment_id, progress)
        code = "finalization_failed" if progress == "finalize" else "revert_failed"
        # M1 of the slice F read: the restore landed, so the report already reads as the undo put it back; the held
        # answer and the hold row say when that is everybody (a session that is discarded cannot keep it in the row).
        told = {"open_to_everyone": opened} if isinstance(opened, bool) else {}
        if not settle_apply(db, failed=True):
            code = "session_discarded"
        elif progress == "revert" and write == "started" and (cleared := _clear_hold(
                db, persist, record, deployment_id, exc, target_before, doctype, start_time, kind)) is not None:
            return cleared
        else:
            try:
                persist(deployment_id, {"outcome": {**_revert_hold(record, code, is_report), **told}})
            except Exception:
                # The UPDATE may have been sent before the failure: it is rolled back before the lock is released,
                # and a session that cannot roll it back is discarded (CE-SEC-016 review). The hold committed before
                # the first write still holds the deployment.
                logger.exception("could not update the revert hold for %s", deployment_id)
                if not settle_apply(db, failed=True):
                    code = "session_discarded"
        return {
            **told,
            "deployment_id": deployment_id,
            "status": "RECOVERY_REQUIRED",
            "success": False,
            "stage": "REVERT",
            "disposition": "REVERT_HELD",
            "reason_code": code,
            "reason": _HELD_REASONS[code],
            "doctype": doctype,
            "fieldname": fieldname,
            "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
        }
    finally:
        release_scoped_locks(db, held)
