"""In-memory fake of the engine adapter (contracts/engine-adapter.md 0.1.2, BPL-025).

Purpose: let the compiler side build and test against the contract before the real adapter exists, and give the
conformance suite (services/blueprint/tests/adapter) a reference that passes every ADP-C item.
It models behaviour only (journaled, recoverable apply of ADR-0028, idempotency, per-site lock, tenant from context,
fail closed). It is NOT evidence about any engine: every engine-specific behaviour is UNVERIFIED.

Public surface: `FakeAdapter.call(operation, context, input) -> response`. Test hooks (faults, probes) exist only when
`test_hooks=True` and are never listed in `capabilities`.
"""
from __future__ import annotations

import copy
import hashlib
from typing import Any, Callable

from .contract import CONTRACTS, artifact_hashes, canon, response_validator, schema_urn, sha, validator_for  # noqa: F401
from .fake_model import (EXPORTED, PLAN_TOKEN_TTL, SECTION_OF, SETTINGS, STEP_KINDS, AdapterError, HooksDisabled, _cfg_segs,
                         _fields_of, _MISSING, _project, _Site, _ulid, _walk)
from . import fake_accounts, fake_documents, fake_jobs, fake_mapping, fake_modules, fake_rights
from .fake_backward import out_of_order, without_other_half
from .fake_modules import EXPORTED_MODULE, MODULE_KINDS, exported
from .fake_plan import Planning
from .fake_run import Running

ADAPTER_ID = "change_engine"  # the one canonical adapter id (Q-53, contract 16.12); never the engine's own name
ADAPTER_VERSION = "0.1.0"
# 0.2: derived reorder (ADR-0072); 0.2.1: features.splitLinkCycles (ADR-0075); 0.3: component eligibility (ADR-0106); 0.4: a step names
# only what is there when it runs (ADR-0115); 0.4.2: a step that cannot be built in full is blocked (ADR-0180); 0.4.3: a
# rollback that would leave part of the change is refused (ADR-0186); 0.5: module steps, and the plan of an undo (ADR-0187, ADR-0192)
CONTRACT_VERSIONS = ["0.1.3", "0.2.1", "0.3.0", "0.4.3", "0.5.0"]
# 0.2.0: derived reorder steps (ADR-0072); 0.3.0: certification binding (ADR-0106); 0.4.0: detached relations and links (ADR-0115);
# 0.5.0: module steps (ADR-0187)
ARTIFACT_SCHEMA_VERSIONS = ["0.1.0", "0.2.0", "0.3.0", "0.4.0", "0.5.0"]
# Contract 4.4 (0.3.0, ADR-0106): certification levels a site class allows. The registry's environment table
# (services/blueprint/registry ELIGIBLE_LEVELS); a drift test keeps the two equal. draft is allowed for no class.
ELIGIBLE_LEVELS = {"sandbox": ("tested", "reviewed", "certified", "regulated"), "production": ("certified", "regulated")}
PRE_BINDING_SCHEMAS = ("0.1.0", "0.2.0")  # artifacts without certificationLevel
# Contract 5.1 features.splitLinkCycles (0.2.1, ADR-0075): plan in step order (5.3), restore a split entity and
# compensate a split (5.6.3). The compiler splits a Link cycle only for an adapter that states it. Passed to the
# compiler by callers until capabilities.schema.json lists the feature (then capabilities().features carries it).
COMPILER_FEATURES = {"splitLinkCycles": True}
VERSION_SETS = ["set-example", "set-example-2"]
MAX_REQUEST_BYTES = 2 * 1024 * 1024
MAX_ARTIFACT_BYTES = 1024 * 1024
MAX_STEPS = 500
MAX_MEMBERS = 1000

SERVICES = ["control_plane", "compiler", "simulator", "operate_gateway", "identity", "observability"]
# (allowed services, onBehalfOf rule) from section 4.2
AUTHZ = {
    "capabilities": (SERVICES, "any"),
    "health": (["control_plane", "observability", "operate_gateway"], "any"),
    "site_status": (["control_plane", "compiler", "simulator"], "any"),
    "export_config": (["control_plane", "compiler", "simulator"], "any"),
    "plan": (["control_plane", "compiler", "simulator"], "any"),
    "preview": (["control_plane", "compiler", "simulator"], "any"),
    "provision_site": (["control_plane"], "system_or_user"),
    "apply": (["control_plane"], "change"),
    "rollback": (["control_plane"], "change"),
    "sync_members": (["control_plane", "identity"], "system_or_user"),
}
SCHEMA_OF = {  # operation -> (schema name, request def)
    "capabilities": ("capabilities", "request"), "provision_site": ("site", "provisionRequest"),
    "site_status": ("site", "statusRequest"), "plan": ("plan", "request"), "preview": ("preview", "request"),
    "apply": ("apply", "request"), "rollback": ("rollback", "request"), "export_config": ("export-config", "request"),
    "sync_members": ("sync-members", "request"), "health": ("health", "request"),
}

SUPPORTED_TYPES = {"string", "text", "integer", "decimal", "money", "percent", "boolean", "date", "datetime",
                   "select", "link", "phone", "email"}  # 'attachment' is unsupported in the fake


class FakeAdapter(Planning, Running):
    contract_versions, artifact_schemas = CONTRACT_VERSIONS, ARTIFACT_SCHEMA_VERSIONS  # a test build may list others
    certified_only = staticmethod(fake_modules.certified_only)  # module settings the contract does not hand over yet (9.4 item 8)

    def __init__(self, test_hooks: bool = True, require_binding: bool = False):
        self.test_hooks = test_hooks
        # ADP-C-075: refuse a pre-binding artifact (no levels) on a production site. Off by default so the suite's
        # 0.1.0 samples on production sites keep running; the real adapter makes it a MUST from ERP-046.
        self.require_binding = require_binding
        self.sites: dict[str, _Site] = {}
        self._events: list[dict] = []
        self._audit: list[dict] = []
        self._seq = 0
        self.now = 0
        self._faults: list[dict] = []
        self._lock_hook: Callable[[], None] | None = None
        self.dropped_data: list[str] = []  # nothing ever appends: the fake never removes stored data (ADP-C-050)
        self._exec_log: list[dict] = []  # every step run, forward or compensating, in order: independent execution evidence (ADP-C-047)
        self._mappings: dict[int, dict] = {}  # Blueprint revision -> its mapping (use_mapping); internal
        self._kept: dict[str, dict] = {}  # auditId of a run -> the documents its `keptDocuments` counted (5.6.6); internal

    # ---------------------------------------------------------------- test hooks
    def _need_hooks(self):
        if not self.test_hooks:
            raise HooksDisabled("test hooks are not available in this build")

    def fault(self, stage, step_seq=None, post_condition_id=None, during_compensation=False):
        self._need_hooks()
        self._faults.append({"stage": stage, "step_seq": step_seq, "pc": post_condition_id, "comp": during_compensation})

    def on_lock_held(self, callback: Callable[[], None]):
        self._need_hooks()
        self._lock_hook = callback

    def advance_time(self, seconds: int):
        self._need_hooks()
        self.now += seconds

    def set_site_state(self, tenant_id: str, state: str):
        self._need_hooks()
        self.sites[tenant_id].state = state

    def data_probe(self, tenant_id, pointer, value=None):
        self._need_hooks()
        site = self.sites[tenant_id]
        if value is not None:
            if _walk(site.config, _cfg_segs(pointer)) is _MISSING:
                raise ValueError("no active element at pointer")
            site.data[pointer] = value
        return site.data.get(pointer)

    def plan_evidence(self, tenant_id, evidence_ref):
        """Internal plan evidence (section 5.4): the storage statements a plan would run. Never part of a response."""
        self._need_hooks()
        return list(self.sites[tenant_id].evidence[evidence_ref])

    def execution_journal(self):
        """Every step this adapter ran, forward or compensating, kept apart from the export (ADP-C-047)."""
        self._need_hooks()
        return copy.deepcopy(self._exec_log)

    def auth_probe(self, tenant_id, member_ref):
        self._need_hooks()
        return {"exists": fake_accounts.on_site(self.sites[tenant_id], member_ref) is not None, "canAuthenticate": False, "emailSent": False}

    def action_probe(self, tenant_id, member_ref):
        self._need_hooks()
        member = fake_accounts.on_site(self.sites[tenant_id], member_ref)
        return {"allowed": bool(member and member["status"] == "active" and member["roleIds"])}

    def lose_member(self, tenant_id, member_ref):
        """The adapter's record loses a member whose account stays on the site (5.9)."""
        self._need_hooks()
        fake_accounts.lose(self.sites[tenant_id], member_ref)

    def lost_accounts(self, tenant_id):
        """What the adapter's own log says about such accounts. Never part of a response."""
        self._need_hooks()
        return copy.deepcopy(self.sites[tenant_id].lost_log)

    def open_document(self, tenant_id, kind, document_id, status, hours=()):
        """Someone opens a document on the site or brings it into another status (5.6.6). `document_id` is the adapter's own; `hours`
        are those of a timesheet: {"billable", "invoice"} each, `invoice` the status of the invoice that the hour is on, None
        without one. None in place of the hours: the adapter cannot read them."""
        self._need_hooks()
        if kind not in fake_documents.MODULE_OF:
            raise ValueError("no module has documents of this kind")
        self.sites[tenant_id].documents[(kind, document_id)] = {"kind": kind, "status": status, "hours": None if hours is None else copy.deepcopy(list(hours))}

    def add_job(self, tenant_id, module, job_id, after_seconds=None):
        """A job that the adapter runs for a module (5.6.6 rule 3): due after so many seconds, or in the queue already."""
        self._need_hooks()
        fake_jobs.add(self.sites[tenant_id], module, job_id, None if after_seconds is None else self.now + after_seconds)

    def run_jobs(self, tenant_id):
        self._need_hooks()
        fake_jobs.work(self.sites[tenant_id], self.now)

    def jobs(self, tenant_id):
        self._need_hooks()
        return {job_id: job["state"] for job_id, job in self.sites[tenant_id].jobs.items()}

    def use_mapping(self, mapping, revision=0):
        """The mapping (contracts/engine-mapping.md) from this Blueprint revision on, until a later one has its own. Without any,
        each entity has a record of its own."""
        self._need_hooks()
        self._mappings[revision] = copy.deepcopy(mapping)

    def _mapping(self, revision: dict | None) -> dict | None:
        """The mapping that fits a revision ({hash, revision}, or None before the first one)."""
        there = [n for n in self._mappings if n <= (revision["revision"] if revision else 0)]
        return self._mappings[max(there)] if there else None

    def right_probe(self, tenant_id, role_id, entity_id):
        """What a role reaches on the records of an entity, on the site itself and not through the gateway (5.6.6)."""
        self._need_hooks()
        site = self.sites[tenant_id]
        was = self._mapping(site.applied and site.applied["revision"])
        return copy.deepcopy(fake_rights.reach(site.config, was and fake_mapping.remember(site.built, (was, site.config))[0], role_id, entity_id))

    def kept_record(self, audit_id):
        """The adapter's own record of the documents that a run counted (5.6.6). Never part of a response."""
        self._need_hooks()
        return copy.deepcopy(self._kept.get(audit_id))

    def events(self) -> list[dict]:
        return copy.deepcopy(self._events)

    def audit_log(self) -> list[dict]:
        return copy.deepcopy(self._audit)

    def reset(self):
        self.__init__(self.test_hooks)

    def _take_fault(self, stage, step_seq=None, pc=None):
        for f in self._faults:
            if f["stage"] == stage and (f["step_seq"] in (None, step_seq)) and (f["pc"] in (None, pc)):
                self._faults.remove(f)
                return f
        return None

    # ---------------------------------------------------------------- envelope
    def _next(self) -> int:
        self._seq += 1
        return self._seq

    def call(self, operation: str, context: Any, input: Any) -> dict:  # noqa: A002 (name from the contract)
        seq = self._next()
        audit = {"auditId": f"aud_{seq:012d}", "operation": operation, "requestId": None, "correlationId": None,
                 "tenant": None, "service": None, "onBehalfOf": None, "inputHash": None, "artifactId": None,
                 "result": None}
        self._audit.append(audit)
        try:
            result, replayed = self._dispatch(operation, context, input, audit)
            response = {"ok": True, "result": result, "auditId": audit["auditId"], "replayed": replayed}
            audit["result"] = "ok" if "status" not in result else result["status"]
        except AdapterError as exc:
            response = {"ok": False, "error": exc.to_error(), "auditId": audit["auditId"]}
            audit["result"] = exc.code
        return response

    def _emit(self, etype: str, data: dict) -> str:
        eid = _ulid(len(self._events) + 1)
        self._events.append({"eventId": eid, "type": etype, "data": data})
        return eid

    def _dispatch(self, op: str, context: Any, inp: Any, audit: dict):
        if op not in SCHEMA_OF:
            raise AdapterError("invalid_request", {"fields": ["/operation"]})
        size = len(canon({"context": context, "input": inp})) if isinstance(inp, dict) else 0
        if size > MAX_REQUEST_BYTES:
            raise AdapterError("limit_exceeded", {"limit": "request_bytes", "allowed": MAX_REQUEST_BYTES, "actual": size})
        errors = list(validator_for("urn:platform:contract:engine-adapter:common:0.1.0#/$defs/context").iter_errors(context))
        if errors or not isinstance(inp, dict):
            raise AdapterError("invalid_request", {"fields": [("/context" + f if f != "/" else "/context") for f in _fields_of(errors)] or ["/input"]})
        audit.update(requestId=context["requestId"], correlationId=context["correlationId"], tenant=context["tenantId"],
                     service=context["caller"]["service"], onBehalfOf=copy.deepcopy(context["caller"]["onBehalfOf"]),
                     inputHash=sha(inp))
        tenant = context["tenantId"]
        site = self.sites.get(tenant)
        self._authorize(op, context, site)
        self._check_contract_version(context["contractVersion"])
        self._prechecks(op, inp, context["contractVersion"])
        schema = SCHEMA_OF[op]
        errors = list(validator_for(schema_urn(schema[0]) + "#/$defs/" + schema[1]).iter_errors({"context": context, "input": inp}))
        if errors:
            raise AdapterError("invalid_request", {"fields": _fields_of(errors)})
        artifact = inp.get("artifact") or inp.get("forwardArtifact")
        if artifact:
            audit["artifactId"] = artifact["artifactId"]
            self._check_integrity(artifact)
            if faults := out_of_order(artifact) or fake_modules.undo_faults(artifact) or without_other_half(artifact):
                raise AdapterError("invalid_request", {"fields": faults})
            self._check_target(artifact, site)
            self._check_eligibility(artifact, site)
        if tenant == "platform" and op not in ("capabilities", "health"):
            raise AdapterError("tenant_not_found")
        handler = getattr(self, "_op_" + op)
        return handler(context, inp, site, audit)

    def _authorize(self, op, context, site):
        services, rule = AUTHZ[op]
        who = context["caller"]["onBehalfOf"]
        kind = who["kind"] if who else None
        ok = context["caller"]["service"] in services
        if ok and rule == "system_or_user":
            ok = kind in ("system", "user")
        if ok and rule == "change" and site is not None and site.site_class == "production":
            ok = kind == "user" or (kind == "support" and bool(who.get("supportGrantId")))
        if ok and rule == "change" and site is not None and site.site_class == "sandbox":
            ok = kind is not None
        if ok and rule == "change" and site is None:
            ok = kind is not None
        if not ok:
            self._emit("permission.denied", {"action": op, "resource": "engine_adapter", "reason_code": "service_or_caller_not_allowed"})
            raise AdapterError("permission_denied", stage="authorize")

    def _check_contract_version(self, version: str):
        mm = ".".join(version.split(".")[:2])
        if mm not in {".".join(v.split(".")[:2]) for v in self.contract_versions}:
            raise AdapterError("unsupported_contract_version", {"supported": list(self.contract_versions)})

    def _prechecks(self, op, inp, contract_version):
        """Limits and artifact schema version are checked before the schema, which would otherwise mask them.
        The request's contract minor and the artifact's schema minor must match (4.3, ADR-0072): 0.1.x with 0.1.0,
        0.2.x with 0.2.0, never mixed."""
        art = inp.get("artifact") if op in ("plan", "preview", "apply") else inp.get("forwardArtifact") if op == "rollback" else None
        if isinstance(art, dict):
            schema = art.get("artifactSchema")
            if schema not in self.artifact_schemas or schema.split(".")[1] != contract_version.split(".")[1]:
                raise AdapterError("unsupported_contract_version", {"supported": list(self.artifact_schemas)})
            steps = art.get("steps")
            if isinstance(steps, list) and len(steps) > MAX_STEPS:
                raise AdapterError("limit_exceeded", {"limit": "steps_per_artifact", "allowed": MAX_STEPS, "actual": len(steps)})
            size = len(canon(art))
            if size > MAX_ARTIFACT_BYTES:
                raise AdapterError("limit_exceeded", {"limit": "artifact_bytes", "allowed": MAX_ARTIFACT_BYTES, "actual": size})
        if op == "sync_members" and isinstance(inp.get("members"), list) and len(inp["members"]) > MAX_MEMBERS:
            raise AdapterError("limit_exceeded", {"limit": "members_per_sync", "allowed": MAX_MEMBERS, "actual": len(inp["members"])})

    def _check_integrity(self, artifact: dict):
        for art in (artifact, artifact.get("inverse")):
            if art is None:
                continue
            digest, art_id = artifact_hashes(art)
            if art["integrity"]["contentHash"] != digest or art["artifactId"] != art_id:
                raise AdapterError("artifact_integrity_failed")

    def _check_target(self, artifact: dict, site: _Site | None):
        target = artifact["engineTarget"]
        if target["adapter"] != ADAPTER_ID or target["versionSet"] not in VERSION_SETS or (
                site is not None and site.engine_target["versionSet"] != target["versionSet"]):
            raise AdapterError("unsupported_engine_target")

    def _check_eligibility(self, artifact: dict, site: _Site | None):
        """Contract 4.4 (0.3.0, ADR-0106): every component of the artifact and of its embedded inverse must have a
        level the site's class allows. Without a site there is no class: the site lookup refuses later. Details carry
        the pointer only, never the level or digest."""
        if site is None:
            return
        allowed = ELIGIBLE_LEVELS.get(site.site_class, ())
        if artifact["artifactSchema"] in PRE_BINDING_SCHEMAS:
            if not allowed or (self.require_binding and site.site_class != "sandbox"):  # unknown class: nothing
                raise AdapterError("component_not_eligible", {"pointer": "/components"})
            return
        if not allowed:  # an unknown class allows nothing, even an artifact without components
            raise AdapterError("component_not_eligible", {"pointer": "/components"})
        parts = [(prefix, art) for prefix, art in (("", artifact), ("/inverse", artifact.get("inverse")))
                 if isinstance(art, dict)]
        for prefix, art in parts:  # ADP-C-076: ids of both parts before any level, so no entry can shadow another
            ids = [c.get("id") for c in art["components"]]
            if ids != sorted(set(ids)):  # x-validator-rules: unique and sorted
                raise AdapterError("invalid_request", {"fields": [prefix + "/components"]})
        for prefix, art in parts:
            for i, comp in enumerate(art["components"]):
                if comp.get("certificationLevel") not in allowed:
                    raise AdapterError("component_not_eligible", {"pointer": f"{prefix}/components/{i}"})

    def _need_site(self, site: _Site | None, ready: bool = True) -> _Site:
        if site is None:
            raise AdapterError("tenant_not_found")
        if ready and site.state in ("provisioning", "failed"):
            raise AdapterError("site_not_ready")
        return site

    # ---------------------------------------------------------------- idempotency
    def _idem_lookup(self, site: _Site, op: str, inp: dict):
        key = (op, inp["idempotencyKey"])
        if key in site.idem:
            stored_hash, stored = site.idem[key]
            if stored_hash != sha(inp):
                raise AdapterError("idempotency_conflict", stage="acquire")
            return copy.deepcopy(stored)
        return None

    def _idem_store(self, site: _Site, op: str, inp: dict, result: dict):
        site.idem[(op, inp["idempotencyKey"])] = (sha(inp), copy.deepcopy(result))

    # ---------------------------------------------------------------- simple operations
    def _op_capabilities(self, context, inp, site, audit):
        modules = "0.5.0" in self.artifact_schemas  # 5.1: the module kinds and key are listed with that schema and only then
        kinds = [{"kind": k, "support": v} for k, v in sorted({**STEP_KINDS, **(MODULE_KINDS if modules else {})}.items())]
        return {"adapterId": ADAPTER_ID, "adapterVersion": ADAPTER_VERSION, "contractVersions": list(self.contract_versions),
                "artifactSchemaVersions": list(self.artifact_schemas), "versionSets": list(VERSION_SETS),
                "stepKinds": kinds,
                "limits": {"maxRequestBytes": MAX_REQUEST_BYTES, "maxStepsPerArtifact": MAX_STEPS,
                           "maxMembersPerSync": MAX_MEMBERS, "planTokenTtlSeconds": PLAN_TOKEN_TTL},
                "exportedProperties": copy.deepcopy({**EXPORTED, **({"module": EXPORTED_MODULE} if modules else {})}), "idempotencyRetentionSeconds": 30 * 86400,
                "features": {"signatureVerification": False, "previewPredictsExport": True, **COMPILER_FEATURES}}, False

    def _op_provision_site(self, context, inp, site, audit):
        tenant = context["tenantId"]
        if tenant == "platform":
            raise AdapterError("invalid_request", {"fields": ["/context/tenantId"]})
        if inp["engineTarget"]["adapter"] != ADAPTER_ID or inp["engineTarget"]["versionSet"] not in VERSION_SETS:
            raise AdapterError("unsupported_engine_target")
        if site is not None:
            stored = self._idem_lookup(site, "provision_site", inp)
            if stored is not None:
                return stored, True
            same = all(getattr(site, a) == v for a, v in (("engine_target", inp["engineTarget"]), ("blueprint_id", inp["blueprintId"]),
                                                          ("site_class", inp["siteClass"]), ("country_pack", inp["countryPack"])))
            if not same:
                raise AdapterError("site_exists_different_target")
            return site.status(), False
        site = self.sites[tenant] = _Site(inp)
        result = site.status()
        self._idem_store(site, "provision_site", inp, result)
        return result, False

    def _op_site_status(self, context, inp, site, audit):
        return self._need_site(site, ready=False).status(), False

    def _op_health(self, context, inp, site, audit):
        if context["tenantId"] == "platform":
            checks = [{"name": "database", "status": "ok"}, {"name": "workers", "status": "ok"}]
        else:
            site = self._need_site(site, ready=False)
            checks = [{"name": "database", "status": "ok"}, {"name": "site_lock", "status": "ok"},
                      {"name": "recovery", "status": "down" if site.state == "recovery_required" else "ok"}]
        order = {"ok": 0, "degraded": 1, "down": 2}
        status = max((c["status"] for c in checks), key=order.get)
        return {"status": status, "adapterVersion": ADAPTER_VERSION, "checks": checks}, False

    def _op_export_config(self, context, inp, site, audit):
        site = self._need_site(site)
        doc = self._export(site)
        return {"exportHash": sha(doc), "export": doc, "retained": self._retained(site)}, False

    def _retained(self, site: _Site) -> list[dict]:
        return [{"pointer": p, "state": r["state"]} for p, r in sorted(site.retained.items())]

    def _export(self, site: _Site, config: dict | None = None) -> dict:
        cfg = site.config if config is None else config
        sections: dict[str, Any] = {"settings": {}}
        for name in SETTINGS:
            if name in cfg["settings"]:
                sections["settings"][name] = _project("settings_intl" if name == "i18n" else "settings_" + name, cfg["settings"][name])
        for kind, section in SECTION_OF.items():
            sections[section] = sorted((_project(kind, e) for e in cfg[section]), key=lambda e: e["id"])
        if cfg["modules"]:
            sections["modules"] = exported(cfg["modules"])
        rev = site.applied["revision"] if site.applied else None
        return {"exportSchema": "0.1.0", "engineTarget": copy.deepcopy(site.engine_target),
                "blueprintId": site.blueprint_id, "revision": copy.deepcopy(rev), "sections": sections}

    @staticmethod
    def _storage_reason(defn: Any) -> tuple[str, str] | None:
        fields = defn.get("fields", [defn]) if isinstance(defn, dict) else []
        for f in fields:
            if "type" in f and f["type"] not in SUPPORTED_TYPES:
                return "blocked", "unsupported_value_type"
        if any(f.get("unique") or f.get("indexed") for f in fields):
            return "gated", "unique_or_index"
        return None

    def _token(self, tenant: str, content_hash: str, config_hash: str) -> str:
        return "pln_" + hashlib.sha256(f"{tenant}|{content_hash}|{config_hash}|{ADAPTER_VERSION}".encode()).hexdigest()[:40]

    # ---------------------------------------------------------------- members
    def _op_sync_members(self, context, inp, site, audit):
        refs = [m["memberRef"] for m in inp["members"]]
        if len(refs) != len(set(refs)):  # 5.9: which entry counts must not depend on their order; a schema cannot say it
            raise AdapterError("invalid_request", {"fields": ["/members/memberRef"]})
        site = self._need_site(site)
        stored = self._idem_lookup(site, "sync_members", inp)
        if stored is not None:
            return stored, True
        if inp["syncVersion"] <= site.sync_version:
            raise AdapterError("stale_sync_version")
        active_roles = {e["id"] for e in site.config["roles"]}
        unknown = sorted({r for m in inp["members"] for r in m["roleIds"] if r not in active_roles})
        if unknown:
            raise AdapterError("unknown_role", {"fields": ["/members/roleIds"]})
        records = fake_mapping.records_of(site, self._mapping(site.applied and site.applied["revision"]))
        mixed = {m["memberRef"]: _mixed_ranges(site.config, m["roleIds"], records) for m in inp["members"] if m["status"] == "active"}
        if any(mixed.values()):
            raise AdapterError("scope_conflict", {"fields": ["/members/roleIds"], "conflicts": [
                {"memberRef": ref, "entities": mixed[ref][:100]} for ref in sorted(mixed) if mixed[ref]]})
        created = updated = disabled = unchanged = 0
        listed = set()
        for m in inp["members"]:
            listed.add(m["memberRef"])
            new = {"status": m["status"], "roleIds": sorted(m["roleIds"]), "displayName": m.get("displayName")}
            old = site.members.get(m["memberRef"])
            if old is None:
                created += 1
            elif old == new:
                unchanged += 1
            else:
                updated += 1
                disabled += int(old["status"] == "active" and new["status"] == "disabled")
            site.members[m["memberRef"]] = new
            site.lost.pop(m["memberRef"], None)  # the record has it again
        if inp["mode"] == "full":
            for ref, member in site.members.items():
                if ref not in listed and member["status"] == "active":
                    member["status"] = "disabled"
                    disabled += 1
            fake_accounts.switch_off(site, context["tenantId"], audit["auditId"])
        site.sync_version = inp["syncVersion"]
        result = {"syncVersion": site.sync_version, "created": created, "updated": updated, "disabled": disabled, "unchanged": unchanged}
        self._idem_store(site, "sync_members", inp, result)
        return result, False


def _mixed_ranges(config: dict, role_ids: list, records: dict[str, set[str]]) -> list[str]:
    """The entities on which two of these roles give different ranges (5.9): the union of both would let the wider one win.
    Entities on one engine record count as one, and each of them that one of the roles has is named."""
    held: dict[tuple, list] = {}
    for role in config["roles"]:
        if role["id"] in role_ids:
            own = (role["scope"]["type"], frozenset(role["scope"].get("values", [])))
            for p in role["permissions"]:
                for record in [("record", r) for r in records.get(p["entity"], ())] or [("entity", p["entity"])]:
                    held.setdefault(record, []).append((p["entity"], own))
    return sorted({entity for on in held.values() if len({own for _, own in on}) > 1 for entity, _ in on})
