"""BPL-033 slice 4, fix round 1 of #966: the review's Medium items 2 to 4, Low items 7, 8 and 10, and its surviving mutants.

A re-read before the report write that fails is no hand change (`engine_unavailable`, clean only when nothing was written);
the two `modified` values are compared as times; a refused report deployment never makes a hand report "ours"; field ids are
Blueprint ids; a refused new type clears its cache; and one test for each check the review's mutants showed untested. Not
tested here: the plan's check that inverse steps are a list of steps (`engine.py`), because the request schema refuses such
an inverse first (`invalid_request`), so that check is a second line no request reaches.
Offline, on the simulated engine and small fakes; synthetic data.
"""
from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

from change_engine.adapter import FrappeBackendError
from change_engine.adapter.frappe_backend import FrappeRuntimeBackend, _FieldDeploymentAdapter, field_subject_conflict
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    entity,
    setUpModule,
    tearDownModule,
)
from change_engine.tests.test_bpl_033_nothing_ignored import (
    WAREHOUSE,
    UndoSite,
    artifact,
    entity_add,
    full_step,
    report,
    revision,
)
from change_engine.tests.test_bpl_033_slice4_clean_refusal import VAT, hand_report, report_upsert

T0 = datetime(2026, 12, 24, 10, 0, 0, 1)


class _ReadDB:
    """The engine's `get_value` for one Report read: returns `row`, or raises it; records the call."""

    def __init__(self, row):
        self.row, self.calls = row, []

    def get_value(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        if isinstance(self.row, Exception):
            raise self.row
        return self.row


def changed(base, row):
    dep = _FieldDeploymentAdapter.__new__(_FieldDeploymentAdapter)
    db = _ReadDB(row)
    dep._frappe = SimpleNamespace(db=db)
    return dep.report_changed("stock_on_hand", base), db


class TestTheModifiedTimesAreComparedAsTimes(unittest.TestCase):
    """Review item 3 (M3): never the raw text; a time that cannot be read is a refusal, not a change anyone saw."""

    def test_the_same_time_in_another_form_is_unchanged(self) -> None:
        for base_time, read_time in (("2026-12-24 10:00:00.000001", T0),  # text against a datetime
                                     (T0, "2026-12-24 10:00:00.000001"),
                                     ("2026-12-24 10:00:00", T0.replace(microsecond=0)),  # zero microseconds
                                     ("2026-12-24 10:00:00.000000", T0.replace(microsecond=0))):
            with self.subTest(base=base_time, read=read_time):
                got, db = changed({"name": "stock_on_hand", "modified": base_time}, ("stock_on_hand", read_time))
                self.assertFalse(got)
                self.assertEqual(db.calls, [(("Report", "stock_on_hand", ["name", "modified"]), {"for_update": True})])

    def test_one_microsecond_another_name_or_a_missing_row_is_a_change(self) -> None:
        base = {"name": "stock_on_hand", "modified": "2026-12-24 10:00:00.000001"}
        self.assertTrue(changed(base, ("stock_on_hand", T0 + timedelta(microseconds=1)))[0])
        self.assertTrue(changed(base, ("Stock_On_Hand", T0))[0])
        self.assertTrue(changed(base, None)[0], "the report went away after the locked read")
        self.assertTrue(changed(None, ("stock_on_hand", T0))[0], "a report appeared after the locked read")
        self.assertFalse(changed(None, None)[0], "no report on both sides: a create")

    def test_a_time_that_cannot_be_compared_or_a_failed_read_raises(self) -> None:
        base = {"name": "stock_on_hand", "modified": "2026-12-24 10:00:00.000001"}
        for case, b, row in (("no base time", {"name": "stock_on_hand"}, ("stock_on_hand", T0)),
                             ("base not a time", {**base, "modified": "yesterday"}, ("stock_on_hand", T0)),
                             ("read not a time", base, ("stock_on_hand", "yesterday")),
                             ("read no time", base, ("stock_on_hand", None)),
                             ("with and without a zone", base, ("stock_on_hand", T0.replace(tzinfo=timezone.utc))),
                             ("deadlock", base, RuntimeError("Deadlock found when trying to get lock"))):
            with self.subTest(case=case), self.assertRaises(Exception):
                changed(b, row)


class _ReportSite(UndoSite):
    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add({**entity("customer"), "fields": [VAT]})]], old_code=False)

    def audit(self) -> list:
        rows = self.eng.current_site_db().rows.get("tabChange Engine Audit", {}).values()
        return [r for r in rows if str(r.get("deployment_id", "")).startswith("dep_rep_")]

    def apply_ours(self) -> dict:
        art = artifact([report_upsert(1, report("customer"))], base=revision(self.revision), target=self.revision + 1)
        self.assertEqual(self.run_artifact(art, "idemp_bpl033_s4f_ours")["status"], "applied")
        return self.eng.current_site_db().rows["tabReport"]["stock_on_hand"]


class TestAReReadThatFailsIsNoHandChange(_ReportSite):
    """Review item 2 (M2) and item 10 (a deadlock on the locking read): `engine_unavailable`, clean only when the step wrote
    nothing; the owner is never told of a hand change (`protected_subject`)."""

    def run_failing_reread(self, step: dict) -> FrappeBackendError:
        def report_changed(dep, name, base):
            raise RuntimeError("Deadlock found when trying to get lock")

        with mock.patch.object(_FieldDeploymentAdapter, "report_changed", report_changed), \
                self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, step)
        return err.exception

    def test_a_failed_reread_of_our_report_is_a_clean_engine_unavailable(self) -> None:
        held = dict(self.apply_ours())
        got = self.run_failing_reread(report_upsert(1, {**report("customer"), "labels": {"en": "y", "ar": "y"}}))
        self.assertEqual((got.code, got.side_effect_free), ("engine_unavailable", True))
        self.assertNotEqual(got.details, {"reasonCode": "protected_subject"})
        self.assertEqual(self.eng.current_site_db().rows["tabReport"]["stock_on_hand"], held)
        statuses = {(r["status"], json.loads(r.get("outcome_json") or "{}").get("disposition")) for r in self.audit()}
        self.assertIn(("FAILED_CLEAN", "REPORT_REREAD_FAILED"), statuses)
        self.assertNotIn("PREPARED", {s for s, _ in statuses}, "the refused write left its intent as a hold")

    def test_not_clean_when_the_step_made_the_type_first(self) -> None:
        got = self.run_failing_reread(report_upsert(1, {**report("widget"), "id": "rep_widget"}))
        self.assertEqual((got.code, got.side_effect_free), ("engine_unavailable", False))

    def test_a_time_on_the_engine_that_cannot_be_read_is_the_same_clean_refusal(self) -> None:
        row = self.apply_ours()
        row["modified"] = "not a time"
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, report_upsert(1, {**report("customer"), "labels": {"en": "y", "ar": "y"}}))
        self.assertEqual((err.exception.code, err.exception.side_effect_free), ("engine_unavailable", True))

    def test_a_session_that_cannot_be_relied_on_is_held(self) -> None:
        self.apply_ours()
        with mock.patch("change_engine.guarded_apply.report_engine.settle_apply", return_value=False):
            got = self.run_failing_reread(report_upsert(1, {**report("customer"), "labels": {"en": "y", "ar": "y"}}))
        self.assertEqual(got.code, "recovery_required")

    def test_a_step5_read_that_failed_is_never_taken_for_no_report(self) -> None:
        from change_engine.api.endpoints import FrappeDeploymentAdapter
        held = dict(self.apply_ours())
        real_exists = type(self.eng.db).exists
        def failing_report_check(db, doctype, *a, **kw):
            if doctype == "Report":
                raise RuntimeError("gone")
            return real_exists(db, doctype, *a, **kw)

        for case, exists in (("the report is there", real_exists), ("the check fails too", failing_report_check)):
            with self.subTest(case=case), \
                    mock.patch.object(FrappeDeploymentAdapter, "get_report", lambda dep, name: None), \
                    mock.patch.object(type(self.eng.db), "exists", exists), \
                    mock.patch.object(FrappeRuntimeBackend, "_read_report", staticmethod(lambda f, rep_id: None)), \
                    self.assertRaises(FrappeBackendError) as err:
                self.backend.execute_step(bpl027.TENANT, report_upsert(1, {**report("customer"),
                                                                           "labels": {"en": "y", "ar": "y"}}))
            self.assertEqual((err.exception.code, err.exception.side_effect_free), ("engine_unavailable", True))
            self.assertNotEqual(err.exception.details, {"reasonCode": "protected_subject"})
        self.assertEqual(self.eng.current_site_db().rows["tabReport"]["stock_on_hand"], held)


class TestOnlyAnAppliedDeploymentMakesAReportOurs(_ReportSite):
    """Review item 4 (M4), end to end: a refused deployment finalizes a `FAILED_CLEAN` row that names the report."""

    def test_a_hand_report_under_the_name_of_a_refused_deployment_is_not_ours(self) -> None:
        from change_engine.api.endpoints import FrappeDeploymentAdapter

        def refuse(dep, name, doc):
            raise RuntimeError("simulated engine validation error")

        with mock.patch.object(FrappeDeploymentAdapter, "apply_report", refuse), self.assertRaises(FrappeBackendError):
            self.backend.execute_step(bpl027.TENANT, report_upsert(1, report("customer")))
        named = [r for r in self.audit() if json.loads(r.get("outcome_json") or "{}").get("report_name") == "stock_on_hand"]
        self.assertEqual({r["status"] for r in named}, {"FAILED_CLEAN"}, "the case under test needs that row")
        held = hand_report(self.eng, "stock_on_hand", "Change Engine")
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, report_upsert(1, report("customer")))
        self.assertEqual(err.exception.details, {"reasonCode": "protected_subject"})
        self.assertEqual(self.eng.current_site_db().rows["tabReport"]["stock_on_hand"], held)


class TestReportOursReadsOnlyTheRightRows(unittest.TestCase):
    """The survivors in `_report_ours`: the `dep_rep_` prefix, `APPLIED`, `is_standard`, the site and the exact name."""

    ROW = {"name": "stock_on_hand", "module": "Change Engine", "is_standard": "No", "ref_doctype": "Customer"}

    def ours(self, audit_row: tuple, row: dict | None = None) -> tuple:
        sql = mock.MagicMock(return_value=[audit_row])
        f = SimpleNamespace(db=SimpleNamespace(table_exists=lambda t: True, sql=sql))
        backend = FrappeRuntimeBackend.__new__(FrappeRuntimeBackend)
        backend.site_resolver = None
        with mock.patch("change_engine.adapter.frappe_backend._read_site_ids", return_value=("site_a",)):
            return backend._report_ours(f, "tenant_a", row or self.ROW), sql

    def test_only_an_applied_report_deployment_of_this_site_naming_exactly_this_report(self) -> None:
        good = ("dep_rep_00000001", "APPLIED", json.dumps({"report_name": "stock_on_hand"}), "site_a")
        got, sql = self.ours(good)
        self.assertTrue(got, "the control case must pass")
        query, params = sql.call_args[0]
        self.assertIn("WHERE site_id IN (%s) AND doctype = %s", query)
        self.assertEqual(params, ("site_a", "Customer"))
        for case, audit_row, row in (
                ("a field deployment", ("dep_cf_1", *good[1:]), None),
                ("refused (FAILED_CLEAN)", (good[0], "FAILED_CLEAN", *good[2:]), None),
                ("another site", (*good[:3], "site_b"), None),
                ("another name", (good[0], good[1], json.dumps({"report_name": "Stock_On_Hand"}), good[3]), None),
                ("a standard report", good, {**self.ROW, "is_standard": "Yes"}),
                ("another module", good, {**self.ROW, "module": "Selling"})):
            with self.subTest(case=case):
                self.assertFalse(self.ours(audit_row, row)[0])


class _Refused:
    """A database after a refused DocType insert: the row and the table are there until the rollback takes them away; the
    table cache keeps showing the table unless read past it."""

    def __init__(self, *, rollback_clears=True, table_stays=False, fail=None):
        self.row = self.table = True
        self.rollback_clears, self.table_stays, self.fail, self.cleared = rollback_clears, table_stays, fail, []

    def rollback(self):
        if self.fail == "rollback":
            raise RuntimeError("rollback failed")
        if self.rollback_clears:
            self.row, self.table = False, self.table_stays

    def table_exists(self, doctype, cached=True):
        return True if cached else self.table

    def exists(self, doctype, name):
        return self.row


def type_refusal(db: _Refused) -> FrappeBackendError:
    def clear_cache(doctype=None):
        if db.fail == "cache":
            raise RuntimeError("cache clear failed")
        db.cleared.append(doctype)

    return FrappeRuntimeBackend._type_refusal(SimpleNamespace(db=db, clear_cache=clear_cache), "Widget")


class TestARefusedTypeIsCleanOnlyAfterItsRollback(unittest.TestCase):
    """The survivors in `_type_refusal` (the rollback, a DocType row with no table) and review item 10 (the cache)."""

    def test_clean_after_the_rollback_with_the_cache_cleared(self) -> None:
        db = _Refused()
        got = type_refusal(db)
        self.assertEqual((got.code, got.side_effect_free, db.cleared), ("engine_unavailable", True, ["Widget"]))

    def test_anything_left_or_any_failed_step_is_not_clean(self) -> None:
        for case, db in (("no rollback took it away", _Refused(rollback_clears=False)),
                         ("the table stayed", _Refused(table_stays=True)),
                         ("the rollback failed", _Refused(fail="rollback")),
                         ("the cache clear failed", _Refused(fail="cache"))):
            with self.subTest(case=case):
                self.assertFalse(type_refusal(db).side_effect_free)
        db = _Refused()
        db.rollback = lambda: setattr(db, "table", False)  # the table went, the DocType row stayed
        self.assertFalse(type_refusal(db).side_effect_free)


class TestFieldIdsAreBlueprintIds(UndoSite):
    """Review item 7 (L7): `field_subject_conflict` full-matches the parent and the field id, and an add names its field."""

    def step(self, pointer_field: str = "vat_number", parent: str = "customer", kind: str = "field.quarantine",
             defn_id: str = "vat_number") -> dict:
        return full_step(1, kind, f"/entities/{parent}/fields/{pointer_field}", {**VAT, "id": defn_id}, 15, parent=parent)

    def test_a_folded_id_is_a_conflict_and_a_blueprint_id_is_not(self) -> None:
        self.assertFalse(field_subject_conflict(self.step()))
        self.assertFalse(field_subject_conflict(self.step(kind="field.add")))
        for case, s in (("field in capitals", self.step("VAT_number")), ("trailing newline", self.step("vat_number\n")),
                        ("parent in capitals", self.step(parent="Customer")), ("a space", self.step("vat number")),
                        ("an add naming another field", self.step(kind="field.add", defn_id="cr_number"))):
            with self.subTest(case=case):
                self.assertTrue(field_subject_conflict(s))

    def test_execute_never_hides_the_folded_field(self) -> None:
        self.legacy_site([[entity_add({**entity("customer"), "fields": [VAT]})]], old_code=False)
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, self.step("VAT_number"))
        self.assertEqual(err.exception.details, {"reasonCode": "definition_conflict"})
        hidden = [r for r in self.eng.current_site_db().rows["tabProperty Setter"].values() if r.get("property") == "hidden"]
        self.assertEqual(hidden, [])


class TestEachReportCheckHoldsOnItsOwn(_ReportSite):
    """The pre-write check and the check under the locks each refuse a hand report; neither hides behind the other."""

    def test_the_pre_write_check_refuses_before_the_type_is_made(self) -> None:
        held = hand_report(self.eng, "rep_widget", "Selling")
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, report_upsert(1, {**report("widget"), "id": "rep_widget"}))
        self.assertEqual((err.exception.details, err.exception.side_effect_free), ({"reasonCode": "protected_subject"}, True))
        site = self.eng.current_site_db()
        self.assertNotIn("Widget", set(site.doctype_meta) | set(site.rows.get("tabDocType", {})))
        self.assertEqual(site.rows["tabReport"]["rep_widget"], held)

    def test_the_check_under_the_locks_refuses_a_report_made_after_the_first_check(self) -> None:
        real = FrappeRuntimeBackend._ensure_doctype_exists
        planted = {}

        def ensure(backend, f, doctype, defn):  # runs after the pre-write check, before the report engine's locks
            real(backend, f, doctype, defn)
            planted.update(hand_report(self.eng, "stock_on_hand", "Selling"))

        with mock.patch.object(FrappeRuntimeBackend, "_ensure_doctype_exists", ensure), \
                self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, report_upsert(1, report("customer")))
        self.assertEqual(err.exception.details, {"reasonCode": "protected_subject"})
        self.assertEqual(self.eng.current_site_db().rows["tabReport"]["stock_on_hand"], planted)


class TestALocationDisableActsOnItsPointer(UndoSite):
    """The survivor `subject.id` of `location.disable`: the warehouse is named by the pointer id, never another subject."""

    def test_the_pointer_names_the_warehouse(self) -> None:
        self.legacy_site([[entity_add({**entity("customer"), "fields": [VAT]})]], old_code=False)
        step = full_step(1, "location.disable", "/locations/wh_a", WAREHOUSE, 17)
        step["subject"]["id"] = "hand_made"
        self.backend.execute_step(bpl027.TENANT, step)
        name = self.eng.db.get_value("Warehouse", {"warehouse_name": "wh_a"}, "name")
        self.assertEqual(int(self.eng.db.get_value("Warehouse", name, "disabled") or 0), 1)


if __name__ == "__main__":
    unittest.main()
