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
import sqlite3
import unittest
from datetime import timedelta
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

    def type_change(self, field_id: str, before: str, after: str) -> dict:
        def step(b: str, a: str) -> dict:
            out = full_step(1, "field.set_property", f"/entities/customer/fields/{field_id}", {}, 6, parent="customer",
                            impact="data_shape", ddl="semantic")
            out["params"] = {"property": "/type", "before": b, "after": a}
            return out
        return artifact([step(before, after)], base=revision(self.revision), target=self.revision + 1,
                        inverse=artifact([step(after, before)], kind="inverse", base=revision(self.revision + 1),
                                         target=self.revision))

    def test_a_type_the_engine_already_holds_on_a_hand_field_is_still_refused_everywhere(self) -> None:
        """Fix round 1: the held-type pass (M4) never reopens D2: a hand field (Data) asked to be `email` (also Data)."""
        art = self.type_change("hand", "string", "email")
        before = engine_view(self.eng)
        plan = self.call("plan", {"artifact": art})
        self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]], [("blocked", "protected_subject")])
        for check in (lambda: self.backend.check_ready(bpl027.TENANT, art["steps"]),
                      lambda: self.backend.execute_step(bpl027.TENANT, art["steps"][0])):
            with self.assertRaises(FrappeBackendError) as err:
                check()
            self.assertEqual(err.exception.details.get("reasonCode"), "protected_subject")
        self.assertEqual(engine_view(self.eng), before)

    def test_a_forward_type_change_between_two_types_the_engine_holds_alike_writes_nothing(self) -> None:
        """Disclosed in the PR (For Eldon): `string` and `email` are both a Data field with no options on the engine, so
        a forward `/type` between them passes (gated), writes nothing and the record follows."""
        before = engine_view(self.eng)
        out = self.run_artifact(self.type_change("vat_number", "string", "email"), "idemp_bpl033_s2_email")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual(engine_view(self.eng), before)
        self.assertEqual(record_field(self, "customer", "vat_number")["type"], "email")

    def test_a_missing_field_is_refused(self) -> None:
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.check_ready(bpl027.TENANT, [default_step("nowhere", "today")])
        self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type")


def rollback(case: UndoSite, art: dict, key: str) -> dict:
    """Roll `art` back with both approvals (a `/type` step is gated)."""
    return case.call("rollback", {"idempotencyKey": key, "forwardArtifact": art, "reason": "owner_request",
                                  "approvals": {"rollbackApproved": "01J00000000000000000000060",
                                                "gateApproved": "01J00000000000000000000061"}})


def record_field(case: UndoSite, entity_id: str, field_id: str) -> dict:
    config = case.adapter.store.get_site(bpl027.TENANT).config
    return next(f for e in config["entities"] if e["id"] == entity_id for f in e["fields"] if f["id"] == field_id)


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

    def test_setting_the_type_back_the_engine_holds_writes_nothing_and_compensates(self) -> None:
        """Fix round 1 (M4): the engine field (Data) holds `string`, so setting the type back passes and writes nothing;
        when a later step fails, its undo puts back the record alone and the site ends compensated (was: refused)."""
        self.assert_compensated(self.forward(type_step("string", before="attachment"), type_step("attachment", 2)),
                                engine_view(self.eng))
        self.assertEqual(record_field(self, "customer", "vat_number")["type"], "attachment")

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

    def test_its_rollback_puts_the_record_back_on_what_the_engine_holds(self) -> None:
        """Fix round 1 (M4): the rollback sets `/type` back to `string`, which the engine field (Data) still holds, so it
        writes nothing and the record follows the engine. On main this rollback also applied with nothing written."""
        before = engine_view(self.eng)
        out = rollback(self, self.built[-1], "idemp_bpl033_s2_attachment_rb")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertEqual(record_field(self, "customer", "vat_number")["type"], "string")
        self.assertEqual(engine_view(self.eng), before)

    def test_removing_its_entity_is_refused_on_execute_before_any_write(self) -> None:
        """The second line in `execute_step` (the plan refuses first): nothing written, the refusal is clean."""
        held = {**entity("customer"), "fields": [ATTACHMENT_FIELD]}
        removal = full_step(1, "entity.quarantine", "/entities/customer", held, 16, impact="destructive")
        before = engine_view(self.eng)
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, removal)
        self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type")
        self.assertTrue(err.exception.side_effect_free)
        self.assertEqual(engine_view(self.eng), before)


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


# --- Fix round 1 of #938 -------------------------------------------------------------------------------------------

AUDIT = "tabChange Engine Audit"
FIELD = ("Customer", "custom_vat_number")


class _PlacedSite(UndoSite):
    """`vat_number` placed by `entity.add` on the existing Customer type (an entity-field journal row and the guarded
    writer's audit row)."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add({**entity("customer", ("vat_number", "string"))})]], old_code=False)
        self.alias = self.backend.site_resolver.resolve(bpl027.TENANT)

    def placed(self) -> bool:
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            return self.backend._adapter_placed(f, bpl027.TENANT, *FIELD)

    def site_rows(self, table: str) -> dict:
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            return f.current_site_db().rows[table]

    def audit_rows(self) -> list[dict]:
        return [r for r in self.site_rows(AUDIT).values() if (r.get("doctype"), r.get("fieldname")) == FIELD]

    def make_again_by_hand(self) -> None:
        rows = self.site_rows("tabCustom Field")
        del rows[next(k for k, r in rows.items() if (r["dt"], r["fieldname"]) == FIELD)]
        place_by_hand(self.backend, FIELD[1])

    def assert_refused_everywhere(self, code: str = "protected_subject") -> None:
        step = default_step("vat_number", "today", before=None)
        inverse = artifact([default_step("vat_number", None, before="today")], kind="inverse",
                           base=revision(self.revision + 1), target=self.revision)
        before = engine_view(self.eng)
        plan = self.call("plan", {"artifact": artifact([step], base=revision(self.revision), target=self.revision + 1,
                                                       inverse=inverse)})
        self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]], [("blocked", code)])
        for check in (lambda: self.backend.check_ready(bpl027.TENANT, [step]),
                      lambda: self.backend.execute_step(bpl027.TENANT, step)):
            with self.assertRaises(FrappeBackendError) as err:
                check()
            self.assertEqual(err.exception.details.get("reasonCode"), code)
        self.assertEqual(engine_view(self.eng), before)


class TestPlacedMeansTheFieldOnTheEngineNow(_PlacedSite):
    """M1 and M3: "placed by the adapter" counts only for the Custom Field the engine holds now, created no later than an
    `APPLIED` `dep_cf_` audit row of this site was finalized."""

    def test_a_field_the_adapter_placed_through_the_journal_passes(self) -> None:
        journal = self.site_rows("tabChange Engine Entity Field")
        self.assertIn(("Customer", "custom_vat_number", "created"),
                      {(r.get("doctype"), r.get("fieldname"), r.get("status")) for r in journal.values()})
        self.assertTrue(self.placed())

    def test_a_field_deleted_and_made_again_by_hand_is_refused_everywhere(self) -> None:
        self.make_again_by_hand()
        self.assertEqual(len([r for r in self.audit_rows() if r["status"] == "APPLIED"]), 1, "the old row is still there")
        self.assertFalse(self.placed())
        self.assert_refused_everywhere()

    def test_a_field_with_no_readable_creation_time_is_refused(self) -> None:
        for value in (None, "", "not a time"):
            with self.subTest(creation=value):
                row = next(r for r in self.site_rows("tabCustom Field").values() if (r["dt"], r["fieldname"]) == FIELD)
                row["creation"] = value
                self.assertFalse(self.placed())

    def applied_row(self) -> dict:
        return next(r for r in self.audit_rows() if r["status"] == "APPLIED")

    def test_the_older_host_name_alias_still_counts_and_another_site_does_not(self) -> None:
        row = self.applied_row()
        row["site_id"] = self.alias
        self.assertTrue(self.placed(), "a row written before CE-SEC-008 under the site's host name")
        row["site_id"] = "other-tenant.localhost"
        self.assertFalse(self.placed())

    def test_only_an_applied_field_deployment_counts(self) -> None:
        row = self.applied_row()
        for key, value in (("status", "PREPARED"), ("status", "applied"), ("deployment_id", "dep_ps_1"),
                           ("deployment_id", "DEP_CF_1"), ("deployment_id", "xdep_cf_1")):
            with self.subTest(**{key: value}):
                saved = row[key]
                row[key] = value
                self.assertFalse(self.placed())
                row[key] = saved
        self.assertTrue(self.placed())

    def site_db(self):
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            return f.current_site_db()

    def field_row(self) -> dict:
        return next(r for r in self.site_rows("tabCustom Field").values() if (r["dt"], r["fieldname"]) == FIELD)

    def test_a_site_ahead_of_the_database_still_places_its_own_field(self) -> None:
        """The engine stamps `creation` in the site's time zone (Asia/Riyadh, UTC+3), the audit row's `NOW(6)` is in the
        database's (UTC): both are taken to UTC, so the field is still ours, and one made again by hand is not."""
        self.assertEqual(self.site_db().singles["System Settings"]["time_zone"], "Asia/Riyadh")  # the `sa` country pack
        self.assertGreater(self.field_row()["creation"], self.applied_row()["updated_at"], "as written, not in UTC")
        self.assertTrue(self.placed())
        self.make_again_by_hand()
        self.assertFalse(self.placed())

    def test_a_database_session_ahead_of_utc_still_places_the_field(self) -> None:
        site = self.site_db()
        site.db_utc_offset_seconds = 3 * 3600
        for row in self.audit_rows():
            row["updated_at"] += timedelta(hours=3)
        self.assertTrue(self.placed())
        self.make_again_by_hand()
        self.assertFalse(self.placed())

    def test_an_unknown_time_zone_or_offset_is_refused(self) -> None:
        site = self.site_db()
        zone_now = site.singles["System Settings"]["time_zone"]
        for zone in ("", None, "Mars/Base"):
            with self.subTest(zone=zone):
                site.singles["System Settings"]["time_zone"] = zone
                self.assertFalse(self.placed())
        site.singles["System Settings"]["time_zone"] = zone_now
        for offset in (None, "0", True):
            with self.subTest(offset=offset):
                site.db_utc_offset_seconds = offset
                self.assertFalse(self.placed())
        site.db_utc_offset_seconds = 0
        self.assertTrue(self.placed())

    def test_a_journal_row_alone_is_no_proof(self) -> None:
        """The journal holds no time, so a field journaled `created` whose audit row is gone is not shown to be ours."""
        rows = self.site_rows(AUDIT)
        for key in [k for k, r in rows.items() if (r.get("doctype"), r.get("fieldname")) == FIELD]:
            del rows[key]
        self.assertFalse(self.placed())
        self.assert_refused_everywhere()

    def test_a_hand_field_with_only_a_property_setter_row_is_refused(self) -> None:
        """An older adapter changed a hand field (a `dep_ps_` row, finalized after the field was made): not placed."""
        place_by_hand(self.backend, "custom_hand")
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            later = f.current_site_db().now()
        self.site_rows(AUDIT)["dep_ps_hand"] = {
            "name": "dep_ps_hand", "deployment_id": "dep_ps_hand", "site_id": bpl027.TENANT, "doctype": "Customer",
            "fieldname": "custom_hand", "status": "APPLIED", "created_at": later, "updated_at": later}
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            self.assertFalse(self.backend._adapter_placed(f, bpl027.TENANT, "Customer", "custom_hand"))


class TestPlacedSqlRunsOnSqlite(_PlacedSite):
    """M3: the audit statement `_adapter_placed` sends, run as written on sqlite3 (`%s` as `?`), on a table with the
    audit table's columns whose text columns ignore case (`COLLATE NOCASE`, as a MariaDB `_ci` collation would). What only
    MariaDB can prove: its real collation and DATETIME(6) comparison, and that the Custom Field `creation` (the engine's
    Python clock, in the site's time zone) and the audit row's `NOW(6)` (the database session's time zone) are on one
    clock (UNVERIFIED; a site ahead of the database refuses its own fields, one behind lets a field made again by hand
    within the offset pass)."""

    COLUMNS = ("name", "deployment_id", "site_id", "doctype", "fieldname", "status", "created_at", "updated_at")

    def run_on_sqlite(self, rows: list[tuple], read_ids: tuple) -> tuple[bool, list]:
        con = sqlite3.connect(":memory:")
        con.execute(f"CREATE TABLE `{AUDIT}` (" + ", ".join(f"{c} TEXT COLLATE NOCASE" for c in self.COLUMNS) + ")")
        con.executemany(f"INSERT INTO `{AUDIT}` VALUES ({', '.join('?' * len(self.COLUMNS))})", rows)
        seen: list = []
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            real = f.db.sql

            def sql(query, params=None, *a, **k):
                if query.startswith("SELECT deployment_id"):
                    seen.append((query, params))
                    return con.execute(query.replace("%s", "?"), params).fetchall()
                return real(query, params, *a, **k)

            with mock.patch.object(f.db, "sql", sql), \
                    mock.patch("change_engine.adapter.frappe_backend._read_site_ids", return_value=read_ids):
                placed = self.backend._adapter_placed(f, bpl027.TENANT, *FIELD)
        con.close()
        return placed, seen

    def test_each_part_of_the_statement(self) -> None:
        late, early = "2030-01-01 00:00:00", "2020-01-01 00:00:00"
        good = ("r1", "dep_cf_1", bpl027.TENANT, *FIELD, "APPLIED", early, late)
        cases = {
            "this site": (good, (bpl027.TENANT,), True),
            "the alias": (("r1", "dep_cf_1", self.alias, *FIELD, "APPLIED", early, late), (bpl027.TENANT, self.alias), True),
            "the alias not read": (("r1", "dep_cf_1", self.alias, *FIELD, "APPLIED", early, late), (bpl027.TENANT,), False),
            "another site": (("r1", "dep_cf_1", "t_b", *FIELD, "APPLIED", early, late), (bpl027.TENANT,), False),
            "the site in other case": (("r1", "dep_cf_1", bpl027.TENANT.upper(), *FIELD, "APPLIED", early, late),
                                       (bpl027.TENANT,), False),
            "the type in other case": (("r1", "dep_cf_1", bpl027.TENANT, "CUSTOMER", FIELD[1], "APPLIED", early, late),
                                       (bpl027.TENANT,), False),
            "another field": (("r1", "dep_cf_1", bpl027.TENANT, FIELD[0], "custom_x", "APPLIED", early, late),
                              (bpl027.TENANT,), False),
            "prepared": (("r1", "dep_cf_1", bpl027.TENANT, *FIELD, "PREPARED", early, late), (bpl027.TENANT,), False),
            "evidence": (("r1#b", "dep_cf_1#baseline", bpl027.TENANT, *FIELD, "EVIDENCE_BASELINE", early, late),
                         (bpl027.TENANT,), False),
            "a property setter": (("r1", "dep_ps_1", bpl027.TENANT, *FIELD, "APPLIED", early, late), (bpl027.TENANT,), False),
            "the prefix in other case": (("r1", "DEP_CF_1", bpl027.TENANT, *FIELD, "APPLIED", early, late),
                                         (bpl027.TENANT,), False),
            "an underscore wildcard": (("r1", "depxcfx1", bpl027.TENANT, *FIELD, "APPLIED", early, late),
                                       (bpl027.TENANT,), False),
            "finalized before the field": (("r1", "dep_cf_1", bpl027.TENANT, *FIELD, "APPLIED", early, early),
                                           (bpl027.TENANT,), False),
            "never finalized": (("r1", "dep_cf_1", bpl027.TENANT, *FIELD, "APPLIED", early, None), (bpl027.TENANT,), False),
        }
        for name, (row, read_ids, expected) in cases.items():
            with self.subTest(case=name):
                placed, seen = self.run_on_sqlite([row], read_ids)
                self.assertEqual(placed, expected)
                self.assertEqual(seen[0][1], (*read_ids, *FIELD), "the site ids, the type and the field, as parameters")
                self.assertNotIn("LIKE", seen[0][0].upper())


def type_and_label(type_after: str, label_after: str, type_before: str = "string", label_before: str = "x") -> list:
    kind = full_step(1, "field.set_property", "/entities/customer/fields/vat_number", {}, 6, parent="customer",
                     impact="data_shape", ddl="semantic")
    kind["params"] = {"property": "/type", "before": type_before, "after": type_after}
    label = full_step(2, "field.set_property", "/entities/customer/fields/vat_number", {}, 6, parent="customer")
    label["params"] = {"property": "/labels/en", "before": label_before, "after": label_after}
    return [kind, label]


def older_engine_takes_type():
    """How an older site took `/type`: answered applied and wrote nothing (every other step as today)."""
    real = FrappeRuntimeBackend.execute_step

    def execute_step(self, tenant_id, step):
        if (step.get("params") or {}).get("property") != "/type":
            real(self, tenant_id, step)
    return mock.patch.object(FrappeRuntimeBackend, "execute_step", execute_step)


class TestOlderSiteRollsBackATypeTheEngineHolds(UndoSite):
    """M4 (the coordinator's choice under the partner's delegation, for Eldon's line-by-line read): an older site recorded
    `/type` string to text and wrote nothing. Its rollback sets the type the engine still holds, so it passes, writes
    nothing for that step and the record follows the engine; the label step of the same artifact is written back."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add({**entity("customer", ("vat_number", "string"))})]], old_code=False)
        back = type_and_label("string", "x", type_before="text", label_before="y")
        self.old = artifact(type_and_label("text", "y"), base=revision(self.revision), target=self.revision + 1,
                            inverse=artifact(back, kind="inverse", base=revision(self.revision + 1), target=self.revision))
        with OLD_CODE, older_engine_takes_type():
            self.assertEqual(self.run_artifact(self.old, "idemp_bpl033_s2_old_type")["status"], "applied")
        self.revision += 1
        self.assertEqual(record_field(self, "customer", "vat_number")["type"], "text")
        self.assertEqual(self.eng.get_meta(FIELD[0]).get_field(FIELD[1]).fieldtype, "Data")

    def test_it_rolls_back_whole(self) -> None:
        out = rollback(self, self.old, "idemp_bpl033_s2_old_type_rb")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        held = self.eng.get_meta(FIELD[0]).get_field(FIELD[1])
        self.assertEqual((held.fieldtype, held.label), ("Data", "x"))
        self.assertEqual((record_field(self, "customer", "vat_number")["type"],
                          record_field(self, "customer", "vat_number")["labels"]["en"]), ("string", "x"))

    def test_a_later_failing_step_compensates_without_writing_the_type(self) -> None:
        """The held step wrote nothing, so its undo puts back the record alone; the site ends compensated and ready."""
        before, record = engine_view(self.eng), copy.deepcopy(self.adapter.store.get_site(bpl027.TENANT).config)
        self.adapter.fault("execute", step_seq=2)
        out = rollback(self, self.old, "idemp_bpl033_s2_old_type_comp")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual(engine_view(self.eng), before)
        self.assertEqual(self.adapter.store.get_site(bpl027.TENANT).config, record)

    def test_an_engine_holding_another_type_is_refused(self) -> None:
        row = next(r for r in self.site_rows_custom_field() if (r["dt"], r["fieldname"]) == FIELD)
        row["fieldtype"] = "Int"
        self.assert_rollback_refused()

    def test_a_field_the_engine_no_longer_holds_is_refused(self) -> None:
        rows = self.site_rows_custom_field(as_dict=True)
        del rows[next(k for k, r in rows.items() if (r["dt"], r["fieldname"]) == FIELD)]
        self.assert_rollback_refused()

    def test_a_type_with_options_on_the_engine_is_refused(self) -> None:
        row = next(r for r in self.site_rows_custom_field() if (r["dt"], r["fieldname"]) == FIELD)
        row["options"] = "Email"
        self.assert_rollback_refused()

    def site_rows_custom_field(self, as_dict: bool = False):
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            rows = f.current_site_db().rows["tabCustom Field"]
        return rows if as_dict else list(rows.values())

    def assert_rollback_refused(self) -> None:
        before = engine_view(self.eng)
        out = rollback(self, self.old, "idemp_bpl033_s2_old_type_refused")
        self.assertEqual((out["status"], out["error"]["details"].get("reasonCode")), ("rejected", "unsupported_value_type"),
                         out)
        self.assertEqual(engine_view(self.eng), before)
        self.assertEqual(record_field(self, "customer", "vat_number")["type"], "text")
        step = copy.deepcopy(type_and_label("string", "x", type_before="text")[0])
        for check in (lambda: self.backend.check_ready(bpl027.TENANT, [step]),
                      lambda: self.backend.execute_step(bpl027.TENANT, step)):
            with self.assertRaises(FrappeBackendError) as err:
                check()
            self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type")


class TestAnUnsetIsOneWriteOrOneDelete(UndoSite):
    """Low: an unset of a property the field was created with (default "d") writes the unset value over the setter; it
    never deletes the setter first, so a failing write leaves the engine as it was."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add(CUSTOMER)]], old_code=False)
        out = self.run_artifact(artifact([default_step("vat_number", "e", before="d")], base=revision(self.revision),
                                         target=self.revision + 1,
                                         inverse=artifact([default_step("vat_number", "d", before="e")], kind="inverse",
                                                          base=revision(self.revision + 1), target=self.revision)),
                                "idemp_bpl033_s2_unset_seed")
        self.assertEqual(out["status"], "applied", out)

    def test_a_failing_unset_leaves_the_setter(self) -> None:
        before = engine_view(self.eng)
        boom = FrappeBackendError("engine_unavailable", stage="execute")
        with mock.patch.object(FrappeRuntimeBackend, "_apply_property_setter", side_effect=boom), \
                mock.patch.object(FrappeRuntimeBackend, "_delete_property_setter") as delete:
            with self.assertRaises(FrappeBackendError):
                self.backend.execute_step(bpl027.TENANT, default_step("vat_number", None, before="e"))
        delete.assert_not_called()
        self.assertEqual(engine_view(self.eng), before)
        self.assertEqual(self.eng.get_meta(FIELD[0]).get_field(FIELD[1]).default, "e")

    def test_an_unset_whose_created_value_cannot_be_read_is_refused_before_any_write(self) -> None:
        """A second line behind the placed check (a placed field has a readable row): no row, no write, no delete."""
        before = engine_view(self.eng)
        with mock.patch.object(FrappeRuntimeBackend, "_created_value", return_value=(False, None)), \
                mock.patch.object(FrappeRuntimeBackend, "_apply_property_setter") as write, \
                mock.patch.object(FrappeRuntimeBackend, "_delete_property_setter") as delete:
            with self.assertRaises(FrappeBackendError) as err:
                self.backend.execute_step(bpl027.TENANT, default_step("vat_number", None, before="e"))
        self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type")
        write.assert_not_called()
        delete.assert_not_called()
        self.assertEqual(engine_view(self.eng), before)

    def test_the_unset_writes_the_unset_value(self) -> None:
        self.backend.execute_step(bpl027.TENANT, default_step("vat_number", None, before="e"))
        self.assertEqual(self.eng.get_meta(FIELD[0]).get_field(FIELD[1]).default, "")


if __name__ == "__main__":
    unittest.main()
