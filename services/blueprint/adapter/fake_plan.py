"""`plan` and `preview` of the in-memory fake adapter (fake.py): each step judged on the site as the steps before leave it."""
from __future__ import annotations

import copy
import hashlib

from . import fake_mapping, fake_modules, fake_undo
from .contract import sha
from .fake_backward import BEFORE_MODULES, INLINE_SCHEMAS, detached, names_what_is_missing, restorable
from .fake_model import (PLAN_TOKEN_TTL, PROTECTED_ENTITIES, SEMANTIC_PROPS, SETTINGS, STEP_KINDS, AdapterError, _cfg_segs, _key,
                         _MISSING, _segs, _Site, _walk)
from .fake_run import undone_exactly


def _statements(step: dict) -> list[str]:
    """Simulated storage statements for a step, kept as internal plan evidence only. Removal is quarantine (a state flag),
    so no statement ever drops or deletes stored data (contract principle 5)."""
    kind, pointer = step["kind"], step["pointer"]
    if kind == "entity.add":
        return [f"CREATE TABLE store_{step['subject']['id']} (id VARCHAR PRIMARY KEY)"]
    if kind == "field.add":
        parent = step["subject"]["parents"][0]["id"]
        return [f"ALTER TABLE store_{parent} ADD COLUMN {step['subject']['id']} NULL"]
    if kind.endswith((".quarantine", ".disable")):
        return [f"UPDATE element_state SET state = '{kind.rsplit('.', 1)[1]}d' WHERE pointer = '{pointer}'"]
    return [f"UPDATE element_config SET value = ? WHERE pointer = '{pointer}'"]


def stored_undo(site: _Site, artifact: dict) -> dict | None:
    """What the site keeps of the artifact it is on, when this one is the stored undo of it: the whole of it, by its digest (5.3)."""
    kept = site.undo.get(site.applied["artifactId"]) if site.applied else None
    return kept if kept and kept["digest"] == artifact["integrity"]["contentHash"] else None


class Planning:
    def _plan_checks(self, site: _Site, artifact: dict):
        if artifact["blueprint"]["id"] != site.blueprint_id:
            raise AdapterError("blueprint_mismatch")
        base = artifact["blueprint"]["base"]
        if base != (site.applied["revision"] if site.applied else None):
            raise AdapterError("base_revision_mismatch")

    def _evaluate(self, site: _Site, artifact: dict) -> dict:
        steps, additive, semantic = [], 0, 0
        trial: _Site | None = copy.deepcopy(site)  # the site as each step will find it, for the reorder key check
        # Contract 5.3 (0.2.1, features.splitLinkCycles, ADR-0075): each step is judged against the trial site as the
        # steps before it leave it, so a field.add on an entity this artifact adds (a split Link cycle) is not
        # subject_missing; if a trial run raises (that step is blocked anyway), later steps fall back to the live site.
        split = _split_view(artifact)
        for step in artifact["steps"]:
            found = trial if trial is not None else site
            disp, reason, ddl = (fake_modules.judge(found, step, artifact["steps"], self.certified_only) if fake_modules.is_module(step)
                                 else self._judge(found, step, split))
            if trial is not None and step["kind"].endswith(".reorder") and disp in ("ok", "gated") \
                    and not self._order_matches(trial, step):
                disp, reason = "blocked", "definition_conflict"  # order must list exactly the active keys (ADR-0072)
            if trial is not None and disp in ("ok", "gated") and artifact["artifactSchema"] not in INLINE_SCHEMAS \
                    and names_what_is_missing(trial, step):
                disp, reason = "blocked", "subject_missing"  # what a step names is there when it runs (9.4 item 7)
            if trial is not None:
                try:
                    self._exec(trial, step)
                except Exception:  # noqa: BLE001 (a step the plan blocks anyway): stop predicting later steps
                    # Skipping the key check for later reorders is safe only because a step whose trial run raises
                    # is also blocked by _judge, so the verdict is already `rejected` and apply never runs it or
                    # any later step. It would become unsafe if a step could fail here yet be judged ok or gated
                    # (verdict not rejected), or if apply could continue past a failing step: a later reorder
                    # would then run unchecked against a site this trial no longer models.
                    trial = None
            if ddl == "additive":
                additive += 1
            elif ddl == "semantic":
                semantic += 1
            entry = {"seq": step["seq"], "disposition": disp, "ddlImpact": ddl}
            if reason:
                entry["reasonCode"] = reason
            steps.append(entry)
        was, now = (self._mapping(ref) for ref in (artifact["blueprint"]["base"], artifact["blueprint"]["target"]))
        kept = stored_undo(site, artifact)
        exact = bool(kept and kept["exact"])  # it gives the state before back (9.5): judged as a rollback, in `plan` as in `rollback`
        refused = fake_mapping.refused(site, trial or site, artifact, was, now, kept if exact else {})
        if kept and not exact:
            refused = {s["seq"]: refused.get(s["seq"], {"reasonCode": "definition_conflict"}) for s in steps}
        for entry in steps:
            if entry["seq"] in refused and entry["disposition"] not in ("blocked", "unsupported"):
                entry.update(disposition="blocked", **refused[entry["seq"]])
        whole = ("recovery_required" if site.state == "recovery_required" else
                 "undo_not_current" if artifact["kind"] == "inverse" and not kept else None)  # an undo of what the site is not on
        if whole:
            steps = [{"seq": s["seq"], "disposition": "blocked", "ddlImpact": s["ddlImpact"], "reasonCode": whole} for s in steps]
        kinds = {s["disposition"] for s in steps}
        verdict = "rejected" if kinds & {"blocked", "unsupported"} else "needs_gate_approval" if "gated" in kinds else "auto_approved"
        return {"steps": steps, "verdict": verdict, "storage": {"additive": additive, "semantic": semantic, "statementCount": additive + semantic}}

    def _answer(self, site: _Site, artifact: dict) -> dict:
        """What `plan` and `preview` say. A stored undo that would leave part of its change is rejected as the rollback is (5.7)."""
        result, kept = self._evaluate(site, artifact), stored_undo(site, artifact)
        if kept and result["verdict"] != "rejected" and fake_undo.leaves(self, site, kept, artifact):
            result["verdict"] = "rejected"
            for entry in result["steps"]:
                entry.update(disposition="blocked", reasonCode="definition_conflict")
        return result

    def _judge(self, site: _Site, step: dict, split: tuple[dict, set, dict] = ({}, set(), {})) -> tuple[str, str | None, str]:
        """One step against `site`. `split` (_split_view): an entity.add restores a retained entity when the retained
        definition is one the split can leave behind (the full intended one, or the entity.add definition plus a
        leading part of its split field.add definitions, after a fault inside the split), and a split field.add whose
        field that restore brought back with the same definition is a no-op (5.6.3, ADR-0075). Since 0.4.0 the relations
        and the workflow link that follow in steps of their own count as well (5.6.4)."""
        kind, pointer, params = step["kind"], step["pointer"], step["params"]
        ddl = step["ddlImpact"]
        support = STEP_KINDS.get(kind, "unsupported")
        if support == "unsupported":
            return "unsupported", "unsupported_step_kind", ddl
        if kind in ("field.add", "relation.add", "entity.add"):
            ddl = "additive" if ddl == "none" else ddl
        if kind.endswith("set_property") and params.get("property") in SEMANTIC_PROPS:
            ddl = "semantic"
        segs = _segs(pointer)
        if segs[:1] == ["entities"] and len(segs) > 1 and segs[1] in PROTECTED_ENTITIES:
            return "blocked", "protected_subject", ddl
        defn = params.get("definition")
        coll = self._collection(site, segs)
        elem = _walk(site.config, _cfg_segs(pointer))
        if kind.endswith((".add", ".upsert", ".enable")):
            if coll is None:
                return "blocked", "subject_missing", ddl
            held = site.retained.get(pointer)
            if held is not None:
                if not restorable(held["definition"], split[0].get(pointer, [defn]), split[2].get(pointer)) \
                        or held.get("concepts", []) != params.get("concepts", []):  # part of the definition (9.3)
                    return "blocked", "definition_conflict", ddl
            elif elem is not _MISSING and kind.endswith(".add") and not (pointer in split[1] and elem == defn):
                return "blocked", "subject_exists", ddl
            reason = self._storage_reason(defn) if ddl != "none" or kind in ("field.add", "entity.add") else None
            if reason and reason[0] == "blocked":
                return "blocked", reason[1], ddl
            if reason:
                return "gated", reason[1], ddl
        elif kind.endswith((".quarantine", ".disable")):
            if elem is _MISSING:
                return "blocked", "subject_missing", ddl
            if kind == "role.disable" and any(segs[1] in m["roleIds"] and m["status"] == "active" for m in site.members.values()):
                return "blocked", "subject_in_use", ddl
        elif kind != "settings.set" and elem is _MISSING:
            return "blocked", "subject_missing", ddl
        if ddl == "semantic":
            return "gated", "storage_not_additive", ddl
        if support == "gated":
            return "gated", "protected_subject", ddl
        return "ok", None, ddl

    @staticmethod
    def _order_matches(trial: "_Site", step: dict) -> bool:
        node = _walk(trial.config, _segs(step["pointer"]))
        node = node if isinstance(node, list) else node.get("fields", node.get("options")) if isinstance(node, dict) else None
        order = step["params"]["order"]
        return isinstance(node, list) and len(order) == len(set(order)) and sorted(order) == sorted(_key(e) for e in node)

    def _collection(self, site: _Site, segs: list[str]):
        """The list or dict that would hold the element at segs, or None if the parent is missing."""
        if segs[0] in SETTINGS:
            return site.config["settings"]
        parent = _walk(site.config, segs[:-1])
        return None if parent is _MISSING else parent

    def _op_plan(self, context, inp, site, audit):
        site = self._need_site(site)
        artifact = inp["artifact"]
        self._plan_checks(site, artifact)
        result = self._answer(site, artifact)
        config_hash = sha(self._export(site))
        token = self._token(context["tenantId"], artifact["integrity"]["contentHash"], config_hash)
        site.tokens[token] = self.now
        evidence = "evd_" + hashlib.sha256(token.encode()).hexdigest()[:24]
        site.evidence[evidence] = [stmt for step in artifact["steps"] for stmt in _statements(step)]
        # Both fields are new in contract 0.5.0, so an answer at an older version has neither (5.3, 5.7).
        says = {}
        if artifact["artifactSchema"] not in BEFORE_MODULES:
            if stored_undo(site, artifact):
                says["carriedOutBy"] = "rollback"
            elif artifact["kind"] != "inverse" and not (artifact["inverse"] and undone_exactly(artifact)):
                says["cannotBeUndone"] = True
        return {**says, "planToken": token, "artifactId": artifact["artifactId"], "siteConfigHash": config_hash,
                "verdict": result["verdict"], "steps": result["steps"], "storage": result["storage"],
                "evidenceRef": evidence, "expiresInSeconds": PLAN_TOKEN_TTL}, False

    def _op_preview(self, context, inp, site, audit):
        site = self._need_site(site)
        artifact = inp["artifact"]
        self._plan_checks(site, artifact)
        result = self._answer(site, artifact)
        out = {"artifactId": artifact["artifactId"], "siteConfigHash": sha(self._export(site)),
               "verdict": result["verdict"], "predictedExportHash": None, "delta": []}
        if result["verdict"] != "rejected":
            trial = copy.deepcopy(site)
            for step in artifact["steps"]:
                self._exec(trial, step)
            trial.applied = {"artifactId": artifact["artifactId"], "revision": copy.deepcopy(artifact["blueprint"]["target"])}
            doc = self._export(trial)
            out["predictedExportHash"] = sha(doc)
            if inp.get("includeExport"):
                out["predictedExport"] = doc
            out["delta"] = self._delta(site, artifact)
        return out, False

    def _delta(self, site: _Site, artifact: dict) -> list[dict]:
        rows = []
        for step in artifact["steps"]:
            kind, pointer = step["kind"], step["pointer"]
            held = site.retained.get(pointer)
            exists = _walk(site.config, _cfg_segs(pointer)) is not _MISSING
            if kind.endswith(".quarantine"):
                change = "quarantine"
            elif kind.endswith(".disable"):
                change = "disable"
            elif kind.endswith(".reorder"):
                change = "reorder"
            elif kind.endswith(".enable"):
                change = "restore" if held else "enable"
            elif kind.endswith((".add", ".upsert")):
                change = "restore" if held else "replace" if exists else "add"
            else:
                change = "replace"
            row = {"change": change, "pointer": pointer}
            if kind.endswith(("set_property", "settings.set", ".configure")) and not fake_modules.is_module(step):
                row["property"] = step["params"]["property"]
            rows.append(row)
        return sorted(rows, key=lambda r: (r["pointer"], r.get("property", "")))


def _split_view(artifact: dict) -> tuple[dict, set, dict]:
    """(accepted, deferred, `detached`) of a split Link cycle (ADR-0075): deferred holds the pointers of the field.add steps on an
    entity the same artifact adds; accepted maps that entity.add's pointer to every definition a retained copy may
    hold and still be restored (5.6.3): the full intended one (its own fields, the deferred ones in step order, then
    in the order of the artifact's field.reorder of that entity, if any), and the entity.add definition plus each
    leading part of the deferred fields in step order (what a fault at a split field.add or at the reorder leaves)."""
    adds = {s["pointer"]: s for s in artifact["steps"] if s["kind"] == "entity.add"}
    intended, deferred, partial = {}, set(), {}
    for s in artifact["steps"]:
        if s["kind"] not in ("field.add", "field.reorder"):
            continue
        # field.add points at <entity>/fields/<id>; field.reorder at <entity>/fields. Cutting at the bare
        # "/fields" would split a field id that starts with "fields" in the middle (#391 round 3 Low 2).
        ptr = s["pointer"]
        owner = ptr.rsplit("/fields/", 1)[0] if s["kind"] == "field.add" else ptr.removesuffix("/fields")
        if owner not in adds:
            continue
        defn = intended.setdefault(owner, copy.deepcopy(adds[owner]["params"]["definition"]))
        steps = partial.setdefault(owner, [copy.deepcopy(defn)])
        if s["kind"] == "field.add":
            deferred.add(s["pointer"])
            defn.setdefault("fields", []).append(copy.deepcopy(s["params"]["definition"]))
            steps.append(copy.deepcopy(defn))
        elif s["pointer"] == owner + "/fields":
            order = s["params"]["order"]
            defn["fields"].sort(key=lambda f: order.index(f.get("id")) if f.get("id") in order else len(order))
    return {p: [d] + [x for x in partial[p] if x != d] for p, d in intended.items()}, deferred, detached(artifact)
