"""BPL-033 slice 2: no step the real adapter accepts at plan answers "applied" with nothing written.

1. Every property the Blueprint schema allows on an entity, a field and a relation (read from the schema when the test
   runs, so a new property is walked without a test change), set to another value and, where the schema lets it be
   absent, unset: refused at plan, or applied with the engine field changed and put back exactly by the rollback. A step
   accepted at plan and then refused at apply fails the walk too (Eldon's D21 on #917).
2. A field the adapter did not place (placed by hand or shipped with the engine) takes no property change: refused at
   plan, at readiness and on execute, before any write (Eldon's D2 on #916). A field the adapter placed still does.
3. An older site whose record says a field is `attachment` (the old code answered applied to `/type` = `attachment`
   and wrote nothing): setting the type back, removing the field or its entity, and the rollback are refused at plan,
   never a lock after a later failing step (Eldon's F2 and F5 on #917).
4. Compensation: a removal whose stored inverse adds another definition puts back the retained one (the substitution
   also covers `.add`), and an undo that leaves the record changed ends `recovery_required` (the export-hash compare).
Offline, on the simulated engine. Synthetic data only.
"""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path
from unittest import mock

from change_engine.adapter import FrappeBackendError
from change_engine.adapter.frappe_backend import FrappeRuntimeBackend
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    entity,
    setUpModule,
    tearDownModule,
)
from change_engine.tests.test_bpl_033_nothing_ignored import (
    OLD_CODE,
    UndoSite,
    artifact,
    engine_view,
    entity_add,
    full_step,
    relation,
    revision,
)

SCHEMA = json.loads((Path(__file__).resolve().parents[5] / "contracts" / "blueprint.schema.json").read_text())
DEFS = SCHEMA["$defs"]
LABELS = {"en": "x", "ar": "x"}
# The seeded field carries every optional property the engine holds, so unsetting each one is a real change.
SEEDED_FIELD = {"id": "vat_number", "type": "string", "labels": LABELS, "required": True, "readOnly": True, "default": "d"}
CUSTOMER = {**entity("customer"), "fields": [SEEDED_FIELD], "relations": []}
OWNER = {"id": "owner", "target": "item", "cardinality": "one", "kind": "reference", "required": True, "labels": LABELS}
ELEMENTS = {"entity": ("entity.set_property", "/entities/customer", None),
            "field": ("field.set_property", "/entities/customer/fields/vat_number", ("Customer", "custom_vat_number")),
            "relation": ("relation.set_property", "/entities/customer/relations/owner", ("Customer", "custom_owner"))}
# What the real adapter writes (BPL-033 slice 2, `WRITTEN_PROPERTIES`); every other case of the walk is refused at plan.
WRITTEN = {("field", "/labels", "set"), ("field", "/labels/en", "set"), ("field", "/required", "set"),
           ("field", "/required", "unset"), ("field", "/readOnly", "set"), ("field", "/readOnly", "unset"),
           ("field", "/default", "set"), ("field", "/default", "unset"), ("field", "/options", "set"),
           ("relation", "/labels", "set"), ("relation", "/labels/en", "set"), ("relation", "/required", "set"),
           ("relation", "/required", "unset")}


def resolve(spec: dict) -> dict:
    while "$ref" in spec:
        spec = {**DEFS[spec["$ref"].rsplit("/", 1)[-1]], **{k: v for k, v in spec.items() if k != "$ref"}}
    return spec


def schema_paths(element: str) -> list[tuple[str, dict, bool]]:
    """(property path, its schema, may be absent) for every property of the element, and each required key of an object
    with no fixed properties (the locales of a label)."""
    out = []
    required = set(DEFS[element].get("required", []))
    for name, raw in DEFS[element]["properties"].items():
        spec = resolve(raw)
        out.append(("/" + name, spec, name not in required))
        if spec.get("type") == "object" and "properties" not in spec:
            out.extend(("/" + name + "/" + key, {"type": "string"}, False) for key in spec.get("required", []))
    return out


def other_value(spec: dict, current, path: str):
    """A value valid for `spec` that differs from `current`. Raises for a schema shape it cannot build, so a new kind
    of property turns the walk red until it is handled."""
    spec = resolve(spec)
    if "enum" in spec:
        return next(v for v in spec["enum"] if v != current)
    kind = spec.get("type")
    if kind == "boolean":
        return not current
    if kind == "integer":
        low = spec.get("minimum", 0)
        return low + 1 if current != low + 1 else low + 2
    if kind == "number":
        return 7 if current != 7 else 8
    if kind == "string" and "pattern" in spec and spec["pattern"].startswith("^[a-z][a-z0-9_]"):
        return next(v for v in ("item", "supplier") if v != current)  # an id: an entity the mapping knows
    if kind == "string" and "pattern" in spec:
        return "fiscal.vat.rate"  # a dotted function name (`computed`)
    if kind == "string" or (not kind and "not" in spec):
        return "changed" if current != "changed" else "changed again"
    if kind == "array":
        item = resolve(spec["items"])
        return [other_value(item, None, path)]
    if kind == "object" and "properties" in spec:
        return {k: other_value(spec["properties"][k], None, path) for k in spec.get("required", [])}
    if kind == "object":
        return {key: "changed" for key in spec.get("required", [])}
    raise AssertionError(f"the walk cannot build a value for {path}: {spec}")


def field_meta(eng, doctype: str, fieldname: str) -> dict | None:
    """The field as the engine shows it (its row and every property setter); an absent flag reads as 0."""
    meta_field = eng.get_meta(doctype).get_field(fieldname)
    if meta_field is None:
        return None
    return {"hidden": 0, "reqd": 0, "read_only": 0, **vars(meta_field)}


def walk(element_def: dict, path: str):
    node = element_def
    for seg in path.strip("/").split("/"):
        node = node.get(seg) if isinstance(node, dict) else None
    return node


class TestEverySchemaPathIsWrittenOrRefused(UndoSite):
    """Eldon's D21 on #917: the walk. In production, so the kinds with no engine write are judged as on a customer site."""

    def setUp(self) -> None:
        super().setUp()
        self.adapter._production = True
        self.backend._production = True
        self.legacy_site([[entity_add(CUSTOMER)], [relation("relation.add", "customer", OWNER)]], old_code=False)

    def held(self) -> dict:
        return {"entity": CUSTOMER, "field": SEEDED_FIELD, "relation": OWNER}

    def snapshot(self, element: str):
        target = ELEMENTS[element][2]
        if target is None:
            return engine_view(self.eng)
        return field_meta(self.eng, *target)

    def step(self, element: str, path: str, before, after, seq: int = 1) -> dict:
        kind, pointer, _ = ELEMENTS[element]
        step = full_step(seq, kind, pointer, {}, 6, parent=None if element == "entity" else "customer")
        step["params"] = {"property": path}
        if before is not None:
            step["params"]["before"] = before
        if after is not None:
            step["params"]["after"] = after
        return step

    def cases(self) -> list[tuple[str, str, str, object, object]]:
        out = []
        for element in ELEMENTS:
            for path, spec, optional in schema_paths(element):
                current = walk(self.held()[element], path)
                out.append((element, path, "set", current, other_value(spec, current, path)))
                if optional and current is not None:
                    out.append((element, path, "unset", current, None))
        return out

    def run_case(self, element: str, path: str, before, after) -> str:
        """`refused`, `written`, or what went wrong."""
        fwd_step, inv_step = self.step(element, path, before, after), self.step(element, path, after, before)
        inverse = artifact([inv_step], kind="inverse", base=revision(self.revision + 1), target=self.revision)
        fwd = artifact([fwd_step], base=revision(self.revision), target=self.revision + 1, inverse=inverse)
        start = self.snapshot(element)
        plan = self.call("plan", {"artifact": fwd})
        if plan["verdict"] == "rejected":
            return "refused" if self.snapshot(element) == start else "refused, but the plan wrote"
        out = self.run_artifact(fwd, "idemp_bpl033_s2_walk")
        if out["status"] != "applied":
            return f"accepted at plan, refused at apply ({out.get('error', {}).get('details')})"
        if self.snapshot(element) == start:
            return "applied with nothing written"
        back = self.call("rollback", {"idempotencyKey": "idemp_bpl033_s2_walk_back", "forwardArtifact": fwd,
                                      "reason": "owner_request", "approvals": {
                                          "rollbackApproved": "01J00000000000000000000060",
                                          "gateApproved": "01J00000000000000000000061"}})
        if back["status"] != "applied" or self.snapshot(element) != start:
            return f"written, but the rollback did not put it back ({back['status']}, {back.get('error')})"
        return "written"

    def test_every_path_is_written_with_read_back_or_refused_at_plan(self) -> None:
        cases = self.cases()
        self.assertGreater(len(cases), 30)
        found, wrong = set(), []
        for element, path, mode, before, after in cases:
            self.setUp()
            outcome = self.run_case(element, path, before, after)
            if outcome == "written":
                found.add((element, path, mode))
            elif outcome != "refused":
                wrong.append(f"{element} {path} {mode}: {outcome}")
        self.assertEqual(wrong, [], "a step answered applied with nothing written, or the plan promised what apply refused")
        self.assertEqual(found, WRITTEN, "the walk found another set of written properties than the adapter documents")

    def test_a_label_set_from_nothing_is_refused_at_plan(self) -> None:
        """A relation may have no labels; its label set from nothing would be undone by an unset the engine cannot do
        (a later failing step would lock the site), so it is refused at plan."""
        step = self.step("relation", "/labels/en", None, "y")
        inverse = artifact([self.step("relation", "/labels/en", "y", None)], kind="inverse",
                           base=revision(self.revision + 1), target=self.revision)
        plan = self.call("plan", {"artifact": artifact([step], base=revision(self.revision), target=self.revision + 1,
                                                       inverse=inverse)})
        self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]],
                         [("blocked", "unsupported_value_type")])

    def test_labels_with_only_the_arabic_changed_are_refused_at_plan(self) -> None:
        """`/labels` writes the English label; with only the Arabic one changed nothing would be written."""
        for element in ("field", "relation"):
            with self.subTest(element):
                after = {"en": "x", "ar": "changed"}
                step = self.step(element, "/labels", LABELS, after)
                inverse = artifact([self.step(element, "/labels", after, LABELS)], kind="inverse",
                                   base=revision(self.revision + 1), target=self.revision)
                plan = self.call("plan", {"artifact": artifact([step], base=revision(self.revision),
                                                               target=self.revision + 1, inverse=inverse)})
                self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]],
                                 [("blocked", "unsupported_value_type")])
                self.assertEqual(self.backend.unbuilt_reason(step), "unsupported_value_type")  # read on `before`

    def test_unique_the_engine_does_not_hold_is_refused_at_plan(self) -> None:
        """Item 4: `/unique` passes only when the engine field already holds it; the plan reads that, so it no longer
        promises what apply refuses."""
        plan = self.call("plan", {"artifact": artifact([self.step("field", "/unique", None, True)], base=revision(
            self.revision), target=self.revision + 1, inverse=artifact([self.step("field", "/unique", True, None)],
                                                                        kind="inverse", base=revision(self.revision + 1),
                                                                        target=self.revision))})
        self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]], [("blocked", "unique_or_index")])


def default_step(field_id: str, after, seq: int = 1, before=None) -> dict:
    step = full_step(seq, "field.set_property", f"/entities/customer/fields/{field_id}", {}, 6, parent="customer")
    step["params"] = {"property": "/default", "after": after, **({"before": before} if before is not None else {})}
    return step


def place_by_hand(backend, fieldname: str) -> None:
    """A custom field someone placed on Customer outside the adapter (its row only, no audit row, no journal row)."""
    with backend._site_session(bpl027.TENANT) as (f, _):
        f.get_doc({"doctype": "Custom Field", "dt": "Customer", "fieldname": fieldname, "label": fieldname,
                   "fieldtype": "Data"}).insert(ignore_permissions=True)


class TestFieldNotPlacedByTheAdapter(UndoSite):
    """Eldon's D2 on #916: `custom_hand` is on the engine before the adapter's `entity.add` of a customer that names it,
    so the adapter left it alone and never placed it; `vat_number` it placed."""

    def setUp(self) -> None:
        super().setUp()
        place_by_hand(self.backend, "custom_hand")
        self.legacy_site([[entity_add({**entity("customer", ("vat_number", "string"), ("hand", "string"))})]],
                         old_code=False)

    def one_step(self, step: dict) -> dict:
        inverse = artifact([default_step("hand" if "hand" in step["pointer"] else "vat_number", None, before="today")],
                           kind="inverse", base=revision(self.revision + 1), target=self.revision)
        return artifact([step], base=revision(self.revision), target=self.revision + 1, inverse=inverse)

    def test_a_prefilled_default_on_a_field_placed_by_hand_is_refused_everywhere(self) -> None:
        step = default_step("hand", "today")
        before = engine_view(self.eng)
        plan = self.call("plan", {"artifact": self.one_step(step)})
        self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]], [("blocked", "protected_subject")])
        for check in (lambda: self.backend.check_ready(bpl027.TENANT, [step]),
                      lambda: self.backend.execute_step(bpl027.TENANT, step)):
            with self.assertRaises(FrappeBackendError) as err:
                check()
            self.assertEqual(err.exception.details.get("reasonCode"), "protected_subject")
            self.assertTrue(err.exception.side_effect_free)
        self.assertEqual(engine_view(self.eng), before)

    def test_a_field_the_adapter_placed_still_takes_it(self) -> None:
        out = self.run_artifact(self.one_step(default_step("vat_number", "today")), "idemp_bpl033_s2_placed")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual(self.eng.get_meta("Customer").get_field("custom_vat_number").default, "today")

    def test_a_field_an_earlier_step_of_the_same_run_adds_passes_readiness(self) -> None:
        add = full_step(1, "field.add", "/entities/customer/fields/memo",
                        {"id": "memo", "type": "string", "labels": LABELS}, 5, parent="customer")
        self.backend.check_ready(bpl027.TENANT, [add, default_step("memo", "today", seq=2)])

    def test_adding_a_field_onto_one_placed_by_hand_is_refused_everywhere(self) -> None:
        """`field.add` of an id whose engine field was placed by hand would take it over as a restore (writing hidden,
        mandatory and read-only on it); refused at plan, readiness and execute, nothing written."""
        place_by_hand(self.backend, "custom_hand_two")
        add = full_step(1, "field.add", "/entities/customer/fields/hand_two",
                        {"id": "hand_two", "type": "string", "labels": LABELS}, 5, parent="customer")
        before = engine_view(self.eng)
        inverse = artifact([{**add, "kind": "field.quarantine", "phase": 15}], kind="inverse",
                           base=revision(self.revision + 1), target=self.revision)
        plan = self.call("plan", {"artifact": artifact([add], base=revision(self.revision), target=self.revision + 1,
                                                       inverse=inverse)})
        self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]], [("blocked", "protected_subject")])
        for check in (lambda: self.backend.check_ready(bpl027.TENANT, [add]),
                      lambda: self.backend.execute_step(bpl027.TENANT, add)):
            with self.assertRaises(FrappeBackendError) as err:
                check()
            self.assertEqual(err.exception.details.get("reasonCode"), "protected_subject")
        self.assertEqual(engine_view(self.eng), before)

    def test_a_field_the_adapter_placed_and_removed_is_still_restored(self) -> None:
        field = {"id": "vat_number", "type": "string", "labels": {"en": "vat_number", "ar": "vat_number"}}
        removal = full_step(1, "field.quarantine", "/entities/customer/fields/vat_number", field, 15,
                            impact="destructive", parent="customer")
        self.assertEqual(self.run_artifact(artifact([removal], base=revision(self.revision), target=self.revision + 1,
                                                    inverse=artifact([{**removal, "kind": "field.add", "phase": 5}],
                                                                     kind="inverse", base=revision(self.revision + 1),
                                                                     target=self.revision)),
                                           "idemp_bpl033_s2_rm")["status"], "applied")
        self.revision += 1
        self.assertEqual(self.eng.get_meta("Customer").get_field("custom_vat_number").hidden, 1)
        restore = {**removal, "kind": "field.add", "phase": 5, "impact": "data_shape", "ddlImpact": "additive"}
        out = self.run_artifact(artifact([restore], base=revision(self.revision), target=self.revision + 1,
                                         inverse=artifact([removal], kind="inverse", base=revision(self.revision + 1),
                                                          target=self.revision)), "idemp_bpl033_s2_re")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual(self.eng.get_meta("Customer").get_field("custom_vat_number").hidden, 0)

    def test_removing_a_field_placed_by_hand_is_refused_at_plan(self) -> None:
        field = {"id": "hand", "type": "string", "labels": LABELS}
        removal = full_step(1, "field.quarantine", "/entities/customer/fields/hand", field, 15, impact="destructive",
                            parent="customer")
        plan = self.call("plan", {"artifact": artifact([removal], base=revision(self.revision), target=self.revision + 1,
                                                       inverse=artifact([{**removal, "kind": "field.add", "phase": 5}],
                                                                        kind="inverse", base=revision(self.revision + 1),
                                                                        target=self.revision))})
        self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]], [("blocked", "protected_subject")])

    def test_a_missing_field_is_refused(self) -> None:
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.check_ready(bpl027.TENANT, [default_step("nowhere", "today")])
        self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type")


def type_step(after, seq: int = 1, before="string") -> dict:
    step = full_step(seq, "field.set_property", "/entities/customer/fields/vat_number", {}, 6, parent="customer",
                     impact="data_shape", ddl="semantic")
    step["params"] = {"property": "/type", "before": before, "after": after}
    return step


ATTACHMENT_FIELD = {"id": "vat_number", "type": "attachment", "labels": LABELS}
STRING_FIELD = {"id": "vat_number", "type": "string", "labels": LABELS}


class TestOlderSiteWithAnAttachmentType(UndoSite):
    """Eldon's F2 and F5 on #917: the old code answered applied to `/type` = `attachment` and wrote nothing, so the record
    says `attachment` while the engine holds a text field. No step whose undo would re-add an `attachment` field plans."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add({**entity("customer", ("vat_number", "string"))})]], old_code=False)
        with OLD_CODE, mock.patch.object(FrappeRuntimeBackend, "execute_step", lambda *a, **k: None):
            self.legacy_site_step(type_step("attachment"))

    def legacy_site_step(self, step: dict) -> None:
        inverse = artifact([type_step("string", before="attachment")], kind="inverse", base=revision(self.revision + 1),
                           target=self.revision)
        art = artifact([step], base=revision(self.revision), target=self.revision + 1, inverse=inverse)
        self.assertEqual(self.run_artifact(art, "idemp_bpl033_s2_legacy_type")["status"], "applied")
        self.built.append(art)
        self.revision += 1

    def test_setting_the_type_back_is_refused_at_plan(self) -> None:
        self.assert_refused_at_plan(self.forward(type_step("string", before="attachment"), type_step("attachment", 2)))

    def test_removing_the_field_is_refused_at_plan(self) -> None:
        removal = full_step(1, "field.quarantine", "/entities/customer/fields/vat_number", ATTACHMENT_FIELD, 15,
                            impact="destructive", parent="customer")
        restore = full_step(2, "field.add", "/entities/customer/fields/vat_number", ATTACHMENT_FIELD, 5, parent="customer")
        self.assert_refused_at_plan(self.forward(removal, restore))

    def test_a_removal_that_names_the_old_type_is_judged_on_the_record(self) -> None:
        removal = full_step(1, "field.quarantine", "/entities/customer/fields/vat_number", STRING_FIELD, 15,
                            impact="destructive", parent="customer")
        restore = full_step(2, "field.add", "/entities/customer/fields/vat_number", STRING_FIELD, 5, parent="customer")
        self.assert_refused_at_plan(self.forward(removal, restore))

    def test_removing_its_entity_is_refused_at_plan(self) -> None:
        held = {**entity("customer"), "fields": [ATTACHMENT_FIELD]}
        removal = full_step(1, "entity.quarantine", "/entities/customer", held, 16, impact="destructive")
        self.assert_refused_at_plan(self.forward(removal, entity_add(held, seq=2)))

    def test_its_rollback_is_refused(self) -> None:
        self.assert_refused_at_plan(self.built[-1], operation="rollback")


class TestOwnType(UndoSite):
    """A type the adapter made: its fields are the type's own definition, placed by the adapter."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add({**entity("widget", ("note", "string")), "relations": []})]], old_code=False)

    def test_a_label_change_on_an_own_type_field_is_written(self) -> None:
        def label(before: str, after: str) -> dict:
            step = full_step(1, "field.set_property", "/entities/widget/fields/note", {}, 6, parent="widget")
            step["params"] = {"property": "/labels/en", "before": before, "after": after}
            return step

        out = self.run_artifact(artifact([label("note", "Memo")], base=revision(self.revision), target=self.revision + 1,
                                         inverse=artifact([label("Memo", "note")], kind="inverse",
                                                          base=revision(self.revision + 1), target=self.revision)),
                                "idemp_bpl033_s2_own")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual(self.eng.get_meta("Widget").get_field("custom_note").label, "Memo")

    def test_an_older_own_type_with_an_attachment_field_still_removes_and_compensates(self) -> None:
        """Only a mapped entity is refused: an own type's undo (`entity.add`) writes nothing while the engine holds it.
        The older site took `/type` = `attachment` on the own type's field and wrote nothing."""
        step = full_step(1, "field.set_property", "/entities/widget/fields/note", {}, 6, parent="widget",
                         impact="data_shape", ddl="semantic")
        step["params"] = {"property": "/type", "before": "string", "after": "attachment"}
        back = {**step, "params": {"property": "/type", "before": "attachment", "after": "string"}}
        art = artifact([step], base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact([back], kind="inverse", base=revision(self.revision + 1), target=self.revision))
        with OLD_CODE, mock.patch.object(FrappeRuntimeBackend, "execute_step", lambda *a, **k: None):
            self.assertEqual(self.run_artifact(art, "idemp_bpl033_s2_own_type")["status"], "applied")
        self.revision += 1
        held = {**entity("widget", ("note", "attachment")), "relations": []}
        before = engine_view(self.eng)
        removal = full_step(1, "entity.quarantine", "/entities/widget", held, 16, impact="destructive")
        self.assert_compensated(self.forward(removal, entity_add(held, seq=2)), before)


class TestCompensationPutsBackTheRecord(UndoSite):
    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add({**entity("customer", ("vat_number", "string"))})]], old_code=False)

    def test_a_removal_whose_stored_add_differs_puts_back_the_retained_definition(self) -> None:
        """The stored inverse's `field.add` names another definition (mandatory, read only); the engine and the record get
        back what the site put aside, never the stored one."""
        record = copy.deepcopy(self.adapter.store.get_site(bpl027.TENANT).config)
        meta = field_meta(self.eng, "Customer", "custom_vat_number")
        removal = full_step(1, "field.quarantine", "/entities/customer/fields/vat_number", STRING_FIELD, 15,
                            impact="destructive", parent="customer")
        other = {**STRING_FIELD, "labels": {"en": "other", "ar": "other"}, "required": True, "readOnly": True}
        restore = full_step(2, "field.add", "/entities/customer/fields/vat_number", other, 5, parent="customer")
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(self.forward(removal, restore), "idemp_bpl033_s2_retained")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual(field_meta(self.eng, "Customer", "custom_vat_number"), meta)
        self.assertEqual(self.adapter.store.get_site(bpl027.TENANT).config, record)

    def test_an_undo_that_leaves_the_record_changed_locks_the_site(self) -> None:
        """The stored inverse sets the label to a third value: the export after compensation differs from before the
        apply, so the site goes to `recovery_required`, never `compensated`."""
        def label(before: str, after: str, seq: int = 1) -> dict:
            step = full_step(seq, "field.set_property", "/entities/customer/fields/vat_number", {}, 6, parent="customer")
            step["params"] = {"property": "/labels/en", "before": before, "after": after}
            return step

        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(self.forward(label("vat_number", "y"), label("y", "z", 2)), "idemp_bpl033_s2_hash")
        self.assertEqual((out["status"], out["site"]["state"]), ("recovery_required", "recovery_required"), out)


if __name__ == "__main__":
    unittest.main()
