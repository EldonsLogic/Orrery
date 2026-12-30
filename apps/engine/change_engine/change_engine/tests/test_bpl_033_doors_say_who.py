"""BPL-033 slice E: the direct report doors say who and for whom, and a plan sees a held record type for a report step.

1. A direct report call with no reader roles (left out, empty or blank) is refused before any write, an update too.
2. A report made, changed or undone through a door keeps the signed-in user in its stored outcome (the audit row's
   outcome), also when it fails after its intent, is held or is given back; neither the answer nor a replay shows it.
3. The hold written before an undo names the user who started it.
4. A report the door made under the caller's own id or under the default id: a later plan refuses both alike.
5. A plan sees a held record type for a report step (upsert, disable): blocked `recovery_required`; readiness refuses
   it with nothing written, so an apply ends `failed_clean` and the site stays `ready`.
(6 and 7 left out of this slice for size.)
8. L-c of the #1128 fix-check: a closed field whose native column sits on level 1 is not refused.

Offline: the in-memory adapter and the simulated engine. Synthetic data.
"""
from __future__ import annotations

import contextlib
import json
import types
import unittest
from unittest import mock

from change_engine.adapter import FrappeBackendError
from change_engine.adapter.frappe_backend import FrappeRuntimeBackend
from change_engine.api.endpoints import FrappeDeploymentAdapter, apply_report_change, revert_configuration_change
from change_engine.guarded_apply import report_engine, rollback_engine
from change_engine.guarded_apply.report_engine import execute_report_deployment
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    role, setUpModule, tearDownModule)
from change_engine.tests.test_bpl_033_nothing_ignored import (
    LEGACY_REPORT, UndoSite, artifact, full_step, report, revision)
from change_engine.tests.test_bpl_033_older_mediums import DIRECT_ID, _Direct
from change_engine.tests.test_bpl_033_plan_hand_changed_report import APPROVALS, CHANGED, report_disable
from change_engine.tests.test_bpl_033_slice4_clean_refusal import report_upsert
from change_engine.tests.test_bpl_033_unenforced_settings import _RoleSite, field_add, role_up

ADMIN = ["System Manager"]
NAME = "receivables_aging"
MAKER, UNDOER = "maker@example.test", "undoer@example.test"


def definition(**extra) -> dict:
    return {"report_name": NAME, "ref_doctype": "Sales Invoice", "columns": [{"fieldname": "name"}], **extra}


@contextlib.contextmanager
def signed_in(user: str):
    """The engine's signed-in session, as both engines read it (each from its own import of the engine module)."""
    session = types.SimpleNamespace(session=types.SimpleNamespace(user=user))
    with mock.patch.object(report_engine, "frappe", session), mock.patch.object(rollback_engine, "frappe", session):
        yield


class _Door(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)

    def call(self, dep: str, user: str = MAKER, **extra) -> dict:
        with signed_in(user):
            return apply_report_change(doctype="Sales Invoice", deployment_id=dep, report_def=definition(**extra),
                                       adapter=self.adapter, user_roles=ADMIN, site_id="site_a")

    def revert(self, dep: str, user: str = UNDOER) -> dict:
        with signed_in(user):
            return revert_configuration_change(dep, adapter=self.adapter, caller_roles=ADMIN)

    def stored(self, dep: str) -> dict:
        return self.adapter.audit_journal[dep]["outcome"]

    def assert_untold(self, answer: dict) -> None:
        text = json.dumps(answer, default=str)
        for user in (MAKER, UNDOER, "u0@example.test", "u5@example.test"):
            self.assertNotIn(user, text, answer)


class TestItem1NoReadersIsRefused(_Door):
    def test_left_out_empty_or_blank_is_refused_before_any_write(self) -> None:
        for i, extra in enumerate(({}, {"roles": []}, {"roles": ["", "  "]})):
            with self.subTest(extra=extra):
                out = self.call(f"dep_rep_n{i}", **extra)
                self.assertEqual((out["status"], out["stage"], out["reason_code"]),
                                 ("REJECTED", "VALIDATE", "invalid_report_definition"), out)
                self.assertEqual((self.adapter.audit_journal, self.adapter.reports), ({}, {}), "something was written")
        self.assertEqual(self.call("dep_rep_n9", roles=["Accounts User"])["status"], "APPLIED", "control")

    def test_an_update_without_roles_keeps_the_readers_it_has(self) -> None:
        self.assertEqual(self.call("dep_rep_u1", roles=["Accounts User"])["status"], "APPLIED")
        before = json.dumps(self.adapter.reports[NAME], sort_keys=True, default=str)
        out = self.call("dep_rep_u2", columns=[{"fieldname": "customer"}])
        self.assertEqual(out["reason_code"], "invalid_report_definition", out)
        self.assertEqual(json.dumps(self.adapter.reports[NAME], sort_keys=True, default=str), before)
        self.assertNotIn("dep_rep_u2", self.adapter.audit_journal)


class TestItem2And3TheDoorsSayWho(_Door):
    def test_the_maker_is_stored_never_answered_nor_replayed(self) -> None:
        out = self.call("dep_rep_w1", roles=["Accounts User"])
        self.assertEqual((out["status"], self.stored("dep_rep_w1")["requested_by"]), ("APPLIED", MAKER), out)
        self.assert_untold(out)
        replay = self.call("dep_rep_w1", user=UNDOER, roles=["Accounts User"])
        self.assertEqual(replay["status"], "APPLIED", replay)
        self.assert_untold(replay)

    def test_also_when_it_fails_after_its_intent_or_is_held(self) -> None:
        def raise_(*_a, **_k):
            raise RuntimeError("engine refused the write")

        real_persist = self.adapter.persist_final_outcome_and_audit
        first = []

        def lose_the_first(dep, record):
            if not first:
                first.append(dep)
                raise RuntimeError("final record lost")
            return real_persist(dep, record)

        for dep, patch, status in (("dep_rep_f1", ("report_changed", lambda *_a: True), "FAILED_CLEAN"),
                                   ("dep_rep_f2", ("apply_report", raise_), "FAILED_CLEAN"),
                                   ("dep_rep_f3", ("persist_final_outcome_and_audit", lose_the_first),
                                    "RECOVERY_REQUIRED")):
            with self.subTest(dep=dep), mock.patch.object(self.adapter, *patch):
                out = self.call(dep, roles=["Accounts User"])
                self.assertEqual((out["status"], self.stored(dep)["requested_by"]), (status, MAKER), out)
                self.assert_untold(out)
                self.adapter.audit_journal.pop(dep)
                self.adapter.idempotency_store.clear()
                self.adapter.reports.clear()

    def test_an_intent_left_by_a_discarded_session_names_the_maker(self) -> None:
        with mock.patch.object(report_engine, "settle_apply", lambda *_a, **_k: False):
            out = self.call("dep_rep_d1", roles=["Accounts User"])
        self.assertEqual(out["disposition"], "SESSION_DISCARDED", out)
        self.assertEqual(self.adapter.audit_journal["dep_rep_d1"].get("requested_by"), MAKER)
        self.assert_untold(out)

    def test_the_undo_names_its_user_from_the_hold_on_and_keeps_the_maker(self) -> None:
        self.assertEqual(self.call("dep_rep_k1", roles=["Accounts User"])["status"], "APPLIED")
        holds = []
        real = self.adapter.persist_guarded_outcome

        def seen(dep, record):
            holds.append(json.loads(json.dumps(record["outcome"], default=str)))
            return real(dep, record)

        with mock.patch.object(self.adapter, "persist_guarded_outcome", seen):
            rb = self.revert("dep_rep_k1")
        self.assertEqual(rb["status"], "ROLLED_BACK", rb)
        self.assert_untold(rb)
        self.assertEqual((holds[0]["status"], holds[0]["revert_started_by"]), ("RECOVERY_REQUIRED", UNDOER), holds[0])
        done = self.stored("dep_rep_k1")
        self.assertEqual((done["reverted_by"], done["requested_by"]), (UNDOER, MAKER), done)
        self.assert_untold(self.call("dep_rep_k1", roles=["Accounts User"]))

    def test_a_held_undo_keeps_who_started_it_and_a_replay_tells_nobody(self) -> None:
        self.assertEqual(self.call("dep_rep_h1", roles=["Accounts User"])["status"], "APPLIED")

        def raise_(*_a, **_k):
            raise RuntimeError("cache clear failed")

        with mock.patch.object(self.adapter, "clear_doctype_cache", raise_):
            rb = self.revert("dep_rep_h1")  # the switch-off returned, then the cache clear failed: held
        self.assertEqual((rb["status"], rb["reason_code"]), ("RECOVERY_REQUIRED", "revert_failed"), rb)
        held = self.stored("dep_rep_h1")
        self.assertEqual((held["revert_started_by"], held["requested_by"]), (UNDOER, MAKER), held)
        self.assert_untold(rb)
        self.assert_untold(self.call("dep_rep_h1", roles=["Accounts User"]))

    def test_a_live_record_keeps_who_in_the_hold(self) -> None:
        """The live record (`get_deployment_record`) carries the stored outcome's keys at its top level and as text, not
        as an `outcome` dict: the hold keeps them through `_REVERT_CONTEXT_KEYS`."""
        record = {"status": "APPLIED", "outcome_json": "{}", "requested_by": MAKER}
        with signed_in(UNDOER):
            held = rollback_engine._revert_hold(record, "revert_failed", True)
            plain = rollback_engine._revert_hold(record, "revert_failed")
        self.assertEqual((held["requested_by"], held["revert_started_by"]), (MAKER, UNDOER), held)
        self.assertNotIn("revert_started_by", plain, "only a report revert names it")


def hold_role(eng, name: str = "System Manager") -> None:
    """The simulated site holds the role ``name`` (the report door reads each reader role back; fix round, M2)."""
    eng.current_site_db().rows.setdefault("tabRole", {})[name] = {"doctype": "Role", "name": name, "role_name": name,
                                                                   "disabled": 0}


class TestItem2OnTheSimulatedEngine(_Direct):
    def setUp(self) -> None:
        super().setUp()
        hold_role(self.eng)

    def test_the_audit_row_carries_the_maker(self) -> None:
        with signed_in(MAKER), self.backend._site_session(bpl027.TENANT) as (f, _):
            out = execute_report_deployment(
                db=(db := self.backend._deployment_adapter(f)), deployment_id=DIRECT_ID, site_id=bpl027.TENANT,
                doctype="Customer", refuse_unowned_report=True, user_roles=ADMIN, idempotency_key=f"idemp-{DIRECT_ID}",
                report_def={"report_name": "stock_on_hand", "ref_doctype": "Customer",
                            "columns": [{"fieldname": "name"}], "roles": ["System Manager"]})
        self.assertEqual(out["status"], "APPLIED", out)
        row = self.eng.current_site_db().rows["tabChange Engine Audit"][DIRECT_ID]
        self.assertEqual(json.loads(row["outcome_json"])["requested_by"], MAKER, row)
        self.assertNotIn(MAKER, json.dumps(out, default=str))
        self.assertIsNone(db.intent_requested_by, "a later row of the same adapter names nobody")

    def test_an_intent_left_by_a_discarded_session_names_the_maker_and_a_replay_tells_nobody(self) -> None:
        def door() -> dict:
            with signed_in(MAKER), self.backend._site_session(bpl027.TENANT) as (f, _):
                return execute_report_deployment(
                    db=self.backend._deployment_adapter(f), deployment_id=DIRECT_ID, site_id=bpl027.TENANT,
                    doctype="Customer", refuse_unowned_report=True, user_roles=ADMIN,
                    idempotency_key=f"idemp-{DIRECT_ID}",
                    report_def={"report_name": "stock_on_hand", "ref_doctype": "Customer",
                                "columns": [{"fieldname": "name"}], "roles": ["System Manager"]})
        with mock.patch.object(report_engine, "settle_apply", lambda *_a, **_k: False):
            out = door()
        self.assertEqual(out["disposition"], "SESSION_DISCARDED", out)
        row = self.eng.current_site_db().rows["tabChange Engine Audit"][DIRECT_ID]
        self.assertEqual((row["status"], json.loads(row["outcome_json"])["requested_by"]), ("PREPARED", MAKER), row)
        again = door()
        self.assertEqual(again.get("reason_code"), "idempotency_key_held", again)
        self.assertNotIn(MAKER, json.dumps([out, again], default=str))


class TestItem4OwnIdOrDefaultIdAlike(_Direct):
    def check(self, dep_id: str) -> None:
        self.direct(dep_id)
        self.assert_refused(report_upsert(1, report("customer")), "protected_subject")
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, report_disable(1))
        self.assertEqual(getattr(err.exception, "report_reason", None), "protected_subject")
        del self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]
        self.assert_refused(report_upsert(1, report("customer")), "report_changed")

    def test_the_default_id(self) -> None:
        self.check(DIRECT_ID)

    def test_the_caller_s_own_id(self) -> None:
        self.check("dep_101")


HELD_ID = "dep_ps_" + "0" * 32


class TestItem5APlanSeesAHeldType(_Direct):
    def hold(self) -> None:
        self.eng.current_site_db().rows["tabChange Engine Audit"][HELD_ID] = {
            "name": HELD_ID, "deployment_id": HELD_ID, "idempotency_key": "idemp-held", "payload_hash": "h",
            "site_id": bpl027.TENANT, "doctype": "Customer", "fieldname": "x", "base_revision_hash": "r",
            "ddl_plan_statements": "[]", "status": "RECOVERY_REQUIRED", "outcome_json": None}

    def test_upsert_and_disable_are_blocked_at_plan(self) -> None:
        self.ours()
        self.hold()
        self.assertEqual(self.plan_blocked([report_upsert(1, CHANGED)]), [(1, "recovery_required")])
        self.assertEqual(self.plan_blocked([report_disable(1)]), [(1, "recovery_required")])

    def test_a_hold_on_another_type_does_not_block(self) -> None:
        self.ours()
        with mock.patch.object(FrappeDeploymentAdapter, "is_target_in_recovery_required",
                               lambda _dep, _site, doctype: doctype != "Customer"):
            self.assertEqual(self.plan_blocked([report_upsert(1, CHANGED)]), [])
            self.assertEqual(self.plan_blocked([report_disable(1)]), [])

    def test_a_hold_after_the_plan_ends_the_apply_failed_clean_with_the_site_ready(self) -> None:
        self.ours()
        for step in (report_upsert(1, CHANGED), report_disable(1)):
            with self.subTest(kind=step["kind"]):
                art = artifact([step], base=revision(self.revision), target=self.revision + 1)
                plan = self.call("plan", {"artifact": art})
                self.assertEqual(plan["verdict"], "auto_approved", plan)
                self.hold()
                before = json.dumps(self.row(), sort_keys=True, default=str)
                with self.assertRaises(FrappeBackendError) as err:
                    self.backend.check_ready(bpl027.TENANT, art["steps"])
                self.assertEqual((err.exception.code, err.exception.side_effect_free), ("recovery_required", True))
                # the hold lands after the apply's own plan check: readiness alone sees it
                try:
                    with mock.patch.object(FrappeRuntimeBackend, "inspect_report_plan", lambda *_a: None):
                        out = self.call("apply", {"idempotencyKey": f"idemp_c351_held_{step['kind'][7:]}",
                                                  "artifact": art, "planToken": plan["planToken"],
                                                  "approvals": APPROVALS})
                finally:
                    self.eng.current_site_db().rows["tabChange Engine Audit"].pop(HELD_ID)
                self.assertEqual((out["status"], out["site"]["state"]), ("failed_clean", "ready"), out)
                self.assertEqual(json.dumps(self.row(), sort_keys=True, default=str), before)


class TestItem5AFailedHoldReadAtReadiness(_Direct):
    def test_a_failed_hold_lookup_is_engine_unavailable_with_nothing_written(self) -> None:
        self.ours()

        def broken(*_a):
            raise RuntimeError("lookup failed")

        with mock.patch.object(FrappeDeploymentAdapter, "is_target_in_recovery_required", broken), \
                self.assertRaises(FrappeBackendError) as err:
            self.backend.check_ready(bpl027.TENANT, [report_upsert(1, CHANGED)])
        self.assertEqual((err.exception.code, err.exception.side_effect_free), ("engine_unavailable", True))


class TestItem5ALegacyFixInPlaceSeesTheHold(UndoSite):
    """The trading template's `stock_on_hand` given its entity in place (slice 3) is a report step too."""

    def test_blocked_at_plan_and_failed_clean_at_apply(self) -> None:
        self.legacy_site([[full_step(3, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10)]])
        fix = full_step(1, "report.upsert", "/reports/stock_on_hand", report("customer"), 10)
        art = self.forward(fix, full_step(2, "report.upsert", "/reports/stock_on_hand", LEGACY_REPORT, 10))
        TestItem5APlanSeesAHeldType.hold(self)
        steps = self.call("plan", {"artifact": art})["steps"]
        self.assertIn((1, "recovery_required"), [(s["seq"], s.get("reasonCode")) for s in steps
                                                 if s["disposition"] == "blocked"], steps)
        with mock.patch.object(FrappeRuntimeBackend, "legacy_report_refusal", lambda *_a: None):
            out = self.run_artifact(art, "idemp_c351_legacy_held")
        self.assertEqual((out["status"], self.site_state()), ("failed_clean", "ready"), out)
        self.assertEqual(self.report_row(), ("Sales Order", 0))


class TestItem8ANativeColumnOnLevel1IsNotRefused(_RoleSite):
    def test_a_closed_field_on_a_native_level_1_column_passes_the_plan(self) -> None:
        self.site([], old=False)
        name = {"id": "customer_name", "type": "string", "labels": {"en": "name"}, "visibleToRoles": ["owner"]}
        hides = role_up(2, role("viewer", "customer", "customer_name"))
        self.assertEqual(self.blocked([field_add(1, name), hides]), [(1, "unsupported_value_type")], "level 0: refused")
        self.eng.current_site_db().rows["tabProperty Setter"]["Customer-customer_name-permlevel"] = {
            "name": "Customer-customer_name-permlevel", "doc_type": "Customer", "doctype_or_field": "DocField",
            "field_name": "customer_name", "property": "permlevel", "value": "1", "property_type": "Int"}
        self.assertEqual(int(self.eng.get_meta("Customer").get_field("customer_name").permlevel), 1)
        self.assertEqual(self.blocked([field_add(1, name), hides]), [])


if __name__ == "__main__":
    unittest.main()
