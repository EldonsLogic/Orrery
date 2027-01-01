"""One in-memory Studio session: the working Blueprint, the registry, the engine mapping and one engine site.

Everything is computed on each call with the merged code: compile_blueprint (BPL-004), the adapter harness (BPL-025 fake
by default), resolve_tokens (BRD-004). Nothing is written to disk. All public methods take the session lock."""
from __future__ import annotations

import copy
import json
import re
import threading
import unicodedata
from collections import Counter
from typing import Any, Optional

from . import _paths as P
from .engine import Engine
from compiler import compile_blueprint  # type: ignore  # noqa: E402
from compiler.incremental import irreversible_reason  # type: ignore  # noqa: E402
from registry import Registry  # type: ignore  # noqa: E402
from tokens import layer_from_css, merge, resolve_tokens  # type: ignore  # noqa: E402
from adapter import testkit as tk  # type: ignore  # noqa: E402

ENVIRONMENT = "sandbox"   # the fixture's manifests are 'tested'; production refuses them (CMP-COMP-003). See question 3.
ARTIFACT_SCHEMAS = ["0.3.0"]  # the form Studio asks the compiler for: each component with its certification level (ADR-0106)
CONTRACT_VERSION = "0.3.0"  # stated with every engine call; its minor has to match the artifact's (engine-adapter.md 4.3)
TENANT = "t_studio"
TENANT_SLUG = "studio-preview"
HEX = re.compile(r"#[0-9A-Fa-f]{6}")
ENTITY_ID = re.compile(r"[a-z][a-z0-9_]{0,63}")
TOKEN_VALUE = re.compile(r"#[0-9A-F]{6}|rgba\(\d{1,3},\d{1,3},\d{1,3},(0|1|0\.\d{1,4})\)")
TEXT_MAX = 200            # contract localizedText maxLength
LOCALES = ("ar", "en")
THEME_KEYS = ("--color-primary", "--color-primary-hover", "--color-primary-pressed", "--color-primary-label",
              "--color-link-visited", "--state-selected", "--state-secondary-hover", "--color-accent",
              "--color-background", "--color-surface", "--color-surface-raised", "--color-text", "--color-text-muted",
              "--color-border", "--color-success", "--color-warning", "--color-danger")
RISK_KEYS = ("total", "maxImpact", "touchesLedgerOrTax", "touchesCompliance", "touchesAccess", "requiresTeamReview",
             "needsDdlPlanGate", "irreversibleSteps")
SECTIONS = ("components", "locations", "entities", "roles", "workflows", "approvals", "reports")


def require_sandbox(environment: str, path: str) -> None:
    """Studio grants approvals itself with synthetic ids, which is only acceptable in sandbox on synthetic data (Q-79).
    Any other target is refused; production changes go through the human review queue (ADR-0049), never an agent (ADR-0048)."""
    if environment != "sandbox":
        raise StudioError(403, "STUDIO-APPROVAL-SANDBOX-ONLY", path)


def _can_be_undone(artifact: dict) -> bool:
    """engine-adapter.md 5.7: it has an undo, and no step of either part is marked as not reversible."""
    inverse = artifact.get("inverse")
    return inverse is not None and not any(part["risk"].get("irreversibleSteps") for part in (artifact, inverse))


class StudioError(Exception):
    """A refusal with an HTTP status, a stable code and a JSON pointer. Extra keys go into the error object."""

    def __init__(self, status: int, code: str, path: str = "/", **extra: Any):
        super().__init__(code)
        self.status, self.code, self.path, self.extra = status, code, path, extra

    def body(self) -> dict:
        return {"ok": False, "error": {"code": self.code, "path": self.path, **self.extra}}


def _load(path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _issues(result) -> list:
    return [{"code": i.code, "path": i.path or "/", "message": i.message} for i in result.errors]


def check_text(value: Any, path: str) -> str:
    if not isinstance(value, str):
        raise StudioError(400, "STUDIO-TEXT-TYPE", path)
    text = value.strip()
    if not text:
        raise StudioError(400, "STUDIO-TEXT-EMPTY", path)
    if len(text) > TEXT_MAX:
        raise StudioError(400, "STUDIO-TEXT-TOO-LONG", path, max=TEXT_MAX)
    if any(unicodedata.category(ch) in ("Cc", "Cs") for ch in text):
        raise StudioError(400, "STUDIO-TEXT-CONTROL", path)
    return text


def check_localized(value: Any, path: str) -> dict:
    if not isinstance(value, dict):
        raise StudioError(400, "STUDIO-FIELD-TYPE", path)
    for k in value:
        if k not in LOCALES:
            raise StudioError(400, "STUDIO-FIELD-UNKNOWN", f"{path}/{k}")
    for loc in LOCALES:
        if loc not in value:
            raise StudioError(400, "STUDIO-FIELD-MISSING", f"{path}/{loc}")
    return {loc: check_text(value[loc], f"{path}/{loc}") for loc in LOCALES}


def only_keys(body: dict, allowed: tuple, required: tuple = ()) -> None:
    for k in body:
        if k not in allowed:
            raise StudioError(400, "STUDIO-FIELD-UNKNOWN", "/" + k)
    for k in required:
        if k not in body:
            raise StudioError(400, "STUDIO-FIELD-MISSING", "/" + k)


class Session:
    def __init__(self, engine: Engine):
        self.engine = engine
        self._lock = threading.RLock()
        self._fixture = _load(P.FIXTURE)
        self._manifests = [_load(p) for p in sorted(P.REGISTRY_DIR.glob("*.json"))]
        self.registry = Registry.from_manifests(copy.deepcopy(self._manifests))
        self.mapping = _load(P.MAPPING)
        self._base = layer_from_css((P.TOKENS_DIR / "tokens.css").read_text(encoding="utf-8"))
        self._product = layer_from_css((P.TOKENS_DIR / "tokens.proposed.css").read_text(encoding="utf-8"))
        self.reset()

    # ------------------------------------------------------------------ state
    def reset(self) -> dict:
        with self._lock:
            self.blueprint = copy.deepcopy(self._fixture)
            self._all_components = copy.deepcopy(self._fixture["components"])
            self.harness = self.engine.new_harness()
            self.provisioned = False
            self.last_applied: Optional[dict] = None
            self.last_applied_bp: Optional[dict] = None   # the Blueprint revision behind last_applied (BPL-039)
            self.last_engine_bp: Optional[dict] = None    # the engine-form Blueprint that was compiled into last_applied
            self.last_skip: tuple = ()                    # the field types dropped from it
            self.history: list = []                       # applied (artifact, Blueprint, engine-form, skip), newest last
            return self.state()

    def _base_bp(self) -> Optional[dict]:
        """The base for an incremental compile: the last applied revision, once an edit made a newer one."""
        b = self.last_applied_bp
        return b if b is not None and self.blueprint["meta"]["revision"] > b["meta"]["revision"] else None

    def _touch(self) -> None:
        """Every accepted edit is a new Blueprint revision, so an incremental compile can name its base."""
        self.blueprint["meta"]["revision"] += 1

    def state(self) -> dict:
        with self._lock:
            bp = self.blueprint
            return {"ok": True, "engine": self.engine.badge(), "environment": ENVIRONMENT,
                    "blueprint": {"id": bp["meta"]["id"], "revision": bp["meta"]["revision"],
                                  "locales": bp["meta"]["locales"], "country": bp["company"].get("country"),
                                  "currency": bp["company"].get("locale", {}).get("currency"),
                                  "legalName": bp["company"]["legalName"], "tradeName": bp["company"]["tradeName"],
                                  "primaryColour": bp["branding"].get("primaryColour"),
                                  "counts": {k: len(bp.get(k, [])) for k in SECTIONS},
                                  "entities": [{"id": e["id"], "labels": e["labels"], "kind": e.get("kind"),
                                                "components": [c["component"] for c in e.get("components", [])]}
                                               for e in bp["entities"]]},
                    "components": self._components_view(), "site": self._site_view()}

    def _manifest(self, cid: str, rng: str) -> Optional[dict]:
        try:
            return self.registry.resolve(cid, rng)
        except ValueError:
            return None

    def _components_view(self) -> list:
        enabled = {c["id"] for c in self.blueprint["components"]}
        manifests = {c["id"]: self._manifest(c["id"], c["versionRange"]) for c in self._all_components}
        providers: dict = {}
        for cid, m in manifests.items():
            for p in (m or {}).get("provides", []):
                if p.get("capability"):
                    providers.setdefault(p["capability"], set()).add(cid)
        requires: dict = {}
        for cid, m in manifests.items():
            need = set()
            for r in (m or {}).get("requires", []):
                need |= {r["component"]} if r.get("component") else providers.get(r.get("capability"), set())
            requires[cid] = sorted(need - {cid})
        out = []
        for c in self._all_components:
            cid, m = c["id"], manifests[c["id"]]
            cert = (m or {}).get("certification", {})
            out.append({"id": cid, "versionRange": c["versionRange"], "enabled": cid in enabled,
                        "name": (m or {}).get("name"), "version": (m or {}).get("version"),
                        "level": cert.get("level"), "touchesLedgerOrTax": bool(cert.get("touchesLedgerOrTax")),
                        "eligible": {env: bool(m) and self.registry.is_eligible(cid, m["version"], env)
                                     for env in ("sandbox", "production")},
                        "requires": requires[cid],
                        "requiredBy": sorted(o for o, need in requires.items() if cid in need and o in enabled),
                        "boundEntities": [e["id"] for e in self.blueprint["entities"]
                                          if any(b.get("component") == cid for b in e.get("components", []))]})
        return out

    # ------------------------------------------------------------------ edits
    def set_company(self, body: dict) -> dict:
        only_keys(body, ("legalName", "tradeName"))
        if not body:
            raise StudioError(400, "STUDIO-FIELD-MISSING", "/legalName")
        values = {k: check_localized(v, "/" + k) for k, v in body.items()}
        with self._lock:
            self.blueprint["company"].update(values)
            self._touch()
            return self.state()

    def set_component(self, body: dict) -> dict:
        only_keys(body, ("id", "enabled"), ("id", "enabled"))
        if not isinstance(body["enabled"], bool):
            raise StudioError(400, "STUDIO-FIELD-TYPE", "/enabled")
        with self._lock:
            known = [c["id"] for c in self._all_components]
            if body["id"] not in known:
                raise StudioError(404, "STUDIO-COMPONENT-UNKNOWN", "/id")
            on = {c["id"] for c in self.blueprint["components"]}
            on = on | {body["id"]} if body["enabled"] else on - {body["id"]}
            self.blueprint["components"] = [copy.deepcopy(c) for c in self._all_components if c["id"] in on]
            self._touch()
            return self.state()

    def set_entity_labels(self, entity_id: str, body: dict) -> dict:
        if not ENTITY_ID.fullmatch(entity_id):
            raise StudioError(404, "STUDIO-ENTITY-UNKNOWN", "/entities")
        labels = check_localized(body, "")
        with self._lock:
            entity = next((e for e in self.blueprint["entities"] if e["id"] == entity_id), None)
            if entity is None:
                raise StudioError(404, "STUDIO-ENTITY-UNKNOWN", "/entities")
            entity["labels"] = labels
            self._touch()
            return self.state()

    def set_branding(self, body: dict) -> dict:
        only_keys(body, ("primaryColour",), ("primaryColour",))
        value = body["primaryColour"]
        if not isinstance(value, str) or not HEX.fullmatch(value):
            raise StudioError(400, "STUDIO-HEX-INVALID", "/primaryColour")
        with self._lock:
            self.blueprint["branding"]["primaryColour"] = value.upper()
            self._touch()
            return self.state()

    # ------------------------------------------------------------------ compile
    def _compile(self, bp: dict, registry=None, mapping=None, base: Optional[dict] = None):
        # A session keeps one engine mapping, so the last applied revision was compiled with this one too. A change of
        # modules needs the mapping of its base (engine-mapping.md rule 11).
        # That comparison holds only while a session's mapping cannot change; if it ever can, keep the one of each apply.
        mp = mapping or self.mapping
        return compile_blueprint(copy.deepcopy(bp), registry or self.registry, copy.deepcopy(mp),
                                 environment=ENVIRONMENT, base=copy.deepcopy(base) if base is not None else None,
                                 base_mapping=copy.deepcopy(mp) if base is not None else None,
                                 artifact_schemas=ARTIFACT_SCHEMAS)

    def compile(self) -> dict:
        with self._lock:
            r = self._compile(self.blueprint, base=self._base_bp())
            unchanged = self.last_applied_bp is not None and self._base_bp() is None   # no edit since the last apply
        if not r.ok:
            return {"ok": False, "refusals": _issues(r)}
        a = r.artifact
        steps = [{"seq": s["seq"], "phase": s["phase"], "kind": s["kind"], "pointer": s["pointer"],
                  "subject": {"kind": s["subject"]["kind"], "id": s["subject"]["id"]},
                  "property": s["params"].get("property"), "impact": s["impact"], "ddlImpact": s["ddlImpact"],
                  "irreversibleReason": irreversible_reason(s)}
                 for s in a["steps"]]
        return {"ok": True, "artifactId": a["artifactId"], "stepCount": len(steps), "steps": steps,
                "kinds": dict(sorted(Counter(s["kind"] for s in steps).items())),
                "postConditionCount": len(a["postConditions"]), "skippedOpCount": len(a["skippedOps"]),
                "risk": {k: a["risk"].get(k) for k in RISK_KEYS}, "environment": ENVIRONMENT,
                "incremental": a["blueprint"].get("base") is not None, "unchanged": unchanged,
                "irreversibleCount": sum(1 for s in steps if s["irreversibleReason"]),
                # One artifact-level answer (contract 5.7): only an incremental artifact carries an inverse, and one
                # irreversible step blocks the rollback of the whole artifact.
                "reversible": _can_be_undone(a)}

    # ------------------------------------------------------------------ engine
    def _call(self, operation: str, payload: dict, where: str) -> dict:
        resp = self.harness.call(operation, tk.ctx(TENANT, version=CONTRACT_VERSION), payload)
        if not isinstance(resp, dict) or not resp.get("ok"):
            err = (resp or {}).get("error") or {} if isinstance(resp, dict) else {}
            raise StudioError(502, str(err.get("code") or "STUDIO-ENGINE-ERROR"), where, stage=operation,
                              reasonCode=(err.get("details") or {}).get("reasonCode"))
        return resp["result"]

    def _engine_artifact(self, extra_unsupported: tuple = ()) -> tuple:
        """Re-target a copy for the engine (compiler open question 4) and drop field types it cannot store. After the
        first apply the base is the engine-form Blueprint that was applied, and the target drops at least the field
        types that one dropped, so the base revision hash matches the site (BPL-039)."""
        adapter_id = self._call("capabilities", {}, "/engine")["adapterId"]
        mp, mans = copy.deepcopy(self.mapping), copy.deepcopy(self._manifests)
        mp["engine"]["adapter"] = adapter_id
        for m in mans:
            m["engineCompatibility"]["adapter"] = adapter_id
        base_bp = self._base_bp()
        skip = tuple(dict.fromkeys(tuple(self.engine.unsupported_field_types) + tuple(extra_unsupported)
                                   + (self.last_skip if base_bp is not None else ())))
        counts = []

        def retarget(src: dict) -> dict:
            bp = copy.deepcopy(src)
            bp["meta"]["engineTarget"]["adapter"] = adapter_id
            n = 0
            for e in bp["entities"]:
                keep = [f for f in e["fields"] if f.get("type") not in skip]
                n, e["fields"] = n + len(e["fields"]) - len(keep), keep
            counts.append(n)
            return bp

        bp = retarget(self.blueprint)
        base = self.last_engine_bp if base_bp is not None else None
        r = self._compile(bp, Registry.from_manifests(mans), mp, base=base)
        if not r.ok:
            raise StudioError(409, r.errors[0].code, r.errors[0].path or "/", stage="retarget")
        return r.artifact, counts[0], bp, skip

    def _export(self) -> dict:
        return self._call("export_config", {}, "/site")

    def _site_view(self) -> dict:
        if not self.provisioned:
            return {"provisioned": False}
        s = self._call("site_status", {}, "/site")
        applied = s.get("applied") or {}
        return {"provisioned": True, "state": s.get("state"), "appliedArtifactId": applied.get("artifactId"),
                "revision": (applied.get("revision") or {}).get("revision"), "historyDepth": len(self.history),
                "canRollback": self.last_applied is not None and _can_be_undone(self.last_applied)}

    def _require_sandbox_site(self) -> None:
        """Ask the adapter what the bound site is, not what this module assumes: self-made approvals (Q-79) are granted
        only on a site the adapter reports as 'sandbox'. A missing or any other class is refused (fail closed)."""
        if self._call("site_status", {}, "/site").get("siteClass") != "sandbox":
            raise StudioError(403, "STUDIO-APPROVAL-SANDBOX-ONLY", "/site")

    def _refuse_existing_non_sandbox_site(self) -> None:
        """Before provision_site: a site that already exists as anything but sandbox is refused first, so a first apply
        never calls provision_site over it. Only the adapter's `tenant_not_found` (engine-adapter.md, no site record)
        means "no site yet" and lets provisioning go on. Every other engine error (unavailable, timeout, site_not_ready)
        and a success that carries no site class are refused: fail closed, never provision on a doubt."""
        try:
            site_class = self._call("site_status", {}, "/site").get("siteClass")
        except StudioError as err:
            if err.code == "tenant_not_found":
                return   # no site yet
            raise
        if site_class != "sandbox":
            raise StudioError(403, "STUDIO-APPROVAL-SANDBOX-ONLY", "/site")

    def _why_rejected(self, art: dict) -> dict:
        """The one refused plan Studio can explain: an approval rule (a workflow) replaced by one of another id for the
        same record type, while the plan refuses a workflow step as a conflict (BPL-033, #1171). The engine's code is
        shared by other refusals, so both must hold; anything else keeps the general words."""
        base = self._base_bp()
        now = {w["entity"]: w["id"] for w in self.blueprint.get("workflows") or []}
        old = [w["id"] for w in (base or {}).get("workflows") or [] if now.get(w["entity"], w["id"]) != w["id"]]
        if not old:
            return {}
        try:
            plan = self._call("plan", {"artifact": art}, "/artifact")
        except StudioError:
            return {}
        flows = {s["seq"] for s in art["steps"] if s["kind"].startswith("workflow.")}
        if not any(s["seq"] in flows and s.get("reasonCode") == "definition_conflict" for s in plan["steps"]):
            return {}
        return {"reasonCode": "workflow_replaced", "left": ["/workflows/" + i for i in old], "leftCount": len(old)}

    @staticmethod
    def _left(details: dict) -> dict:
        """What a refused undo says it would leave (contract 5.7): at most 32 site pointers, and how many there are."""
        fields, count = details.get("fields"), details.get("actual")
        left = [f for f in fields if isinstance(f, str)][:32] if isinstance(fields, list) else []
        whole = isinstance(count, int) and not isinstance(count, bool)
        return {"left": left, "leftCount": max(count, len(left)) if whole else len(left)}

    @staticmethod
    def _outcome(res: dict) -> dict:
        steps = res.get("steps", [])
        pcs = res.get("postConditions", [])
        err = res.get("error") or {}
        left = Session._left(err.get("details") or {}) if (err.get("details") or {}).get("reasonCode") == "undo_incomplete" else {}
        return {"status": res.get("status"), "artifactId": res.get("artifactId"),
                "stages": [{"stage": s["stage"], "status": s["status"]} for s in res.get("stages", [])],
                "stepCount": len(steps), "stepStatus": dict(sorted(Counter(s["status"] for s in steps).items())),
                "steps": [{"seq": s["seq"], "status": s["status"]} for s in steps],
                "postConditions": {"total": len(pcs), "passed": sum(1 for p in pcs if p.get("passed")),
                                   "failed": [p["id"] for p in pcs if not p.get("passed")]},
                "error": {"code": err["code"], "stage": err.get("stage"),
                          "path": "/steps/%d" % (err.get("details") or {})["stepSeq"]
                          if isinstance((err.get("details") or {}).get("stepSeq"), int) else "/",
                          "reasonCode": (err.get("details") or {}).get("reasonCode"),
                          "stepSeq": (err.get("details") or {}).get("stepSeq"), **left} if err else None,
                "exportHash": res.get("exportHash")}

    def apply(self, body: dict) -> dict:
        only_keys(body, ("failAtStep",))
        fail_at = body.get("failAtStep")
        if fail_at is not None and (isinstance(fail_at, bool) or not isinstance(fail_at, int) or fail_at < 1):
            raise StudioError(400, "STUDIO-FIELD-TYPE", "/failAtStep")
        require_sandbox(ENVIRONMENT, "/site")
        with self._lock:
            if self.last_applied_bp is not None and self._base_bp() is None:
                raise StudioError(409, "STUDIO-NO-CHANGES", "/")   # nothing edited since the last apply
            r = self._compile(self.blueprint, base=self._base_bp())
            if not r.ok:
                return {"ok": False, "stage": "compile", "refusals": _issues(r), "site": self._site_view()}
            art, dropped, engine_bp, skip = self._engine_artifact()
            if fail_at is not None and fail_at > len(art["steps"]):
                raise StudioError(400, "STUDIO-STEP-OUT-OF-RANGE", "/failAtStep", max=len(art["steps"]))
            if not self.provisioned:
                self._refuse_existing_non_sandbox_site()
                self._call("provision_site", {"idempotencyKey": tk.key(), "engineTarget": copy.deepcopy(art["engineTarget"]),
                                              "countryPack": self.blueprint["compliance"]["countryPack"]["id"],
                                              "siteClass": ENVIRONMENT, "blueprintId": art["blueprint"]["id"]}, "/site")
                self.provisioned = True
            self._require_sandbox_site()
            before = self._export()["exportHash"]
            preview = self._call("preview", {"artifact": art}, "/artifact")
            if preview["verdict"] == "rejected" and self.engine.kind == "plugged":
                # A plugged engine cannot list its unsupported value types (contract 0.1.2, Studio question 7), and the
                # real adapter rejects 'attachment' fields like the fake does. Retry once without them; say so in the result.
                art, dropped, engine_bp, skip = self._engine_artifact(extra_unsupported=("attachment",))
                preview = self._call("preview", {"artifact": art}, "/artifact")
            if preview["verdict"] == "rejected":
                raise StudioError(409, "STUDIO-PREVIEW-REJECTED", "/artifact", verdict="rejected", **self._why_rejected(art))
            plan = self._call("plan", {"artifact": art}, "/artifact")
            approvals = tk.approvals_for(plan, art)
            if fail_at is not None:
                self.harness.fault("execute", step_seq=fail_at)
            res = self._call("apply", {"idempotencyKey": tk.key(), "artifact": art, "planToken": plan["planToken"],
                                       "approvals": approvals}, "/artifact")
            if res.get("status") in ("applied", "already_applied"):
                entry = (art, copy.deepcopy(self.blueprint), engine_bp, skip)
                self.history.append(entry)
                self.last_applied, self.last_applied_bp, self.last_engine_bp, self.last_skip = entry
            after = self._export()["exportHash"]
            out = self._outcome(res)
            out.update(ok=res.get("status") in ("applied", "already_applied"), stage="apply",
                       compiledArtifactId=r.artifact["artifactId"], droppedFields=dropped,
                       incremental=art["blueprint"].get("base") is not None,
                       verdict=preview["verdict"], approvalsGranted=sorted(approvals),
                       predictedExportHash=preview["predictedExportHash"], exportHashBefore=before, exportHashAfter=after,
                       exportHashMatches=after == preview["predictedExportHash"], site=self._site_view())
            return out

    def rollback(self) -> dict:
        require_sandbox(ENVIRONMENT, "/site")
        with self._lock:
            if self.last_applied is None:
                raise StudioError(409, "STUDIO-ROLLBACK-NOTHING-APPLIED", "/")
            self._require_sandbox_site()
            before = self._export()["exportHash"]
            approvals = {"rollbackApproved": tk.ulid()}
            inverse, plan = self.last_applied.get("inverse"), {}
            if _can_be_undone(self.last_applied):
                # An inverse can change storage, a field made required again for example, which the gate must approve (contract 5.7).
                plan = self._call("plan", {"artifact": inverse}, "/inverse")
                if plan["verdict"] == "needs_gate_approval":
                    approvals["gateApproved"] = tk.ulid()
            res = self._call("rollback", {"idempotencyKey": tk.key(), "forwardArtifact": self.last_applied,
                                          "reason": "owner_request", "approvals": approvals}, "/forwardArtifact")
            after = self._export()["exportHash"]
            if res.get("status") == "applied":
                self.history.pop()
                self.last_applied, self.last_applied_bp, self.last_engine_bp, self.last_skip = (
                    self.history[-1] if self.history else (None, None, None, ()))
            out = self._outcome(res)
            out.update(ok=res.get("status") == "applied", stage="rollback", approvalsGranted=sorted(approvals), exportHashBefore=before,
                       exportHashAfter=after, siteChanged=before != after, site=self._site_view())
            waits = [w for step in plan.get("steps", []) if out["error"] and step["seq"] == out["error"]["stepSeq"]
                     for w in step.get("moduleOff", [])]
            if waits:
                out["error"]["moduleOff"] = [{"role": self._labels("roles", w["role"]), "entity": self._labels("entities", w["entity"]),
                                              "module": w["module"]} for w in waits]
            return out

    def _labels(self, section: str, element_id: str) -> dict:
        """The labels of an element of a revision that was applied, the newest first; its id when none has it."""
        for _, bp, _, _ in reversed(self.history):
            for e in bp[section]:
                if e["id"] == element_id:
                    return e["labels"]
        return {"en": element_id, "ar": element_id}

    def export_view(self) -> dict:
        with self._lock:
            if not self.provisioned:
                return {"ok": True, "provisioned": False}
            e = self._export()
        ex, sections = e["export"], e["export"]["sections"]
        names = {k: [{"id": x.get("id"), "labels": x.get("labels")} for x in sections.get(k, [])] for k in SECTIONS}
        company = sections.get("settings", {}).get("company", {})
        fields = sum(len(x.get("fields", [])) for x in sections.get("entities", []))
        return {"ok": True, "provisioned": True, "exportHash": e["exportHash"],
                "revision": (ex.get("revision") or {}).get("revision"),
                "counts": {**{k: len(sections.get(k, [])) for k in SECTIONS}, "fields": fields,
                           "settings": sum(len(v) for v in sections.get("settings", {}).values() if isinstance(v, dict))},
                "names": names, "company": {"legalName": company.get("legalName"), "tradeName": company.get("tradeName")},
                "retainedCount": len(e.get("retained") or []), "site": self.state()["site"]}

    # ------------------------------------------------------------------ brand
    def theme(self) -> dict:
        with self._lock:
            branding = copy.deepcopy(self.blueprint["branding"])
        r = resolve_tokens(self._base, self._product, branding, "system", algo_version=1, tenant_slug=TENANT_SLUG)
        platform = merge(self._base, self._product)

        def pick(theme_set: dict) -> dict:
            out = {k: theme_set[k] for k in THEME_KEYS if k in theme_set}
            if any(not TOKEN_VALUE.fullmatch(v) for v in out.values()):
                raise StudioError(500, "STUDIO-TOKEN-VALUE", "/resolved")
            return out

        findings = [f.to_dict() for f in r.findings]
        resolved = {t: pick(r.resolved[t]) for t in ("light", "dark")}
        base = {t: pick(platform[t]) for t in ("light", "dark")}
        return {"ok": r.ok, "input": branding.get("primaryColour"), "themeAlgo": r.theme_algo,
                "resolved": resolved, "platform": base,
                "platformKept": all(resolved[t]["--color-primary"] == base[t]["--color-primary"] for t in resolved),
                "findings": findings,
                "codes": {sev: sorted({f["code"] for f in findings if f["severity"] == sev})
                          for sev in ("refusal", "adjustment", "warning", "notice")}}
