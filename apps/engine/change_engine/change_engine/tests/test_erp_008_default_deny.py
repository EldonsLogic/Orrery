"""ERP-008 slice S4: built-in and automatic engine roles hold nothing outside the reviewed list (ADR-0039 items 1, 9, 15
and 24; ADR-0191, amending ADR-0051 item 3). Offline; synthetic data.

Offline the engine side shows the stored rules in force (a type's custom rules when it has any, else its standard ones),
not a real denial by the engine; the bench file `test_erp_008_default_deny_real_bench.py` shows the denial. Each denied
case stands beside an allowed control.

Run from apps/engine/change_engine:
    PYTHONPATH=. python3 -m pytest change_engine/tests/test_erp_008_default_deny.py -q
"""
from __future__ import annotations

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

    def test_a_failed_role_disable_clears_the_types_its_clean_up_wrote(self) -> None:
        self.upsert(role("owner", [grant("customer", "read")]))
        seed(self.rows, "DocPerm", (("Kanban Board", "Desk User", 0, {"read": 1}),))  # in no plan of the role
        calls: list[str] = []
        with mock.patch.object(self.engine, "clear_cache", create=True,
                               side_effect=lambda user=None, doctype=None: calls.append(doctype)), \
                mock.patch.object(FrappeRuntimeBackend, "_verify_rules", side_effect=RuntimeError("read-back")), \
                self.assertRaises(Exception):
            self.run_step(step("role.disable", "owner"))
        self.assertIn("Kanban Board", calls)
        self.assertIn("Customer", calls)  # control: the plan's own type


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


if __name__ == "__main__":
    unittest.main()
