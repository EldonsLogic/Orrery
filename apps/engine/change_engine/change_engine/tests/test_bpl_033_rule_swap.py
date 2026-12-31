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
        reads = []

        def wrong_after_the_flip(db, doctype, filters, fieldname, for_update=False):
            rows = real(db, doctype, filters, fieldname, for_update)
            if doctype == "Workflow" and filters.get("is_active") == 1:
                reads.append(rows)
                if len(reads) == 2:
                    return []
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


if __name__ == "__main__":
    unittest.main()
