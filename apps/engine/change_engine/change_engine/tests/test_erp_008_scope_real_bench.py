"""ERP-008 S1b bench proof: what the pinned engine does with record-level user permissions (ADR-0039 items 4 and 14).

Measures the engine, not the adapter: roles, rules and User Permission rows are written by hand on the real site, the
way a sync would leave them, and each case reads stored Sales Orders as a user through a single read
(`frappe.client.get`) and a list (`frappe.get_list`). Every deny has an allowed control, except the `hide_descendants`
one in test_04 (only the descendant is read, not an order of the group itself). Cases: DENY-16 (branch), DENY-17
(owner only), DENY-39 (link search and `validate_link`), strict user permissions off and on, an empty link field, a
link held only in a child row, list against single read, a warehouse tree, and whether a branch reaches a warehouse. A
test states what the engine DOES; where that differs from the design, the docstring names the design line.

This alone does not meet ADR-0039 item 14. Not measured: DENY-16 links on save, DENY-39 on Customer and Employee and
through `search_link`, any search with strict on, an empty warehouse on a line, Department, ignore flags, DENY-34,
DENY-35 and empty values. DENY-16 (a line link in the list) and DENY-39 (`validate_link`, the reference type of a
search) fail on the raw engine and need our own code around it. Sales Order has no native branch field, so this test
adds a custom Link field to Branch for the duration of the class. The adapter makes no Branch or Department record
today (`location.upsert` writes a Warehouse only). Same skip and fail-closed rules as the CE-SEC-005 live suites
(`CE_SEC_005_REAL_BENCH=1`); synthetic data only. Users, roles, rules, rows, orders, warehouses, branches, the custom
field record and the strict setting are put back after; audit rows (Deleted Document), event outbox rows of the
warehouses, possibly Contacts, and an empty `custom_erp008_branch` column stay on the throwaway site.
"""
from __future__ import annotations

import unittest

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

# Import the module, not its classes: a TestCase class bound by name here would be collected again from this module.
from change_engine.tests import test_ce_sec_005_real_bench as _sec005_bench

if frappe is not None:
    from frappe.client import get as client_get
    from frappe.client import validate_link
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    from frappe.desk.search import search_widget
    from frappe.permissions import add_permission, reset_perms

SO, SOI, BRANCH_FIELD, STRICT = "Sales Order", "Sales Order Item", "custom_erp008_branch", "apply_strict_user_permissions"
DENIED = "denied"


class TestErp008ScopeProbe(_sec005_bench.RealBenchTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        try:
            cls._fixture()
        except BaseException:
            cls.tearDownClass()  # a failed set-up leaves nothing on the shared site for the modules after this one
            raise

    @classmethod
    def _fixture(cls) -> None:
        t = cls._run_tag
        cls.strict_before = int(frappe.db.get_single_value("System Settings", STRICT) or 0)
        cls.had_custom = {dt: bool(frappe.db.exists("Custom DocPerm", {"parent": dt})) for dt in (SO, "Warehouse")}
        cls.made: dict[str, list[str]] = {"User": [], "Role": [], "Branch": [], "Warehouse": [], SO: []}
        create_custom_fields({SO: [{"fieldname": BRANCH_FIELD, "label": "ERP008 Branch", "fieldtype": "Link",
                                    "options": "Branch", "insert_after": "customer"}]}, update=True)
        cls.br = {k: cls._make("Branch", {"branch": f"ERP008 {k} {t}"}) for k in ("A", "B")}
        company = (frappe.get_all("Company", pluck="name", limit=1) or [None])[0]
        wh = lambda name, **kw: cls._make("Warehouse", {"warehouse_name": f"ERP008 {name} {t}", "company": company, **kw})
        cls.wh = {"A": wh("WA"), "B": wh("WB"), "G": wh("WG", is_group=1)}
        cls.wh["C"] = wh("WC", parent_warehouse=cls.wh["G"])  # a warehouse under the group
        cls.roles = {k: cls._make("Role", {"role_name": f"ERP008 {k} {t}", "desk_access": 0}) for k in ("read", "own")}
        add_permission(SO, cls.roles["read"], 0, "read")
        add_permission("Warehouse", cls.roles["read"], 0, "read")
        add_permission(SO, cls.roles["own"], 0, "read")
        frappe.db.set_value("Custom DocPerm", {"parent": SO, "role": cls.roles["own"]}, "if_owner", 1)
        for dt in (SO, "Warehouse"):
            frappe.clear_cache(doctype=dt)
        u = {k: cls._user(f"erp008-{k.lower()}-{t}@example.invalid", "own" if k.startswith("O") else "read")
             for k in ("A", "B", "W", "G", "H", "Z", "X", "AS", "WS", "O1", "O2")}
        cls.u = u
        for user, allow, value, extra in (
            ("A", "Branch", cls.br["A"], {}), ("B", "Branch", cls.br["B"], {}), ("W", "Warehouse", cls.wh["A"], {}),
            ("G", "Warehouse", cls.wh["G"], {}), ("H", "Warehouse", cls.wh["G"], {"hide_descendants": 1}),
            ("X", "Branch", cls.br["A"], {"apply_to_all_doctypes": 0, "applicable_for": "Delivery Note"}),
            # the row shape ADR-0039 item 4 names: limited to the role's document types
            ("AS", "Branch", cls.br["A"], {"apply_to_all_doctypes": 0, "applicable_for": SO}),
            ("WS", "Warehouse", cls.wh["A"], {"apply_to_all_doctypes": 0, "applicable_for": SO}),
        ):  # Z holds the role and no row at all
            frappe.get_doc({"doctype": "User Permission", "user": u[user], "allow": allow, "for_value": value,
                            **extra}).insert(ignore_permissions=True)
        so = cls._order
        cls.so = {
            "A": so("A", {BRANCH_FIELD: cls.br["A"]}), "B": so("B", {BRANCH_FIELD: cls.br["B"]}),
            "E": so("E", {}),  # empty branch and warehouse links
            "W1": so("W1", {"set_warehouse": cls.wh["A"]}, cls.wh["A"]),
            "W2": so("W2", {"set_warehouse": cls.wh["A"]}, cls.wh["B"]),  # the other warehouse only on a line
            "C": so("C", {"set_warehouse": cls.wh["C"]}, cls.wh["C"]),
            "AWB": so("AWB", {BRANCH_FIELD: cls.br["A"], "set_warehouse": cls.wh["B"]}, cls.wh["B"]),
            "O1": so("O1", {}, owner=u["O1"]), "O2": so("O2", {}, owner=u["O2"]),
        }
        frappe.db.commit()

    @classmethod
    def _make(cls, doctype: str, values: dict) -> str:
        doc = frappe.get_doc({"doctype": doctype, **values})
        doc.flags.ignore_mandatory = True  # a bare bench site has no company; the scope rules do not read it
        doc.insert(ignore_permissions=True)
        cls.made[doctype].append(doc.name)
        return doc.name

    @classmethod
    def _user(cls, email: str, role: str) -> str:
        cls._make("User", {"email": email, "first_name": "ERP008", "enabled": 1, "send_welcome_email": 0,
                           "roles": [{"role": cls.roles[role]}]})
        return email

    @classmethod
    def _order(cls, key: str, parent: dict, line_wh: str | None = None, owner: str | None = None) -> str:
        doc = frappe.get_doc({"doctype": SO, "customer": "ERP008 Customer", "currency": "SAR",
                              "transaction_date": "2024-01-01", "delivery_date": "2024-01-02", **parent,
                              "items": [{"item_code": "ERP008-ITEM", "item_name": "ERP008", "uom": "Nos", "qty": 1,
                                         "rate": 1, "warehouse": line_wh}]})
        doc.name = f"ERP008-SO-{key}-{cls._run_tag}"
        doc.db_insert()
        for i, row in enumerate(doc.items):
            row.parent, row.name = doc.name, f"{doc.name}-{i}"
            row.db_insert()
        if owner:
            frappe.db.set_value(SO, doc.name, "owner", owner, update_modified=False)
        cls.made[SO].append(doc.name)
        return doc.name

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if frappe is not None and getattr(cls, "made", None):
                frappe.db.rollback()
                frappe.set_user("Administrator")
                cls._strict(cls.strict_before)
                frappe.db.delete("User Permission", {"user": ["in", cls.made["User"] or [""]]})
                for name in cls.made[SO]:
                    frappe.db.delete(SOI, {"parent": name})
                    frappe.db.delete(SO, {"name": name})
                for doctype in ("User", "Warehouse", "Branch"):
                    for name in reversed(cls.made[doctype]):
                        if frappe.db.exists(doctype, name):
                            frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)
                for doctype in (SO, "Warehouse"):
                    if cls.had_custom.get(doctype):
                        frappe.db.delete("Custom DocPerm", {"parent": doctype, "role": ["in", cls.made["Role"]]})
                    else:
                        reset_perms(doctype)
                for name in cls.made["Role"]:
                    frappe.delete_doc("Role", name, ignore_permissions=True, force=True)
                if frappe.db.exists("Custom Field", f"{SO}-{BRANCH_FIELD}"):
                    frappe.delete_doc("Custom Field", f"{SO}-{BRANCH_FIELD}", ignore_permissions=True, force=True)
                frappe.clear_cache(doctype=SO)
                frappe.clear_cache(doctype="Warehouse")
                frappe.db.commit()
        finally:
            super().tearDownClass()

    @staticmethod
    def _strict(on: int) -> None:
        frappe.db.set_single_value("System Settings", STRICT, int(on))
        frappe.db.commit()
        frappe.clear_document_cache("System Settings", "System Settings")
        if hasattr(frappe.local, "system_settings"):
            del frappe.local.system_settings
        assert int(frappe.get_system_settings(STRICT) or 0) == int(on)

    def sees(self, user: str, *keys: str) -> dict:
        """{key: (single read result, in the list)} as that user, single read DENIED on a permission error."""
        names = [self.so[k] for k in keys]
        frappe.set_user(self.u[user])
        try:
            listed = set(frappe.get_list(SO, filters={"name": ["in", names]}, pluck="name"))
            out = {}
            for k, name in zip(keys, names):
                try:
                    single = client_get(SO, name)["name"] == name
                except frappe.PermissionError:
                    single = DENIED
                frappe.clear_messages()
                out[k] = (single, name in listed)
            return out
        finally:
            frappe.set_user("Administrator")

    def test_00_fixture(self) -> None:
        # Users made with desk_access 0 roles are Website Users, like the shadow users `sync_members` makes.
        self.assertEqual({frappe.db.get_value("User", e, "user_type") for e in self.u.values()}, {"Website User"})
        self.assertEqual(frappe.db.get_value(SO, self.so["O1"], "owner"), self.u["O1"])
        self.assertEqual(int(frappe.get_system_settings(STRICT) or 0), 0)

    def test_01_deny16_branch_scope_single_and_list(self) -> None:
        self.assertEqual(self.sees("A", "A", "B"), {"A": (True, True), "B": (DENIED, False)})
        self.assertEqual(self.sees("B", "A", "B"), {"A": (DENIED, False), "B": (True, True)})  # control

    def test_02_empty_link_is_open_unless_strict(self) -> None:
        """Strict off (the engine's default on a new site): an order with an empty branch link is read by a branch-A
        holder. ADR-0039 item 14 needs strict on; this is why."""
        self.assertEqual(self.sees("A", "E"), {"E": (True, True)})
        self._strict(1)
        try:
            self.assertEqual(self.sees("A", "A", "E"), {"A": (True, True), "E": (DENIED, False)})
        finally:
            self._strict(0)

    def test_03_a_line_link_denies_single_read_but_not_the_list(self) -> None:
        """BREAKS the design (ADR-0039 item 4, DENY-16 "reads, lists"): the single read checks the links on every child
        row, the list checks only the parent's own link fields. W2's parent names warehouse A and one line names B: the
        warehouse-A holder cannot open it but sees it listed (with its parent fields)."""
        self.assertEqual(self.sees("W", "W1", "W2"), {"W1": (True, True), "W2": (DENIED, True)})

    def test_04_warehouse_tree_and_hide_descendants(self) -> None:
        self.assertEqual(self.sees("G", "C", "W1"), {"C": (True, True), "W1": (DENIED, False)})
        self.assertEqual(self.sees("H", "C"), {"C": (DENIED, False)})  # hide_descendants: the group only

    def test_05_a_branch_does_not_reach_a_warehouse(self) -> None:
        """BREAKS the place rule of ADR-0153 (on PR #1011) item 5 (a warehouse counts as at or under its branch): the engine has no link
        from Branch to Warehouse, so a branch-A row says nothing about warehouses. AWB (branch A, warehouse B) is read by
        the branch-A holder; W1 (no branch) is read by him with strict off. Any branch-to-warehouse reach must be written
        as Warehouse rows by the adapter."""
        self.assertEqual(self.sees("A", "AWB", "W1"), {"AWB": (True, True), "W1": (True, True)})

    def test_06_no_row_or_a_row_for_another_type_restricts_nothing(self) -> None:
        """Scope lives only in the rows: a holder with none (Z), or with one applicable to another type only (X), reads
        every order. ADR-0039 item 14's "zero rows rejects at sync" has to be enforced by the adapter."""
        self.assertEqual(self.sees("Z", "A", "B"), {"A": (True, True), "B": (True, True)})
        self.assertEqual(self.sees("X", "A", "B"), {"A": (True, True), "B": (True, True)})

    def test_07_deny17_owner_only(self) -> None:
        self.assertEqual(self.sees("O1", "O1", "O2"), {"O1": (True, True), "O2": (DENIED, False)})
        self.assertEqual(self.sees("O2", "O1", "O2"), {"O1": (DENIED, False), "O2": (True, True)})  # control

    def search(self, user: str, doctype: str, reference: str | None = None) -> set:
        frappe.set_user(self.u[user])
        try:
            return {r[0] if isinstance(r, (list, tuple)) else r.get("value") for r in search_widget(
                doctype, txt="ERP008", page_length=50, reference_doctype=reference) or []}
        finally:
            frappe.set_user("Administrator")

    def test_08_deny39_link_search_is_scoped(self) -> None:
        found = self.search("W", "Warehouse")  # rows for every type
        self.assertIn(self.wh["A"], found)
        self.assertNotIn(self.wh["B"], found)
        orders = self.search("A", SO)  # the scoped type itself
        self.assertIn(self.so["A"], orders)
        self.assertNotIn(self.so["B"], orders)

    def test_09_deny39_validate_link_leaks_existence(self) -> None:
        """BREAKS DENY-39 ("existence not leaked"): `validate_link` checks only that the user may read or select the
        type, then returns the name of any record that exists, in or out of the user's scope. A name that does not exist
        returns none (control). The gateway must not pass this method through."""
        frappe.set_user(self.u["A"])
        try:
            out_of_scope = validate_link(SO, self.so["B"]).get("name")
            missing = validate_link(SO, f"ERP008-NO-SUCH-{self._run_tag}").get("name")
        finally:
            frappe.set_user("Administrator")
        self.assertEqual(out_of_scope, self.so["B"])
        self.assertIsNone(missing)

    def test_10_strict_on_matrix_for_both_row_shapes(self) -> None:
        """Strict on, as ADR-0039 item 14 requires, with rows for every type (A, W, G) and rows limited to Sales Order
        (AS, WS, the shape item 4 names): a holder reads only orders whose own place link is in scope; an empty link
        closes the order (E, and W1 for a branch holder); a line in another warehouse closes the single read but the
        list still shows it (W2, as in test_03); a holder with no row (Z) or a row for another type (X) is not limited."""
        keys = ("A", "B", "E", "W1", "W2", "C", "AWB")
        d, y, n = (DENIED, False), (True, True), (DENIED, True)
        branch = dict(zip(keys, (y, d, d, d, d, d, y)))
        wh_a = dict(zip(keys, (d, d, d, y, n, d, d)))
        self._strict(1)
        try:
            got = {user: self.sees(user, *keys) for user in ("A", "AS", "W", "WS", "G", "Z", "X")}
        finally:
            self._strict(0)
        self.assertEqual(got, {"A": branch, "AS": branch, "W": wh_a, "WS": wh_a,
                               "G": dict(zip(keys, (d, d, d, d, d, y, d))),
                               "Z": dict.fromkeys(keys, y), "X": dict.fromkeys(keys, y)})

    def test_11_a_search_for_a_place_trusts_the_callers_reference_type(self) -> None:
        """BREAKS DENY-39 for rows limited to the role's types (ADR-0039 item 4): a Warehouse search applies such rows
        only when the caller names Sales Order as `reference_doctype`. With none, or another type, every warehouse is
        listed. Rows for every type (W) are applied whatever the caller sends (control)."""
        for reference in (None, "Delivery Note"):
            self.assertLessEqual({self.wh["A"], self.wh["B"]}, self.search("WS", "Warehouse", reference), reference)
        scoped = self.search("WS", "Warehouse", SO)
        self.assertIn(self.wh["A"], scoped)
        self.assertNotIn(self.wh["B"], scoped)
        self.assertNotIn(self.wh["B"], self.search("W", "Warehouse", "Delivery Note"))


if __name__ == "__main__":
    unittest.main()
