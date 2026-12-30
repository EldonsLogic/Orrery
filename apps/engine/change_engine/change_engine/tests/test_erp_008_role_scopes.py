"""ERP-008 slice S1: the scope planner (ADR-0039 item 4 and 14). Offline; each denied case stands beside an allowed control.

The table is pinned three ways: to the adapter's mapping (a new mapped entity without an entry fails), to the place fields
the contract examples name, and to a literal list of every engine place field and its flag, compared with the pinned engine's type definitions
(a field dropped from the table or a flag changed fails). A field a later engine adds is S3's: it compares the site's own
metadata with the table and refuses a difference.

Run from apps/engine/change_engine:
    PYTHONPATH=. python3 -m pytest change_engine/tests/test_erp_008_role_scopes.py -q
"""
from __future__ import annotations

import json
import pathlib
import re
import unittest
from unittest import mock

from change_engine.adapter import role_scopes as rs
from change_engine.adapter.mapping import CONTRACT_NATIVE_FIELDS, ENTITY_TO_DOCTYPE, PROTECTED_ENTITY_IDS

EXAMPLES = pathlib.Path(rs.__file__).resolve().parents[5] / "contracts" / "examples"
LOCS = [{"id": "wh_a", "kind": "warehouse"}, {"id": "wh_b", "kind": "warehouse"}, {"id": "br_a", "kind": "branch"},
        {"id": "br_b", "kind": "branch"}, {"id": "dep_a", "kind": "department"}]
# Contract entities that the adapter does not map (engine-mapping-modules.json); a change here is a reviewed change.
UNMAPPED_CONTRACT = {"contact", "lead", "opportunity", "crm_activity", "campaign", "project", "task", "timesheet", "bom",
                     "work_order", "job_card", "operation", "workstation", "routing", "subcontracting_order",
                     "subcontracting_receipt", "messaging_campaign", "email_campaign"}
# The reviewed class of each entity today, per scope kind (ADR-0039 item 4 and Consequences): all class 3.
# Every engine place field of the table and its flag (`~`: the ignore flag is on), compared by script with the pinned
# engine's type definitions (erpnext 733286eb): 17 of 17 entries equal. Fields with a dot sit on a line; `reference_name` is a Dynamic Link, every other field links a warehouse.
PINNED = {
    "delivery_note": "set_warehouse set_target_warehouse~ items.warehouse items.target_warehouse~ packed_items.warehouse "
                     "packed_items.target_warehouse",
    "delivery_note_line": "warehouse target_warehouse~",
    "item": "reorder_levels.warehouse_group~ reorder_levels.warehouse~ item_defaults.default_warehouse~",
    "purchase_invoice": "set_warehouse rejected_warehouse~ supplier_warehouse~ set_from_warehouse~ items.warehouse "
                        "items.rejected_warehouse~ items.from_warehouse~ advances.reference_name advance_tax.reference_name",
    "purchase_invoice_line": "warehouse rejected_warehouse~ from_warehouse~",
    "purchase_order": "set_warehouse supplier_warehouse~ set_reserve_warehouse set_from_warehouse~ items.warehouse "
                      "items.from_warehouse~ supplied_items.reserve_warehouse",
    "purchase_order_line": "warehouse from_warehouse~",
    "purchase_receipt": "set_warehouse rejected_warehouse~ supplier_warehouse~ set_from_warehouse~ items.warehouse "
                        "items.rejected_warehouse items.from_warehouse~",
    "purchase_receipt_line": "warehouse rejected_warehouse from_warehouse~",
    "sales_invoice": "set_warehouse set_target_warehouse~ items.warehouse items.target_warehouse~ packed_items.warehouse "
                     "packed_items.target_warehouse advances.reference_name",
    "sales_invoice_line": "warehouse target_warehouse~",
    "sales_order": "set_warehouse items.warehouse items.target_warehouse~ packed_items.warehouse packed_items.target_warehouse",
    "sales_order_line": "warehouse target_warehouse~",
    "customer": "", "price_list": "", "price_list_item": "", "supplier": "",
}
WH_ONLY_HEADER = {"sales_order", "delivery_note", "sales_invoice", "purchase_order", "purchase_receipt", "purchase_invoice"}


def expected_reason(entity: str, kind: str) -> str:
    if entity == "item":
        return "item_fields_not_hidden"
    if entity.endswith("_line"):
        return "line_type"
    if kind != "warehouse" or entity not in WH_ONLY_HEADER:
        return "no_place_field"
    if entity in ("delivery_note", "sales_invoice", "purchase_order", "purchase_receipt", "purchase_invoice"):
        return "unchecked_place_field"  # a second header Warehouse link has the ignore flag on
    return "line_place_link"  # sales_order: one checked header link, Warehouse links on its lines


def cfg(*roles, locations=LOCS, entities=()):
    return {"locations": locations, "roles": list(roles), "entities": [{"id": e} for e in entities]}


def role(rid="r", stype="warehouse", values=("wh_a",), entities=("customer",), actions=("read",)):
    scope = {"type": stype} if values is None else {"type": stype, "values": list(values)}
    return {"id": rid, "scope": scope, "permissions": [{"entity": e, "actions": list(actions)} for e in entities]}


def refused(test, code, fn, *args):
    with test.assertRaises(rs.ScopeRefusal) as ctx:
        fn(*args)
    test.assertEqual(ctx.exception.code, code)


SYNTH = {"widget": rs.Entry("Widget", (rs.PlaceLink("set_warehouse", "warehouse", False, True),))}
OPEN = {"GUARDED_ENTITIES": frozenset({"widget"}), "SCOPE_GATES_PASSED": True}


def patched(table=None, **flags):
    """Patch the closed module constants for one block; the shipped values stay closed (test_shipped_gates_are_closed)."""
    stack = [mock.patch.dict(rs.PLACE_LINKS, table or {})] + [mock.patch.object(rs, k, v) for k, v in flags.items()]

    class _Ctx:
        def __enter__(self):
            for p in stack:
                p.start()

        def __exit__(self, *exc):
            for p in reversed(stack):
                p.stop()
    return _Ctx()


class TableTests(unittest.TestCase):
    def test_table_is_the_mapping_minus_protected(self):
        mapped = {e: d for e, d in ENTITY_TO_DOCTYPE.items() if e not in PROTECTED_ENTITY_IDS}
        self.assertEqual({e: x.doctype for e, x in rs.PLACE_LINKS.items()}, mapped)

    def test_contract_entities_and_place_fields_are_in_the_table(self):
        seen, paths = set(), sorted(EXAMPLES.glob("engine-mapping-*.json"))
        self.assertGreaterEqual(len(paths), 3)  # not vacuous
        for path in paths:
            for ent in json.loads(path.read_text(encoding="utf-8"))["entities"]:
                eid = ent["blueprintEntity"]
                seen.add(eid)
                if eid not in rs.PLACE_LINKS:
                    self.assertIn(eid, UNMAPPED_CONTRACT, f"{path.name}: {eid} has no reviewed entry")
                    continue
                self.assertEqual(ent["engineDocType"], rs.PLACE_LINKS[eid].doctype)
                fields = {lk.field for lk in rs.PLACE_LINKS[eid].links}
                for f in ent.get("fields", []):
                    if f.get("engineField") and (f.get("engineLinkDoctype") in rs.ENGINE_PLACE_TYPE.values()
                                                 or f.get("engineType") == "Dynamic Link"):
                        self.assertIn(f["engineField"], fields, f"{eid}.{f['blueprintField']}")
        self.assertEqual(seen - set(rs.PLACE_LINKS), UNMAPPED_CONTRACT)

    def test_every_engine_place_field_and_flag_is_pinned(self):
        self.assertEqual({e: " ".join(lk.field + ("" if lk.checked else "~") for lk in x.links)
                          for e, x in rs.PLACE_LINKS.items()}, PINNED)
        for e, x in rs.PLACE_LINKS.items():
            for lk in x.links:
                kind = "dynamic" if lk.field.endswith("reference_name") else "warehouse"
                self.assertEqual((lk.kind, lk.line), (kind, "." in lk.field), f"{e}.{lk.field}")

    def test_role_and_grant_keys_are_the_blueprint_schemas(self):
        role = json.loads((EXAMPLES.parent / "blueprint.schema.json").read_text(encoding="utf-8"))["$defs"]["role"]
        self.assertEqual(rs._ROLE_KEYS, set(role["properties"]))
        self.assertEqual(rs._GRANT_KEYS, set(role["properties"]["permissions"]["items"]["properties"]))

    def test_native_warehouse_fields_are_checked_header_links(self):
        for (eid, field), engine in CONTRACT_NATIVE_FIELDS.items():
            if field == "warehouse":
                self.assertIn(rs.PlaceLink(engine, "warehouse", False, True), rs.PLACE_LINKS[eid].links, eid)

    def test_shipped_gates_are_closed_and_codes_are_closed_lists(self):
        self.assertEqual((rs.GUARDED_ENTITIES, rs.ITEM_SHOWN_LIST_BUILT, rs.SCOPE_GATES_PASSED), (frozenset(), False, False))
        src = pathlib.Path(rs.__file__).read_text(encoding="utf-8")
        self.assertLessEqual(set(re.findall(r'ScopeRefusal\("([a-z_]+)"\)', src)), rs.REFUSALS)
        self.assertEqual(set(re.findall(r'return \(?3, "([a-z_]+)"', src)) | {"entity_not_reviewed"}, rs.REASONS)
        for code in rs.REASONS | rs.REFUSALS:
            self.assertRegex(code, r"^[a-z_]+$")
            self.assertNotRegex(code, "frappe|erpnext")
        with self.assertRaises(ValueError):
            rs.ScopeRefusal("no_limit")

    def test_every_mapped_entity_is_withheld_today_with_its_reviewed_reason(self):
        for kind, place in (("warehouse", "wh_a"), ("branch", "br_a"), ("department", "dep_a")):
            got = rs.plan_role(cfg(role(stype=kind, values=[place], entities=sorted(rs.PLACE_LINKS))), "r")
            self.assertEqual({v.entity: (v.klass, v.reason, v.rows) for v in got},
                             {e: (3, expected_reason(e, kind), ()) for e in rs.PLACE_LINKS}, kind)


class UnlimitedTests(unittest.TestCase):
    def test_company_and_own_records_have_no_place_limit(self):
        for stype in ("company", "own_records"):
            got = rs.plan_role(cfg(role(stype=stype, values=None, entities=["customer", "widget"]), entities=["widget"]), "r")
            self.assertEqual([(v.entity, v.doctype, v.klass, v.rows, v.reason) for v in got],
                             [("customer", "Customer", None, (), None), ("widget", "Widget", None, (), None)])

    def test_company_scope_still_refuses_odd_entities_and_places(self):
        for entities, code in ((["general_ledger"], "protected_subject"), (["widget"], "entity_unknown"),
                               (["customer", "Customer"], "config_unreadable"),
                               (["customer", "customer "], "config_unreadable"),
                               (["sales_order", "sales order"], "config_unreadable"),
                               (["price_list_item", "item_price"], "definition_conflict")):
            with self.subTest(entities=entities):
                refused(self, code, rs.plan_role, cfg(role(stype="company", values=None, entities=entities),
                                                      entities=["Customer", "customer ", "sales order", "item_price"]), "r")
        for stype in ("company", "own_records"):  # review 6567356399 M1: the gateway's shape, and `null` too
            for values in (["wh_a"], [], "", 0, False, {}, None):
                with self.subTest(stype=stype, values=values):
                    odd = role(stype=stype, values=None)
                    odd["scope"]["values"] = values
                    refused(self, "scope_values_unexpected", rs.plan_role, cfg(odd), "r")
                    refused(self, "scope_values_unexpected", rs.plan_member, cfg(odd), ["r"])
            for key, value in (("value", ["wh_a"]), ("warehouses", ["wh_a"]), ("warehouse", "wh_a")):
                with self.subTest(stype=stype, key=key):
                    stray = role(stype=stype, values=None)
                    stray["scope"][key] = value
                    refused(self, "config_unreadable", rs.plan_role, cfg(stray), "r")
                    refused(self, "config_unreadable", rs.plan_member, cfg(stray), ["r"])
        place = role()
        place["scope"]["warehouses"] = ["wh_b"]  # a place kind with a stray key refuses too
        refused(self, "config_unreadable", rs.plan_role, cfg(place), "r")
        second = role(stype="company", values=None)
        second["scopes"] = [{"type": "warehouse", "values": ["wh_a"]}]
        refused(self, "config_unreadable", rs.plan_role, cfg(second), "r")
        refused(self, "config_unreadable", rs.plan_member, cfg(second), ["r"])
        extra = role(stype="company", values=None)
        extra["permissions"][0]["scope"] = {"type": "warehouse", "values": ["wh_a"]}
        refused(self, "config_unreadable", rs.plan_role, cfg(extra), "r")
        for actions in (["create"], []):  # every grant needs read, also on a company role (schema, #412)
            no_read = role(stype="company", values=None, actions=actions)
            refused(self, "action_needs_read", rs.plan_role, cfg(no_read), "r")
        bad = role(stype="own_records", values=None)
        bad["permissions"][0]["actions"] = "read"
        refused(self, "config_unreadable", rs.plan_role, cfg(bad), "r")

    def test_assigned_records_and_unknown_scopes_refuse(self):
        refused(self, "unsupported_value_type", rs.plan_role, cfg(role(stype="assigned_records", values=None)), "r")
        for scope in ({"type": "region", "values": ["wh_a"]}, {"type": ["warehouse"]}, {}, None, "warehouse"):
            bad = role()
            bad["scope"] = scope
            refused(self, "scope_unknown_kind", rs.plan_role, cfg(bad), "r")


class PlaceScopeRefusalTests(unittest.TestCase):
    def test_values_must_be_present_applied_and_of_the_scope_kind(self):
        self.assertEqual(len(rs.plan_role(cfg(role()), "r")), 1)  # allowed control
        for values, code in ((None, "scope_values_empty"), ([], "scope_values_empty"), (["wh_x"], "subject_missing"),
                             (["br_a"], "place_kind_mismatch"), (["wh_a", "wh_a"], "config_unreadable"),
                             ([["wh_a"]], "config_unreadable"), ([{"id": "wh_a"}], "config_unreadable")):
            with self.subTest(values=values):
                refused(self, code, rs.plan_role, cfg(role(values=values)), "r")

    def test_unknown_protected_or_duplicate_entities_refuse(self):
        for entities, code in ((["widget"], "entity_unknown"), (["general_ledger"], "protected_subject"),
                               (["customer", "customer"], "definition_conflict"), ([None], "config_unreadable")):
            with self.subTest(entities=entities):
                refused(self, code, rs.plan_role, cfg(role(entities=entities)), "r")

    def test_an_applied_unreviewed_entity_is_withheld_and_the_rest_stays(self):
        got = rs.plan_role(cfg(role(entities=["customer", "widget"]), entities=["widget"]), "r")
        self.assertEqual([(v.entity, v.klass, v.reason) for v in got],
                         [("customer", 3, "no_place_field"), ("widget", 3, "entity_not_reviewed")])

    def test_every_grant_of_a_place_role_needs_read(self):
        self.assertEqual(len(rs.plan_role(cfg(role(actions=["read", "update"])), "r")), 1)  # allowed control
        for actions in (["update"], []):
            refused(self, "action_needs_read", rs.plan_role, cfg(role(actions=actions)), "r")
        refused(self, "config_unreadable", rs.plan_role, cfg(role(actions=[["read"]])), "r")

    def test_unreadable_configuration_refuses(self):
        good = role()
        cases = [(None, "r"), (cfg(good), ["r"]), ({"roles": "x"}, "r"), (cfg(good), "missing"),
                 (cfg(good, good), "r"), (cfg(good, locations=[{"id": "wh_a"}]), "r"),
                 (cfg(good, locations=[{"id": ["wh_a"], "kind": "warehouse"}]), "r"),
                 (cfg(good, locations=[{"id": "wh_a", "kind": ["warehouse"]}]), "r"),
                 (cfg({**good, "permissions": "customer"}), "r")]
        for config, rid in cases:
            with self.subTest(config=config, rid=rid):
                with self.assertRaises(rs.ScopeRefusal):
                    rs.plan_role(config, rid)


class ClassOneTests(unittest.TestCase):
    """The real table has no class 1 type, so the path is exercised on a synthetic entry with the closed gates patched."""

    def plan(self, kind="warehouse", values=("wh_a", "wh_b"), entity="widget"):
        return rs.plan_role(cfg(role(stype=kind, values=values, entities=[entity])), "r")[0]

    def test_open_only_with_guard_and_gates_and_rows_per_place(self):
        with patched(SYNTH, **OPEN):
            v = self.plan()
        self.assertEqual((v.klass, v.reason), (1, None))
        self.assertEqual(v.rows, (rs.Row("Warehouse", "wh_a", "Widget", True), rs.Row("Warehouse", "wh_b", "Widget", True)))

    def test_each_gate_withholds_alone(self):
        with patched(SYNTH, SCOPE_GATES_PASSED=True):
            self.assertEqual((self.plan().klass, self.plan().reason), (3, "place_guard_missing"))
        with patched(SYNTH, GUARDED_ENTITIES=frozenset({"widget"})):
            self.assertEqual((self.plan().reason, self.plan().rows), ("scope_gates_pending", ()))
        branch = {"widget": rs.Entry("Widget", (rs.PlaceLink("branch", "branch", False, True),))}
        with patched(branch, **OPEN):
            self.assertEqual(self.plan("branch", ["br_a"]).reason, "place_no_record")

    def test_structure_withholds_even_with_every_gate_open(self):
        wh = rs.PlaceLink("set_warehouse", "warehouse", False, True)
        cases = {"no_place_field": rs.Entry("Widget", (rs.PlaceLink("branch", "branch", False, True),)),
                 "unchecked_place_field": rs.Entry("Widget", (wh, rs.PlaceLink("w2", "warehouse", False, False))),
                 "line_type": rs.Entry("Widget", (wh,), table=True), "single_type": rs.Entry("Widget", (wh,), single=True)}
        for reason, entry in cases.items():
            with self.subTest(reason=reason), patched({"widget": entry}, **OPEN):
                self.assertEqual((self.plan().klass, self.plan().reason, self.plan().rows), (3, reason, ()))

    def test_other_links_withhold_until_the_guard_covers_the_type(self):
        wh = rs.PlaceLink("set_warehouse", "warehouse", False, True)
        for reason, extra in (("other_kind_place_link", rs.PlaceLink("branch", "branch", False, True)),
                              ("dynamic_place_link", rs.PlaceLink("x.ref", "dynamic", True, False)),
                              ("line_place_link", rs.PlaceLink("items.warehouse", "warehouse", True, True))):
            entry = {"widget": rs.Entry("Widget", (wh, extra))}
            with self.subTest(reason=reason):
                with patched(entry, SCOPE_GATES_PASSED=True):
                    self.assertEqual(self.plan().reason, reason)
                with patched(entry, **OPEN):
                    self.assertEqual(self.plan().klass, 1)


class ItemTests(unittest.TestCase):
    def plan(self, actions=("read",)):
        return rs.plan_role(cfg(role(entities=["item"], actions=actions)), "r")[0]

    def test_item_is_class_two_read_only_only_when_built_and_gated(self):
        self.assertEqual(self.plan().reason, "item_fields_not_hidden")
        with patched(ITEM_SHOWN_LIST_BUILT=True):
            self.assertEqual(self.plan().reason, "scope_gates_pending")
        with patched(ITEM_SHOWN_LIST_BUILT=True, SCOPE_GATES_PASSED=True):
            self.assertEqual((self.plan().klass, self.plan().rows, self.plan().read_only), (2, (), False))
            self.assertTrue(self.plan(("read", "update")).read_only)


class MemberTests(unittest.TestCase):
    def test_an_alias_of_a_mapped_type_cannot_hide_a_conflict(self):
        for odd, real in (("sales order", "sales_order"), ("SALES ORDER", "sales_order"), ("sales  order", "sales_order"),
                          ("sales_order ", "sales_order"), ("customer ", "customer")):  # review 6567356399 M2
            with self.subTest(odd=odd):
                config = cfg(role("a", entities=[real]), role("b", "company", None, entities=[odd]), entities=[odd])
                refused(self, "config_unreadable", rs.plan_member, config, ["a", "b"])
        alias = cfg(role("a", entities=["price_list_item"]), role("b", "company", None, entities=["item_price"]),
                    entities=["item_price"])  # inside the id grammar: caught by the exact type comparison
        refused(self, "scope_conflict", rs.plan_member, alias, ["a", "b"])
        ok = cfg(role("a", entities=["sales_order"]), role("b", "company", None, entities=["customer"]))
        self.assertEqual(len(rs.plan_member(ok, ["a", "b"])), 2)  # allowed control

    def test_mixed_scopes_on_a_shared_type_refuse(self):
        for other in (role("b", values=["wh_b"]), role("b", "own_records", None), role("b", "company", None),
                      role("b", "branch", ["br_a"])):
            with self.subTest(other=other["scope"]):
                refused(self, "scope_conflict", rs.plan_member, cfg(role("a"), other), ["a", "b"])

    def test_identical_scopes_and_disjoint_types_pass_and_share_rows(self):
        same = cfg(role("a", values=["wh_a", "wh_b"]), role("b", values=["wh_b", "wh_a"], entities=["customer", "item"]))
        self.assertEqual(len(rs.plan_member(same, ["a", "b"])), 3)
        disjoint = cfg(role("a"), role("b", "company", None, entities=["supplier"]))
        self.assertEqual([v.scope for v in rs.plan_member(disjoint, ["a", "b"])], ["warehouse", "company"])
        with patched(SYNTH, **OPEN):
            both = cfg(role("a", entities=["widget"]), role("b", entities=["widget", "customer"]))
            self.assertEqual(rs.member_rows(rs.plan_member(both, ["a", "b"])), (rs.Row("Warehouse", "wh_a", "Widget"),))

    def test_member_input_must_be_a_list_of_known_unique_roles(self):
        for ids in ([], ["a", "a"], "a", [1], ["a", "zz"]):
            with self.subTest(ids=ids), self.assertRaises(rs.ScopeRefusal):
                rs.plan_member(cfg(role("a")), ids)
