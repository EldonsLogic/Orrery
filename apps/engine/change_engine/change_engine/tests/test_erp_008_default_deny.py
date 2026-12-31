"""ERP-008 slice S4: built-in and automatic engine roles hold nothing outside the reviewed list (ADR-0039 items 1, 9, 15
and 24; ADR-0191, amending ADR-0051 item 3). Offline; synthetic data.

Offline the engine side shows the stored rules in force (a type's custom rules when it has any, else its standard ones),
not a real denial by the engine; the bench file `test_erp_008_default_deny_real_bench.py` shows the denial. Each denied
case stands beside an allowed control.

Run from apps/engine/change_engine:
    PYTHONPATH=. python3 -m pytest change_engine/tests/test_erp_008_default_deny.py -q
"""
from __future__ import annotations

import contextlib
import copy
import os
import unittest
from unittest import mock

from change_engine.adapter import FrappeBackendError, make_frappe_adapter
from change_engine.adapter import builtin_role_allowlist as allow
from change_engine.adapter.builtin_role_allowlist import AUTOMATIC_ROLES, Entry, entry_refusals
from change_engine.adapter import frappe_backend as backend_module
from change_engine.adapter.frappe_backend import FrappeRuntimeBackend
from change_engine.adapter.mapping import ENTITY_TO_DOCTYPE, RULE_FLAGS
from change_engine.adapter.simulated_frappe import SimulatedFrappeRuntime
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import role as built_role
from change_engine.tests.test_bpl_033_nothing_ignored import APPROVALS, artifact, full_step, revision
from change_engine.tests.test_bpl_033_unenforced_settings import _Site as _BuiltSite
from change_engine.tests.test_erp_008_sync_hardening import _TxEngine
from change_engine.tests.test_sec_022_bpl_032_roles import _Base, grant, role, step

# The engine's right columns, written out here so a test does not read them from the code under test.
FLAGS = ("select", "read", "write", "create", "delete", "submit", "cancel", "amend", "report", "export", "import", "share",
         "print", "email")
KNOWN = frozenset(FLAGS)
# What the pinned engine gives these roles, in short (measured on a bench, ADR-0191): standard rules, and some that the
# install already copied to custom rules. `ZATCA Submission` stands for the ADR-0042 records (none built yet).
SEED_STANDARD = (
    ("File", "All", 0, {"read": 1, "write": 1, "create": 1, "delete": 1}),
    ("File", "System Manager", 0, {"read": 1, "write": 1, "create": 1, "delete": 1}),
    ("ToDo", "All", 0, {"read": 1, "write": 1, "create": 1, "delete": 1}),
    ("Communication", "All", 0, {"read": 1, "delete": 1, "email": 1, "if_owner": 1}),
    ("Notification Log", "All", 0, {"read": 1, "report": 1}),
    ("Customer", "Website Manager", 0, {"select": 1}),
    ("Sales Order", "All", 0, {"read": 1}),
    ("Item", "Desk User", 0, {"select": 1, "report": 1, "export": 1, "print": 1}),
    ("Company", "Desk User", 0, {"select": 1}),
    ("Letter Head", "Desk User", 0, {"read": 1, "report": 1}),
    ("Event", "Guest", 0, {"read": 1}),
    ("ZATCA Submission", "All", 0, {"read": 1}),
    ("ZATCA Submission", "Desk User", 0, {"read": 1, "write": 1}),
)
SEED_CUSTOM = (
    ("Address", "All", 0, {"read": 1, "write": 1, "create": 1, "export": 1, "print": 1, "if_owner": 1}),
    ("Address", "Sales User", 0, {"read": 1, "write": 1}),
    ("Sales Invoice", "All", 1, {"read": 1}),
)


def seed(rows: dict, table: str, items) -> None:
    for i, (parent, role_name, level, flags) in enumerate(items):
        name = f"seed_{table[:3]}_{i}"
        rows[f"tab{table}"][name] = {"doctype": table, "name": name, "parent": parent, "role": role_name,
                                     "permlevel": level, **flags}


def in_force(rows: dict) -> dict[tuple[str, str, int], set[str]]:
    """The engine's own reading: custom rules of a type that has any, else its standard rules (read without the adapter)."""
    custom = list(rows["tabCustom DocPerm"].values())
    customised = {r["parent"] for r in custom}
    out: dict[tuple[str, str, int], set[str]] = {}
    for r in custom + [r for r in rows["tabDocPerm"].values() if r["parent"] not in customised]:
        flags = {k for k in FLAGS if int(r.get(k) or 0)}
        if flags:
            out.setdefault((r["parent"], r["role"], int(r.get("permlevel") or 0)), set()).update(flags)
    return out


def automatic(rows: dict) -> dict:
    return {k: v for k, v in in_force(rows).items() if k[1] in AUTOMATIC_ROLES}


class _Seeded(_Base):
    def setUp(self) -> None:
        super().setUp()
        self.rows = self.engine.ensure_site("ci.localhost").rows
        seed(self.rows, "DocPerm", SEED_STANDARD)
        seed(self.rows, "Custom DocPerm", SEED_CUSTOM)

    def strip(self) -> set[str]:
        return self.backend._strip_automatic_roles(self.engine)


class Deny13MappedTypes(_Seeded):
    """DENY-13: a user holding no managed role reads no mapped type through an automatic role."""

    def test_after_a_role_write_automatic_roles_hold_nothing_on_any_mapped_type(self) -> None:
        mapped = set(ENTITY_TO_DOCTYPE.values())
        self.assertTrue({k for k in automatic(self.rows) if k[0] in mapped})  # seeded: Customer, Sales Order, Item
        self.upsert(role("owner", [grant("customer", "read", "update")]))
        self.assertEqual({k for k in automatic(self.rows) if k[0] in mapped}, set())
        # allowed controls: the managed role reads Customer; a built-in role no member holds keeps its standard rule
        self.assertEqual(in_force(self.rows)[("Customer", "bp-owner", 0)], {"read", "write"})
        self.assertEqual(in_force(self.rows)[("Customer", "Sales User", 0)], {"read", "write", "create"})

    def test_level_one_read_of_all_on_sales_invoice_goes(self) -> None:
        self.upsert(role("owner", [grant("sales_invoice", "read")]))
        self.assertNotIn(("Sales Invoice", "All", 1), in_force(self.rows))
        self.assertEqual(in_force(self.rows)[("Sales Invoice", "bp-owner", 0)], {"read"})
        # the zeroed row is kept, so its level stays reserved and the type never falls back to its standard rules
        self.assertTrue(any(r["role"] == "All" and r["parent"] == "Sales Invoice" for r in self.rows["tabCustom DocPerm"].values()))


class Deny37UnmappedTypes(_Seeded):
    """DENY-37: automatic roles hold nothing on unmapped audit, system, file and ledger types; `select` counts."""

    def test_every_automatic_right_on_every_type_goes_and_other_roles_keep_theirs(self) -> None:
        self.assertTrue(automatic(self.rows))
        self.strip()
        self.assertEqual(automatic(self.rows), {})
        self.assertEqual(in_force(self.rows)[("File", "System Manager", 0)], {"read", "write", "create", "delete"})
        self.assertEqual(in_force(self.rows)[("Address", "Sales User", 0)], {"read", "write"})
        self.assertEqual(in_force(self.rows)[("Customer", "Auditor", 0)], {"read"})

    def test_select_alone_is_a_right_and_goes(self) -> None:
        self.strip()
        self.assertNotIn(("Company", "Desk User", 0), in_force(self.rows))
        self.assertNotIn(("Customer", "Website Manager", 0), in_force(self.rows))

    def test_a_second_run_writes_nothing(self) -> None:
        self.assertTrue(self.strip())
        before = {t: dict(self.rows[t]) for t in ("tabDocPerm", "tabCustom DocPerm")}
        with mock.patch.object(self.engine, "get_doc", wraps=self.engine.get_doc) as get_doc:
            self.assertEqual(self.strip(), set())
        self.assertFalse(get_doc.called)
        self.assertEqual({t: dict(self.rows[t]) for t in before}, before)

    def test_a_standard_rule_an_engine_update_adds_is_found_at_the_next_role_write(self) -> None:
        self.upsert(role("owner", [grant("customer", "read")]))
        seed(self.rows, "DocPerm", (("Kanban Board", "All", 0, {"read": 1, "write": 1}),))
        self.assertIn(("Kanban Board", "All", 0), in_force(self.rows))
        self.upsert(role("owner", [grant("customer", "read", "update")]))
        self.assertEqual(automatic(self.rows), {})

    def test_a_standard_rule_on_a_customised_type_is_not_in_force_and_needs_no_write(self) -> None:
        self.strip()
        seed(self.rows, "DocPerm", (("Address", "All", 0, {"read": 1}),))  # the engine ignores it: Address has custom rules
        self.assertEqual(self.strip(), set())

    def test_role_disable_strips_too(self) -> None:
        self.upsert(role("owner", [grant("customer", "read")]))
        seed(self.rows, "DocPerm", (("Kanban Board", "Desk User", 0, {"read": 1}),))
        self.run_step(step("role.disable", "owner"))
        self.assertEqual(automatic(self.rows), {})


class ComplianceTables(_Seeded):
    """ADR-0039 item 15, ADR-0042: no right for anybody of these roles on a compliance record; no entry can name one."""

    def test_zatca_submission_holds_nothing_for_any_automatic_role(self) -> None:
        self.strip()
        self.assertEqual({k for k in in_force(self.rows) if k[0] == "ZATCA Submission"}, set())

    def test_no_managed_role_can_be_granted_the_compliance_record(self) -> None:
        self.engine.add_doctype("ZATCA Submission", module="Regional", custom=0)  # an engine type, not the adapter's
        self.refused(lambda: self.upsert(role("r_zatca", [grant("zatca_submission", "read")])))
        self.assertNotIn("bp-r_zatca", self.roles())
        self.assertEqual({k for k in in_force(self.rows) if k[0] == "ZATCA Submission" and k[1].startswith("bp-")}, set())
        self.upsert(role("r_zatca", [grant("customer", "read")]))  # allowed control: the same role on a mapped type
        self.assertEqual(in_force(self.rows)[("Customer", "bp-r_zatca", 0)], {"read"})

    def test_no_entry_may_name_a_compliance_ledger_or_audit_type_for_any_role(self) -> None:
        for doctype in ("ZATCA Submission", "zatca  submission", "GL Entry", "Version", "Activity Log"):
            for role_name in AUTOMATIC_ROLES:
                got = entry_refusals((Entry(doctype, role_name, 0, frozenset({"read"}), "r"),), KNOWN)
                self.assertTrue(any("compliance" in g for g in got), (doctype, role_name))
        self.assertEqual(entry_refusals((Entry("Letter Head", "Desk User", 0, frozenset({"read"}), "r"),), KNOWN), [])


class Deny45ListChecks(unittest.TestCase):
    """DENY-45 (the list's structural checks): read-only unless justified, never All or Guest, only automatic roles."""

    def refused(self, entry: Entry, word: str) -> None:
        got = entry_refusals((entry,), KNOWN)
        self.assertTrue(any(word in g for g in got), got)

    def test_the_shipped_list_passes_and_is_empty(self) -> None:
        self.assertEqual(entry_refusals(allow.ALLOWLIST, KNOWN), [])
        self.assertEqual(allow.ALLOWLIST, ())

    def test_each_bad_entry_is_refused_beside_a_good_one(self) -> None:
        good = Entry("Letter Head", "Desk User", 0, frozenset({"read"}), "reason")
        self.assertEqual(entry_refusals((good,), KNOWN), [])
        self.assertEqual(entry_refusals((good._replace(rights=frozenset({"read", "write"}), justification="why"),), KNOWN), [])
        self.refused(good._replace(rights=frozenset({"read", "write"})), "justification")
        self.refused(good._replace(rights=frozenset({"export"})), "justification")
        self.refused(good._replace(role="All"), "All and Guest")
        self.refused(good._replace(role="Guest"), "All and Guest")
        self.refused(good._replace(role="Sales User"), "not a built-in or automatic role")
        self.refused(good._replace(rights=frozenset({"approve"})), "rights unknown")
        self.refused(good._replace(rights=frozenset()), "rights unknown")
        self.refused(good._replace(reason=" "), "no reason")
        self.refused(good._replace(permlevel=10), "level")
        self.assertTrue(any("twice" in g for g in entry_refusals((good, good), KNOWN)))
        self.refused(good._replace(doctype=" "), "no document type")  # fix round 1, L1
        self.refused(good._replace(doctype=None), "no document type")

    def test_a_value_that_is_not_an_entry_is_refused(self) -> None:  # fix round 1, L1
        good = Entry("Letter Head", "Desk User", 0, frozenset({"read"}), "reason")
        self.assertEqual(entry_refusals((tuple(good),), KNOWN), ["0: not an entry"])
        self.assertEqual(entry_refusals((good, "File"), KNOWN), ["1: not an entry"])


class TheListAndTheGuards(_Seeded):
    def test_an_entry_on_the_list_keeps_only_its_rights(self) -> None:
        entry = Entry("Letter Head", "Desk User", 0, frozenset({"read"}), "letter heads print on our documents")
        with mock.patch("change_engine.adapter.frappe_backend.ALLOWLIST", (entry,)):
            self.strip()
        self.assertEqual(automatic(self.rows), {("Letter Head", "Desk User", 0): {"read"}})

    def test_a_list_that_fails_its_checks_refuses_before_any_write(self) -> None:
        before = {t: dict(self.rows[t]) for t in ("tabDocPerm", "tabCustom DocPerm")}
        bad = (Entry("File", "All", 0, frozenset({"read"}), "no"),)
        with mock.patch("change_engine.adapter.frappe_backend.ALLOWLIST", bad), self.assertRaises(FrappeBackendError) as err:
            self.strip()
        self.assertEqual(err.exception.details["reasonCode"], "automatic_role_allowlist")
        self.assertEqual({t: dict(self.rows[t]) for t in before}, before)

    def test_a_write_that_does_not_hold_is_found_by_the_read_back_and_the_role_write_rolls_back(self) -> None:
        # the simulator has no transaction, so the rollback is shown by its call, before any commit
        with mock.patch.object(FrappeRuntimeBackend, "_copy_standard_rules"), \
                mock.patch.object(self.engine.db, "rollback") as rollback, \
                mock.patch.object(self.engine.db, "commit") as commit:  # the copy silently does nothing
            with self.assertRaises(FrappeBackendError) as err:
                self.upsert(role("owner", [grant("customer", "read")]))
        self.assertEqual(err.exception.details["reasonCode"], "automatic_role_readback")
        self.assertTrue(rollback.called)
        self.assertFalse(commit.called)

    def test_any_failure_inside_the_clean_up_rolls_back(self) -> None:  # fix round 1, L5
        real = FrappeRuntimeBackend._copy_standard_rules

        def copy_rules(f, doctype):
            if doctype == "ToDo":  # a later copy fails after earlier ones were written
                raise RuntimeError("copy")
            return real(f, doctype)
        with mock.patch.object(FrappeRuntimeBackend, "_copy_standard_rules", side_effect=copy_rules), \
                mock.patch.object(self.engine.db, "rollback") as rollback, self.assertRaises(RuntimeError):
            self.strip()
        self.assertTrue(rollback.called)

    def test_an_unknown_rule_column_refuses(self) -> None:
        known = sorted({*FLAGS, "name", "parent", "role", "permlevel", "if_owner"})
        with mock.patch.object(self.engine.db, "get_table_columns", create=True, return_value=[*known, "approve"]), \
                self.assertRaises(FrappeBackendError) as err:
            self.strip()
        self.assertEqual(err.exception.details["reasonCode"], "automatic_role_readback")
        with mock.patch.object(self.engine.db, "get_table_columns", create=True, return_value=known):
            self.strip()  # allowed control: known columns only
        self.assertEqual(automatic(self.rows), {})


class S2ReadBackOnTheRealColumns(_Base):
    """The pinned engine has no `set_user_permissions` column (a read of it fails, 1054). Since S2's fix round 1 no flag
    without a column can be planned (`RULE_FLAGS` is exactly the engine's right columns) and the simulator refuses an
    unknown column; here a role write reads back on an engine that fails on any other column, and the clean-up's flags
    are the same names."""

    def engine_columns(self):
        real = self.engine.get_all
        columns = sorted({*FLAGS, "name", "parent", "role", "permlevel", "if_owner"})

        def get_all(doctype, fields=None, filters=None, **kw):
            if doctype == "Custom DocPerm" and fields and set(fields) - set(columns):
                raise RuntimeError("(1054, \"Unknown column 'set_user_permissions'\")")
            return real(doctype, fields=fields, filters=filters, **kw)
        return (mock.patch.object(self.engine, "get_all", side_effect=get_all),
                mock.patch.object(self.engine.db, "get_table_columns", create=True, return_value=columns))

    def test_a_role_write_reads_back_without_the_missing_column(self) -> None:
        a, b = self.engine_columns()
        with a, b:
            self.upsert(role("owner", [grant("customer", "read", "update")]))
        self.assertEqual(self.granted("bp-owner", "Customer"), {"read", "write"})

    def test_the_role_write_and_the_clean_up_use_exactly_the_engine_right_columns(self) -> None:
        self.assertEqual(set(RULE_FLAGS), KNOWN)
        self.assertEqual(set(backend_module.AUTOMATIC_FLAGS), KNOWN)
        self.assertLessEqual(KNOWN, backend_module._RULE_COLUMNS)
        self.assertNotIn("set_user_permissions", backend_module._RULE_COLUMNS)


class FailedWriteClearsStrippedTypes(_Seeded):
    """A role write that fails after the clean-up began clears the cached rules of the types the clean-up wrote, also
    those no plan touches, and also the type whose write was under way when it failed."""

    def cleared(self, **patches):
        calls: list[str] = []
        clear = mock.patch.object(self.engine, "clear_cache", create=True,
                                  side_effect=lambda user=None, doctype=None: calls.append(doctype))
        with clear, mock.patch.multiple(FrappeRuntimeBackend, **patches), self.assertRaises(Exception):
            self.upsert(role("owner", [grant("customer", "read")]))
        return set(calls)

    def test_a_failure_after_the_clean_up_clears_its_types(self) -> None:
        calls = self.cleared(_verify_rules=mock.Mock(side_effect=RuntimeError("read-back")))
        self.assertLessEqual({"File", "ToDo", "Address", "Sales Invoice"}, calls)
        self.assertIn("Customer", calls)  # control: the plan's own type, as S2 clears it

    def test_a_failure_part_way_through_the_clean_up_clears_the_type_under_way(self) -> None:
        real = FrappeRuntimeBackend._copy_standard_rules

        def copy(f, doctype):  # the role write's own copy works; the clean-up's first copy fails
            if doctype == "Communication":
                raise RuntimeError("copy")
            return real(f, doctype)
        calls = self.cleared(_copy_standard_rules=mock.Mock(side_effect=copy))
        self.assertIn("Communication", calls)  # the first standard-only type: its copy had begun
        self.assertIn("Customer", calls)

    def test_a_failed_clean_up_after_a_role_disable_clears_the_types_it_began(self) -> None:
        # fix round 1 (M1): the disable commits first; its clean-up fails part way and the disable still stands
        self.upsert(role("owner", [grant("customer", "read")]))
        seed(self.rows, "DocPerm", (("Kanban Board", "Desk User", 0, {"read": 1}),))  # in no plan of the role
        real = FrappeRuntimeBackend._copy_standard_rules

        def copy(f, doctype):
            if doctype == "Kanban Board":
                raise RuntimeError("copy")
            return real(f, doctype)
        calls: list[str] = []
        with mock.patch.object(self.engine, "clear_cache", create=True,
                               side_effect=lambda user=None, doctype=None: calls.append(doctype)), \
                mock.patch.object(FrappeRuntimeBackend, "_copy_standard_rules", side_effect=copy), \
                self.assertLogs("change_engine.adapter.frappe_backend", "ERROR"):
            self.run_step(step("role.disable", "owner"))
        self.assertIn("Kanban Board", calls)
        self.assertIn("Customer", calls)  # control: the role's own type
        self.assertEqual(int(self.roles()["bp-owner"]["disabled"]), 1)


LOGGER = "change_engine.adapter.frappe_backend"
# Fix round 1 (M1 of the RULES 42 read): three ways the clean-up can fail (shown offline by the reviewer).
FAULTS = ("copy", "column", "read")


class _Tx(_Base):
    """S2's simulated engine with a transaction (a rollback puts back the last commit). What a call leaves is read after
    a rollback, so only committed rows count."""

    def setUp(self) -> None:
        super().setUp()
        self.engine = _TxEngine("ci.localhost")
        rows = self.engine.current_site_db().rows
        seed(rows, "DocPerm", SEED_STANDARD)
        seed(rows, "Custom DocPerm", SEED_CUSTOM)
        self.engine.db.commit()

    def committed(self) -> dict:
        self.engine.db.rollback()
        return self.engine.current_site_db().rows

    def snapshot(self) -> dict:
        rows = self.committed()
        return {t: copy.deepcopy(rows.get(t, {})) for t in ("tabRole", "tabCustom DocPerm", "tabProperty Setter")}

    def engine_update(self, doctype: str = "Kanban Board") -> None:
        """A standard rule an engine update adds on a type no role write touches: the next clean-up has work to do."""
        name = f"update_{doctype}"
        self.engine.current_site_db().rows["tabDocPerm"][name] = {"doctype": "DocPerm", "name": name, "parent": doctype,
                                                                  "role": "All", "permlevel": 0, "read": 1}
        self.engine.db.commit()

    @contextlib.contextmanager
    def failing_clean_up(self, fault: str, updated: str = "Kanban Board"):
        if fault == "copy":  # (a) the copy of that type's standard rules fails
            real = FrappeRuntimeBackend._copy_standard_rules

            def copy_rules(f, doctype):
                if doctype == updated:
                    raise RuntimeError("copy")
                return real(f, doctype)
            patch = mock.patch.object(FrappeRuntimeBackend, "_copy_standard_rules", side_effect=copy_rules)
        elif fault == "column":  # (b) the engine reports one rule column more
            known = sorted({*FLAGS, "name", "parent", "role", "permlevel", "if_owner"})
            patch = mock.patch.object(self.engine.db, "get_table_columns", create=True, return_value=[*known, "approve"])
        else:  # (c) a read of the automatic roles' rules fails
            real_all = self.engine.get_all

            def get_all(doctype, fields=None, filters=None, **kw):
                if doctype in ("DocPerm", "Custom DocPerm") and (filters or {}).get("role") in AUTOMATIC_ROLES:
                    raise RuntimeError("read")
                return real_all(doctype, fields=fields, filters=filters, **kw)
            patch = mock.patch.object(self.engine, "get_all", side_effect=get_all)
        with patch:
            yield


class RevokeStandsWhenTheCleanUpFails(_Tx):
    """M1: a role disable, and a role write that only takes rights away, commit before the clean-up, which runs in a
    transaction of its own. A failing clean-up is rolled back and logged; the revoke stands and the call returns. The
    automatic roles then keep only what they held before (the rule the engine update added here)."""

    def setUp(self) -> None:
        super().setUp()
        self.upsert(role("clerk", [grant("customer", "read", "update"), grant("item", "read")]))
        self.engine_update()

    def revoke(self, fault: str, change, doctype: str = "Kanban Board") -> None:
        with self.failing_clean_up(fault, doctype), self.assertLogs(LOGGER, "ERROR") as logs:
            change()
        self.assertIn("automatic_role_cleanup_failed", logs.output[0])
        self.assertIn("ci.localhost", logs.output[0], "the line names the site")
        self.assertEqual(automatic(self.committed()), {(doctype, "All", 0): {"read"}}, "the clean-up rolled back")

    def each_fault(self, change, check) -> None:
        for fault in FAULTS:
            with self.subTest(fault=fault):
                self.setUp()
                self.revoke(fault, change)
                check()

    def test_a_role_disable_stands(self) -> None:
        def check():
            self.assertEqual(int(self.roles()["bp-clerk"]["disabled"]), 1)
            self.assertEqual({k for row in self.rules("bp-clerk").values() for k, v in row.items() if v}, set())
        self.each_fault(lambda: self.run_step(step("role.disable", "clerk")), check)

    def test_a_removed_flag_stands(self) -> None:
        self.each_fault(lambda: self.upsert(role("clerk", [grant("customer", "read"), grant("item", "read")])),
                        lambda: self.assertEqual((self.granted("bp-clerk", "Customer"), self.granted("bp-clerk", "Item")),
                                                 ({"read"}, {"read"})))

    def test_a_removed_entity_stands(self) -> None:
        self.each_fault(lambda: self.upsert(role("clerk", [grant("customer", "read", "update")])),
                        lambda: self.assertEqual((self.granted("bp-clerk", "Customer"), self.granted("bp-clerk", "Item")),
                                                 ({"read", "write"}, set())))

    def test_allowed_control_the_clean_up_runs_after_the_revoke(self) -> None:
        self.run_step(step("role.disable", "clerk"))
        self.assertEqual(automatic(self.committed()), {})
        self.assertEqual(int(self.roles()["bp-clerk"]["disabled"]), 1)

    def test_a_hidden_field_stands_and_the_other_reader_keeps_it(self) -> None:
        def build():
            self.add_entity("widget", "cost", "note")
            self.upsert(role("reader", [grant("widget", "read")]))
            self.upsert(role("hider", [grant("widget", "read")]))
            self.engine_update("Kanban Column")  # after those writes cleaned the site

        def check():
            self.assertEqual(self.level("Widget", "custom_cost"), 1)
            self.assertEqual(self.granted("bp-hider", "Widget", 1), set())
            self.assertEqual(self.granted("bp-reader", "Widget", 1), {"read"})
            self.assertEqual(self.granted("bp-hider", "Widget"), {"read"})
        for fault in FAULTS:
            with self.subTest(fault=fault):
                self.setUp()
                build()
                self.revoke(fault, lambda: self.upsert(role("hider", [grant("widget", "read", hidden=("cost",))])),
                            "Kanban Column")
                check()

    def test_disabling_with_a_missing_embedded_child_cleans_without_an_error(self) -> None:
        # the clean-up's layout plan runs as a revoke (`revoking`): a type it cannot judge reserves every level
        self.add_entity("widget", "cost", "note")
        self.upsert(role("reader", [grant("widget", "read")]))
        self.upsert(role("hider", [grant("widget", "read", hidden=("cost",))]))
        self.engine.add_field("Widget", "ghost_lines", fieldtype="Table", options="Ghost Line")
        self.engine.db.commit()
        with self.assertNoLogs(LOGGER, "ERROR"):
            self.run_step(step("role.disable", "hider"))
        self.assertEqual(automatic(self.committed()), {})
        self.assertEqual(int(self.roles()["bp-hider"]["disabled"]), 1)
        self.assertEqual(self.level("Widget", "custom_cost"), 0, "laid out as the one-transaction disable did")

    def test_a_failed_type_clear_after_the_disable_tries_every_type_and_raises(self) -> None:
        committed = []
        keep = self.engine.db.commit
        self.engine.db.commit = lambda: (committed.append(1), keep())

        def clear(user=None, doctype=None):
            self.engine.log.append(("clear", doctype))
            if committed and doctype == "Customer":  # the cache is down from the revoke's commit on
                raise RuntimeError("cache down")
        self.engine.log.clear()
        with mock.patch.object(self.engine, "clear_cache", side_effect=clear), self.assertRaises(Exception):
            self.run_step(step("role.disable", "clerk"))
        self.engine.db.commit = keep
        after = self.engine.log[self.engine.log.index("commit"):]  # from the revoke's commit on
        self.assertIn(("clear", "Item"), after, "the other type is cleared although Customer's clear fails")
        self.committed()
        self.assertEqual(int(self.roles()["bp-clerk"]["disabled"]), 1, "the revoke stood")

    def test_allowed_control_a_narrowing_write_cleans_too(self) -> None:
        self.upsert(role("clerk", [grant("customer", "read"), grant("item", "read")]))
        self.assertEqual(automatic(self.committed()), {})
        self.assertEqual(self.granted("bp-clerk", "Customer"), {"read"})

    def test_a_failure_after_the_clean_up_wrote_leaves_nothing_open(self) -> None:
        real = FrappeRuntimeBackend._verify_rules
        calls = []

        def verify(f, name, plans):
            calls.append(name)
            if len(calls) == 2:  # the clean-up's read-back; the revoke's own passed
                raise RuntimeError("read-back")
            return real(f, name, plans)
        with mock.patch.object(FrappeRuntimeBackend, "_verify_rules", side_effect=verify), \
                self.assertLogs(LOGGER, "ERROR"):
            self.run_step(step("role.disable", "clerk"))
        self.assertEqual(self.engine.current_site_db().rows, self.engine._kept, "rolled back before the call returned")
        self.assertIn(("Kanban Board", "All", 0), automatic(self.committed()))
        self.assertEqual(int(self.roles()["bp-clerk"]["disabled"]), 1)

    def test_a_rollback_that_fails_after_a_failed_clean_up_raises(self) -> None:
        real = self.engine.db.rollback
        commits = []
        keep = self.engine.db.commit
        self.engine.db.commit = lambda: (commits.append(1), keep())

        def rollback():
            if commits:  # after the revoke's commit
                raise RuntimeError("database gone")
            return real()
        self.engine.db.rollback = rollback
        with self.failing_clean_up("read"), self.assertRaises(FrappeBackendError) as err:
            self.run_step(step("role.disable", "clerk"))
        self.engine.db.rollback = real
        self.assertEqual((err.exception.code, err.exception.side_effect_free), ("engine_unavailable", False))
        self.assertEqual(int(self.roles()["bp-clerk"]["disabled"]), 1, "the revoke stood all the same")

    def test_one_failed_type_clear_skips_no_other_and_is_raised(self) -> None:
        def clear(user=None, doctype=None):
            self.engine.log.append(("clear", doctype))
            if doctype == "Address":
                raise RuntimeError("cache down")
        self.engine.log.clear()
        with mock.patch.object(self.engine, "clear_cache", side_effect=clear), self.assertRaises(RuntimeError):
            self.backend._clear_doctype_caches(self.engine, {"Address", "File", "ToDo"})
        self.assertEqual(self.engine.log, [("clear", "Address"), ("clear", "File"), ("clear", "ToDo")])

    def test_the_revoke_commits_before_the_clean_up_writes(self) -> None:
        self.engine.log.clear()
        self.run_step(step("role.disable", "clerk"))
        log = self.engine.log
        self.assertEqual(log.count("commit"), 2, "the revoke's commit, then the clean-up's")
        second = len(log) - 1 - log[::-1].index("commit")
        self.assertIn(("clear", "Kanban Board"), log[second:], "the cleaned type is cleared after its commit")
        self.assertNotIn(("clear", "Kanban Board"), log[:second])


class WideningWaitsForTheCleanUp(_Tx):
    """M1, the other side: a write that gives anything (a new role, a re-enabled role, a flag, every record instead of
    own records, a field shown again, a new type, a write that takes one right and gives another) runs the clean-up in its
    own transaction and keeps nothing when the clean-up fails."""

    def setUp(self) -> None:
        super().setUp()
        self.add_entity("widget", "cost", "note")
        self.upsert(role("clerk", [grant("customer", "read", "update"), grant("item", "read")]))
        self.upsert(role("mine", [grant("customer", "read")], scope="own_records"))
        self.upsert(role("gone", [grant("customer", "read")]))
        self.run_step(step("role.disable", "gone"))
        self.upsert(role("reader", [grant("widget", "read")]))
        self.upsert(role("hider", [grant("widget", "read", hidden=("cost",))]))
        self.engine_update()

    def test_each_widening_write_refuses_and_keeps_nothing(self) -> None:
        cases = {
            "new role": role("newbie", [grant("customer", "read")]),
            "re-enable": role("gone", [grant("customer", "read")]),
            "added flag": role("clerk", [grant("customer", "read", "update", "create"), grant("item", "read")]),
            "own records to every record": role("mine", [grant("customer", "read")]),
            "field shown again": role("hider", [grant("widget", "read")]),
            "new type": role("clerk", [grant("customer", "read", "update"), grant("item", "read"),
                                       grant("sales_order", "read")]),
            "one right taken, one given": role("clerk", [grant("customer", "read", "create"), grant("item", "read")]),
            "re-enable, disabled by hand with its rules": role("clerk", [grant("customer", "read", "update"),
                                                                       grant("item", "read")]),
            "one field hidden, another shown": role("hider", [grant("widget", "read", hidden=("note",))]),
            "one of two fields shown that another role also hides": role("hider2", [grant("widget", "read",
                                                                                          hidden=("note",))]),
        }
        for case, defn in cases.items():
            for fault in FAULTS:
                with self.subTest(case=case, fault=fault):
                    self.setUp()
                    if case.startswith("re-enable, disabled by hand"):  # the engine's own screen: rules kept
                        self.engine.current_site_db().rows["tabRole"]["bp-clerk"]["disabled"] = 1
                        self.engine.db.commit()
                    if case.startswith("one of two fields"):
                        self.upsert(role("hider2", [grant("widget", "read", hidden=("cost", "note"))]))
                        self.engine_update("Kanban Column")
                    before = self.snapshot()
                    updated = "Kanban Column" if case.startswith("one of two fields") else "Kanban Board"
                    with self.failing_clean_up(fault, updated), self.assertRaises(Exception):
                        self.upsert(defn)
                    self.assertEqual(self.snapshot(), before)

    def test_a_widening_write_clears_the_cleaned_types_after_its_commit(self) -> None:  # fix round 1, L1
        self.engine.log.clear()
        self.upsert(role("newbie", [grant("customer", "read")]))
        log = self.engine.log
        self.assertEqual(log.count("commit"), 1, "one transaction")
        self.assertIn(("clear", "Kanban Board"), log[log.index("commit"):])

    def test_allowed_control_each_write_goes_through_with_a_working_clean_up(self) -> None:
        self.upsert(role("mine", [grant("customer", "read")]))
        self.upsert(role("hider", [grant("widget", "read")]))
        self.assertEqual(automatic(self.committed()), {})
        self.assertEqual(self.rules("bp-mine", "Customer")[("bp-mine", "Customer", 0)]["if_owner"], 0)
        self.assertEqual(self.level("Widget", "custom_cost"), 0)

    def test_a_type_the_role_loses_is_only_cleared_before_the_clean_up_commits(self) -> None:
        # the hider keeps customer and loses widget: widget is cleared first, its layout waits for the clean-up
        self.upsert(role("hider", [grant("widget", "read", hidden=("cost",)), grant("customer", "read")]))
        self.engine.db.commit()
        with self.failing_clean_up("read"), self.assertLogs(LOGGER, "ERROR"):
            self.upsert(role("hider", [grant("customer", "read")]))
        self.committed()
        self.assertEqual((self.granted("bp-hider", "Widget"), self.granted("bp-hider", "Customer")), (set(), {"read"}))
        self.assertEqual(self.level("Widget", "custom_cost"), 1, "the field stays off level 0")
        self.upsert(role("hider", [grant("customer", "read")]))  # allowed control: with a working clean-up
        self.assertEqual(self.level("Widget", "custom_cost"), 0)

    def test_disabling_the_only_hider_keeps_the_field_hidden_until_the_clean_up_commits(self) -> None:
        # an automatic role reads level 0 of the type: moving the field there before the clean-up would show it
        seed(self.engine.current_site_db().rows, "Custom DocPerm", (("Widget", "All", 0, {"read": 1}),))
        self.engine.db.commit()
        self.assertEqual(self.level("Widget", "custom_cost"), 1)
        with self.failing_clean_up("read"), self.assertLogs(LOGGER, "ERROR"):
            self.run_step(step("role.disable", "hider"))
        self.committed()
        self.assertEqual(int(self.roles()["bp-hider"]["disabled"]), 1)
        self.assertEqual(self.level("Widget", "custom_cost"), 1, "the field stays off level 0")
        self.assertEqual(self.granted("bp-reader", "Widget", 1), {"read"}, "the other reader keeps the field")
        self.run_step(step("role.upsert", "clerk", role("clerk", [grant("customer", "read", "update"),
                                                                   grant("item", "read")])))  # a later role write
        self.assertEqual(self.level("Widget", "custom_cost"), 1, "a later write of another role lays no type out")
        self.assertEqual(automatic(self.committed()), {})


class AppliedAtTheAdapter(_BuiltSite):
    """M1 end to end: the apply of a disable whose clean-up fails answers `applied` (the step's own change is complete),
    the site stays ready, the same key gives the same answer, and the next role write cleans the site."""

    def setUp(self) -> None:
        env = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})
        env.start()
        self.addCleanup(env.stop)
        super().setUp()
        self.site()
        rows = self.eng.current_site_db().rows
        rows.setdefault("tabDocPerm", {})
        rows.setdefault("tabCustom DocPerm", {})
        seed(rows, "DocPerm", (("Kanban Board", "All", 0, {"read": 1}),))

    def disable(self) -> dict:
        viewer = built_role("viewer", "customer")
        return artifact([full_step(1, "role.disable", "/roles/viewer", viewer, 14, impact="access")], base=revision(1),
                        target=2, inverse=artifact([full_step(1, "role.upsert", "/roles/viewer", viewer, 7, impact="access")],
                                                   kind="inverse", base=revision(2), target=1))

    def test_applied_and_cleaned_at_the_next_role_write(self) -> None:
        art = self.disable()
        refused = FrappeBackendError("postcondition_failed", {"reasonCode": "automatic_role_readback"})
        inp = {"idempotencyKey": "idemp_erp008_s4_m1_disable", "artifact": art, "approvals": APPROVALS,
               "planToken": self.call("plan", {"artifact": art})["planToken"]}
        with mock.patch.object(FrappeRuntimeBackend, "_strip_automatic_roles", side_effect=refused), \
                self.assertLogs(LOGGER, "ERROR"):
            out = self.call("apply", inp)
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        rows = self.eng.current_site_db().rows
        self.assertEqual(int(rows["tabRole"]["bp-viewer"]["disabled"]), 1)
        self.assertIn(("Kanban Board", "All", 0), automatic(rows), "not cleaned yet")
        again = self.call("apply", inp)  # a retry with the same key: the stored outcome, not a refusal
        self.assertEqual((again["status"], again["operationId"]), ("applied", out["operationId"]), again)
        clerk = built_role("clerk", "customer", scope="company")
        later = artifact([full_step(1, "role.upsert", "/roles/clerk", clerk, 7, impact="access")], base=revision(2),
                         target=3)
        self.assertEqual(self.run_artifact(later, "idemp_erp008_s4_m1_later")["status"], "applied")
        self.assertEqual(automatic(rows), {})


class Provisioning(unittest.TestCase):
    """At site readiness, on a new site and on one that already holds its state copy."""

    def setUp(self) -> None:
        env = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})
        env.start()
        self.addCleanup(env.stop)
        self.sim = SimulatedFrappeRuntime()
        self.adapter = make_frappe_adapter(frappe_factory=lambda: self.sim, auto_create_sites=True, offline_ddl_simulator=True)
        self.site = self.adapter.frappe_backend.site_resolver.resolve(bpl027.TENANT)
        self.rows = self.sim.ensure_site(self.site).rows
        self.rows.setdefault("tabDocPerm", {})
        self.rows.setdefault("tabCustom DocPerm", {})
        seed(self.rows, "DocPerm", SEED_STANDARD)
        seed(self.rows, "Custom DocPerm", SEED_CUSTOM)
        self.prov = {"idempotencyKey": "idemp_erp008_s4_prov", "blueprintId": "bp-offline", "siteClass": "sandbox",
                     "countryPack": "sa", "engineTarget": {"adapter": "frappe", "versionSet": "set-example"}}

    def test_a_new_site_is_ready_only_with_automatic_roles_stripped(self) -> None:
        out = self.adapter.call("provision_site", bpl027.ctx(), self.prov)
        self.assertTrue(out["ok"], out)
        self.assertEqual(automatic(self.rows), {})
        self.assertEqual(in_force(self.rows)[("File", "System Manager", 0)], {"read", "write", "create", "delete"})

    def test_an_existing_site_is_stripped_when_provisioning_runs_again(self) -> None:
        self.assertTrue(self.adapter.call("provision_site", bpl027.ctx(), self.prov)["ok"])
        seed(self.rows, "DocPerm", (("Kanban Board", "All", 0, {"read": 1}),))
        backend = self.adapter.frappe_backend
        backend.provision_tenant_site(bpl027.TENANT, self.prov, backend.load_site_state(bpl027.TENANT))
        self.assertEqual(automatic(self.rows), {})

    def recorded(self) -> tuple[list, contextlib.ExitStack]:
        events: list = []
        stack = contextlib.ExitStack()
        real_commit = self.sim.db.commit
        stack.enter_context(mock.patch.object(self.sim.db, "commit", side_effect=lambda: (events.append("commit"),
                                                                                         real_commit())))
        stack.enter_context(mock.patch.object(self.sim, "clear_cache", create=True,
                                              side_effect=lambda user=None, doctype=None: events.append(doctype)))
        return events, stack

    def test_each_provisioning_path_clears_the_cleaned_types_after_its_commit(self) -> None:  # fix round 1, L1
        events, stack = self.recorded()
        with stack:
            self.assertTrue(self.adapter.call("provision_site", bpl027.ctx(), self.prov)["ok"])
        self.assertIn("File", events)
        self.assertLess(events.index("commit"), events.index("File"), events)
        seed(self.rows, "DocPerm", (("Kanban Board", "All", 0, {"read": 1}),))
        backend = self.adapter.frappe_backend
        events, stack = self.recorded()
        with stack:
            backend.provision_tenant_site(bpl027.TENANT, self.prov, backend.load_site_state(bpl027.TENANT))
        self.assertIn("Kanban Board", events)
        self.assertLess(events.index("commit"), events.index("Kanban Board"), events)

    def test_an_extra_rule_column_at_provisioning_rolls_back_inside_the_clean_up(self) -> None:  # fix round 1, L5
        events: list = []
        real_strip = FrappeRuntimeBackend._strip_automatic_roles

        def strip(backend, f, written=None):
            try:
                return real_strip(backend, f, written)
            finally:
                events.append("left the clean-up")
        known = sorted({*FLAGS, "name", "parent", "role", "permlevel", "if_owner"})
        with mock.patch.object(FrappeRuntimeBackend, "_strip_automatic_roles", strip), \
                mock.patch.object(self.sim.db, "get_table_columns", create=True, return_value=[*known, "approve"]), \
                mock.patch.object(self.sim.db, "rollback", side_effect=lambda: events.append("rollback")):
            self.assertFalse(self.adapter.call("provision_site", bpl027.ctx(), self.prov)["ok"])
        self.assertEqual(events[:2], ["rollback", "left the clean-up"], events)

    def test_a_failed_copy_at_provisioning_rolls_back_inside_the_clean_up(self) -> None:  # fix round 1, L5
        events: list = []
        real_strip = FrappeRuntimeBackend._strip_automatic_roles

        def strip(backend, f, written=None):
            try:
                return real_strip(backend, f, written)
            finally:
                events.append("left the clean-up")
        with mock.patch.object(FrappeRuntimeBackend, "_strip_automatic_roles", strip), \
                mock.patch.object(FrappeRuntimeBackend, "_copy_standard_rules", side_effect=RuntimeError("copy")), \
                mock.patch.object(self.sim.db, "rollback", side_effect=lambda: events.append("rollback")):
            self.assertFalse(self.adapter.call("provision_site", bpl027.ctx(), self.prov)["ok"])
        self.assertEqual(events[:2], ["rollback", "left the clean-up"], events)


if __name__ == "__main__":
    unittest.main()
