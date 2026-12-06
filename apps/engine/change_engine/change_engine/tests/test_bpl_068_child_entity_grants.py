"""BPL-068 fix B: grants on child entities and hidden fields held in child tables (ADR-0051 item 3, amendment owed).

The engine judges a child row on its parent's permission rules and levels, never the child type's own (frappe
15.126.0 `Document.get_permissions`, `has_child_permission`, `apply_fieldlevel_read_permissions`; source-read,
bench-UNVERIFIED). Fail closed: a grant on a table type writes nothing on the child and withholds the role's grant on
every granted type that embeds it; a parent's layout never uses a level an embedded child field sits on.

Runs offline on CaseInsensitiveEngine, where the reviewed mapping's child entities are table types embedded through an
`items` table field; `child_fields_read_through` is the test's own reading of the engine rule, independent of the
adapter. Synthetic data only.
"""
from __future__ import annotations

import unittest

from change_engine.tests.test_sec_022_bpl_032_roles import _Base, grant, role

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


if __name__ == "__main__":
    unittest.main()
