"""BPL-068 fix B: grants on child entities and hidden fields held in child tables (ADR-0051 item 3, child entities).

The engine judges a child row on its parent's permission rules and levels, never the child type's own (frappe
15.126.0 `Document.get_permissions`, `has_child_permission`, `apply_fieldlevel_read_permissions`; source-read,
bench-UNVERIFIED). Fail closed: a grant on a table type writes nothing on the child and withholds the role's grant on
every granted type that embeds it, directly or nested; a parent's layout never uses a level an embedded child field
(nested ones included) sits on; a missing embedded child type refuses the upsert and never blocks revocation.

Runs offline on CaseInsensitiveEngine, where the reviewed mapping's child entities are table types embedded through an
`items` table field; `child_fields_read_through` is the test's own reading of the engine rule, independent of the
adapter. Synthetic data only.
"""
from __future__ import annotations

import unittest
from unittest import mock

from change_engine.adapter import frappe_backend
from change_engine.adapter.mapping import CONTRACT_NATIVE_FIELDS
from change_engine.adapter.simulated_frappe import SimulatedFrappeRuntime
from change_engine.tests.test_sec_022_bpl_032_roles import _Base, grant, role, step

PARENT, OTHER, CHILD = "Sales Order", "Sales Invoice", "Sales Order Item"


class TestBpl068ChildEntityGrants(_Base):
    def setUp(self) -> None:
        super().setUp()
        # The child shared by two parents: Sales Invoice embeds Sales Order Item too (synthetic).
        self.engine.add_field(OTHER, "so_lines", fieldtype="Table", options=CHILD)

    def setters(self, doctype: str) -> list[dict]:
        return [r for r in self.engine.rows("Property Setter") if r.get("doc_type") == doctype and r.get("property") == "permlevel"]

    def test_a_child_grant_writes_no_rules_on_the_child_type(self) -> None:
        self.upsert(role("clerk", [grant("sales_order_line", "read", "update")]))
        self.assertEqual(self.rules("bp-clerk", CHILD), {})

    def test_a_masked_child_grant_withholds_the_grant_on_every_embedding_parent(self) -> None:
        # quantity is the native qty (level 0): the child grant was already withheld; both parents still read qty.
        self.upsert(role("clerk", [grant("sales_order", "read", "update"), grant("sales_invoice", "read"),
                                   grant("sales_order_line", "read", hidden=("quantity",)), grant("customer", "read")]))
        self.assertEqual(self.granted("bp-clerk", PARENT), set())
        self.assertEqual(self.granted("bp-clerk", OTHER), set())
        self.assertEqual(self.rules("bp-clerk", CHILD), {})
        self.assertEqual(self.granted("bp-clerk", "Customer"), {"read"})  # grants on unrelated types are kept
        for parent in (PARENT, OTHER):
            self.assertEqual(self.engine.child_fields_read_through("bp-clerk", parent, CHILD), set(), parent)

    def test_an_unmasked_child_grant_also_withholds_its_parents(self) -> None:
        # Literal fix B: any grant on a table type withholds the embedding parents (the child's narrower actions,
        # here no update on lines, cannot be enforced while the parent grants write).
        self.upsert(role("clerk", [grant("sales_order", "read", "update"), grant("sales_order_line", "read")]))
        self.assertEqual(self.granted("bp-clerk", PARENT), set())
        self.assertEqual(self.rules("bp-clerk", CHILD), {})

    def test_adding_a_child_grant_later_zeroes_the_parent_rules_already_written(self) -> None:
        self.upsert(role("clerk", [grant("sales_order", "read", "update")]))
        self.assertEqual(self.granted("bp-clerk", PARENT), {"read", "write"})
        self.upsert(role("clerk", [grant("sales_order", "read", "update"), grant("sales_order_line", "read", hidden=("quantity",))]))
        self.assertEqual(self.granted("bp-clerk", PARENT), set())
        self.assertEqual(self.engine.child_fields_read_through("bp-clerk", PARENT, CHILD), set())
        self.assertEqual(self.rules("bp-clerk", CHILD), {})

    def test_a_hidden_custom_child_field_lays_out_no_child_level(self) -> None:
        self.engine.add_field(CHILD, "custom_margin")
        self.upsert(role("clerk", [grant("sales_order", "read"), grant("sales_order_line", "read", hidden=("margin",))]))
        self.assertEqual(self.setters(CHILD), [])
        self.assertEqual(self.level(CHILD, "custom_margin"), 0)
        self.assertEqual(self.rules(doctype=CHILD), {})
        self.assertEqual(self.granted("bp-clerk", PARENT), set())

    def test_a_hidden_field_held_in_a_table_field_withholds_every_parent_of_that_child(self) -> None:
        # A native table field already above level 0 was taken as protected; it holds a child the role could still
        # reach through any other parent that embeds it, so the grants on both parents are withheld.
        self.engine.add_field(PARENT, "invoice_lines", permlevel=1, fieldtype="Table", options="Sales Invoice Item")
        self.upsert(role("clerk", [grant("sales_order", "read", hidden=("invoice_lines",)), grant("sales_invoice", "read"),
                                   grant("customer", "read")]))
        self.assertEqual(self.granted("bp-clerk", PARENT), set())
        self.assertEqual(self.granted("bp-clerk", OTHER), set())
        self.assertEqual(self.granted("bp-clerk", "Customer"), {"read"})

    def test_a_parent_layout_never_uses_a_level_an_embedded_child_field_holds(self) -> None:
        self.engine.add_field(CHILD, "custom_cost", permlevel=1)  # placed on the child by hand or an app
        self.engine.add_field(PARENT, "custom_margin")
        self.upsert(role("reader", [grant("sales_order", "read")]))
        self.upsert(role("clerk", [grant("sales_order", "read", hidden=("margin",))]))
        self.assertEqual(self.level(PARENT, "custom_margin"), 2)
        for name in ("bp-reader", "bp-clerk"):
            self.assertNotIn((name, PARENT, 1), self.rules(name, PARENT), name)
            self.assertNotIn("custom_cost", self.engine.child_fields_read_through(name, PARENT, CHILD), name)
        self.assertEqual(self.engine.child_fields_read_through("bp-reader", PARENT, CHILD), {"item_code", "qty"})

    def test_a_held_parent_level_a_child_field_later_takes_is_given_up(self) -> None:
        self.engine.add_field(PARENT, "custom_margin")
        self.upsert(role("reader", [grant("sales_order", "read")]))
        clerk = role("clerk", [grant("sales_order", "read", hidden=("margin",))])
        self.upsert(clerk)
        self.assertEqual(self.level(PARENT, "custom_margin"), 1)
        self.engine.add_field(CHILD, "custom_cost", permlevel=1)
        self.upsert(clerk)
        self.assertEqual(self.level(PARENT, "custom_margin"), 2)
        for name in ("bp-reader", "bp-clerk"):
            self.assertEqual(self.granted(name, PARENT, 1), set(), name)  # the old level's rules are zeroed
            self.assertNotIn("custom_cost", self.engine.child_fields_read_through(name, PARENT, CHILD), name)
        self.assertEqual(self.granted("bp-reader", PARENT, 2), {"read"})

    def set_permlevel(self, doctype: str, fieldname: str, level: int) -> None:
        """A Property Setter row as the engine merges it into meta (set by hand or an app, not by the adapter)."""
        site = self.engine.current_site_db()
        name = f"{doctype}-{fieldname}-permlevel"
        site.rows.setdefault("tabProperty Setter", {})[name] = {
            "doctype": "Property Setter", "name": name, "doc_type": doctype, "field_name": fieldname,
            "property": "permlevel", "property_type": "Int", "value": str(level),
        }

    def test_a_table_multiselect_field_holding_a_hidden_child_withholds_every_parent_of_that_child(self) -> None:
        self.engine.add_field(PARENT, "invoice_lines", permlevel=1, fieldtype="Table MultiSelect", options="Sales Invoice Item")
        self.upsert(role("clerk", [grant("sales_order", "read", hidden=("invoice_lines",)), grant("sales_invoice", "read"),
                                   grant("customer", "read")]))
        self.assertEqual(self.granted("bp-clerk", PARENT), set())
        self.assertEqual(self.granted("bp-clerk", OTHER), set())
        self.assertEqual(self.rules("bp-clerk", "Sales Invoice Item"), {})
        self.assertEqual(self.granted("bp-clerk", "Customer"), {"read"})

    def test_a_table_multiselect_embedding_withholds_the_parent_of_a_granted_child(self) -> None:
        self.engine.add_field("Delivery Note", "order_lines", fieldtype="Table MultiSelect", options=CHILD)
        self.upsert(role("clerk", [grant("delivery_note", "read"), grant("sales_order_line", "read"), grant("customer", "read")]))
        self.assertEqual(self.granted("bp-clerk", "Delivery Note"), set())
        self.assertEqual(self.rules("bp-clerk", CHILD), {})
        self.assertEqual(self.granted("bp-clerk", "Customer"), {"read"})

    def test_a_parent_layout_never_uses_a_level_held_by_a_field_of_a_table_multiselect_child(self) -> None:
        self.engine.add_field("Delivery Note", "order_lines", fieldtype="Table MultiSelect", options=CHILD)
        self.engine.add_field("Delivery Note", "custom_margin")
        self.engine.add_field(CHILD, "custom_cost", permlevel=1)
        self.upsert(role("clerk", [grant("delivery_note", "read", hidden=("margin",))]))
        self.assertEqual(self.level("Delivery Note", "custom_margin"), 2)
        self.assertNotIn(("bp-clerk", "Delivery Note", 1), self.rules("bp-clerk", "Delivery Note"))

    def test_permission_order_child_before_parent_gives_the_same_result_as_parent_before_child(self) -> None:
        self.engine.add_field(PARENT, "invoice_lines", permlevel=1, fieldtype="Table", options="Sales Invoice Item")
        cases = {
            "child_grant": [grant("sales_order", "read", "update"), grant("sales_order_line", "read", hidden=("quantity",)),
                            grant("customer", "read")],
            "hidden_table": [grant("sales_order", "read", hidden=("invoice_lines",)), grant("sales_invoice", "read"),
                             grant("customer", "read")],
        }
        for label, perms in cases.items():
            with self.subTest(label):
                self.upsert(role(f"fwd{label.replace('_', '')}", perms))
                self.upsert(role(f"rev{label.replace('_', '')}", list(reversed(perms))))
                fwd, rev = (f"bp-{p}{label.replace('_', '')}" for p in ("fwd", "rev"))
                seen = {}
                for name in (fwd, rev):
                    seen[name] = {(dt, lvl): self.granted(name, dt, lvl) for dt in (PARENT, OTHER, CHILD, "Customer") for lvl in (0, 1, 2)}
                self.assertEqual(seen[fwd], seen[rev])
                self.assertEqual(self.granted(fwd, PARENT), set())
                self.assertEqual(self.granted(fwd, OTHER), set())
                self.assertEqual(self.granted(fwd, "Customer"), {"read"})  # the control: a grant that must survive does, in both orders
                self.assertEqual(self.granted(rev, "Customer"), {"read"})

    def test_a_property_setter_permlevel_on_a_child_field_is_reserved_in_the_parent_layout(self) -> None:
        # No native or custom field was added at level 1: only a setter lifts the native qty to level 1 (meta merges it).
        self.set_permlevel(CHILD, "qty", 1)
        self.assertEqual(self.level(CHILD, "qty"), 1)
        self.engine.add_field(PARENT, "custom_margin")
        self.upsert(role("reader", [grant("sales_order", "read")]))
        self.upsert(role("clerk", [grant("sales_order", "read", hidden=("margin",))]))
        self.assertEqual(self.level(PARENT, "custom_margin"), 2)
        for name in ("bp-reader", "bp-clerk"):
            self.assertNotIn((name, PARENT, 1), self.rules(name, PARENT), name)
            self.assertNotIn("qty", self.engine.child_fields_read_through(name, PARENT, CHILD), name)
        self.assertEqual(self.engine.child_fields_read_through("bp-reader", PARENT, CHILD), {"item_code"})


    # Review round 3 (Eldon review 6229687077): hidden ids reaching a table field, nested tables, a missing child type,
    # rules the pre-BPL-068 adapter left, and the shipped simulator's istable.

    def test_a_hidden_id_whose_contract_native_field_is_a_table_withholds_every_parent_of_that_child(self) -> None:
        # Only the contract-native name reaches the table field: neither line_detail nor custom_line_detail exists.
        self.engine.add_field(PARENT, "invoice_lines", permlevel=1, fieldtype="Table", options="Sales Invoice Item")
        with mock.patch.dict(CONTRACT_NATIVE_FIELDS, {("sales_order", "line_detail"): "invoice_lines"}):
            self.upsert(role("clerk", [grant("sales_order", "read", hidden=("line_detail",)), grant("sales_invoice", "read"),
                                       grant("customer", "read")]))
        self.assertEqual(self.granted("bp-clerk", OTHER), set())  # the second parent of the held child
        self.assertEqual(self.granted("bp-clerk", PARENT), set())
        self.assertEqual(self.granted("bp-clerk", "Customer"), {"read"})

    def test_a_hidden_id_whose_custom_twin_is_a_table_withholds_every_parent_of_that_child(self) -> None:
        # Only the custom_<id> twin reaches the table field (the grant itself could be laid out: the twin is custom_).
        self.engine.add_field(PARENT, "custom_line_detail", fieldtype="Table", options="Sales Invoice Item")
        self.upsert(role("clerk", [grant("sales_order", "read", hidden=("line_detail",)), grant("sales_invoice", "read"),
                                   grant("customer", "read")]))
        self.assertEqual(self.granted("bp-clerk", OTHER), set())  # the second parent of the held child
        self.assertEqual(self.granted("bp-clerk", PARENT), set())
        self.assertEqual(self.granted("bp-clerk", "Customer"), {"read"})

    def test_a_grant_on_a_nested_child_withholds_every_type_above_it(self) -> None:
        # P -> C -> G: Sales Order embeds Sales Order Item, which embeds Sales Invoice Item (synthetic nesting).
        self.engine.add_field(CHILD, "invoice_lines", fieldtype="Table", options="Sales Invoice Item")
        self.upsert(role("clerk", [grant("sales_order", "read", "update"), grant("sales_invoice_line", "read"),
                                   grant("customer", "read")]))
        self.assertEqual(self.granted("bp-clerk", PARENT), set())
        self.assertEqual(self.rules("bp-clerk", "Sales Invoice Item"), {})
        self.assertEqual(self.granted("bp-clerk", "Customer"), {"read"})

    def test_a_parent_layout_never_uses_a_level_a_nested_child_field_holds(self) -> None:
        self.engine.add_field(CHILD, "invoice_lines", fieldtype="Table", options="Sales Invoice Item")
        self.engine.add_field("Sales Invoice Item", "custom_cost", permlevel=1)  # on the grandchild only
        self.engine.add_field(PARENT, "custom_margin")
        self.upsert(role("reader", [grant("sales_order", "read")]))
        self.upsert(role("clerk", [grant("sales_order", "read", hidden=("margin",))]))
        self.assertEqual(self.level(PARENT, "custom_margin"), 2)
        for name in ("bp-reader", "bp-clerk"):
            self.assertNotIn((name, PARENT, 1), self.rules(name, PARENT), name)

    def test_a_hidden_table_also_taints_the_types_nested_under_the_child_it_holds(self) -> None:
        # Sales Order hides invoice_lines (Sales Invoice Item), which embeds Delivery Note Item; Delivery Note embeds
        # Delivery Note Item but not Sales Invoice Item, and is withheld all the same.
        self.engine.add_field(PARENT, "invoice_lines", permlevel=1, fieldtype="Table", options="Sales Invoice Item")
        self.engine.add_field("Sales Invoice Item", "dn_lines", fieldtype="Table", options="Delivery Note Item")
        self.upsert(role("clerk", [grant("sales_order", "read", hidden=("invoice_lines",)), grant("delivery_note", "read"),
                                   grant("customer", "read")]))
        self.assertEqual(self.granted("bp-clerk", "Delivery Note"), set())
        self.assertEqual(self.granted("bp-clerk", PARENT), set())
        self.assertEqual(self.granted("bp-clerk", "Customer"), {"read"})

    def test_a_cycle_of_table_fields_ends_and_a_type_is_never_its_own_child(self) -> None:
        self.engine.add_field(CHILD, "self_lines", fieldtype="Table", options=CHILD)
        self.engine.add_field(CHILD, "invoice_lines", fieldtype="Table", options="Sales Invoice Item")
        self.engine.add_field("Sales Invoice Item", "order_lines", fieldtype="Table", options=CHILD)
        self.engine.add_field(CHILD, "order_back", fieldtype="Table", options=PARENT)
        self.engine.add_field(PARENT, "custom_margin")
        hider = role("hider", [grant("sales_order", "read", hidden=("margin",))])
        self.upsert(hider)
        self.assertEqual(self.level(PARENT, "custom_margin"), 1)
        before = self.rules(doctype=PARENT)
        self.upsert(hider)  # Sales Order's own level 1 is not read as a child level: nothing moves
        self.assertEqual(self.level(PARENT, "custom_margin"), 1)
        self.assertEqual(self.rules(doctype=PARENT), before)
        self.upsert(role("clerk", [grant("sales_order", "read"), grant("sales_invoice_line", "read")]))
        self.assertEqual(self.granted("bp-clerk", PARENT), set())

    def test_a_missing_embedded_child_type_refuses_the_upsert_before_any_write(self) -> None:
        for where, label in ((PARENT, "direct"), (CHILD, "nested")):
            with self.subTest(label):
                self.setUp()
                self.engine.add_field(where, "ghost_lines", fieldtype="Table", options="Ghost Line")
                before = self.engine.rows("Custom DocPerm")
                self.refused(lambda: self.upsert(role("clerk", [grant("sales_order", "read")])), reason="subject_missing")
                self.assertNotIn("bp-clerk", self.roles())
                self.assertEqual(self.engine.rows("Custom DocPerm"), before)

    def test_a_missing_embedded_child_type_never_blocks_revocation(self) -> None:
        self.engine.add_field(PARENT, "custom_margin")
        self.upsert(role("reader", [grant("sales_order", "read")]))
        self.upsert(role("hider", [grant("sales_order", "read", hidden=("margin",))]))
        self.assertEqual(self.level(PARENT, "custom_margin"), 1)
        self.engine.add_field(PARENT, "ghost_lines", fieldtype="Table", options="Ghost Line")
        self.run_step(step("role.disable", "hider"))
        self.assertEqual(int(self.roles()["bp-hider"]["disabled"]), 1)
        for lvl in (0, 1):
            self.assertEqual(self.granted("bp-hider", PARENT, lvl), set(), lvl)
        self.assertEqual(self.granted("bp-reader", PARENT), {"read"})  # other roles' rules are not touched

    def test_re_applying_a_role_clears_child_rules_and_parent_grants_the_old_adapter_wrote(self) -> None:
        # The adapter before BPL-068 knew no table types: it wrote the child grant on the child type and kept the
        # parent grant. Re-applying the same definition (the dev-tenant re-apply) zeroes both; nothing is migrated.
        clerk = role("clerk", [grant("sales_order", "read", "update"), grant("sales_order_line", "read")])
        site = self.engine.current_site_db()
        with mock.patch.object(frappe_backend, "_TABLE_FIELDTYPES", frozenset()), \
                mock.patch.dict(site.doctype_meta[CHILD], {"istable": 0}):
            self.upsert(clerk)
        self.assertEqual(self.granted("bp-clerk", CHILD), {"read"})  # the old state, as the old adapter left it
        self.assertEqual(self.granted("bp-clerk", PARENT), {"read", "write"})
        self.upsert(clerk)
        self.assertEqual(self.granted("bp-clerk", CHILD), set())
        self.assertEqual(self.granted("bp-clerk", PARENT), set())
        self.assertEqual(self.engine.child_fields_read_through("bp-clerk", PARENT, CHILD), set())


class TestBpl068SimulatorTableTypes(unittest.TestCase):
    """The shipped offline simulator carries istable on meta (review request 2), not only the test fake."""

    def test_line_types_are_tables_and_a_new_doctype_keeps_its_flag(self) -> None:
        sim = SimulatedFrappeRuntime()
        sim.ensure_site("sim.localhost")
        sim.init("sim.localhost")
        for child in ("Sales Order Item", "Sales Invoice Item", "Delivery Note Item", "Purchase Order Item",
                      "Purchase Receipt Item", "Purchase Invoice Item"):
            self.assertEqual(sim.get_meta(child).istable, 1, child)
        for parent in ("Sales Order", "Sales Invoice", "Customer", "Item"):
            self.assertEqual(sim.get_meta(parent).istable, 0, parent)
        sim.get_doc({"doctype": "DocType", "name": "Widget Line", "istable": 1, "fields": []}).insert(ignore_permissions=True)
        sim.get_doc({"doctype": "DocType", "name": "Widget", "fields": []}).insert(ignore_permissions=True)
        self.assertEqual(sim.get_meta("Widget Line").istable, 1)
        self.assertEqual(sim.get_meta("Widget").istable, 0)


if __name__ == "__main__":
    unittest.main()
