"""BPL-033 slice 5 A: taking back a change to one of our own existing reports through the revert endpoint.

Before this slice the revert (`execute_rollback`, report branch) passed the stored old report row, `modified` included, to
`apply_report`. The engine's save keeps that `modified` as the time the row was read and refuses it as stale, because our
own forward write made the row newer (`TimestampMismatchError`): the revert was always held and blocked the record type.
Dropping the times alone is not enough: the old reader rows keep the names of rows our forward write deleted, and the
engine updates a child row by name and silently does nothing when the name is gone, so the report would lose its readers.

Here: `apply_report` drops the times and the child rows' own names before the write, returns the row as written, and with
`expected` refuses a row that is no longer the one the caller checked (read with a row lock, never inserted); the report
engine stores what it wrote (`written_report`); the revert refuses a report changed since our write (`report_changed`,
nothing written, no hold); `get_report` raises on a failed read instead of answering "no report".

Offline. The fake engine below copies the two engine rules this depends on (frappe 15.131.0, frappe/model/document.py:717
`set_user_and_timestamp` keeps the doc's own `modified` as `_original_modified`; :1014-1022 `check_if_latest` refuses when
the row in the database differs; :593-623 `update_child_table` deletes rows not named, then `db_update` updates by name,
:2370-2395, which changes nothing when the name is gone) and returns real datetimes. Synthetic data.
"""
from __future__ import annotations

import copy
import itertools
import json
import types
import unittest
from datetime import datetime, timedelta

from change_engine.api.endpoints import FrappeDeploymentAdapter
from change_engine.guarded_apply import report_engine
from change_engine.guarded_apply.report_engine import ReportChangedSinceCheck, execute_report_deployment, report_fingerprint
from change_engine.guarded_apply.rollback_engine import execute_rollback

ADMIN = ["System Manager"]
NAME = "receivables_aging"
T0 = datetime(2026, 12, 24, 10, 0, 0, 123456)
T1 = datetime(2026, 12, 24, 11, 0, 0, 654321)
_ROW_KEYS = ("name", "parent", "parenttype", "parentfield", "idx", "creation", "modified", "modified_by", "owner",
             "docstatus", "doctype")


class TimestampMismatchError(Exception):
    pass


class FakeReportEngine:
    """One engine site holding Report rows with reader rows, saved the way the engine saves them."""

    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.clock = itertools.count(1)
        self.names = itertools.count(1)
        self.saves = 0
        self.inserts = 0
        self.locked_reads: list[str] = []
        self.db = types.SimpleNamespace(exists=self._exists)

    def _exists(self, doctype, name):
        return doctype == "Report" and name in self.rows

    def put(self, name: str, roles: list[str], modified: datetime, json_text: str = '{"columns": []}') -> None:
        self.rows[name] = {"doctype": "Report", "name": name, "report_name": name, "ref_doctype": "Sales Invoice",
                           "report_type": "Report Builder", "is_standard": "No", "module": "Change Engine", "disabled": 0,
                           "add_total_row": 0, "json": json_text, "creation": T0, "modified": modified,
                           "modified_by": "Administrator", "owner": "Administrator", "idx": 0, "docstatus": 0,
                           "roles": [self._row(name, r, i, modified) for i, r in enumerate(roles, 1)]}

    def _row(self, parent, role, idx, when):
        return {"doctype": "Has Role", "name": f"hr{next(self.names)}", "parent": parent, "parenttype": "Report",
                "parentfield": "roles", "idx": idx, "role": role, "creation": when, "modified": when,
                "modified_by": "Administrator", "owner": "Administrator", "docstatus": 0}

    def get_doc(self, arg, name=None, for_update=False):
        if isinstance(arg, dict):
            return FakeReportDoc(self, copy.deepcopy(arg), new=True)
        if name not in self.rows:
            raise KeyError(name)
        if for_update:
            self.locked_reads.append(name)
        return FakeReportDoc(self, copy.deepcopy(self.rows[name]))

    def roles(self, name: str) -> list[str]:
        return sorted(r["role"] for r in self.rows[name]["roles"])


class FakeReportDoc:
    def __init__(self, engine: FakeReportEngine, data: dict, new: bool = False) -> None:
        self.__dict__["_e"], self.__dict__["_d"], self.__dict__["_new"] = engine, data, new

    def __getattr__(self, key):
        return self._d.get(key)

    def update(self, d: dict) -> None:
        for k, v in d.items():
            self._d[k] = [dict(r) for r in v] if k == "roles" else v  # a child row keeps the name it is given

    def as_dict(self) -> dict:
        return copy.deepcopy(self._d)

    def insert(self, ignore_permissions=False) -> None:
        e, d = self._e, self._d
        e.inserts += 1
        now = T1 + timedelta(seconds=next(e.clock))
        d.update(creation=now, modified=now)
        d["roles"] = [e._row(d["report_name"], r["role"], i, now) for i, r in enumerate(d.get("roles") or [], 1)]
        e.rows[d["report_name"]] = d

    def save(self, ignore_permissions=False) -> None:
        e, d = self._e, self._d
        original = d.get("modified")  # set_user_and_timestamp: the doc's own `modified` is the time it was read
        if e.rows[d["name"]]["modified"] != original:  # check_if_latest
            raise TimestampMismatchError(d["name"])
        e.saves += 1
        now = T1 + timedelta(seconds=next(e.clock))
        stored = e.rows[d["name"]]
        held = {r["name"]: r for r in stored["roles"]}
        named = {r.get("name") for r in d.get("roles") or [] if r.get("name")}
        kept = []
        for i, r in enumerate(d.get("roles") or [], 1):
            if r.get("name"):
                if r["name"] in held and r["name"] in named:  # db_update by name; a gone name changes nothing
                    kept.append({**held[r["name"]], "role": r["role"], "modified": now})
            else:
                kept.append(e._row(d["name"], r["role"], i, now))
        for k, v in d.items():
            if k not in ("roles", "creation", "modified"):
                stored[k] = v
        stored.update(roles=kept, modified=now)


def live_adapter(engine: FakeReportEngine) -> FrappeDeploymentAdapter:
    adapter = FrappeDeploymentAdapter(frappe_module=engine, in_memory=False, use_shared_state=False)
    adapter._require_guarded_write = lambda: None
    adapter.commits = 0

    def commit():
        adapter.commits += 1

    adapter._commit_durable = commit
    return adapter


def stored_baseline(engine: FakeReportEngine, name: str) -> dict:
    """The old row as the report engine keeps it in its audit row: `as_dict`, times as their text."""
    return json.loads(json.dumps(engine.get_doc("Report", name).as_dict(), default=str))


class _EngineWithOurUpdate(unittest.TestCase):
    """Our first version (three readers) was read as the baseline, then our forward write left two new reader rows."""

    def setUp(self) -> None:
        self.engine = FakeReportEngine()
        self.engine.put(NAME, ["Accounts Manager", "Accounts User", "Auditor"], T0, '{"columns": [["name", "x"]]}')
        self.previous = stored_baseline(self.engine, NAME)
        self.engine.put(NAME, ["Accounts Manager", "Accounts User"], T1, '{"columns": [["name", "x"], ["total", "x"]]}')
        self.adapter = live_adapter(self.engine)


class TestApplyReportPutsBackAnOlderRow(_EngineWithOurUpdate):
    def test_the_older_row_is_written_with_every_reader(self) -> None:
        self.adapter.apply_report(NAME, self.previous)
        self.assertEqual(self.engine.roles(NAME), ["Accounts Manager", "Accounts User", "Auditor"])
        self.assertEqual(self.engine.rows[NAME]["json"], '{"columns": [["name", "x"]]}')
        self.assertEqual(self.adapter.commits, 1)

    def test_the_callers_row_is_not_changed(self) -> None:
        kept = copy.deepcopy(self.previous)
        self.adapter.apply_report(NAME, self.previous)
        self.assertEqual(self.previous, kept)

    def test_it_returns_the_row_as_written(self) -> None:
        written = self.adapter.apply_report(NAME, self.previous)
        self.assertEqual(report_fingerprint(written), report_fingerprint(self.engine.rows[NAME]))
        self.assertEqual(sorted(r["role"] for r in written["roles"]), self.engine.roles(NAME))

    def test_expected_writes_under_a_row_lock_when_the_row_is_the_one_checked(self) -> None:
        checked = report_fingerprint(self.engine.rows[NAME])
        self.adapter.apply_report(NAME, self.previous, expected=checked)
        self.assertEqual(self.engine.locked_reads, [NAME])
        self.assertEqual(self.engine.roles(NAME), ["Accounts Manager", "Accounts User", "Auditor"])

    def test_expected_refuses_a_row_changed_since_the_check(self) -> None:
        checked = report_fingerprint(self.engine.rows[NAME])
        self.engine.put(NAME, ["Accounts Manager"], T1 + timedelta(hours=1))
        with self.assertRaises(ReportChangedSinceCheck):
            self.adapter.apply_report(NAME, self.previous, expected=checked)
        self.assertEqual((self.engine.saves, self.adapter.commits), (0, 0))
        self.assertEqual(self.engine.roles(NAME), ["Accounts Manager"])

    def test_expected_never_inserts_a_report_that_went_away(self) -> None:
        checked = report_fingerprint(self.engine.rows[NAME])
        del self.engine.rows[NAME]
        with self.assertRaises(ReportChangedSinceCheck):
            self.adapter.apply_report(NAME, self.previous, expected=checked)
        self.assertEqual((self.engine.inserts, self.adapter.commits), (0, 0))
        self.assertNotIn(NAME, self.engine.rows)


class TestReportFingerprint(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = FakeReportEngine()
        self.engine.put(NAME, ["A", "B"], T0)
        self.row = self.engine.rows[NAME]

    def test_times_names_and_row_order_do_not_count(self) -> None:
        other = copy.deepcopy(self.row)
        other.update(modified=T1, creation=T1, modified_by="someone", owner="someone", idx=3)
        other["roles"] = [{**r, "name": "x" + r["name"], "idx": 9 - r["idx"], "modified": T1} for r in reversed(other["roles"])]
        self.assertEqual(report_fingerprint(other), report_fingerprint(self.row))
        self.assertEqual(report_fingerprint(json.loads(json.dumps(other, default=str))), report_fingerprint(self.row))

    def test_readers_content_and_state_count(self) -> None:
        for change in ({"roles": self.row["roles"][:1]}, {"json": '{"columns": [1]}'}, {"disabled": 1},
                       {"ref_doctype": "Item"}, {"module": "Selling"}, {"roles": [*self.row["roles"], {"role": "C"}]}):
            with self.subTest(change=sorted(change)):
                self.assertNotEqual(report_fingerprint({**self.row, **change}), report_fingerprint(self.row))


class TestGetReportRaisesOnAFailedRead(unittest.TestCase):
    def test_a_failed_read_raises_and_is_never_no_report(self) -> None:
        engine = FakeReportEngine()

        def broken(*_a, **_k):
            raise ConnectionError("lost")

        engine.db.exists = broken
        with self.assertRaises(ConnectionError):
            live_adapter(engine).get_report(NAME)

    def test_the_backend_answers_a_failed_read_as_a_side_effect_free_engine_unavailable(self) -> None:
        from change_engine.adapter import FrappeBackendError
        from change_engine.adapter.frappe_backend import _FieldDeploymentAdapter

        engine = FakeReportEngine()
        engine.put(NAME, ["A"], T0)

        def broken(*_a, **_k):
            raise ConnectionError("lost")

        engine.get_doc = broken  # the report is there and its read fails
        with self.assertRaises(FrappeBackendError) as err:
            _FieldDeploymentAdapter(frappe_module=engine, in_memory=False, use_shared_state=False).get_report(NAME)
        self.assertEqual((err.exception.code, err.exception.side_effect_free), ("engine_unavailable", True))

    def test_a_missing_report_is_none(self) -> None:
        self.assertIsNone(live_adapter(FakeReportEngine()).get_report(NAME))

    def test_the_report_engine_does_not_swallow_a_failed_read_of_the_old_report(self) -> None:
        adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
        adapter.get_report = None  # no reader on the adapter: the report engine reads through the engine module

        def broken(*_a, **_k):
            raise ConnectionError("lost")

        real = report_engine.frappe
        report_engine.frappe = types.SimpleNamespace(db=types.SimpleNamespace(exists=lambda *a: True), get_doc=broken)
        try:
            with self.assertRaises(ConnectionError):
                execute_report_deployment(adapter, "dep_rep_read_1", "site_a", "Sales Invoice", definition(["Accounts User"]),
                                          user_roles=ADMIN)
        finally:
            report_engine.frappe = real
        self.assertEqual(adapter.audit_journal, {}, "nothing was prepared")


def definition(roles: list[str], columns: tuple[str, ...] = ("name",)) -> dict:
    return {"report_name": NAME, "ref_doctype": "Sales Invoice", "columns": [{"fieldname": c} for c in columns],
            "roles": roles}


class _InMemoryReports(unittest.TestCase):
    """The report engine and the revert on the in-memory adapter: first version D0, then our update D1."""

    V1, V2, V3 = ["Accounts Manager", "Accounts User", "Auditor"], ["Accounts Manager", "Accounts User"], ["Accounts Manager"]

    def deploy(self, dep_id: str, roles: list[str]) -> dict:
        out = execute_report_deployment(self.adapter, dep_id, "site_a", "Sales Invoice", definition(roles), user_roles=ADMIN)
        self.assertEqual(out["status"], "APPLIED", out)
        return out

    def roles(self) -> list[str]:
        return sorted(r["role"] for r in self.adapter.reports[NAME]["roles"])

    def setUp(self) -> None:
        self.adapter = FrappeDeploymentAdapter(in_memory=True, use_shared_state=False)
        self.deploy("dep_rep_v1", self.V1)
        self.d1 = self.deploy("dep_rep_v2", self.V2)

    def assert_refused_and_left(self, dep_id: str, code: str, held_roles: list[str]) -> None:
        writes = []
        real = self.adapter.apply_report
        self.adapter.apply_report = lambda *a, **k: (writes.append(a), real(*a, **k))[1]
        out = execute_rollback(dep_id, caller_roles=ADMIN, db=self.adapter)
        self.adapter.apply_report = real
        self.assertEqual((out["status"], out.get("reason_code")), ("REJECTED", code), out)
        self.assertEqual(writes, [], "nothing was written")
        self.assertEqual(self.adapter.audit_journal[dep_id]["status"], "APPLIED", "no hold, the deployment is as it was")
        self.assertIs(self.adapter.is_target_in_recovery_required("site_a", "Sales Invoice"), False)
        if held_roles is not None:
            self.assertEqual(self.roles(), held_roles)


class TestTheRevertPutsBackOurUpdate(_InMemoryReports):
    def test_the_update_records_what_it_wrote(self) -> None:
        self.assertEqual(self.d1["written_report"], report_fingerprint(self.adapter.reports[NAME]))

    def test_the_revert_restores_the_first_version(self) -> None:
        out = execute_rollback("dep_rep_v2", caller_roles=ADMIN, db=self.adapter)
        self.assertEqual((out["status"], out["disposition"]), ("ROLLED_BACK", "PREVIOUS_REPORT_RESTORED"), out)
        self.assertEqual(self.roles(), sorted(self.V1))

    def test_two_updates_in_a_row_go_back_newest_first_and_the_older_one_first_is_refused(self) -> None:
        self.deploy("dep_rep_v3", self.V3)
        self.assert_refused_and_left("dep_rep_v2", "report_changed", self.V3)
        self.assertEqual(execute_rollback("dep_rep_v3", caller_roles=ADMIN, db=self.adapter)["status"], "ROLLED_BACK")
        self.assertEqual(self.roles(), sorted(self.V2))
        self.assertEqual(execute_rollback("dep_rep_v2", caller_roles=ADMIN, db=self.adapter)["status"], "ROLLED_BACK")
        self.assertEqual(self.roles(), sorted(self.V1))

    def test_a_report_a_person_changed_after_our_write_is_refused_and_left_until_put_right(self) -> None:
        self.adapter.reports[NAME]["roles"].append({"role": "Sales User"})
        self.assert_refused_and_left("dep_rep_v2", "report_changed", sorted([*self.V2, "Sales User"]))
        self.adapter.reports[NAME]["roles"].pop()
        self.assertEqual(execute_rollback("dep_rep_v2", caller_roles=ADMIN, db=self.adapter)["status"], "ROLLED_BACK")
        self.assertEqual(self.roles(), sorted(self.V1))

    def test_a_report_that_went_away_is_refused(self) -> None:
        del self.adapter.reports[NAME]
        self.assert_refused_and_left("dep_rep_v2", "report_changed", None)
        self.assertNotIn(NAME, self.adapter.reports)

    def test_an_update_recorded_without_what_it_wrote_is_refused(self) -> None:
        self.adapter.audit_journal["dep_rep_v2"]["outcome"].pop("written_report")
        self.assert_refused_and_left("dep_rep_v2", "report_unverifiable", sorted(self.V2))

    def test_a_failed_read_of_the_report_is_engine_unavailable_never_changed(self) -> None:
        def broken(_name):
            raise ConnectionError("lost")

        self.adapter.get_report = broken
        out = execute_rollback("dep_rep_v2", caller_roles=ADMIN, db=self.adapter)
        self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "engine_unavailable"), out)
        self.assertEqual(self.adapter.audit_journal["dep_rep_v2"]["status"], "APPLIED")

    def test_the_restoring_write_carries_the_checked_row(self) -> None:
        seen = []
        real = self.adapter.apply_report
        self.adapter.apply_report = lambda name, doc, expected=None: (seen.append(expected), real(name, doc, expected=expected))[1]
        execute_rollback("dep_rep_v2", caller_roles=ADMIN, db=self.adapter)
        self.assertEqual(seen, [self.d1["written_report"]])

    def test_a_new_report_is_still_disabled_on_the_way_back(self) -> None:
        self.assertEqual(execute_rollback("dep_rep_v2", caller_roles=ADMIN, db=self.adapter)["status"], "ROLLED_BACK")
        out = execute_rollback("dep_rep_v1", caller_roles=ADMIN, db=self.adapter)
        self.assertEqual((out["status"], out["disposition"]), ("ROLLED_BACK", "REPORT_DISABLED"), out)
        self.assertEqual(self.adapter.reports[NAME]["disabled"], 1)


if __name__ == "__main__":
    unittest.main()
