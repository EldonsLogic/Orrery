"""BPL-033, card 52 (the partner, 2026-12-31, "A as recommended for all"): a workflow is replaced in one step (security, Tier 3).

The engine keeps one active workflow per type. When a plan replaces it (the compiler's order: the new one, then the old
one off), there is never a moment with no workflow on the type:
1. On the engine the new one goes on in the same commit in which the old one goes off (`_FieldDeploymentAdapter`): every
   commit leaves exactly one active workflow on the type.
2. A stop between the two steps (a later refusal, a fault) writes the old one back in the commit that switches the new
   one off (`_flow_fallback`, the backend's `workflow_fallback`); the plan check sees the same (`_sim`).
3. The other order (the old one off, then the new one) has a moment with none and is refused at plan (`_refuse_flow_gaps`).
Apply, a crash in the middle, the same-key replay after it, rollback, a fault in the rollback and a second apply are each
run. Offline, on the simulated engine (it has no transactions, so each commit is observed); synthetic data.
"""
from __future__ import annotations

import time
import unittest
from unittest import mock

from change_engine.adapter.engine import ChangeEngineAdapter
from change_engine.adapter.frappe_backend import FrappeRuntimeBackend, _FieldDeploymentAdapter
from change_engine.adapter.simulated_frappe import SimulatedFrappeDB
from change_engine.api.endpoints import FrappeDeploymentAdapter
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import setUpModule, tearDownModule  # noqa: F401
from change_engine.tests.test_bpl_033_held_points import CONFLICT, LOC, LOC_OFF
from change_engine.tests.test_bpl_033_held_points_fix1 import LOOSE, _Flows, off, up
from change_engine.tests.test_bpl_033_nothing_ignored import FLOW, artifact, revision

SWAP, BACK = [up(1, LOOSE), off(2, FLOW)], [up(1, FLOW), off(2, LOOSE)]


class _Death(BaseException):
    """The worker process dies here (not an error any code catches)."""


class _Swap(_Flows):
    """`customer_flow` is the active workflow of `customer`; every commit on the engine is observed."""

    def setUp(self) -> None:
        super().setUp()
        self.applies([up(1, FLOW)], "idemp_c433_flow_key", [off(1, FLOW)])
        self.seen: list[list[str]] = []
        real = SimulatedFrappeDB.commit
        test = self

        def observed(db):
            test.seen.append(test.active())
            return real(db)

        patcher = mock.patch.object(SimulatedFrappeDB, "commit", observed)
        patcher.start()
        self.addCleanup(patcher.stop)

    def active(self) -> list[str]:
        return sorted(k for k, (dt, on) in self.flows().items() if dt == "Customer" and on in (1, True))

    def swap(self, steps: list = SWAP, back: list = BACK) -> dict:
        return artifact(steps, base=revision(self.revision), target=self.revision + 1,
                        inverse=artifact(back, kind="inverse", base=revision(self.revision + 1), target=self.revision))

    def assert_one_active_at_every_commit(self) -> None:
        self.assertTrue(self.seen, "no commit observed")
        self.assertEqual([s for s in self.seen if len(s) != 1], [], "a commit left the type with no or two workflows")


class TestTheCompilersSwap(_Swap):
    def test_it_plans_applies_and_never_leaves_the_type_without_a_workflow(self) -> None:
        self.assertEqual(self.blocked_with(SWAP, BACK), [])
        out = self.run_artifact(self.swap(), "idemp_c433_swap_key")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual(self.active(), ["loose_flow"])
        self.assertEqual(self.flows()["customer_flow"], ("Customer", 0))
        self.assert_one_active_at_every_commit()

    def test_the_one_commit_is_what_holds_it(self) -> None:
        """Control: with the adapter's one commit taken out, this file's check notices."""
        with mock.patch.object(_FieldDeploymentAdapter, "set_workflow_active", FrappeDeploymentAdapter.set_workflow_active), \
                mock.patch.object(_FieldDeploymentAdapter, "apply_workflow", FrappeDeploymentAdapter.apply_workflow):
            self.assertEqual(self.run_artifact(self.swap(), "idemp_c433_swap_red_key")["status"], "applied")
        self.assertIn([], self.seen, "the control must be noticed")

    def test_an_update_in_place_and_a_first_workflow_keep_the_engines_path(self) -> None:
        calls = []
        real = _FieldDeploymentAdapter.apply_workflow

        def spy(dep, doctype, data):
            calls.append(dep._displaced)
            return real(dep, doctype, data)

        with mock.patch.object(_FieldDeploymentAdapter, "apply_workflow", spy):
            self.applies([up(1, {**LOOSE, "id": "customer_flow"})], "idemp_c433_in_place_key", [up(1, FLOW)])
            self.applies([up(1, {**FLOW, "id": "item_flow", "entity": "item"})], "idemp_c433_first_key")
        self.assertEqual(calls, [None, None])
        self.assert_one_active_at_every_commit()

    def test_a_switch_off_outside_a_workflow_deployment_is_written_at_once(self) -> None:
        """The deferral is only for the workflow engine's own switch-off inside a deployment whose intent is written;
        any other caller (the revert engine) gets the switch-off written as before."""
        from change_engine.api.endpoints import FrappeDeploymentAdapter as Base
        dep = _FieldDeploymentAdapter(frappe_module=self.eng, in_memory=False, use_shared_state=False)
        with mock.patch.object(Base, "_require_guarded_write", lambda *_a: None), \
                mock.patch.object(Base, "_commit_durable", lambda *_a: None):
            dep._workflow_intent = True
            dep.set_workflow_active("customer_flow", 0)
            self.assertEqual(self.active(), ["customer_flow"], "deferred inside a deployment")
            dep._displaced, dep._workflow_intent = None, False
            dep.set_workflow_active("customer_flow", 0)
        self.assertEqual(self.active(), [], "written at once outside one")

    def test_a_flip_that_does_not_read_back_fails_closed(self) -> None:
        real = SimulatedFrappeDB.get_values

        def wrong_after_the_flip(db, doctype, filters, fieldname, for_update=False):
            rows = real(db, doctype, filters, fieldname, for_update)
            if doctype == "Workflow" and filters.get("is_active") == 1 and for_update \
                    and "loose_flow" in [str(r[0]) for r in rows or []]:
                return []  # the locking read after the switch
            return rows

        with mock.patch.object(SimulatedFrappeDB, "get_values", wrong_after_the_flip):
            out = self.run_artifact(self.swap(), "idemp_c433_flip_key")
        self.assertNotEqual(out["status"], "applied", out)
        self.assertEqual(out["site"]["state"], "recovery_required", out)


class TestAStopBetweenTheTwoSteps(_Swap):
    def test_a_fault_at_the_second_step_writes_the_old_one_back(self) -> None:
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(self.swap(), "idemp_c433_fault2_key")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual(self.active(), ["customer_flow"])
        self.assert_one_active_at_every_commit()

    def test_red_when_the_backend_is_not_given_the_one_to_write_back(self) -> None:
        real = FrappeRuntimeBackend.execute_step

        def drops(backend, tenant, step, **kw):
            kw.pop("workflow_fallback", None)
            return real(backend, tenant, step, **kw)

        self.adapter.fault("execute", step_seq=2)
        with mock.patch.object(FrappeRuntimeBackend, "execute_step", drops):
            self.run_artifact(self.swap(), "idemp_c433_fault2_red_key")
        self.assertEqual(self.active(), [], "without it the stop leaves the type with none")

    def test_a_fault_at_a_later_step_undoes_both_and_keeps_one_on(self) -> None:
        steps = [up(1, LOOSE), off(2, FLOW), {**LOC, "seq": 3}]
        back = [{**LOC_OFF, "seq": 1}, up(2, FLOW), off(3, LOOSE)]
        self.assertEqual(self.blocked_with(steps, back), [])
        self.adapter.fault("execute", step_seq=3)
        out = self.run_artifact(self.swap(steps, back), "idemp_c433_fault3_key")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual(self.active(), ["customer_flow"])
        self.assert_one_active_at_every_commit()

    def test_the_plan_check_sees_the_old_one_written_back(self) -> None:
        """Without `_flow_fallback` the stop after the first step leaves the type with none: the swap does not plan."""
        with mock.patch.object(ChangeEngineAdapter, "_flow_fallback", lambda *_a: None):
            self.assertEqual(self.blocked_with(SWAP, BACK), CONFLICT)

    def pair(self) -> dict:
        """Two live on one type in the record (a site from before M1 (a)); the engine has `other_flow` on."""
        with mock.patch.object(ChangeEngineAdapter, "_refuse_flow_pairs", lambda *_a: None), \
                mock.patch.object(ChangeEngineAdapter, "_refuse_loose_inverse", lambda *_a: None):
            art = self.applies([up(1, {**FLOW, "id": "other_flow"})], "idemp_c433_pair_key",
                               [off(1, {**FLOW, "id": "other_flow"})])
        self.assertEqual(self.active(), ["other_flow"])
        return art

    def test_a_site_that_holds_two_on_one_type_is_judged_as_maybe_none(self) -> None:
        """Which one the engine has on is not known to the plan check, so it counts a disable as maybe none and a
        hand-made undo that takes one away stays refused."""
        self.pair()
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF, off(2, {**FLOW, "id": "other_flow"})]), CONFLICT)

    def test_on_such_a_site_a_disable_of_the_active_one_writes_the_other_back(self) -> None:
        """Executed: the rollback of the apply that brought `other_flow` switches it off; the record still holds
        `customer_flow` live, so that one goes on in the same commit (never none)."""
        art = self.pair()
        self.seen.clear()
        out = self.run_artifact(art, "idemp_c433_pair_rb_key", operation="rollback")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual(self.active(), ["customer_flow"])
        self.assert_one_active_at_every_commit()


class TestTheOtherOrder(_Swap):
    def test_the_old_one_off_first_is_refused(self) -> None:
        """Refused by the gap check on its first step; without it, by the undo check of held point 2 (its stop after the
        new one is undone leaves the type with none)."""
        self.assertEqual(self.blocked_with([off(1, FLOW), up(2, LOOSE)], BACK), CONFLICT)
        with mock.patch.object(ChangeEngineAdapter, "_refuse_flow_gaps", lambda *_a: None):
            self.assertEqual(self.blocked_with([off(1, FLOW), up(2, LOOSE)], BACK), [(2, "definition_conflict")])

    def test_off_and_on_again_in_one_plan_is_refused(self) -> None:
        """The same workflow switched off, then put back: on the engine a moment with none between the two steps. No
        undo of it is wider, so only the gap check refuses it."""
        none = artifact([], kind="inverse", base=revision(self.revision + 1), target=self.revision)
        steps = [off(1, FLOW), up(2, FLOW)]
        blocked = lambda: [(s["seq"], s.get("reasonCode")) for s in self.plan(steps, inverse=none)["steps"]
                           if s["disposition"] == "blocked"]
        self.assertEqual(blocked(), CONFLICT)
        with mock.patch.object(ChangeEngineAdapter, "_refuse_flow_gaps", lambda *_a: None):
            self.assertEqual(blocked(), [], "red without the gap check")

    def test_still_refused(self) -> None:
        """The undos that leave a moment with none, and two live on one type at the end."""
        self.assertEqual(self.blocked_with(SWAP, [off(1, LOOSE), up(2, FLOW)]), CONFLICT)
        self.assertEqual(self.blocked_with([up(1, LOOSE)], [off(1, LOOSE)]), CONFLICT)

    def test_a_plan_that_only_switches_one_off_still_plans(self) -> None:
        self.assertEqual(self.blocked_with([off(1, FLOW)], [up(1, FLOW)]), [])


class TestCrashRollbackAndASecondApply(_Swap):
    def die(self, when) -> dict:
        """The worker dies at `when`; its lease runs out and `recover_interrupted` closes the apply."""
        art = self.swap()
        plan = self.call("plan", {"artifact": art})
        inp = {"idempotencyKey": "idemp_c433_crash_key", "artifact": art, "planToken": plan["planToken"],
               "approvals": {"changeApproved": "01J00000000000000000000010", "gateApproved": "01J00000000000000000000011"}}
        with when, self.assertRaises(_Death):
            self.adapter.call("apply", bpl027.ctx(), inp)
        self.assertEqual(len(self.active()), 1, "one workflow on the type after the crash")
        self.adapter.store.clock = lambda: time.time() + 10_000_000
        self.adapter.recover_interrupted()
        self.assertEqual(self.site_state(), "recovery_required")
        replay = self.adapter.call("apply", bpl027.ctx(), inp)["result"]
        self.assertEqual(replay["status"], "recovery_required", "the replay is no second blind run")
        self.assert_one_active_at_every_commit()
        return replay

    def test_a_crash_between_the_two_steps(self) -> None:
        real = FrappeRuntimeBackend.execute_step

        def dies_at_step_2(backend, tenant, step, **kw):
            if step.get("seq") == 2:
                raise _Death()
            return real(backend, tenant, step, **kw)

        self.die(mock.patch.object(FrappeRuntimeBackend, "execute_step", dies_at_step_2))
        self.assertEqual(self.active(), ["loose_flow"])

    def test_a_crash_before_the_flip(self) -> None:
        real = _FieldDeploymentAdapter._commit_durable
        count = []

        def dies_after_the_first_commit(dep):
            real(dep)
            if dep._displaced is None and dep.apply_called and not count:
                count.append(1)
                raise _Death()

        self.die(mock.patch.object(_FieldDeploymentAdapter, "_commit_durable", dies_after_the_first_commit))
        self.assertEqual(self.active(), ["customer_flow"], "the new one is saved switched off, the old one guards")

    def test_a_crash_after_the_flip_before_the_final_record(self) -> None:
        real = _FieldDeploymentAdapter.persist_final_outcome_and_audit

        def dies(dep, deployment_id, record):
            if str(deployment_id).startswith("dep_wf"):
                raise _Death()
            return real(dep, deployment_id, record)

        self.die(mock.patch.object(_FieldDeploymentAdapter, "persist_final_outcome_and_audit", dies))
        self.assertEqual(self.active(), ["loose_flow"])

    def test_rollback_then_a_second_apply(self) -> None:
        art = self.swap()
        self.assertEqual(self.run_artifact(art, "idemp_c433_rb_fwd_key")["status"], "applied")
        out = self.run_artifact(art, "idemp_c433_rb_key", operation="rollback")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual(self.active(), ["customer_flow"])
        again = self.run_artifact(art, "idemp_c433_rb_again_key")
        self.assertEqual(again["status"], "applied", again)
        self.assertEqual(self.active(), ["loose_flow"])
        self.assert_one_active_at_every_commit()

    def test_a_fault_in_the_rollback(self) -> None:
        art = self.swap()
        self.assertEqual(self.run_artifact(art, "idemp_c433_rbf_fwd_key")["status"], "applied")
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(art, "idemp_c433_rbf_key", operation="rollback")
        self.assertNotEqual(out["status"], "applied", out)
        self.assertEqual(len(self.active()), 1, out)
        self.assert_one_active_at_every_commit()


PROTECTED = "protected_subject"


class TestAWorkflowTheRecordDoesNotHold(_Swap):
    """M1 of the first read (option a): a workflow change on a type where the engine has a workflow on that the record
    does not hold live is refused, at plan and again on the engine before any write and in the switch's transaction."""

    def on_by_hand(self, wid: str = "hand_made", doctype: str = "Customer") -> None:
        """A person makes `wid` the workflow of `doctype` on the engine (the engine keeps one on per type)."""
        import copy as _copy
        rows = self.eng.current_site_db().rows["tabWorkflow"]
        template = next(v for k, v in rows.items() if v.get("document_type") == "Customer")
        for k, v in rows.items():
            if v.get("document_type") == doctype:
                v["is_active"] = 0
        rows[wid] = {**_copy.deepcopy(template), "name": wid, "workflow_name": wid, "document_type": doctype,
                     "is_active": 1}

    def refused(self, out: dict) -> None:
        self.assertNotEqual(out["status"], "applied", out)
        self.assertEqual(out["site"]["state"], "ready", out)

    def test_a_replacement_is_refused_at_plan(self) -> None:
        self.on_by_hand()
        self.assertEqual(self.blocked_with(SWAP, BACK), [(1, PROTECTED), (2, PROTECTED)])
        self.refused(self.run_artifact(self.swap(), "idemp_c437_plan_key"))
        self.assertEqual(self.active(), ["hand_made"])
        self.assertEqual(self.blocked_with([{**LOC, "seq": 1}], [{**LOC_OFF, "seq": 1}]), [], "other steps still plan")

    def test_one_made_by_hand_under_the_steps_own_name_is_not_ours(self) -> None:
        """The engine has a `loose_flow` on that the record does not hold: writing over it would leave none on undo."""
        self.on_by_hand("loose_flow")
        self.assertEqual(self.blocked_with(SWAP, BACK), [(1, PROTECTED), (2, PROTECTED)])

    def test_a_rollback_is_refused_too(self) -> None:
        art = self.swap()
        self.assertEqual(self.run_artifact(art, "idemp_c437_rb_fwd_key")["status"], "applied")
        self.on_by_hand()
        out = self.run_artifact(art, "idemp_c437_rb_key", operation="rollback")
        self.assertEqual((out["status"], out["error"]["code"], out["error"]["details"].get("reasonCode")),
                         ("rejected", "plan_rejected", PROTECTED), out)
        self.assertEqual(self.active(), ["hand_made"])

    def test_one_made_after_the_plan_is_refused_on_the_engine_before_any_write(self) -> None:
        real = FrappeRuntimeBackend.check_ready
        test = self

        def then_by_hand(backend, tenant, steps):
            real(backend, tenant, steps)
            test.on_by_hand()

        with mock.patch.object(FrappeRuntimeBackend, "check_ready", then_by_hand):
            out = self.run_artifact(self.swap(), "idemp_c437_after_plan_key")
        self.refused(out)
        self.assertEqual(out["error"]["details"], {"stepSeq": 1, "reasonCode": PROTECTED}, out)
        self.assertEqual(self.active(), ["hand_made"])
        self.assertNotIn("loose_flow", self.flows(), "nothing written")

    def test_one_made_just_before_the_switch_is_refused_in_its_transaction(self) -> None:
        real = _FieldDeploymentAdapter._commit_durable
        test, done = self, []

        def then_by_hand(dep):
            real(dep)
            if dep._displaced is None and dep.apply_called and not done:  # the new one saved switched off
                done.append(1)
                test.on_by_hand()

        with mock.patch.object(_FieldDeploymentAdapter, "_commit_durable", then_by_hand):
            out = self.run_artifact(self.swap(), "idemp_c437_in_switch_key")
        self.assertTrue(done)
        self.assertEqual((out["status"], out["site"]["state"], out["error"]["code"]),
                         ("recovery_required", "recovery_required", "recovery_required"), out)  # held for a person
        self.assertEqual(self.active(), ["hand_made"], "the switch was refused, the hand-made one still on")
        self.assertEqual(self.flows()["loose_flow"], ("Customer", 0))

    def test_a_disable_on_such_a_type_is_refused_on_the_engine_too(self) -> None:
        real = FrappeRuntimeBackend.check_ready
        test = self

        def then_by_hand(backend, tenant, steps):
            real(backend, tenant, steps)
            test.on_by_hand()

        art = self.swap([off(1, FLOW)], [up(1, FLOW)])
        with mock.patch.object(FrappeRuntimeBackend, "check_ready", then_by_hand):
            out = self.run_artifact(art, "idemp_c437_disable_after_plan_key")
        self.refused(out)
        self.assertEqual(out["error"]["details"], {"stepSeq": 1, "reasonCode": PROTECTED}, out)
        self.assertEqual(self.active(), ["hand_made"])

    def test_a_first_workflow_is_checked_in_its_transaction_when_the_engines_own_lookup_misses(self) -> None:
        """The workflow engine's own lookup of the active one answers none on a failed read; the adapter's locking read
        before the write still finds the hand-made one and refuses."""
        from change_engine.api.endpoints import FrappeDeploymentAdapter as Base
        real = _FieldDeploymentAdapter.persist_prepare_and_audit_intent
        test = self

        def then_by_hand(dep, record):
            real(dep, record)
            test.on_by_hand("hand_made_item", "Item")

        item = {**FLOW, "id": "item_flow", "entity": "item"}
        with mock.patch.object(_FieldDeploymentAdapter, "persist_prepare_and_audit_intent", then_by_hand), \
                mock.patch.object(Base, "get_active_workflow", lambda *_a: None):
            out = self.run_artifact(self.swap([up(1, item)], [off(1, item)]), "idemp_c437_first_key")
        self.assertEqual((out["status"], out["site"]["state"], out["error"]["code"]),
                         ("recovery_required", "recovery_required", "recovery_required"), out)  # held for a person
        on_item = sorted(k for k, (dt, on) in self.flows().items() if dt == "Item" and on in (1, True))
        self.assertEqual(on_item, ["hand_made_item"], "nothing switched the hand-made one off")

    def test_one_made_between_the_two_steps_holds_the_run_with_it_still_on(self) -> None:
        """Made after the new one went on: the disable of the old one and the undo of the new one are both refused on
        the engine before any write, so the run is held for a person; the hand-made one stays on."""
        real = FrappeRuntimeBackend.execute_step
        test = self

        def then_by_hand(backend, tenant, step, **kw):
            out = real(backend, tenant, step, **kw)
            if step.get("seq") == 1 and step.get("kind") == "workflow.upsert":
                test.on_by_hand()
            return out

        with mock.patch.object(FrappeRuntimeBackend, "execute_step", then_by_hand):
            out = self.run_artifact(self.swap(), "idemp_c437_between_key")
        self.assertEqual((out["status"], out["site"]["state"]), ("recovery_required", "recovery_required"), out)
        self.assertEqual(self.active(), ["hand_made"])

    def test_a_disable_on_such_a_type_is_refused(self) -> None:
        self.on_by_hand()
        self.assertEqual(self.blocked_with([off(1, FLOW)], [up(1, FLOW)]), [(1, PROTECTED)])

    def test_a_failed_read_refuses(self) -> None:
        def fails(*_a, **_k):
            raise RuntimeError("the engine did not answer")

        with mock.patch.object(FrappeRuntimeBackend, "active_workflows", fails):
            out = self.adapter.call("plan", bpl027.ctx(), {"artifact": self.swap()})
        self.assertEqual((out["ok"], out["error"]["code"]), (False, "engine_unavailable"), out)


ITEM_FLOW = {**FLOW, "id": "item_flow", "entity": "item"}
FIRST, FIRST_BACK = [up(1, ITEM_FLOW)], [off(1, ITEM_FLOW)]


class TestTheNameOnEveryType(_Swap):
    """M1 of the second read: the engine's workflow of the name a step writes, on any type, on or off, must be one the
    record holds (live or put aside) on that type. Checked at plan, on the engine before any write, and in the write's
    own transaction before its first write; a first workflow and a replacement each. Every case reads the engine's rows."""

    def by_hand(self, wid: str, doctype: str = "Supplier", on: int = 1) -> None:
        import copy as _copy
        rows = self.eng.current_site_db().rows["tabWorkflow"]
        template = next(v for v in rows.values() if v.get("document_type") == "Customer")
        rows[wid] = {**_copy.deepcopy(template), "name": wid, "workflow_name": wid, "document_type": doctype,
                     "is_active": on}

    def cases(self):
        """(label, steps, inverse, the name the first step writes)"""
        return (("first", FIRST, FIRST_BACK, "item_flow"), ("replacement", SWAP, BACK, "loose_flow"))

    def assert_untouched(self, wid: str, on: int) -> None:
        self.assertEqual(self.flows()[wid], ("Supplier", on), "the other type's workflow is where it was")
        self.assertEqual(self.active(), ["customer_flow"], "the record's own workflow still guards its type")
        self.assertNotIn("Item", [dt for dt, _on in self.flows().values()], "nothing written on the step's type")

    def test_refused_at_plan_on_or_off(self) -> None:
        for label, steps, back, wid in self.cases():
            for on in (1, 0):
                with self.subTest(label, on=on):
                    self.by_hand(wid, on=on)
                    self.assertIn((1, PROTECTED), self.blocked_with(steps, back))
                    out = self.run_artifact(self.swap(steps, back), f"idemp_c443_plan_{label}_{on}_key")
                    self.assertEqual((out["status"], out["site"]["state"]), ("rejected", "ready"), out)
                    self.assert_untouched(wid, on)
                    del self.eng.current_site_db().rows["tabWorkflow"][wid]

    def test_refused_on_the_engine_before_any_write(self) -> None:
        real = FrappeRuntimeBackend.check_ready
        test = self
        for label, steps, back, wid in self.cases():
            with self.subTest(label):
                def then_by_hand(backend, tenant, steps_, wid=wid):
                    real(backend, tenant, steps_)
                    test.by_hand(wid, on=0)

                with mock.patch.object(FrappeRuntimeBackend, "check_ready", then_by_hand):
                    out = self.run_artifact(self.swap(steps, back), f"idemp_c443_before_{label}_key")
                self.assertEqual((out["site"]["state"], out["error"]["details"]),
                                 ("ready", {"stepSeq": 1, "reasonCode": PROTECTED}), out)
                self.assertNotEqual(out["status"], "applied", out)
                self.assert_untouched(wid, 0)
                del self.eng.current_site_db().rows["tabWorkflow"][wid]

    def test_refused_in_the_writes_own_transaction(self) -> None:
        real = _FieldDeploymentAdapter.persist_prepare_and_audit_intent
        test = self
        for label, steps, back, wid in self.cases():
            with self.subTest(label):
                def then_by_hand(dep, record, wid=wid):
                    real(dep, record)
                    if isinstance(record, dict) and record.get("deployment_type") == "workflow":
                        test.by_hand(wid, on=1)

                with mock.patch.object(_FieldDeploymentAdapter, "persist_prepare_and_audit_intent", then_by_hand):
                    out = self.run_artifact(self.swap(steps, back), f"idemp_c443_in_tx_{label}_key")
                self.assertNotEqual(out["status"], "applied", out)
                self.assert_untouched(wid, 1)
                del self.eng.current_site_db().rows["tabWorkflow"][wid]
                if out["site"]["state"] != "ready":  # held for a person; the runbook clears it once the engine is read
                    self.settled()

    def test_a_failed_read_of_the_name_refuses_at_every_place(self) -> None:
        """The engine's read of a workflow by its name fails: at plan, on the engine before any write, and in the write's
        own transaction. Each answers a refusal, never "none"."""
        from change_engine.adapter.simulated_frappe import SimulatedFrappeDB
        real, real_ready, armed = SimulatedFrappeDB.get_value, FrappeRuntimeBackend.check_ready, []

        def fails_when_armed(db, doctype, filters, fieldname="name", *a, **kw):
            if doctype == "Workflow" and isinstance(filters, str) and fieldname == ["name", "document_type"] and armed \
                    and (armed[0] == "plan" or kw.get("for_update") or armed[-1] == "before"):
                raise RuntimeError("the engine did not answer")
            return real(db, doctype, filters, fieldname, *a, **kw)

        with mock.patch.object(SimulatedFrappeDB, "get_value", fails_when_armed):
            armed[:] = ["plan"]
            out = self.adapter.call("plan", bpl027.ctx(), {"artifact": self.swap()})
            self.assertEqual((out["ok"], out["error"]["code"]), (False, "engine_unavailable"), out)
            for where in ("before", "in_tx"):
                with self.subTest(where):
                    armed[:] = []

                    def arm(backend, tenant, steps_, where=where):
                        real_ready(backend, tenant, steps_)
                        armed.append(where)

                    with mock.patch.object(FrappeRuntimeBackend, "check_ready", arm):
                        out = self.run_artifact(self.swap(), f"idemp_c443_read_fails_{where}_key")
                    self.assertNotEqual(out["status"], "applied", out)
                    self.assertEqual(self.active(), ["customer_flow"])
                    self.assertNotIn("loose_flow", self.flows(), "nothing of the new one written")
                    if out["site"]["state"] != "ready":
                        self.settled()

    def test_the_read_inside_the_switch_failing_keeps_the_old_one(self) -> None:
        """The locking read of the type's active workflows inside the switch (after the new one is saved switched off)
        fails: the switch stops, the old one is still the only one on and the new one stays off."""
        import change_engine.adapter.frappe_backend as fb
        real = fb.active_workflows

        def fails_when_locking(f, doctype, lock=False):
            if lock:
                raise RuntimeError("the engine did not answer")
            return real(f, doctype, lock)

        with mock.patch.object(fb, "active_workflows", fails_when_locking):
            out = self.run_artifact(self.swap(), "idemp_c443_switch_read_key")
        self.assertEqual((out["status"], out["site"]["state"]), ("recovery_required", "recovery_required"), out)
        self.assertEqual(self.active(), ["customer_flow"])
        self.assertEqual(self.flows()["loose_flow"], ("Customer", 0))
        TestOurOwnRecoveryStillRuns.settle_and_run_again(self, "switch_failed")

    def test_a_disable_is_checked_by_its_name_too(self) -> None:
        """The record holds `customer_flow` on `customer`; the engine's row of that name is on another type."""
        rows = self.eng.current_site_db().rows["tabWorkflow"]
        mine = dict(rows["customer_flow"])
        rows["customer_flow"] = {**mine, "document_type": "Supplier"}
        self.assertEqual(self.blocked_with([off(1, FLOW)], [up(1, FLOW)]), [(1, PROTECTED)])
        rows["customer_flow"] = mine
        self.assertEqual(self.blocked_with([off(1, FLOW)], [up(1, FLOW)]), [], "control: on its own type it plans")
        real, test = FrappeRuntimeBackend.check_ready, self

        def then_moved(backend, tenant, steps_):
            real(backend, tenant, steps_)
            rows["customer_flow"] = {**mine, "document_type": "Supplier"}

        with mock.patch.object(FrappeRuntimeBackend, "check_ready", then_moved):
            out = self.run_artifact(self.swap([off(1, FLOW)], [up(1, FLOW)]), "idemp_c443_disable_moved_key")
        self.assertNotEqual(out["status"], "applied", out)
        self.assertEqual((out["site"]["state"], out["error"]["details"]),
                         ("ready", {"stepSeq": 1, "reasonCode": PROTECTED}), out)
        self.assertEqual(test.flows()["customer_flow"], ("Supplier", 1), "the row on the other type is still on")

    def test_the_workflow_a_disable_writes_back_is_checked(self) -> None:
        """A stop at the second step of a replacement: the undo of the new one writes `customer_flow` back. Its engine row
        was moved to another type after step 1, so that write is refused and the run is held; both rows stay."""
        real = FrappeRuntimeBackend.execute_step
        rows = self.eng.current_site_db().rows["tabWorkflow"]

        def then_moved(backend, tenant, step, **kw):
            out = real(backend, tenant, step, **kw)
            if step.get("seq") == 1 and step.get("kind") == "workflow.upsert":
                rows["customer_flow"]["document_type"] = "Supplier"
            return out

        self.adapter.fault("execute", step_seq=2)
        with mock.patch.object(FrappeRuntimeBackend, "execute_step", then_moved):
            out = self.run_artifact(self.swap(), "idemp_c443_fallback_moved_key")
        self.assertEqual((out["status"], out["site"]["state"]), ("recovery_required", "recovery_required"), out)
        self.assertEqual((self.flows()["loose_flow"], self.flows()["customer_flow"]), (("Customer", 1), ("Supplier", 0)))

    def test_a_row_under_another_spelling_or_on_another_type_is_not_ours(self) -> None:
        """The record holds `loose_flow` put aside on `customer` (a compensated replacement). The engine's database finds
        a workflow name without regard to letter case (the engine matches names that way); the stored name and its type
        are compared exactly. The simulated engine compares names exactly, so its lookup is widened here."""
        from change_engine.adapter.simulated_frappe import SimulatedFrappeDB
        self.adapter.fault("execute", step_seq=2)
        self.assertEqual(self.run_artifact(self.swap(), "idemp_c443_spell_comp_key")["status"], "compensated")
        rows = self.eng.current_site_db().rows["tabWorkflow"]
        self.assertEqual(self.blocked_with(SWAP, BACK), [], "ours, put aside: it plans")
        real = SimulatedFrappeDB.get_value

        def any_case(db, doctype, filters, *a, **kw):
            if doctype == "Workflow" and isinstance(filters, str):
                filters = next((k for k in db._site.rows.get("tabWorkflow", {}) if k.lower() == filters.lower()), filters)
            return real(db, doctype, filters, *a, **kw)

        mine = rows.pop("loose_flow")
        rows["Loose_Flow"] = {**mine, "name": "Loose_Flow", "workflow_name": "Loose_Flow"}
        with mock.patch.object(SimulatedFrappeDB, "get_value", any_case):
            self.assertIn((1, PROTECTED), self.blocked_with(SWAP, BACK), "another spelling")
        self.assertEqual(self.blocked_with(SWAP, BACK), [], "control: an exact lookup does not find it")
        del rows["Loose_Flow"]
        rows["loose_flow"] = {**mine, "document_type": "Supplier"}
        self.assertIn((1, PROTECTED), self.blocked_with(SWAP, BACK), "on another type than the record holds it")

    def settled(self) -> None:
        """The runbook's last step after a person has read the engine: the site is `ready` again."""
        site = self.adapter.store.get_site(bpl027.TENANT)
        site.state = "ready"
        self.adapter.store.save_site(site)
        self.adapter._repair_state_copy(bpl027.TENANT)


class TestOurOwnRecoveryStillRuns(_Swap):
    """M1 of the second read: what the record holds put aside is ours, so a run after a compensation, a rollback or the
    undo of a replacement still writes it; a workflow an interrupted run left that the record does not hold waits for a
    person (runbook), and the run after that applies."""

    def test_a_run_after_a_compensated_replacement_applies(self) -> None:
        self.adapter.fault("execute", step_seq=2)
        self.assertEqual(self.run_artifact(self.swap(), "idemp_c443_comp_key")["status"], "compensated")
        self.assertEqual(self.flows()["loose_flow"], ("Customer", 0), "ours, put aside in the record")
        out = self.run_artifact(self.swap(), "idemp_c443_comp_again_key")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual(self.active(), ["loose_flow"])

    def test_a_run_after_a_compensated_first_workflow_applies(self) -> None:
        steps, back = [*FIRST, {**LOC, "seq": 2}], [{**LOC_OFF, "seq": 1}, off(2, ITEM_FLOW)]
        self.adapter.fault("execute", step_seq=2)
        self.assertEqual(self.run_artifact(self.swap(steps, back), "idemp_c443_comp1_key")["status"], "compensated")
        self.assertEqual(self.flows()["item_flow"], ("Item", 0))
        out = self.run_artifact(self.swap(FIRST, FIRST_BACK), "idemp_c443_comp1_again_key")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual(self.flows()["item_flow"], ("Item", 1))

    def test_the_undo_writes_the_old_one_back(self) -> None:
        art = self.swap()
        self.assertEqual(self.run_artifact(art, "idemp_c443_undo_fwd_key")["status"], "applied")
        out = self.run_artifact(art, "idemp_c443_undo_key", operation="rollback")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual(self.active(), ["customer_flow"])
        self.assert_one_active_at_every_commit()

    def test_after_an_interrupted_run_a_person_settles_it_and_the_next_run_applies(self) -> None:
        real = _FieldDeploymentAdapter._commit_durable
        count = []

        def dies_after_the_first_commit(dep):
            real(dep)
            if dep._displaced is None and dep.apply_called and not count:
                count.append(1)
                raise _Death()

        TestCrashRollbackAndASecondApply.die(self, mock.patch.object(_FieldDeploymentAdapter, "_commit_durable",
                                                                     dies_after_the_first_commit))
        self.assertEqual(self.flows()["loose_flow"], ("Customer", 0), "left by the run, not in the record")
        self.settle_and_run_again("crash")

    def settle_and_run_again(self, tag: str) -> None:
        """The site is held and the engine has `loose_flow` saved switched off, not in the record: the next run is refused
        until a person settles it (adapter README), then it applies."""
        TestTheNameOnEveryType.settled(self)
        out = self.run_artifact(self.swap(), f"idemp_c443_{tag}_again_key")
        self.assertEqual((out["status"], out["error"]["details"].get("reasonCode")), ("rejected", PROTECTED), out)
        self.assertEqual(self.active(), ["customer_flow"])
        db = self.eng.current_site_db()
        del db.rows["tabWorkflow"]["loose_flow"]
        held = [r for r in db.rows["tabChange Engine Audit"].values()
                if str(r.get("deployment_id")).startswith("dep_wf")
                and r.get("status") in ("PREPARED", "RECOVERY_REQUIRED")]
        self.assertEqual(len(held), 1, held)
        held[0]["status"] = "FAILED_CLEAN"
        out = self.run_artifact(self.swap(), f"idemp_c443_{tag}_settled_key")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual(self.active(), ["loose_flow"])


class TestTheReadersProbe(_Flows):
    """M1 of the first read: the record holds no workflow on Customer (only one on Item); a workflow made by hand is the
    one on for Customer. A change that brings a workflow on Customer is refused, also when it would stop at its second
    step, and the hand-made one stays on."""

    STEPS = [up(1, FLOW), {**LOC, "seq": 2}]
    BACK = [{**LOC_OFF, "seq": 1}, off(2, FLOW)]

    def setUp(self) -> None:
        super().setUp()
        self.applies([up(1, {**FLOW, "id": "item_flow", "entity": "item"})], "idemp_c437_item_flow_key")
        import copy as _copy
        rows = self.eng.current_site_db().rows["tabWorkflow"]
        rows["hand_made"] = {**_copy.deepcopy(rows["item_flow"]), "name": "hand_made", "workflow_name": "hand_made",
                             "document_type": "Customer", "is_active": 1}

    def active(self) -> list[str]:
        return sorted(k for k, (dt, on) in self.flows().items() if dt == "Customer" and on in (1, True))

    def probe(self, key: str) -> dict:
        self.adapter.fault("execute", step_seq=2)
        art = artifact(self.STEPS, base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact(self.BACK, kind="inverse", base=revision(self.revision + 1), target=self.revision))
        return self.run_artifact(art, key)

    def test_with_the_checks_taken_out_this_check_notices(self) -> None:
        """Control: with the plan check and the engine checks taken out, the check of the next test notices."""
        with mock.patch.object(ChangeEngineAdapter, "_unheld_flow_on", lambda *_a: False), \
                mock.patch.object(FrappeRuntimeBackend, "execute_step", _without_held(FrappeRuntimeBackend.execute_step)):
            self.probe("idemp_c437_probe_control_key")
        self.assertNotEqual(self.active(), ["hand_made"], "the control must be noticed")

    def test_after_it_is_refused_and_the_hand_made_one_stays_on(self) -> None:
        self.assertEqual(self.blocked_with(self.STEPS, self.BACK), [(1, PROTECTED)])
        out = self.probe("idemp_c437_probe_after_key")
        self.assertNotEqual(out["status"], "applied", out)
        self.assertEqual(out["site"]["state"], "ready", out)
        self.assertEqual(self.active(), ["hand_made"])
        self.assertNotIn("customer_flow", self.flows(), "nothing written")


def _without_held(real):
    """A control: the backend is not given the ids the record holds."""
    def run(backend, tenant, step, **kw):
        kw.pop("held_flows", None)
        return real(backend, tenant, step, **kw)
    return run


class TestTheOutcomeOfASwitchThatDidNotGoThrough(_Swap):
    """L3 of the first read: the outcome says the previous one is still on only when a read after the failed switch shows
    it, and names the new definition left saved switched off."""

    def held_outcome(self, get_values=None, saved: bool = True, patch=None) -> dict:
        stored = []
        real_persist = FrappeDeploymentAdapter.persist_final_outcome_and_audit

        def keep(dep, dep_id, record):
            stored.append(record.get("outcome") or {})
            return real_persist(dep, dep_id, record)

        import contextlib
        with mock.patch.object(SimulatedFrappeDB, "get_values", get_values or SimulatedFrappeDB.get_values), \
                patch or contextlib.nullcontext(), \
                mock.patch.object(FrappeDeploymentAdapter, "persist_final_outcome_and_audit", keep):
            out = self.run_artifact(self.swap(), f"idemp_c437_l3_{len(self.seen)}_key")
        self.assertEqual(out["site"]["state"], "recovery_required", out)
        held = [o for o in stored if o.get("workflow_name") == "loose_flow" and o.get("status") != "APPLIED"]
        self.assertEqual(len(held), 1, stored)
        self.assertEqual(held[0].get("unswitched_workflow"), "loose_flow" if saved else None)
        self.assertNotIn("deactivated", held[0]["reason"])
        return held[0]

    def test_a_save_that_failed_names_nothing_and_says_the_previous_one_is_still_on(self) -> None:
        from change_engine.adapter.simulated_frappe import SimulatedDocument
        real = SimulatedDocument.insert

        def refuses_the_new_one(doc, ignore_permissions=False):
            if doc.as_dict().get("doctype") == "Workflow" and doc.as_dict().get("workflow_name") == "loose_flow":
                raise RuntimeError("the engine refused the definition")
            return real(doc, ignore_permissions)

        outcome = self.held_outcome(saved=False, patch=mock.patch.object(SimulatedDocument, "insert", refuses_the_new_one))
        self.assertIn("the previous one is still on", outcome["reason"])
        self.assertNotIn("stored", outcome["reason"])
        self.assertEqual(self.active(), ["customer_flow"])
        self.assertNotIn("loose_flow", self.flows())

    def test_a_switch_that_failed_before_any_write_says_the_previous_one_is_still_on(self) -> None:
        real = SimulatedFrappeDB.get_values

        def fails_at_the_switch(db, doctype, filters, fieldname, for_update=False):
            if doctype == "Workflow" and for_update:
                raise RuntimeError("lost the connection")
            return real(db, doctype, filters, fieldname, for_update)

        outcome = self.held_outcome(fails_at_the_switch)
        self.assertIn("the previous one is still on", outcome["reason"])
        self.assertTrue(outcome["previous_still_on"])
        self.assertEqual(self.active(), ["customer_flow"])

    def test_it_never_says_so_when_the_read_does_not_show_it(self) -> None:
        """The simulated engine has no transactions: the switch it wrote stays, so the read shows the new one on and
        the outcome does not claim the previous one is on."""
        real = SimulatedFrappeDB.get_values

        def wrong_after_the_flip(db, doctype, filters, fieldname, for_update=False):
            rows = real(db, doctype, filters, fieldname, for_update)
            if doctype == "Workflow" and for_update and "loose_flow" in [str(r[0]) for r in rows or []]:
                return []
            return rows

        outcome = self.held_outcome(wrong_after_the_flip)
        for claim in ("still on", "did not go on", "switched off"):
            self.assertNotIn(claim, outcome["reason"])
        self.assertIn("could not be confirmed", outcome["reason"])
        self.assertFalse(outcome["previous_still_on"])

if __name__ == "__main__":
    unittest.main()
