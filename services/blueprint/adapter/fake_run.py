"""`apply` and `rollback` of the in-memory fake adapter (fake.py): the six stages, the step journal and the undo."""
from __future__ import annotations

import copy

from . import fake_documents, fake_jobs, fake_mapping, fake_modules, fake_undo
from .contract import sha
from .fake_backward import give_back, goes_with_its_entity, set_aside
from .fake_rights import left_with
from .fake_model import PLAN_TOKEN_TTL, AdapterError, _Early, _key, _MISSING, _prune_empty, _segs, _set_path, _Site, _walk


def undone_exactly(artifact: dict) -> bool:
    """5.7 and 9.5: whether a rollback gives back the state before: no step of the artifact or of its inverse is marked as not
    reversible. The flag of each step decides, whatever the count says."""
    return all(part["risk"]["irreversibleSteps"] == 0 and all(s["reversible"] for s in part["steps"])
               for part in (artifact, artifact["inverse"] or artifact))


def has_members(site: _Site, step: dict) -> bool:
    """Whether this step disables a role that an active member has. Asked by a plan and by the forward part of a run."""
    return step["kind"] == "role.disable" and any(_segs(step["pointer"])[1] in m["roleIds"] and m["status"] == "active"
                                                  for m in site.members.values())


class Running:
    # ---------------------------------------------------------------- step execution
    def _exec(self, site: _Site, step: dict) -> None:
        kind, pointer, params = step["kind"], step["pointer"], step["params"]
        segs = _segs(pointer)
        cfg = site.config
        if fake_modules.is_module(step):
            fake_modules.run(site, step)
        elif kind == "settings.set":
            doc = cfg["settings"].setdefault(segs[0], {})
            _set_path(doc, params["property"], params)
            if "after" not in params:  # a property removed (an undone first set): leave no empty settings shell behind
                _prune_empty(doc)
                if not doc:
                    del cfg["settings"][segs[0]]
        elif kind.endswith((".set_property", ".configure")):
            elem = _walk(cfg, segs)
            _set_path(elem, params["property"], params)
        elif kind.endswith(".reorder"):
            node = _walk(cfg, segs)
            node = node if isinstance(node, list) else node.get("fields", node.get("options"))
            node.sort(key=lambda e: params["order"].index(_key(e)))
        elif kind.endswith((".quarantine", ".disable")):
            coll = _walk(cfg, segs[:-1])
            idx = next(i for i, e in enumerate(coll) if _key(e) == segs[-1])
            give_back(site, pointer, coll[idx])
            site.retained[pointer] = {"state": "quarantined" if kind.endswith(".quarantine") else "disabled",
                                      "definition": coll.pop(idx), "index": idx}
            if kind == "entity.quarantine":
                site.retained[pointer]["concepts"] = site.bound.get(segs[1], [])
        else:  # add, upsert, enable
            coll = _walk(cfg, segs[:-1])
            if kind == "entity.add":
                site.bound[segs[1]] = params.get("concepts", [])
            held = site.retained.pop(pointer, None)
            defn = copy.deepcopy(params["definition"])
            idx = next((i for i, e in enumerate(coll) if _key(e) == segs[-1]), None)
            if held is not None:
                if kind == "entity.add":
                    set_aside(site, pointer, held["definition"], defn)
                coll.insert(min(held["index"], len(coll)), held["definition"])
            elif idx is not None:
                coll[idx] = defn
            else:
                coll.append(defn)

    def _evaluate_pc(self, doc: dict, retained: dict, pc: dict) -> bool:
        pointer, check = pc["pointer"], pc["check"]
        segs = _segs(pointer)
        sections = doc["sections"]
        node = _walk({**sections, **sections["settings"]}, segs)
        if check == "exists":
            return node is not _MISSING
        if check in ("quarantined", "disabled"):
            held = retained.get(pointer)
            return bool(held and held["state"] == check) and node is _MISSING
        if check == "property_equals":
            return node is not _MISSING and _walk(node, _segs(pc["property"])) == pc["expected"]
        if check == "count_equals" and pointer == "/modules":  # an object by key, absent when no module is on (9.7)
            return len(sections.get("modules", {})) == pc["expected"]
        if check == "count_equals":
            return isinstance(node, list) and len(node) == pc["expected"]
        if check == "order_equals":
            return isinstance(node, list) and [_key(e) for e in node] == pc["expected"]
        return False

    # ---------------------------------------------------------------- apply and rollback
    def _op_apply(self, context, inp, site, audit):
        return self._run(context, inp, self._need_site(site), "apply", audit)

    def _op_rollback(self, context, inp, site, audit):
        return self._run(context, inp, self._need_site(site), "rollback", audit)

    def _event_data(self, operation, status, artifact, target_rev, error):
        if status == "applied":
            if operation == "apply":
                return "blueprint.applied", {"change_id": artifact["artifactId"], "revision": target_rev}
            return "blueprint.rolled_back", {"change_id": artifact["artifactId"], "revision": target_rev}
        return "blueprint.apply_failed", {"change_id": artifact["artifactId"], "revision": target_rev, "error_code": error["code"]}

    def _run(self, context, inp, site: _Site, operation: str, audit: dict):
        stored = self._idem_lookup(site, operation, inp)
        if stored is not None:
            return stored, True
        if site.lock is not None:
            raise AdapterError("concurrent_change", stage="acquire", retry_after_ms=1000)
        forward = inp["artifact"] if operation == "apply" else inp["forwardArtifact"]
        artifact = forward if operation == "apply" else forward.get("inverse") or forward
        op_id = f"op_{self._next():012d}"
        stages: list[dict] = []
        steps = [{"seq": s["seq"], "status": "not_run"} for s in artifact["steps"]]
        pcs: list[dict] = []
        state = {"status": None, "error": None, "export_hash": None, "kept": None}
        timed_out = {"v": False}
        if site.state == "ready":
            site.lock, site.state = op_id, "applying"
        stages.append({"stage": "acquire", "status": "done"})

        def finish(status, error=None, hash_after=None, kept=None):
            state.update(status=status, error=error, export_hash=hash_after, kept=kept)

        pre_hash = sha(self._export(site))
        try:
            self._inspect(context, inp, site, operation, forward, artifact)
        except _Early as early:
            stages.append({"stage": "inspect", "status": "done" if early.status == "already_applied" else "failed"})
            finish(early.status, early.error, pre_hash if early.status == "already_applied" else None)
            if early.status == "already_applied":
                steps = [{"seq": s["seq"], "status": "already_present"} for s in artifact["steps"]]
        else:
            stages.append({"stage": "inspect", "status": "done"})
            self._execute_all(site, artifact, steps, pcs, stages, finish, pre_hash, timed_out, operation,
                              forward if operation == "rollback" else artifact.get("inverse"),
                              lambda journal, undone: self._keep_documents(site, audit["auditId"], op_id, journal, undone))
        if site.lock == op_id:
            site.lock = None
            if site.state == "applying":
                site.state = "ready"
        status, error = state["status"], state["error"]
        target_rev = artifact["blueprint"]["target"]["revision"]
        outcome = {"operationId": op_id, "operation": operation, "artifactId": artifact["artifactId"], "status": status,
                   "stages": stages, "steps": steps, "postConditions": pcs, "site": site.status()}
        if state["export_hash"]:
            outcome["exportHash"] = state["export_hash"]
        if state["kept"]:
            outcome["keptDocuments"] = state["kept"]
        if error:
            outcome["error"] = error
        if status != "already_applied":
            etype, data = self._event_data(operation, status, forward if operation == "rollback" and status == "applied" else artifact,
                                           artifact["blueprint"]["target"]["revision"], error)
            if operation == "rollback" and status == "applied":
                data["revision"] = forward["blueprint"]["base"]["revision"] if forward["blueprint"]["base"] else target_rev
            outcome["eventIds"] = [self._emit(etype, data)]
        self._idem_store(site, operation, inp, outcome)
        if timed_out["v"]:
            raise AdapterError("timeout", stage="execute")
        return outcome, False

    def _inspect(self, context, inp, site: _Site, operation: str, forward: dict, artifact: dict):
        def reject(code, details=None):
            raise _Early("rejected", AdapterError(code, details, stage="inspect").to_error())
        if site.state == "recovery_required":
            reject("recovery_required")
        if operation == "apply" and artifact["kind"] == "inverse":  # an undo runs only as `rollback`, which keeps the history
            reject("plan_rejected", {"fields": ["/artifact/kind"]})
        if operation == "apply" and site.applied and site.applied["artifactId"] == artifact["artifactId"]:
            raise _Early("already_applied", None)
        if operation == "apply":
            self._verify_token(context, inp, site, artifact, reject)
        if operation == "rollback":
            if forward["artifactId"] not in site.applied_ids:
                reject("artifact_not_found")
            if not site.applied or site.applied["artifactId"] != forward["artifactId"]:
                reject("rollback_not_possible", {"reasonCode": "not_latest"})
            if forward.get("inverse") is None:
                reject("rollback_not_possible", {"reasonCode": "no_inverse"})
            if not undone_exactly(forward):
                reject("rollback_not_possible", {"reasonCode": "irreversible_step"})
        try:
            self._plan_checks(site, artifact)
        except AdapterError as exc:
            reject(exc.code)
        result = self._evaluate(site, artifact)
        if result["verdict"] == "rejected":
            bad = next(s for s in result["steps"] if s["disposition"] in ("blocked", "unsupported"))
            if bad.get("reasonCode") == "unsupported_step_kind" and operation == "apply":
                reject("unsupported_step_kind", {"stepSeq": bad["seq"], "reasonCode": bad["reasonCode"]})
            reject("plan_rejected", {"stepSeq": bad["seq"], "reasonCode": bad["reasonCode"]})
        if operation == "rollback" and (left := fake_undo.leaves(self, site, site.undo[forward["artifactId"]], artifact)):
            reject("rollback_not_possible", fake_undo.refusal(left))
        approvals = inp["approvals"]
        need = ["changeApproved"] if operation == "apply" else ["rollbackApproved"]
        if result["verdict"] == "needs_gate_approval":
            need.append("gateApproved")
        if operation == "apply" and artifact["risk"]["requiresTeamReview"]:
            need.append("teamReviewed")
        missing = [n for n in need if n not in approvals]
        if missing:
            reject("approval_missing", {"fields": ["/approvals/" + m for m in missing]})

    def _verify_token(self, context, inp, site, artifact, reject):
        token = inp["planToken"]
        issued = site.tokens.get(token)
        expected = self._token(context["tenantId"], artifact["integrity"]["contentHash"], sha(self._export(site)))
        if issued is None or token != expected or self.now - issued > PLAN_TOKEN_TTL:
            reject("plan_token_invalid")

    def _execute_all(self, site, artifact, steps, pcs, stages, finish, pre_hash, timed_out, operation, counterpart, keep):
        if self._take_fault("prepare"):
            stages.append({"stage": "prepare", "status": "failed"})
            finish("failed_clean", AdapterError("engine_unavailable", stage="prepare").to_error())
            return
        journal: list[dict] = []  # the durable step journal: one entry per step started, in execution order
        stages.append({"stage": "prepare", "status": "done"})
        was, now = (self._mapping(ref) for ref in (artifact["blueprint"]["base"], artifact["blueprint"]["target"]))
        if was or now:
            site.built = fake_mapping.remember(site.built, (was or fake_mapping.NO_MAPPING, site.config))
        site.bound = fake_mapping.bindings(site.config["modules"])
        before = self._export(site)["sections"]
        modules = site.config["modules"]  # a step puts a new object in place and never edits this one
        roles = {r["id"]: r for r in site.config["roles"]}  # a step puts a new role in place and never edits one
        entities = {e["id"] for e in site.config["entities"]}
        # A first switch-on (5.6): never on after a finished run. Only an undo that ran to its end keeps the module on the list.
        on = {s["subject"]["id"]: s["params"]["definition"] for s in artifact["steps"] if s["kind"] == "module.enable"}
        tried = {**{k: [] for k in on if f"/modules/{k}" not in site.retained}, **site.tried}
        site.tried = {k: nodes for k, nodes in tried.items() if k not in on}
        failure: AdapterError | None = None
        comp_fault = False
        if self._lock_hook:
            hook, self._lock_hook = self._lock_hook, None
            hook()
        for step, entry in zip(artifact["steps"], steps):
            seq = step["seq"]
            entry_j = {"artifactId": artifact["artifactId"], "seq": seq, "step": step, "executed": False, "before": self._read_prop(site, step)}
            journal.append(entry_j)
            if self._take_fault("deadline", seq):
                timed_out["v"] = True
            fault = self._take_fault("execute", seq)
            if fault:
                entry["status"], failure, comp_fault = "failed", AdapterError("engine_unavailable", {"stepSeq": seq}, stage="execute"), fault["comp"]
                break
            if fake_documents.in_use(site, step) or has_members(site, step):  # opened, or given to somebody, after `inspect` had asked
                entry["status"], failure = "failed", AdapterError("plan_rejected", {"stepSeq": seq, "reasonCode": "subject_in_use"}, stage="execute")
                break
            self._exec_log.append({"artifactId": artifact["artifactId"], "seq": seq, "phase": "execute"})
            self._exec(site, step)
            entry_j["executed"] = True
            entry["status"] = "applied"
        stages.append({"stage": "execute", "status": "failed" if failure else "done"})
        doc = self._export(site, None)
        if not failure:
            fail_pc = next((f for f in self._faults if f["stage"] == "reconcile"), None)
            if fail_pc:
                self._faults.remove(fail_pc)
            for pc in artifact["postConditions"]:
                passed = self._evaluate_pc(doc, site.retained, pc)
                if fail_pc and (fail_pc["pc"] in (None, pc["id"])):
                    passed = False
                pcs.append({"id": pc["id"], "passed": passed})
                if not passed and failure is None:
                    failure = AdapterError("postcondition_failed", {"postConditionId": pc["id"]}, stage="reconcile")
                    comp_fault = bool(fail_pc and fail_pc["comp"])
            if failure is None and (lost := fake_modules.not_as_ordered(site, artifact["steps"])):
                failure = AdapterError("postcondition_failed", {"stepSeq": lost["seq"], "pointer": lost["pointer"]}, stage="reconcile")
            if failure is None:
                try:  # one more look after the last step (5.6.6); without the record the run does not stand
                    kept = keep(journal, False)
                except Exception:  # noqa: BLE001 (whatever kept the record from being written)
                    failure = AdapterError("engine_unavailable", stage="reconcile")
            stages.append({"stage": "reconcile", "status": "failed" if failure else "done"})
        if failure:
            site.built = fake_mapping.undone(site.built, (now, site.config)) if now else site.built
            self._compensate(site, steps, stages, finish, journal, pre_hash, failure, comp_fault, counterpart, keep)
            if site.state != "recovery_required":
                ran = {e["step"]["subject"]["id"] for e in journal if e["executed"] and e["step"]["kind"] == "module.enable"}
                nodes = {k: [*nodes, *([copy.deepcopy(on[k])] if k in ran else [])] for k, nodes in tried.items()}
                site.tried = {k: found for k, found in nodes.items() if found}
            else:  # a person repairs the site: what the run took off it stays known as gone (5.6.6, "An entity that comes back")
                site.left = left_with(site.left, roles, entities - {e["id"] for e in site.config["entities"]}, site.config)
                fake_jobs.settle(site, modules, self.now)
            return
        site.waiting.clear()  # every step ran, so whatever a restored entity waited for is active again
        before_left, gone = site.left, entities - {e["id"] for e in site.config["entities"]}
        site.left = left_with(site.left, roles, gone, site.config)  # also when the run ends for a person below
        if self._take_fault("finalize"):
            site.state = "recovery_required"
            fake_jobs.settle(site, modules, self.now)
            stages.append({"stage": "finalize", "status": "failed"})
            finish("recovery_required", AdapterError("recovery_required", stage="finalize").to_error(), kept=kept)
            return
        if operation == "rollback":
            site.left = site.undo.get(counterpart["artifactId"], {}).get("left", site.left)  # exactly as before the run undone
            site.history.pop()
            site.applied = copy.deepcopy(site.history[-1]) if site.history else None
        else:
            site.applied = {"artifactId": artifact["artifactId"], "revision": copy.deepcopy(artifact["blueprint"]["target"])}
            site.history.append(copy.deepcopy(site.applied))
            site.undo[artifact["artifactId"]] = {"digest": artifact["inverse"] and artifact["inverse"]["integrity"]["contentHash"], "roles": roles,
                                                 "changed": {(s["pointer"], s["params"]["property"]): copy.deepcopy(s["params"])
                                                             for s in artifact["steps"] if s["kind"].endswith(".set_property")},
                                                 "exact": undone_exactly(artifact), "left": before_left,
                                                 "before": before, "moved": fake_undo.moved_by(artifact),
                                                 "touched": sorted({s["pointer"] for s in artifact["steps"]})}
        site.applied_ids.add(artifact["artifactId"])
        fake_jobs.settle(site, modules, self.now)
        stages.append({"stage": "finalize", "status": "done"})
        finish("applied", None, sha(self._export(site)), kept)

    @staticmethod
    def _read_prop(site: _Site, step: dict):
        """The value a settings.set step is about to overwrite, kept in the journal for steps that carry no stored inverse."""
        if step["kind"] != "settings.set":
            return None
        cur = site.config["settings"].get(_segs(step["pointer"])[0], {})
        for seg in _segs(step["params"]["property"]):
            cur = cur.get(seg, _MISSING) if isinstance(cur, dict) else _MISSING
        return _MISSING if cur is _MISSING else copy.deepcopy(cur)

    @staticmethod
    def _undo_for(entry: dict, counterpart: dict | None, used: set) -> dict:
        """The step that undoes a journaled step: the matching step (same pointer and property) of the stored inverse
        (section 5.6, compensate). An artifact with no stored inverse (initial build, base null) has none, so the undo is
        derived from the journal (section 5.6.2): additions are quarantined or disabled, settings are set back to the
        journaled prior value; any other kind cannot be compensated (recovery_required)."""
        step = entry["step"]
        if counterpart is not None:
            key = (step["pointer"], step["params"].get("property"))
            for cand in counterpart["steps"]:
                if id(cand) not in used and (cand["pointer"], cand["params"].get("property")) == key:
                    used.add(id(cand))
                    return cand
            raise RuntimeError("the stored inverse has no step for " + step["pointer"])
        kind = step["kind"]
        if kind == "settings.set":
            params = {"property": step["params"]["property"]}
            if entry["before"] is not _MISSING:
                params["after"] = entry["before"]
            return {**step, "params": params}
        if kind.endswith(".add"):
            return {**step, "kind": kind[:-4] + ".quarantine"}
        if kind.endswith((".upsert", ".enable")):
            return {**step, "kind": kind.rsplit(".", 1)[0] + ".disable"}
        raise RuntimeError("no stored inverse for " + kind)

    def _compensate(self, site, steps, stages, finish, journal, pre_hash, failure, comp_fault, counterpart, keep):
        """Undo the journaled steps newest first by running their inverse steps; then check the active export equals the
        pre-apply export. Quarantined leftovers of compensated additions stay in `retained` (section 5.6). Last, `keep`
        records and counts the documents that stay in what this undo ended (5.6.6)."""
        used: set = set()
        made = {e["step"]["pointer"] for e in journal if e["executed"] and e["step"]["kind"] == "entity.add"}
        try:
            for entry in reversed(journal):
                if comp_fault:
                    raise RuntimeError("compensation fault")
                status = next(s for s in steps if s["seq"] == entry["seq"])
                if entry["executed"]:
                    self._exec_log.append({"artifactId": entry["artifactId"], "seq": entry["seq"], "phase": "compensate"})
                    if goes_with_its_entity(entry["step"], made):  # whose own undo runs later, newest first
                        status["status"] = "compensated"
                        continue
                    undo = self._undo_for(entry, counterpart, used)
                    self._exec(site, undo)
                    if undo["kind"] == "entity.add":  # no step of this undo brings back the relations and the link: it does
                        give_back(site, undo["pointer"], _walk(site.config, _segs(undo["pointer"])))
                    status["status"] = "compensated"
                else:
                    status["status"] = "failed"  # the failing step never took effect in the fake
            if sha(self._export(site)) != pre_hash:
                raise RuntimeError("compensated state differs from the pre-apply export")
            kept = keep(journal, True)
        except Exception:  # a failed undo leaves a partial state, a failed record a number nobody can back: a human must look
            site.state = "recovery_required"
            stages.append({"stage": "compensate", "status": "failed"})
            finish("recovery_required", AdapterError("recovery_required", stage="compensate").to_error())
            return
        stages.append({"stage": "compensate", "status": "done"})
        finish("compensated", failure.to_error(), pre_hash, kept)

    def _keep_documents(self, site: _Site, audit_id: str, op_id: str, journal: list[dict], undone: bool) -> dict[str, int]:
        """5.6.6: the unfinished documents of each module that this run left off, and the unbilled hours when it ended the billing, by
        the adapter's own ids. The record is written first and the numbers are taken from it, so a run never reports a number that
        nobody can back."""
        left = fake_documents.left_behind(site, fake_documents.ended([e["step"] for e in journal if e["executed"]], undone))
        if left:
            self._write_kept(audit_id, {"operationId": op_id, "documents": left})
        return {module: len(ids) for module, ids in left.items()}

    def _write_kept(self, audit_id: str, record: dict) -> None:
        self._kept[audit_id] = copy.deepcopy(record)
