"""BPL-033, Q-968 point 2 (answered on both sides): an entity of a built-in (mapped) type may carry a list only when the reviewed
mapping names it (`parent.relation`, `parent.engineField`) and it points to that child entity. The engine already has that
list, so the step applies and nothing is written for it. Every other inline list on a mapped type (point 2), and an
inline single reference there (point 1 and the first sentence of contract 5.4: no engine field is made), is refused before
any write (`unsupported_value_type`) at plan, at the readiness check and on the execute path, where before it was
answered "applied" with nothing written. A removal whose undo would be such a refused step is refused too, so a later
failing step cannot lock the site, except where the undo only puts back single references `relation.add` wrote and the
engine still holds as this adapter placed them (read on the engine). Offline, on the simulated engine. Synthetic
data only.
"""
from __future__ import annotations

import json
import unittest
from unittest import mock

from change_engine.adapter import FrappeBackendError, make_frappe_adapter
from change_engine.adapter.frappe_backend import not_written_settings, unbuilt_definition_reason
from change_engine.adapter.mapping import CONTRACT_CHILD_LISTS, ENTITY_TO_DOCTYPE, mapped_child_list
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (
    TENANT,
    backend_for,
    doctype_names,
    engine,
    entity,
    setUpModule,  # noqa: F401  (starts the test environment patch)
    tearDownModule,  # noqa: F401
    written_state,
)
from change_engine.tests.test_bpl_033_nothing_ignored import (
    APPROVALS,
    OLD_CODE,
    OWNER,
    UndoSite,
    artifact,
    child_lines,
    engine_view,
    entity_add,
    entity_quarantine,
    full_step,
    relation,
    revision,
    with_relations,
)
from change_engine.tests.test_bpl_041_check_ready_refusals import entity_step, no_writes

LABELS = {"en": "Lines", "ar": "Lines"}
PAIRS = {"sales_order": "sales_order_line", "delivery_note": "delivery_note_line", "sales_invoice": "sales_invoice_line",
         "purchase_order": "purchase_order_line", "purchase_receipt": "purchase_receipt_line",
         "purchase_invoice": "purchase_invoice_line"}


def lines(target: str, **over) -> dict:
    """The trading template's list, as `services/discovery/templates/trading-distribution` writes it."""
    return {"id": "lines", "target": target, "cardinality": "many", "kind": "child_table", "required": True,
            "onDelete": "cascade", "labels": LABELS, **over}


def order(*relations: dict, entity_id: str = "sales_order") -> dict:
    return with_relations(entity(entity_id, ("memo", "string")), *relations)


GOOD = lines("sales_order_line")
# Each case: (name, the entity.add definition). Every one is refused with `unsupported_value_type`, nothing written.
REFUSED = [
    ("the right name with another child entity", order(lines("item"))),
    ("the right name with the child of another parent", order(lines("purchase_order_line"))),
    ("the right child under another name", order({**GOOD, "id": "items"})),
    ("the right child under a near name", order({**GOOD, "id": "line"})),
    ("a parent the mapping names no list for", order(lines("sales_order_line"), entity_id="customer")),
    ("a mapped child that names no parent (price list)", order(lines("price_list_item"), entity_id="price_list")),
    ("two lists, one of them right", order(GOOD, {**lines("item"), "id": "extra"})),
    ("the right list twice", order(GOOD, GOOD)),
    ("many to many", order({**GOOD, "kind": "many_to_many"})),
    ("a single reference", order({**GOOD, "kind": "reference", "cardinality": "one"})),
    ("a child table of cardinality one", order({**GOOD, "cardinality": "one"})),
    ("no kind (a reference by the schema default)", order({k: v for k, v in GOOD.items() if k != "kind"})),
    ("no cardinality", order({k: v for k, v in GOOD.items() if k != "cardinality"})),
    ("another letter case in the name", order({**GOOD, "id": "Lines"})),
    ("another letter case in the child", order(lines("Sales_Order_Line"))),
    ("a hidden character in the name", order({**GOOD, "id": "lines\u200b"})),
    ("a hidden character in the child", order(lines("sales_order_line\u200b"))),
    ("a space around the name", order({**GOOD, "id": " lines"})),
    ("a name that is not text", order({**GOOD, "id": ["lines"]})),
    ("a list entry that is not an object", order("lines")),
    ("relations that are not a list", {**order(), "relations": {"lines": GOOD}}),
]


class TestTheMappingTable(unittest.TestCase):
    def test_it_is_the_contract_mapping_files_child_entries(self) -> None:
        """Every child entry of contracts/examples/engine-mapping-*.json with a `parent`, both ways: same parent, relation,
        child and engine field, and the child's engine type is the reviewed mapping's."""
        found = {}
        for path in sorted((bpl027.REPO_ROOT / "contracts" / "examples").glob("engine-mapping-*.json")):
            for ent in json.loads(path.read_text(encoding="utf-8"))["entities"]:
                if ent.get("parent"):
                    par = ent["parent"]
                    found[(par["blueprintEntity"], par["relation"])] = (ent["blueprintEntity"], par["engineField"])
                    self.assertEqual(ENTITY_TO_DOCTYPE.get(ent["blueprintEntity"]), ent["engineDocType"])
        self.assertEqual(CONTRACT_CHILD_LISTS, found)
        self.assertEqual({p: c for (p, _), (c, _) in CONTRACT_CHILD_LISTS.items()}, PAIRS)
        # the bench test reads these six on the engine (test_bpl_027 test_05); its literal table agrees with this one
        self.assertEqual({ENTITY_TO_DOCTYPE[p]: (fld, ENTITY_TO_DOCTYPE[c]) for (p, _), (c, fld) in CONTRACT_CHILD_LISTS.items()},
                         bpl027.ENGINE_LINE_LISTS)

    def test_a_child_with_no_reviewed_mapping_is_refused(self) -> None:
        self.assertTrue(mapped_child_list("sales_order", GOOD))
        with mock.patch.dict(ENTITY_TO_DOCTYPE):
            del ENTITY_TO_DOCTYPE["sales_order_line"]
            self.assertFalse(mapped_child_list("sales_order", GOOD))
            self.assertEqual(unbuilt_definition_reason(entity_step(1, order(GOOD))), "unsupported_value_type")


class TestRefusedBeforeAnyWrite(unittest.TestCase):
    def assert_refused(self, err: FrappeBackendError, name: str) -> None:
        self.assertEqual((err.code, err.details.get("reasonCode")), ("plan_rejected", "unsupported_value_type"), name)
        self.assertTrue(err.side_effect_free, name)

    def test_the_step_alone(self) -> None:
        for name, defn in REFUSED:
            with self.subTest(name):
                self.assertEqual(unbuilt_definition_reason(entity_step(1, defn)), "unsupported_value_type", name)

    def test_readiness(self) -> None:
        for name, defn in REFUSED:
            with self.subTest(name):
                eng = engine()
                with no_writes(self, eng):
                    with self.assertRaises(FrappeBackendError) as err:
                        backend_for(eng).check_ready(TENANT, [entity_step(1, defn)])
                self.assert_refused(err.exception, name)

    def test_execute(self) -> None:
        for name, defn in REFUSED:
            with self.subTest(name):
                eng = engine()
                before, types = written_state(eng), doctype_names(eng)
                with self.assertRaises(FrappeBackendError) as err:
                    backend_for(eng).execute_step(TENANT, entity_step(1, defn))
                self.assert_refused(err.exception, name)
                self.assertEqual((written_state(eng), doctype_names(eng)), (before, types), name)


class TestTheNamedListApplies(unittest.TestCase):
    def test_each_mapped_list_applies_and_writes_nothing_for_it(self) -> None:
        """The six lists the mapping names, as the trading template writes them, and with the schema's other values of
        `required` and `onDelete` (not written either way: listed, below). The engine gets the added field, no field
        for the list."""
        for parent, child in PAIRS.items():
            for over in ({}, {"required": False, "onDelete": "restrict"}, {"labels": {"en": "x"}}):
                with self.subTest(parent=parent, over=over):
                    eng = engine()
                    step = entity_step(1, order(lines(child, **over), entity_id=parent))
                    self.assertIsNone(unbuilt_definition_reason(step))
                    backend = backend_for(eng)
                    with no_writes(self, eng):
                        backend.check_ready(TENANT, [step])
                    backend.execute_step(TENANT, step)
                    meta = eng.get_meta(ENTITY_TO_DOCTYPE[parent])
                    self.assertIsNotNone(meta.get_field("custom_memo"))
                    self.assertIsNone(meta.get_field("custom_lines"))

    def test_the_accepted_list_is_listed_as_not_written(self) -> None:
        step = {**entity_step(1, order(GOOD)), "pointer": "/entities/sales_order"}
        self.assertIn(("/entities/sales_order", "/relations", "inline_relations"), not_written_settings(step))

    def test_a_list_added_later_stays_refused(self) -> None:
        """`relation.add` of the named list (an 0.4.0 artifact) is not opened by Q-968: its undo would remove the engine's
        own list. Nor is `relation.quarantine` of it."""
        for kind in ("relation.add", "relation.quarantine"):
            with self.subTest(kind):
                self.assertEqual(unbuilt_definition_reason(relation(kind, "sales_order", GOOD)), "unsupported_value_type")


PRICE_LIST = order(lines("price_list_item"), entity_id="price_list")  # answered applied before this change
PURCHASE_ORDER = order(lines("purchase_order_line"), entity_id="purchase_order")


class TestExistingSites(UndoSite):
    """What a site built before this change sees, and the undo paths of the accepted list."""

    def test_a_removal_whose_undo_would_be_refused_is_refused_at_plan(self) -> None:
        """An older site holds `price_list` with a list the mapping does not name. Removing the type (with a later step
        that fails) would re-add it by a step that is now refused, and lock the site: refused before any write."""
        self.legacy_site([[], [entity_add(PRICE_LIST)]])
        self.assert_refused_at_plan(self.forward(entity_quarantine(PRICE_LIST), entity_add(PRICE_LIST, seq=2)))

    def test_rolling_back_the_old_build_is_refused_at_plan(self) -> None:
        self.legacy_site([[], [entity_add(PRICE_LIST)]])
        self.assert_refused_at_plan(self.built[1], operation="rollback")

    def test_a_later_plan_that_does_not_touch_it_still_applies(self) -> None:
        self.legacy_site([[], [entity_add(PRICE_LIST)]])
        wh_b = {"id": "wh_b", "kind": "warehouse", "labels": LABELS}
        fwd = artifact([full_step(1, "location.upsert", "/locations/wh_b", wh_b, 3)], base=revision(self.revision),
                       target=self.revision + 1)
        self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_lists_later_plan")["status"], "applied")

    def test_the_stored_old_answer_is_only_replayed(self) -> None:
        """The same apply sent again with its key gets the stored answer back (contract section 7) and runs nothing; the
        same artifact planned again is refused (its base is no longer the site's), nothing written."""
        self.legacy_site([[]], old_code=False)
        fwd = artifact([entity_add(PRICE_LIST, seq=1)], base=revision(1), target=2)
        with OLD_CODE:
            token = self.call("plan", {"artifact": fwd})["planToken"]
            request = {"idempotencyKey": "idemp_bpl033_lists_replay", "artifact": fwd, "planToken": token, "approvals": APPROVALS}
            first = self.call("apply", request)
        self.assertEqual(first["status"], "applied")
        before = engine_view(self.eng)
        self.assertEqual(self.call("apply", request), first)
        self.assertEqual(engine_view(self.eng), before)
        res = self.adapter.call("plan", bpl027.ctx(), {"artifact": fwd})
        self.assertEqual(res.get("error", {}).get("code"), "base_revision_mismatch", res)
        self.assertEqual(engine_view(self.eng), before)

    def test_the_accepted_list_compensates_and_rolls_back(self) -> None:
        """A new site: `purchase_order` with its named list is applied, removed with a later step that fails
        (compensated), and rolled back (applied). The engine ends as it does for the same type with no list: the list
        writes nothing, ever. (Compensating a mapped type's removal leaves value-0 property setters, list or not: older.)"""
        views = {}
        for name, defn in (("list", PURCHASE_ORDER), ("no list", order(entity_id="purchase_order"))):
            for run in ("compensate", "rollback"):
                self.setUp()
                self.legacy_site([[], [entity_add(defn)]], old_code=False)
                fwd = self.forward(entity_quarantine(defn), entity_add(defn, seq=2))
                if run == "compensate":
                    self.adapter.fault("execute", step_seq=2)
                out = self.run_artifact(fwd, "idemp_bpl033_lists_forward")
                if run == "rollback":
                    out = self.run_artifact(fwd, "idemp_bpl033_lists_rollback", operation="rollback")
                want = ("compensated" if run == "compensate" else "applied", "ready")
                self.assertEqual((out["status"], out["site"]["state"]), want, (name, out))
                views[(name, run)] = engine_view(self.eng)
                self.assertNotIn("custom_lines", [f[1] for f in views[(name, run)]["fields"]])
        for run in ("compensate", "rollback"):
            self.assertEqual(views[("list", run)], views[("no list", run)], run)

    def test_a_refused_type_rolls_back_nothing(self) -> None:
        """A plan whose second step is refused: rejected at plan, nothing written, the site stays ready; the earlier
        build still rolls back."""
        self.legacy_site([[], [entity_add(PURCHASE_ORDER)]], old_code=False)
        before = engine_view(self.eng)
        refused = artifact([entity_add(order(lines("item")), seq=1)], base=revision(self.revision),
                           target=self.revision + 1)
        plan = self.call("plan", {"artifact": refused})
        self.assertEqual([(s["seq"], s.get("reasonCode")) for s in plan["steps"] if s["disposition"] == "blocked"],
                         [(1, "unsupported_value_type")], plan)
        out = self.run_artifact(refused, "idemp_bpl033_lists_refused_apply")
        self.assertEqual((out["status"], self.site_state(), engine_view(self.eng)), ("rejected", "ready", before), out)
        back = self.run_artifact(self.built[1], "idemp_bpl033_lists_rollback_earlier", operation="rollback")
        self.assertEqual((back["status"], back["site"]["state"]), ("applied", "ready"), back)

    def test_restoring_a_type_an_older_site_removed_is_refused_with_nothing_written(self) -> None:
        """An older site removed `price_list` with its refused list (the old code let the removal through). Rolling that
        removal back would re-add the list: the plan lets a restore of what the record retained through, so readiness
        refuses it, before any write; the site stays ready."""
        self.legacy_site([[], [entity_add(PRICE_LIST)]])
        fwd = self.forward(entity_quarantine(PRICE_LIST), entity_add(PRICE_LIST, seq=2))
        with OLD_CODE:
            self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_lists_old_removal")["status"], "applied")
        before = engine_view(self.eng)
        out = self.run_artifact(fwd, "idemp_bpl033_lists_restore_refused", operation="rollback")
        self.assertEqual((out["status"], out["error"]["details"].get("reasonCode")),
                         ("failed_clean", "unsupported_value_type"), out)
        self.assertEqual((engine_view(self.eng), self.site_state()), (before, "ready"))


CUSTOMER = entity("customer", ("vat_number", "string"))
HELD = with_relations(CUSTOMER, OWNER)  # the record of `customer` after `relation.add` of OWNER
BUYER = {**OWNER, "id": "buyer"}


class TestReferencesThisBackendWrote(UndoSite):
    """A mapped type whose record holds a single reference that `relation.add`
    really wrote (a Link this adapter placed) is removed, undone, rolled back and restored as before, the Link and its
    values untouched. Every list the mapping does not name stays refused, and so does a removal whose undo could not be
    built (the engine does not hold the reference as this adapter placed it): at plan, before any write."""

    def build(self, held: dict = HELD, ref: dict = OWNER, old: bool = False) -> None:
        """The type built (with `old`, on the code from before this rule), then `ref` added by `relation.add` today: a real Link."""
        field = "memo" if held["id"] != "customer" else "vat_number"
        self.legacy_site([[entity_add(with_relations(entity(held["id"], (field, "string")),
                                                     *[r for r in held["relations"] if r is not ref]))]], old_code=old)
        fwd = artifact([relation("relation.add", held["id"], ref)], base=revision(self.revision), target=self.revision + 1)
        self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_refs_reference_added")["status"], "applied")
        self.revision += 1
        self.held = held
        self.rows = self.eng.current_site_db().rows
        self.rows.setdefault("tabCustomer", {})["CUST-0001"] = {"name": "CUST-0001", "custom_owner": "CUST-0002"}

    def link_row(self, name: str = "Customer-custom_owner") -> dict:
        return json.loads(json.dumps(self.rows["tabCustom Field"][name], default=str))

    def entities(self) -> list:
        return self.call("export_config", {})["export"]["sections"]["entities"]

    def removal(self, held: dict | None = None) -> dict:
        held = held or self.held
        return self.forward(entity_quarantine(held), entity_add(held, seq=2))

    def test_removed_undone_rolled_back_and_restored(self) -> None:
        """Each run ends with the record as before and the Link field row (with its creation) and its value as before;
        the engine view differs from the start only as the same run without the reference does (value-0 setters that
        compensating a mapped type's removal leaves, older than this change)."""
        added = {}
        for with_ref in (True, False):
            for run in ("compensate", "rollback", "restore"):
                self.setUp()
                if with_ref:
                    self.build()
                else:
                    self.legacy_site([[entity_add(CUSTOMER)], []], old_code=False)
                    self.held = CUSTOMER
                before, record = engine_view(self.eng), self.entities()
                link = self.link_row() if with_ref else None
                fwd = self.removal()
                if run == "compensate":
                    self.adapter.fault("execute", step_seq=2)
                out = self.run_artifact(fwd, "idemp_bpl033_refs_removal")
                self.assertEqual(out["status"], "compensated" if run == "compensate" else "applied", (with_ref, run, out))
                if run == "rollback":
                    out = self.run_artifact(fwd, "idemp_bpl033_refs_rollback", operation="rollback")
                elif run == "restore":
                    again = artifact([entity_add(self.held, seq=1)], base=revision(8), target=9)
                    out = self.run_artifact(again, "idemp_bpl033_refs_restore")
                self.assertEqual(self.site_state(), "ready", (with_ref, run))
                self.assertIn(out["status"], ("compensated", "applied"), (with_ref, run, out))
                after = engine_view(self.eng)
                self.assertEqual((after["types"], after["fields"]), (before["types"], before["fields"]), (with_ref, run))
                self.assertEqual(self.entities(), record, (with_ref, run))
                added[(with_ref, run)] = set(after["setters"]) - set(before["setters"])
                self.assertEqual(set(before["setters"]) - set(after["setters"]), set(), (with_ref, run))
                if with_ref:
                    self.assertEqual(self.link_row(), link, run)
                    self.assertEqual(self.rows["tabCustomer"]["CUST-0001"]["custom_owner"], "CUST-0002", run)
        for run in ("compensate", "rollback", "restore"):
            self.assertEqual(added[(True, run)], added[(False, run)], run)

    def test_a_named_list_and_a_held_reference(self) -> None:
        """`purchase_order` with its named list, then a reference added by `relation.add`: removed and rolled back."""
        held = with_relations(entity("purchase_order", ("memo", "string")), lines("purchase_order_line"), BUYER)
        self.build(held, BUYER)
        before = engine_view(self.eng)
        fwd = self.removal()
        self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_refs_mixed_apply")["status"], "applied")
        back = self.run_artifact(fwd, "idemp_bpl033_refs_mixed_back", operation="rollback")
        self.assertEqual((back["status"], engine_view(self.eng)["fields"]), ("applied", before["fields"]), back)

    def test_a_held_reference_and_an_invented_list_on_an_older_site(self) -> None:
        """An older site built `customer` with a list no mapping names; a reference is added later. The removal and the
        rollback of the reference's plan keep working only where nothing refused is re-added: the type's removal is
        refused at plan, and so is the rollback of its build."""
        held = with_relations(CUSTOMER, lines("item"), OWNER)
        self.build(held, OWNER, old=True)
        self.assert_refused_at_plan(self.removal())
        self.assertEqual(self.rows["tabCustom Field"]["Customer-custom_owner"]["fieldtype"], "Link")

    def test_an_inline_reference_the_engine_never_held_is_refused_at_plan(self) -> None:
        """An older site built `customer` with an inline reference (answered applied, no field written): its removal
        would be undone by a step that adds a Link the engine never held, refused at plan."""
        self.legacy_site([[], [entity_add(HELD)]])
        self.assertIsNone(self.eng.get_meta("Customer").get_field("custom_owner"))
        self.assert_refused_at_plan(self.removal(HELD))
        self.assert_refused_at_plan(self.built[1], operation="rollback")

    def test_a_link_this_adapter_did_not_place_is_refused_at_plan(self) -> None:
        """The same field name made again by hand (a new creation), another target, or a field that is hidden: refused."""
        changes = {"made again by hand": ("creation", "2030-01-01 00:00:00.000001"),
                   "another target": ("options", "Item"), "hidden": ("hidden", 1), "not a link": ("fieldtype", "Data")}
        for name, (key, value) in changes.items():
            with self.subTest(name):
                self.setUp()
                self.build()
                self.rows["tabCustom Field"]["Customer-custom_owner"][key] = value
                self.assert_refused_at_plan(self.removal())

    def test_a_step_that_leaves_out_a_reference_the_record_holds_is_refused_at_plan(self) -> None:
        """The plan's engine read covers the step's own definition, the undo re-adds the record's: they must agree."""
        self.build()
        self.assert_refused_at_plan(self.forward(entity_quarantine(CUSTOMER), entity_add(CUSTOMER, seq=2)))

    def test_the_link_gone_before_the_rollback_fails_clean(self) -> None:
        """Removed, then the Link deleted or hidden by hand: the rollback is refused at readiness, nothing written."""
        for name in ("deleted", "hidden"):
            with self.subTest(name):
                self.setUp()
                self.build()
                fwd = self.removal()
                self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_refs_gone_apply")["status"], "applied")
                if name == "deleted":
                    self.rows["tabCustom Field"].pop("Customer-custom_owner")
                else:
                    self.rows["tabCustom Field"]["Customer-custom_owner"]["hidden"] = 1
                before = engine_view(self.eng)
                out = self.run_artifact(fwd, "idemp_bpl033_refs_gone_back", operation="rollback")
                self.assertEqual((out["status"], out["error"]["details"].get("reasonCode")),
                                 ("failed_clean", "unsupported_value_type"), out)
                self.assertEqual((engine_view(self.eng), self.site_state()), (before, "ready"))

    def test_a_step_whose_reference_differs_from_what_relation_add_writes_is_refused_at_plan(self) -> None:
        """The removal's own definition names the reference with a delete rule the engine's Link does not hold
        (`cascade`), or twice: the plan's engine read covers only references as `relation.add` writes them, each once."""
        cases = {"another delete rule": with_relations(CUSTOMER, {**OWNER, "onDelete": "cascade"}),
                 "the reference twice": with_relations(CUSTOMER, OWNER, OWNER)}
        for name, defn in cases.items():
            with self.subTest(name):
                self.setUp()
                self.build()
                self.assert_refused_at_plan(self.forward(entity_quarantine(defn), entity_add(HELD, seq=2)))

    def test_the_link_deleted_during_a_run_leaves_recovery_required(self) -> None:
        """A person deletes the Link on the engine after the type's removal ran and before its compensation: the
        compensation's re-add is refused on the engine read and the site is `recovery_required` (kept, README)."""
        self.build()
        fwd = self.removal()
        original = self.backend.execute_step

        def execute_then_delete(tenant_id, step, *args, **kwargs):
            original(tenant_id, step, *args, **kwargs)
            if step.get("kind") == "entity.quarantine":
                self.rows["tabCustom Field"].pop("Customer-custom_owner")

        self.adapter.fault("execute", step_seq=2)
        with mock.patch.object(self.backend, "execute_step", side_effect=execute_then_delete):
            out = self.run_artifact(fwd, "idemp_bpl033_refs_deleted_during_run")
        self.assertEqual((out["status"], self.site_state()), ("recovery_required", "recovery_required"), out)

    def test_the_reference_and_its_type_removed_in_one_plan_is_refused_at_plan(self) -> None:
        """Refused at plan either way, no lock. When the type's definition still names the reference, execute would find
        the Link hidden by the earlier step and refuse, so the plan refuses it first. When it does not, the plan judges
        the record as it stood before the run, which still holds the reference. Two plans work. Today's compiler emits
        only the `entity.quarantine` for a type's removal (`test_a_compiled_removal_...`)."""
        for held in (HELD, CUSTOMER):
            with self.subTest(with_reference=held is HELD):
                self.setUp()
                self.build()
                inverse = artifact([entity_add(held, seq=1), relation("relation.add", "customer", OWNER, seq=2)],
                                   kind="inverse", base=revision(8), target=self.revision)
                fwd = artifact([relation("relation.quarantine", "customer", OWNER),
                                {**entity_quarantine(held), "seq": 2}], base=revision(self.revision), target=8,
                               inverse=inverse)
                plan = self.call("plan", {"artifact": fwd})
                self.assertEqual([(s["seq"], s.get("reasonCode")) for s in plan["steps"] if s["disposition"] == "blocked"],
                                 [(2, "unsupported_value_type")], plan)
                self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_refs_one_plan")["status"], "rejected")
        self.setUp()
        self.build()
        first = artifact([relation("relation.quarantine", "customer", OWNER)], base=revision(self.revision),
                         target=self.revision + 1, inverse=artifact([relation("relation.add", "customer", OWNER)],
                                                                    kind="inverse", base=revision(self.revision + 1),
                                                                    target=self.revision))
        self.assertEqual(self.run_artifact(first, "idemp_bpl033_refs_two_first")["status"], "applied")
        self.revision += 1
        self.assertEqual(self.entities()[0].get("relations") or [], [])
        second = artifact([entity_quarantine(CUSTOMER)], base=revision(self.revision), target=self.revision + 1,
                          inverse=artifact([entity_add(CUSTOMER, seq=1)], kind="inverse",
                                           base=revision(self.revision + 1), target=self.revision))
        self.assertEqual(self.run_artifact(second, "idemp_bpl033_refs_two_second")["status"], "applied")

    def test_a_fresh_add_with_a_reference_stays_refused_even_where_the_engine_holds_it(self) -> None:
        """A new `entity.add` is judged on the step alone at plan: a reference inline on a mapped type is refused there,
        whatever the engine holds; only the undo of a removal (a restore the record retained) reads the engine."""
        self.build()
        step = entity_add(with_relations(entity("customer", ("note", "string")), OWNER), seq=1)
        self.assertEqual(unbuilt_definition_reason(step), "unsupported_value_type")
        self.assertEqual(self.backend.unbuilt_reason(step), "unsupported_value_type")

    def test_a_label_that_differs_in_the_step_still_removes(self) -> None:
        """The plan compares a reference of the record with the step's by id and target (kind, cardinality and delete
        rule are checked on both): a label changed in the step alone does not block the removal."""
        self.build()
        relabelled = with_relations(CUSTOMER, {**OWNER, "labels": {"en": "Owner (old)", "ar": "Owner"}})
        fwd = self.forward(entity_quarantine(relabelled), entity_add(HELD, seq=2))
        self.adapter.fault("execute", step_seq=2)
        self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_refs_label")["status"], "compensated")

    def test_a_failure_after_the_re_add_compensates(self) -> None:
        """The re-add is not the last step: a rollback, and a plan that restores the type, fail after it. Compensation
        removes the type again (its undo, `entity.quarantine` of the record's definition, reads the engine too), the site
        is ready and the Link row is unchanged."""
        clerk = {"id": "clerk", "labels": LABELS, "scope": {"type": "own_records"},
                 "permissions": [{"entity": "customer", "actions": ["read"]}]}
        role_up = full_step(2, "role.upsert", "/roles/clerk", clerk, 7, impact="access")
        role_off = full_step(1, "role.disable", "/roles/clerk", clerk, 14, impact="access")
        for run in ("rollback", "restore"):
            with self.subTest(run):
                self.setUp()
                self.build()
                link = self.link_row()
                if run == "rollback":
                    up = artifact([role_up], base=revision(self.revision), target=self.revision + 1)
                    self.assertEqual(self.run_artifact(up, "idemp_bpl033_refs_role")["status"], "applied")
                    self.revision += 1
                    fwd = artifact([role_off, {**entity_quarantine(HELD), "seq": 2}], base=revision(self.revision),
                                   target=8, inverse=artifact([entity_add(HELD, seq=1), role_up], kind="inverse",
                                                              base=revision(8), target=self.revision))
                    self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_refs_removal")["status"], "applied")
                    before = engine_view(self.eng)
                    self.adapter.fault("execute", step_seq=2)
                    out = self.call("rollback", {"idempotencyKey": "idemp_bpl033_refs_back_fails", "forwardArtifact": fwd,
                                                 "reason": "owner_request",
                                                 "approvals": {"rollbackApproved": "01J00000000000000000000060",
                                                               "gateApproved": APPROVALS["gateApproved"]}})
                else:
                    gone = artifact([entity_quarantine(HELD)], base=revision(self.revision), target=self.revision + 1,
                                    inverse=artifact([entity_add(HELD, seq=1)], kind="inverse",
                                                     base=revision(self.revision + 1), target=self.revision))
                    self.assertEqual(self.run_artifact(gone, "idemp_bpl033_refs_gone")["status"], "applied")
                    before = engine_view(self.eng)
                    again = artifact([entity_add(HELD, seq=1), role_up], base=revision(self.revision + 1),
                                     target=self.revision + 2)
                    self.adapter.fault("execute", step_seq=2)
                    out = self.run_artifact(again, "idemp_bpl033_refs_again_fails")
                self.assertEqual((out["status"], self.site_state()), ("compensated", "ready"), out)
                after = engine_view(self.eng)
                self.assertEqual((after["types"], after["fields"]), (before["types"], before["fields"]))
                self.assertEqual(self.link_row(), link)

    def test_the_bench_removal_of_a_type_holding_a_reference_offline(self) -> None:
        """The twin of bench test_22 (`held_reference_removal`), on the simulated engine with the bench fixture, in the
        bench's order: test_22's own reference added to price_list and rolled back (a hidden Link, a retained relation),
        then price_list gets another reference, a stored value, is removed and the removal rolled back; the Link's row
        and the value are unchanged after each run; then the reference's change is rolled back to v1."""
        self.adapter = make_frappe_adapter(simulated=True, test_hooks=True)
        self.backend, self.eng = self.adapter.frappe_backend, self.adapter.frappe_backend._frappe_factory()
        bp = bpl027.apply_ready(bpl027.load_fixture())
        art = bpl027.compile_for_adapter(bp)
        self.call("provision_site", {"idempotencyKey": "idemp_bpl033_bench_twin_prov", "siteClass": "sandbox",
                                     "engineTarget": art["engineTarget"], "blueprintId": art["blueprint"]["id"],
                                     "countryPack": "sa"})
        approvals = bpl027.TestBpl027FixtureRealAdapter.FWD_APPROVALS
        back = bpl027.TestBpl027FixtureRealAdapter.BACK_APPROVALS

        def run(a: dict, key: str) -> dict:
            token = self.call("plan", {"artifact": a})["planToken"]
            out = self.call("apply", {"idempotencyKey": key, "artifact": a, "planToken": token, "approvals": approvals})
            self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
            return out

        v1 = run(art, "idemp_bpl033_bench_twin_v1")
        # as on the bench, test_22's own change first: `default_supplier` added to price_list and rolled back (hidden)
        rel = {"id": "default_supplier", "target": "supplier", "kind": "reference", "cardinality": "one", "labels": LABELS}
        pointer = "/entities/price_list/relations/default_supplier"
        v2 = {"hash": "sha256:" + "a" * 64, "revision": art["blueprint"]["target"]["revision"] + 1}

        def step(kind: str, phase: int, impact: str, ddl: str) -> dict:
            return {"seq": 1, "phase": phase, "kind": kind, "pointer": pointer, "impact": impact, "ddlImpact": ddl,
                    "reversible": True, "params": {"definition": rel}, "sourceOps": [pointer],
                    "subject": {"kind": "relation", "id": rel["id"], "parents": [{"kind": "entity", "id": "price_list"}]}}

        first = bpl027.one_step_artifact(art, "forward", art["blueprint"]["target"], v2,
                                         step("relation.add", 5, "data_shape", "additive"), "exists",
                                         bpl027.one_step_artifact(art, "inverse", v2, art["blueprint"]["target"],
                                                                  step("relation.quarantine", 15, "destructive", "none"),
                                                                  "quarantined"))
        run(first, "idemp_bpl033_bench_twin_t22")
        out = self.call("rollback", {"idempotencyKey": "idemp_bpl033_bench_twin_t22_back", "forwardArtifact": first,
                                     "reason": "owner_request", "approvals": back})
        self.assertEqual((out["status"], out["exportHash"]), ("applied", v1["exportHash"]), out)
        self.assertEqual(self.eng.get_meta("Price List").get_field("custom_default_supplier").hidden, 1)
        art_b, art_c = bpl027.held_reference_removal(art, bp)
        out_b = run(art_b, "idemp_bpl033_bench_twin_add")
        rows = self.eng.current_site_db().rows
        rows.setdefault("tabPrice List", {})["PL-0001"] = {"name": "PL-0001", "custom_bench_owner_ref": "CUST-0002"}
        link = json.dumps(rows["tabCustom Field"]["Price List-custom_bench_owner_ref"], default=str, sort_keys=True)

        def unchanged() -> None:
            self.assertEqual(json.dumps(rows["tabCustom Field"]["Price List-custom_bench_owner_ref"], default=str,
                                        sort_keys=True), link)
            self.assertEqual(rows["tabPrice List"]["PL-0001"]["custom_bench_owner_ref"], "CUST-0002")

        run(art_c, "idemp_bpl033_bench_twin_remove")
        unchanged()
        out = self.call("rollback", {"idempotencyKey": "idemp_bpl033_bench_twin_back", "forwardArtifact": art_c,
                                     "reason": "owner_request", "approvals": back})
        self.assertEqual((out["status"], out["exportHash"]), ("applied", out_b["exportHash"]), out)
        unchanged()
        out = self.call("rollback", {"idempotencyKey": "idemp_bpl033_bench_twin_add_back", "forwardArtifact": art_b,
                                     "reason": "owner_request", "approvals": back})
        self.assertEqual((out["status"], out["exportHash"]), ("applied", v1["exportHash"]), out)

    def test_a_compiled_removal_applies_compensates_and_rolls_back(self) -> None:
        """The real compiler (BPL-004) on the trading fixture: `price_list_item` (mapped) gets a reference by
        `relation.add`, then the type and a warehouse are removed. The compiler emits one `entity.quarantine` carrying the
        reference and, in the inverse, one `entity.add` carrying it. A fault on the warehouse step compensates; the apply
        and its rollback then run; the Link row is unchanged throughout."""
        ref = {"id": "owner_ref", "target": "customer", "cardinality": "one", "kind": "reference", "labels": LABELS}
        rev_a = bpl027.apply_ready(bpl027.load_fixture())
        next(e for e in rev_a["entities"] if e["id"] == "price_list_item")["relations"] = []
        rev_b = bpl027.next_revision(rev_a)
        next(e for e in rev_b["entities"] if e["id"] == "price_list_item")["relations"].append(ref)
        extra = {**next(loc for loc in rev_b["locations"] if loc["id"] == "wh_riyadh"), "id": "wh_extra"}
        rev_b["locations"].append(extra)
        rev_c = bpl027.next_revision(rev_b)
        rev_c["entities"] = [e for e in rev_c["entities"] if e["id"] != "price_list_item"]
        rev_c["locations"] = [loc for loc in rev_c["locations"] if loc["id"] != "wh_extra"]
        art_a, art_b = bpl027.compile_for_adapter(rev_a), bpl027.compile_revision(rev_b, rev_a)
        art_c = bpl027.compile_revision(rev_c, rev_b)
        kinds = [(s["kind"], [r["id"] for r in s["params"]["definition"].get("relations") or []])
                 for s in (*art_c["steps"], *art_c["inverse"]["steps"]) if s["kind"].startswith("entity.")]
        self.assertEqual(kinds, [("entity.quarantine", ["owner_ref"]), ("entity.add", ["owner_ref"])])
        self.adapter = make_frappe_adapter(simulated=True, test_hooks=True)
        self.backend, self.eng = self.adapter.frappe_backend, self.adapter.frappe_backend._frappe_factory()
        self.call("provision_site", {"idempotencyKey": "idemp_bpl033_refs_compiled_prov", "siteClass": "sandbox",
                                     "engineTarget": art_a["engineTarget"], "blueprintId": art_a["blueprint"]["id"],
                                     "countryPack": "sa"})
        approvals = {**APPROVALS, "teamReviewed": "01J00000000000000000000012"}
        for art, key in ((art_a, "idemp_bpl033_refs_compiled_a"), (art_b, "idemp_bpl033_refs_compiled_b")):
            token = self.call("plan", {"artifact": art})["planToken"]
            out = self.call("apply", {"idempotencyKey": key, "artifact": art, "planToken": token, "approvals": approvals})
            self.assertEqual(out["status"], "applied", out)
        rows = self.eng.current_site_db().rows
        link = dict(rows["tabCustom Field"]["Item Price-custom_owner_ref"])
        before = engine_view(self.eng)
        for key, fault, want in (("idemp_bpl033_refs_compiled_c1", True, "compensated"),
                                 ("idemp_bpl033_refs_compiled_c2", False, "applied")):
            token = self.call("plan", {"artifact": art_c})["planToken"]
            if fault:
                self.adapter.fault("execute", step_seq=2)
            out = self.call("apply", {"idempotencyKey": key, "artifact": art_c, "planToken": token,
                                      "approvals": approvals})
            self.assertEqual((out["status"], out["site"]["state"]), (want, "ready"), out)
            self.assertEqual(rows["tabCustom Field"]["Item Price-custom_owner_ref"], link)
        back = self.run_artifact(art_c, "idemp_bpl033_refs_compiled_back", operation="rollback")
        self.assertEqual((back["status"], back["site"]["state"]), ("applied", "ready"), back)
        self.assertEqual(engine_view(self.eng)["fields"], before["fields"])
        self.assertEqual(rows["tabCustom Field"]["Item Price-custom_owner_ref"], link)
