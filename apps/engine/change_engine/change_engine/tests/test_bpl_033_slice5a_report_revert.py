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
from change_engine.tests.test_bpl_033_direct_reports import report_name_store
from change_engine.guarded_apply.rollback_engine import _revert_hold, execute_rollback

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
        self.gone: set[tuple[str, str]] = set()  # (record type, name) deleted on the engine (#979 M1 and its class)
        self.custom_roles: dict[str, dict] = {}  # Custom Role name -> {"report", "roles"} (#979 M4)
        self.row_locks: list[str] = []  # slice D2: the row lock comes first (`get_value(..., for_update=True)`)
        self.db = types.SimpleNamespace(exists=self._exists, get_value=self._get_value)

    def _get_value(self, doctype, name, fieldname, for_update=False):
        if for_update:
            self.row_locks.append(name)
        return name if doctype == "Report" and fieldname == "name" and name in self.rows else None

    def _exists(self, doctype, name):
        if doctype == "Report":
            return name in self.rows
        return (doctype, name) not in self.gone

    def get_meta(self, doctype):
        """The link fields of Report and its child tables at frappe 15.131.0 (report.json, has_role.json,
        doctype_to_sync.json), plus a custom Dynamic Link pair on Report to prove that kind is read too."""
        f = lambda n, t, o, r=0: types.SimpleNamespace(fieldname=n, fieldtype=t, options=o, reqd=r)  # noqa: E731
        metas = {
            "Report": [f("ref_doctype", "Link", "DocType", 1), f("module", "Link", "Module Def"),
                       f("letter_head", "Link", "Letter Head"), f("report_name", "Data", None),
                       f("custom_link_type", "Link", "DocType"), f("custom_link", "Dynamic Link", "custom_link_type"),
                       f("roles", "Table", "Has Role"), f("doctype_to_sync", "Table", "Doctype To Sync")],
            "Has Role": [f("role", "Link", "Role")], "Doctype To Sync": [f("doc_type", "Link", "DocType")]}
        fields = metas[doctype]
        return types.SimpleNamespace(fields=fields, get_table_fields=lambda: [d for d in fields if d.fieldtype == "Table"])

    def get_all(self, doctype, filters=None, pluck=None):
        """Only the two reads of a report's Custom Role readers (custom_role.py:29-36)."""
        if doctype == "Custom Role":
            return [n for n, c in self.custom_roles.items() if c["report"] == filters["report"]]
        assert doctype == "Has Role" and filters["parenttype"] == "Custom Role" and pluck == "role"
        return [r for n in filters["parent"][1] for r in self.custom_roles[n]["roles"]]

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
        stored.setdefault("prepared_report", 0)  # a column the database fills with its default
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
        self.assertEqual(report_fingerprint(written), report_fingerprint({**self.engine.rows[NAME], "custom_role_readers": []}))
        self.assertEqual(sorted(r["role"] for r in written["roles"]), self.engine.roles(NAME))
        # #979 L2: read back from the engine, not the row that was sent (which has no times and no default column)
        self.assertEqual((written["modified"], written["prepared_report"]),
                         (self.engine.rows[NAME]["modified"], 0))

    def test_it_returns_the_custom_role_readers_with_the_row(self) -> None:
        self.engine.custom_roles["cr1"] = {"report": NAME, "roles": ["Sales User", "Auditor"]}
        self.engine.custom_roles["cr2"] = {"report": "other", "roles": ["Stock User"]}
        written = self.adapter.apply_report(NAME, self.previous)
        self.assertEqual(written["custom_role_readers"], ["Auditor", "Sales User"])

    def test_expected_writes_under_a_row_lock_when_the_row_is_the_one_checked(self) -> None:
        checked = report_fingerprint(self.adapter.get_report_state(NAME))
        self.adapter.apply_report(NAME, self.previous, expected=checked)
        self.assertEqual((self.engine.row_locks, self.engine.locked_reads), ([NAME], [NAME]))
        self.assertEqual(self.engine.roles(NAME), ["Accounts Manager", "Accounts User", "Auditor"])

    def test_expected_refuses_a_custom_role_added_since_the_check(self) -> None:
        checked = report_fingerprint(self.adapter.get_report_state(NAME))
        self.engine.custom_roles["cr1"] = {"report": NAME, "roles": ["Sales User"]}
        with self.assertRaises(ReportChangedSinceCheck):
            self.adapter.apply_report(NAME, self.previous, expected=checked)
        self.assertEqual((self.engine.saves, self.adapter.commits), (0, 0))

    def test_expected_refuses_a_row_changed_since_the_check(self) -> None:
        checked = report_fingerprint(self.adapter.get_report_state(NAME))
        self.engine.put(NAME, ["Accounts Manager"], T1 + timedelta(hours=1))
        with self.assertRaises(ReportChangedSinceCheck):
            self.adapter.apply_report(NAME, self.previous, expected=checked)
        self.assertEqual((self.engine.saves, self.adapter.commits), (0, 0))
        self.assertEqual(self.engine.roles(NAME), ["Accounts Manager"])

    def test_expected_never_inserts_a_report_that_went_away(self) -> None:
        checked = report_fingerprint(self.adapter.get_report_state(NAME))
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

    def test_the_order_of_columns_counts_and_the_order_of_readers_does_not(self) -> None:
        cols = [{"fieldname": "a", "idx": 1}, {"fieldname": "b", "idx": 2}]
        swapped = [{"fieldname": "b", "idx": 1}, {"fieldname": "a", "idx": 2}]
        self.assertNotEqual(report_fingerprint({**self.row, "columns": cols}), report_fingerprint({**self.row, "columns": swapped}))
        self.assertEqual(report_fingerprint({**self.row, "roles": list(reversed(self.row["roles"]))}),
                         report_fingerprint(self.row))

    def test_readers_content_and_state_count(self) -> None:
        for change in ({"roles": self.row["roles"][:1]}, {"json": '{"columns": [1]}'}, {"disabled": 1},
                       {"ref_doctype": "Item"}, {"module": "Selling"}, {"roles": [*self.row["roles"], {"role": "C"}]},
                       {"custom_role_readers": ["C"]}):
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
        with self.assertLogs("change_engine.guarded_apply.rollback_engine", "WARNING") as logged:
            out = execute_rollback(dep_id, caller_roles=ADMIN, db=self.adapter)
        self.adapter.apply_report = real
        self.assertEqual(logged.output, [f"WARNING:change_engine.guarded_apply.rollback_engine:revert of {dep_id} refused "
                                         f"before any write: {code} (Sales Invoice)"], "#979 L4: one fixed line, no content")
        self.assertEqual((out["status"], out.get("reason_code")), ("REJECTED", code), out)
        self.assertEqual(writes, [], "nothing was written")
        self.assertEqual(self.adapter.audit_journal[dep_id]["status"], "APPLIED", "no hold, the deployment is as it was")
        self.assertIs(self.adapter.is_target_in_recovery_required("site_a", "Sales Invoice"), False)
        if held_roles is not None:
            self.assertEqual(self.roles(), held_roles)


class TestTheRevertPutsBackOurUpdate(_InMemoryReports):
    def test_the_update_records_what_it_wrote(self) -> None:
        self.assertEqual(self.d1["written_report"], report_fingerprint({**self.adapter.reports[NAME], "custom_role_readers": []}))

    def test_the_revert_restores_the_first_version(self) -> None:
        out = execute_rollback("dep_rep_v2", caller_roles=ADMIN, db=self.adapter)
        self.assertEqual((out["status"], out["disposition"]), ("ROLLED_BACK", "PREVIOUS_REPORT_RESTORED"), out)
        self.assertEqual(self.roles(), sorted(self.V1))

    def test_two_updates_in_a_row_go_back_newest_first_and_the_older_one_first_is_refused(self) -> None:
        self.deploy("dep_rep_v3", self.V3)
        self.assert_refused_and_left("dep_rep_v2", "report_newer_deployment", self.V3)  # slice D: named first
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

    def test_a_custom_role_a_person_gave_the_report_after_our_write_is_refused(self) -> None:
        # #979 M4: a Custom Role replaces the report's own readers (report.py:124-130); the revert never writes it
        self.adapter.report_custom_roles[NAME] = ["Sales User"]
        self.assert_refused_and_left("dep_rep_v2", "report_changed", sorted(self.V2))

    def test_a_custom_role_the_report_had_when_we_wrote_is_in_the_stamp_and_does_not_refuse(self) -> None:
        # #979 M4: unchanged since our write, it is no change; the revert writes the report and leaves the Custom Role
        self.adapter.report_custom_roles[NAME] = ["Sales User"]
        d3 = self.deploy("dep_rep_v3", self.V3)
        self.assertEqual(d3["written_report"]["custom_role_readers"], ["Sales User"])
        self.assertEqual(execute_rollback("dep_rep_v3", caller_roles=ADMIN, db=self.adapter)["status"], "ROLLED_BACK")
        self.assertEqual((self.roles(), self.adapter.report_custom_roles[NAME]), (sorted(self.V2), ["Sales User"]))
        self.assertIsNone(self.adapter.get_report_state("no_such_report"))

    def test_an_older_deployment_is_refused_while_a_later_one_of_the_same_report_is_applied_even_with_the_same_content(self) -> None:
        # #979 M2: V1, V2, V3, V2 again. The report holds what the first V2 wrote, so only the later deployments refuse it.
        self.deploy("dep_rep_v3", self.V3)
        self.deploy("dep_rep_v2b", self.V2)
        self.assert_refused_and_left("dep_rep_v2", "report_newer_deployment", sorted(self.V2))
        self.assert_refused_and_left("dep_rep_v3", "report_newer_deployment", sorted(self.V2))  # slice D: named first
        for dep, roles in (("dep_rep_v2b", self.V3), ("dep_rep_v3", self.V2), ("dep_rep_v2", self.V1)):
            out = execute_rollback(dep, caller_roles=ADMIN, db=self.adapter)
            self.assertEqual((out["status"], out["disposition"]), ("ROLLED_BACK", "PREVIOUS_REPORT_RESTORED"), out)
            self.assertEqual(self.roles(), sorted(roles))

    def test_a_later_deployment_of_another_report_does_not_refuse(self) -> None:
        other = {**definition(["Accounts User"]), "report_name": "payables_aging"}
        out = execute_report_deployment(self.adapter, "dep_rep_other", "site_a", "Sales Invoice", other, user_roles=ADMIN)
        self.assertEqual(out["status"], "APPLIED", out)
        self.assertEqual(execute_rollback("dep_rep_v2", caller_roles=ADMIN, db=self.adapter)["status"], "ROLLED_BACK")

    def test_a_reader_role_of_the_old_version_that_is_gone_is_refused_with_no_hold(self) -> None:
        # #979 M1: the engine's save would refuse the reader row after the hold (document.py:1121-1134)
        self.adapter.absent_links.add(("Role", "Auditor"))
        self.assert_refused_and_left("dep_rep_v2", "report_role_missing", sorted(self.V2))
        self.adapter.absent_links.clear()
        self.assertEqual(execute_rollback("dep_rep_v2", caller_roles=ADMIN, db=self.adapter)["status"], "ROLLED_BACK")

    def previous(self) -> dict:
        """The old version the revert of dep_rep_v2 would write, as stored on its record."""
        rec = self.adapter.audit_journal["dep_rep_v2"]
        return (rec.get("baseline_snapshot") or rec["outcome"]["baseline_snapshot"])["previous_report_data"]

    def assert_link_gone_is_refused(self, field: str, value, gone: tuple) -> None:
        # #979: a link the engine checks on save (document.py:1121-1134) whose target went away since the old version
        self.previous()[field] = value
        self.adapter.absent_links.add(gone)
        self.assert_refused_and_left("dep_rep_v2", "report_link_missing", sorted(self.V2))
        self.adapter.absent_links.clear()
        self.assertEqual(execute_rollback("dep_rep_v2", caller_roles=ADMIN, db=self.adapter)["status"], "ROLLED_BACK")

    def test_a_letter_head_of_the_old_version_that_is_gone_is_refused(self) -> None:
        self.assert_link_gone_is_refused("letter_head", "Company Head", ("Letter Head", "Company Head"))

    def test_a_module_of_the_old_version_that_is_gone_is_refused(self) -> None:
        self.assert_link_gone_is_refused("module", "Change Engine", ("Module Def", "Change Engine"))

    def test_a_record_type_of_the_old_version_that_is_gone_is_refused(self) -> None:
        self.assert_link_gone_is_refused("ref_doctype", "Sales Invoice", ("DocType", "Sales Invoice"))

    def test_a_synced_record_type_of_the_old_version_that_is_gone_is_refused(self) -> None:
        self.assert_link_gone_is_refused("doctype_to_sync", [{"doc_type": "Item"}], ("DocType", "Item"))

    def test_a_failed_role_or_later_deployment_read_is_refused_before_the_hold(self) -> None:
        def broken(*_a):
            raise ConnectionError("lost")

        for method in ("missing_report_links", "later_report_deployments"):
            with self.subTest(method=method):
                setattr(self.adapter, method, broken)
                out = execute_rollback("dep_rep_v2", caller_roles=ADMIN, db=self.adapter)
                delattr(self.adapter, method)
                self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "engine_unavailable"), out)
                self.assertEqual(self.adapter.audit_journal["dep_rep_v2"]["status"], "APPLIED")
                self.assertEqual(self.roles(), sorted(self.V2))

    def test_a_person_saving_between_the_check_and_the_row_lock_keeps_their_report_and_the_deployment_applied(self) -> None:
        # #979 L1: the change lands after the check, so the hold is already committed; the locked write refuses it
        # before writing. Slice D2 (#979 M1): nothing was written, so the hold is given back and the type is not held.
        real = self.adapter.persist_guarded_outcome
        applied = dict(self.adapter.audit_journal["dep_rep_v2"]["outcome"])

        def hold_then_person_saves(dep_id, record):
            real(dep_id, record)
            if record["outcome"].get("reason_code") == "revert_in_progress":
                self.adapter.reports[NAME]["roles"].append({"role": "Sales User"})

        self.adapter.persist_guarded_outcome = hold_then_person_saves
        out = execute_rollback("dep_rep_v2", caller_roles=ADMIN, db=self.adapter)
        self.assertEqual((out["status"], out["disposition"], out["reason_code"]),
                         ("FAILED_CLEAN", "REVERT_FAILED_CLEAN", "report_changed"), out)
        self.assertEqual(self.roles(), sorted([*self.V2, "Sales User"]), "the person's report is kept")
        row = self.adapter.audit_journal["dep_rep_v2"]
        given_back = dict(row["outcome"])
        self.assertEqual(given_back.pop("failed_revert")["code"], "report_changed")  # #1127 Low 3: the one durable line
        self.assertEqual((row["status"], given_back), ("APPLIED", applied))
        self.adapter.persist_guarded_outcome = real
        again = execute_rollback("dep_rep_v2", caller_roles=ADMIN, db=self.adapter)
        self.assertEqual((again["status"], again["reason_code"]), ("REJECTED", "report_changed"), again)

    def test_the_in_memory_write_refuses_a_row_that_is_not_the_one_checked(self) -> None:
        checked = report_fingerprint(self.adapter.get_report_state(NAME))
        self.adapter.reports[NAME]["disabled"] = 1
        with self.assertRaises(ReportChangedSinceCheck):
            self.adapter.apply_report(NAME, self.d1["baseline_snapshot"]["previous_report_data"], expected=checked)
        self.assertEqual((self.roles(), self.adapter.reports[NAME]["disabled"]), (sorted(self.V2), 1))

    def test_the_hold_of_a_live_record_keeps_what_the_deployment_wrote(self) -> None:
        # #979 L2: a live record is flat (no `outcome` key), so only `_REVERT_CONTEXT_KEYS` carries the stamp into the hold
        flat = {"status": "APPLIED", "deployment_type": "report", "report_name": NAME, "written_report": {"k": 1}}
        self.assertEqual(_revert_hold(flat, "revert_failed")["written_report"], {"k": 1})

    def test_a_new_report_is_still_disabled_on_the_way_back(self) -> None:
        self.assertEqual(execute_rollback("dep_rep_v2", caller_roles=ADMIN, db=self.adapter)["status"], "ROLLED_BACK")
        out = execute_rollback("dep_rep_v1", caller_roles=ADMIN, db=self.adapter)
        self.assertEqual((out["status"], out["disposition"]), ("ROLLED_BACK", "REPORT_DISABLED"), out)
        self.assertEqual(self.adapter.reports[NAME]["disabled"], 1)


class TestLiveLookups(unittest.TestCase):
    """#979 M1 and M2: the adapter's reads on the engine's database (a fake answering the SQL the adapter sends)."""

    def adapter(self, sql=None, engine=None) -> FrappeDeploymentAdapter:
        engine = engine or FakeReportEngine()
        if sql is not None:
            engine.db.sql = sql
        adapter = live_adapter(engine)
        adapter._ensure_audit_table = lambda: None
        return adapter

    def test_missing_report_links_reads_every_link_on_the_engine_meta(self) -> None:
        engine = FakeReportEngine()
        adapter = self.adapter(engine=engine)
        row = {"ref_doctype": "Sales Invoice", "module": "Change Engine", "letter_head": "Head", "report_name": "gone?",
               "custom_link_type": "Item", "custom_link": "I-1", "roles": [{"role": "Accounts User"}],
               "doctype_to_sync": [{"doc_type": "Customer"}]}
        self.assertEqual(adapter.missing_report_links(row), [])
        engine.gone |= {("Letter Head", "Head"), ("Item", "I-1"), ("Role", "Accounts User"), ("DocType", "Customer")}
        self.assertEqual(adapter.missing_report_links(row), ["letter_head", "custom_link", "roles", "doctype_to_sync"])
        engine.gone.clear()
        for change, field in (({"ref_doctype": ""}, "ref_doctype"), ({"roles": [{"role": ""}]}, "roles"),
                              ({"roles": [{}]}, "roles"), ({"custom_link_type": None}, "custom_link"),
                              ({"module": 7}, "module")):
            with self.subTest(change=change):
                self.assertEqual(adapter.missing_report_links({**row, **change}), [field])
        self.assertEqual(adapter.missing_report_links({**row, "letter_head": "", "module": None}), [], "not mandatory")

    def test_missing_report_links_raises_on_a_failed_read(self) -> None:
        engine = FakeReportEngine()

        def broken(*_a, **_k):
            raise ConnectionError("lost")

        engine.db.exists = broken
        with self.assertRaises(ConnectionError):
            self.adapter(engine=engine).missing_report_links({"ref_doctype": "Sales Invoice"})

    def _sql(self, own, rows):
        sent = []

        def sql(query, params=()):
            answer = report_name_store(query, params)  # BPL-033: the store's report name compare
            if answer is not None:
                return answer
            sent.append((" ".join(query.split()), params))
            return own if query.lstrip().startswith("SELECT created_at") else rows

        return sql, sent

    def test_later_deployments_name_this_report_and_come_after_this_one(self) -> None:
        sql, sent = self._sql([(T0,)], [("dep_a", json.dumps({"status": "APPLIED", "report_name": NAME}), "APPLIED"),
                                        ("dep_b", json.dumps({"status": "APPLIED", "report_name": "other"}), "APPLIED")])
        self.assertEqual(self.adapter(sql).later_report_deployments("site_a", NAME, "dep_x"), ["dep_a"])
        query, params = sent[-1]  # the statuses it reads: test_bpl_033_direct_reports.TestDStatusListsOnSqlite
        self.assertNotIn("doctype", query)
        self.assertEqual(params, ("site_a", "dep_x", T0))

    def test_a_missing_time_or_an_unreadable_outcome_raises(self) -> None:
        from change_engine.guarded_apply.schema_reconciler import DurableEvidenceError

        for own, rows in (([], []), ([(None,)], []), ([(T0,)], [("dep_a", "not json", "APPLIED")]),
                          ([(T0,)], [("dep_a", None, "APPLIED")]), ([(T0,)], [("dep_a", "{}")])):
            with self.subTest(own=own, rows=rows), self.assertRaises(DurableEvidenceError):
                self.adapter(self._sql(own, rows)[0]).later_report_deployments("site_a", NAME, "dep_x")


if __name__ == "__main__":
    unittest.main()
