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
5. Fix round 2 of #938: "placed by the adapter" is the exact `creation` the `APPLIED` row stores (a change of country,
   a moved database clock or a hand remake in the same second cannot move it); a written `/labels` or `/required` step is
   undone on the engine, a held `/unique` on the record alone; a default the engine would refuse (a choice outside the
   choices, a yes/no default other than on or off) is refused at plan, at readiness and before the write, on the field
   as the earlier steps leave it, and a yes/no default "on" is written as 1. The walk also runs on a choice field and a
   yes/no field.
Offline, on the simulated engine (which runs the engine's own default check). Synthetic data only.
"""
from __future__ import annotations

import contextlib
import copy
import json
import sqlite3
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from change_engine.adapter import FrappeBackendError
from change_engine.adapter.frappe_backend import FrappeRuntimeBackend, stored_creation
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    entity,
    setUpModule,
    tearDownModule,
)
from change_engine.tests.test_bpl_033_nothing_ignored import (
    OLD_CODE,
    WAREHOUSE,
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
# Fix round 2 (Eldon 32): the walk also runs on a choice field and a yes/no field.
SEEDED_CHOICE = {"id": "tier", "type": "select", "labels": LABELS, "required": True, "readOnly": True, "default": "gold",
                 "options": [{"value": v, "labels": {"en": v, "ar": v}} for v in ("gold", "silver")]}
SEEDED_YESNO = {"id": "active", "type": "boolean", "labels": LABELS, "required": True, "readOnly": True, "default": True}
CUSTOMER = {**entity("customer"), "fields": [SEEDED_FIELD, SEEDED_CHOICE, SEEDED_YESNO], "relations": []}
OWNER = {"id": "owner", "target": "item", "cardinality": "one", "kind": "reference", "required": True, "labels": LABELS}
ELEMENTS = {"entity": ("entity.set_property", "/entities/customer", None),
            "field": ("field.set_property", "/entities/customer/fields/vat_number", ("Customer", "custom_vat_number")),
            "relation": ("relation.set_property", "/entities/customer/relations/owner", ("Customer", "custom_owner")),
            "choice": ("field.set_property", "/entities/customer/fields/tier", ("Customer", "custom_tier")),
            "yesno": ("field.set_property", "/entities/customer/fields/active", ("Customer", "custom_active"))}
SCHEMA_ELEMENT = {"choice": "field", "yesno": "field"}
# A real other value for `/default` (another choice, the other yes/no answer), so the walk proves a write there too.
OTHER_DEFAULT = {"choice": "silver", "yesno": False}
# What the real adapter writes (BPL-033 slice 2, `WRITTEN_PROPERTIES`); every other case of the walk is refused at plan.
WRITTEN = {("field", "/labels", "set"), ("field", "/labels/en", "set"), ("field", "/required", "set"),
           ("field", "/required", "unset"), ("field", "/readOnly", "set"), ("field", "/readOnly", "unset"),
           ("field", "/default", "set"), ("field", "/default", "unset"), ("field", "/options", "set"),
           ("relation", "/labels", "set"), ("relation", "/labels/en", "set"), ("relation", "/required", "set"),
           ("relation", "/required", "unset")}
# The choice field's walked `/options` leave out its default, so the engine would refuse it (Eldon 18): refused at plan.
WRITTEN |= {(element, path, mode) for element in ("choice", "yesno") for (kind, path, mode) in WRITTEN
            if kind == "field" and (element, path, mode) != ("choice", "/options", "set")}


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
        return {"entity": CUSTOMER, "field": SEEDED_FIELD, "relation": OWNER, "choice": SEEDED_CHOICE,
                "yesno": SEEDED_YESNO}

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
            for path, spec, optional in schema_paths(SCHEMA_ELEMENT.get(element, element)):
                current = walk(self.held()[element], path)
                other = OTHER_DEFAULT[element] if path == "/default" and element in OTHER_DEFAULT else other_value(
                    spec, current, path)
                out.append((element, path, "set", current, other))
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

    def site_db(self):
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            return f.current_site_db()

    def field_row(self) -> dict:
        return next(r for r in self.site_rows("tabCustom Field").values() if (r["dt"], r["fieldname"]) == FIELD)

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
    """M1 and M3, fix round 2: "placed by the adapter" counts only for the Custom Field the engine holds now whose exact
    `creation` an `APPLIED` `dep_cf_` audit row of this site stores (no clock, time zone or country is read)."""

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

    def country(self, code: str) -> None:
        """The real `settings.set` of `/compliance/country` (it writes the site's time zone)."""
        step = full_step(1, "settings.set", "/compliance", {}, 1)
        step["params"] = {"property": "/country", "after": code}
        self.backend.execute_step(bpl027.TENANT, step)

    def stored(self) -> str | None:
        return stored_creation(self.applied_row().get("outcome_json"))

    def test_the_applied_row_stores_the_exact_creation(self) -> None:
        """Fix round 2: the `APPLIED` outcome stores the Custom Field's `creation` as the engine holds it, microseconds
        included, in the fixed form."""
        created = self.field_row()["creation"]
        self.assertNotEqual(created.microsecond, 0, "the simulated engine stamps microseconds, as DATETIME(6) holds them")
        self.assertEqual(self.stored(), created.strftime("%Y-%m-%d %H:%M:%S.%f"))
        self.assertEqual(json.loads(self.applied_row()["outcome_json"])["status"], "APPLIED")

    def test_a_country_change_keeps_the_field_ours_and_a_hand_remake_is_refused(self) -> None:
        for code, zone in (("eg", "Africa/Cairo"), ("ae", "Asia/Dubai")):
            with self.subTest(country=code):
                self.setUp()
                self.country(code)
                self.assertEqual(self.site_db().singles["System Settings"]["time_zone"], zone)
                self.assertTrue(self.placed(), "a field we placed stays ours after the country changes")
                self.assert_takes_a_step()
                self.make_again_by_hand()  # in the same hour, under the new zone
                self.assertFalse(self.placed())
                self.assert_refused_everywhere()

    def test_a_database_clock_moved_an_hour_either_way_changes_nothing(self) -> None:
        for hours in (1, -1):
            with self.subTest(hours=hours):
                self.setUp()
                self.site_db().db_utc_offset_seconds = hours * 3600
                self.assertTrue(self.placed())
                self.make_again_by_hand()
                self.assertFalse(self.placed())

    def test_a_field_remade_by_hand_in_the_same_second_is_refused(self) -> None:
        stamp = self.field_row()["creation"]
        self.make_again_by_hand()
        self.field_row()["creation"] = stamp.replace(microsecond=(stamp.microsecond + 1) % 1_000_000)
        self.assertFalse(self.placed())
        self.field_row()["creation"] = stamp  # only the very same creation counts
        self.assertTrue(self.placed())

    def test_a_creation_on_a_whole_second_is_compared_in_the_fixed_form(self) -> None:
        """A `creation` with zero microseconds keeps its `.000000` on both sides (a plain text form would drop it)."""
        whole = self.field_row()["creation"].replace(microsecond=0)
        self.field_row()["creation"] = whole
        row = self.applied_row()
        row["outcome_json"] = json.dumps({**json.loads(row["outcome_json"]),
                                          "fieldCreation": whole.strftime("%Y-%m-%d %H:%M:%S") + ".000000"})
        self.assertTrue(self.placed())

    def test_an_older_row_with_no_stored_creation_proves_nothing(self) -> None:
        """A `dep_cf_` row written before fix round 2 stores no creation: it fails closed, whatever the clocks say, so a
        change of country changes nothing for it (the owner sees `protected_subject`)."""
        row = self.applied_row()
        for outcome in (None, "", "not json", json.dumps({"status": "APPLIED"}), json.dumps(["x"])):
            with self.subTest(outcome=outcome):
                row["outcome_json"] = outcome
                self.assertFalse(self.placed())
        self.assert_refused_everywhere()

    def test_a_stored_value_in_another_form_proves_nothing(self) -> None:
        created = self.field_row()["creation"]
        row = self.applied_row()
        outcome = json.loads(row["outcome_json"])
        for value in (created.strftime("%Y-%m-%d %H:%M:%S"), created.isoformat(), str(created.timestamp()), 1, None,
                      (created + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S.%f")):
            with self.subTest(value=value):
                row["outcome_json"] = json.dumps({**outcome, "fieldCreation": value})
                self.assertFalse(self.placed())

    def test_a_creation_that_cannot_be_read_back_is_never_applied(self) -> None:
        """No `APPLIED` row without its proof: the deployment is held for recovery, and the step is refused."""
        step = full_step(1, "field.add", "/entities/customer/fields/memo", {"id": "memo", "type": "string",
                                                                           "labels": LABELS}, 5, parent="customer")
        with mock.patch("change_engine.adapter.frappe_backend.field_creation", return_value=None):
            with self.assertRaises(FrappeBackendError) as err:
                self.backend.execute_step(bpl027.TENANT, step)
        self.assertNotIn("APPLIED", [r["status"] for r in self.site_rows(AUDIT).values() if r.get("fieldname") == "custom_memo"])
        self.assertFalse(err.exception.side_effect_free)

    def assert_takes_a_step(self) -> None:
        step = default_step("vat_number", "today", before="d0")
        self.backend.check_ready(bpl027.TENANT, [step])
        self.backend.execute_step(bpl027.TENANT, step)
        self.assertEqual(getattr(self.eng.get_meta(FIELD[0]).get_field(FIELD[1]), "default", None), "today")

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
    audit table's columns whose text columns ignore case (`COLLATE NOCASE`, as a MariaDB `_ci` collation would). Fix
    round 2: a row counts only when its outcome stores exactly the `creation` the Custom Field holds now; no clock or time
    zone is compared, so the time-zone limit of fix round 1 is gone. What only MariaDB can prove: its real collation, and
    that `creation` reads back from DATETIME(6) with its microseconds (no BPL-033 or ERP-026 real-bench test places a
    field through this backend; the BPL-027 live class of the real-bench job does, UNVERIFIED until it runs)."""

    COLUMNS = ("name", "deployment_id", "site_id", "doctype", "fieldname", "status", "outcome_json")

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
        created = self.field_row()["creation"]
        ours = json.dumps({"status": "APPLIED", "fieldCreation": created.strftime("%Y-%m-%d %H:%M:%S.%f")})
        other = json.dumps({"status": "APPLIED", "fieldCreation": (created + timedelta(microseconds=1)).strftime(
            "%Y-%m-%d %H:%M:%S.%f")})
        site = bpl027.TENANT
        cases = {
            "this site": (("r1", "dep_cf_1", site, *FIELD, "APPLIED", ours), (site,), True),
            "the alias": (("r1", "dep_cf_1", self.alias, *FIELD, "APPLIED", ours), (site, self.alias), True),
            "the alias not read": (("r1", "dep_cf_1", self.alias, *FIELD, "APPLIED", ours), (site,), False),
            "another site": (("r1", "dep_cf_1", "t_b", *FIELD, "APPLIED", ours), (site,), False),
            "the site in other case": (("r1", "dep_cf_1", site.upper(), *FIELD, "APPLIED", ours), (site,), False),
            "the type in other case": (("r1", "dep_cf_1", site, "CUSTOMER", FIELD[1], "APPLIED", ours), (site,), False),
            "another field": (("r1", "dep_cf_1", site, FIELD[0], "custom_x", "APPLIED", ours), (site,), False),
            "prepared": (("r1", "dep_cf_1", site, *FIELD, "PREPARED", ours), (site,), False),
            "evidence": (("r1#b", "dep_cf_1#baseline", site, *FIELD, "EVIDENCE_BASELINE", ours), (site,), False),
            "a property setter": (("r1", "dep_ps_1", site, *FIELD, "APPLIED", ours), (site,), False),
            "the prefix in other case": (("r1", "DEP_CF_1", site, *FIELD, "APPLIED", ours), (site,), False),
            "an underscore wildcard": (("r1", "depxcfx1", site, *FIELD, "APPLIED", ours), (site,), False),
            "another creation": (("r1", "dep_cf_1", site, *FIELD, "APPLIED", other), (site,), False),
            "an older row with none stored": (("r1", "dep_cf_1", site, *FIELD, "APPLIED", '{"status": "APPLIED"}'),
                                              (site,), False),
            "never finalized": (("r1", "dep_cf_1", site, *FIELD, "APPLIED", None), (site,), False),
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
        # c402: the label steps go from and back to the label the site holds, so the rollback is whole (contract 5.7)
        back = type_and_label("string", "vat_number", type_before="text", label_before="y")
        self.old = artifact(type_and_label("text", "y", label_before="vat_number"), base=revision(self.revision),
                            target=self.revision + 1,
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
        self.assertEqual((held.fieldtype, held.label), ("Data", "vat_number"))
        self.assertEqual((record_field(self, "customer", "vat_number")["type"],
                          record_field(self, "customer", "vat_number")["labels"]["en"]), ("string", "vat_number"))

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


# --- Fix round 2 of #938 -------------------------------------------------------------------------------------------

def prop_step(seq: int, prop: str, before, after, field_id: str = "vat_number") -> dict:
    step = full_step(seq, "field.set_property", f"/entities/customer/fields/{field_id}", {}, 6, parent="customer")
    step["params"] = {"property": prop, "before": before, "after": after}
    return step


class TestAWrittenStepIsUndoneOnTheEngine(_PlacedSite):
    """D6 (Eldon) and the check's test gap: compensation undoes a written step on the engine, never on the record alone
    (`writes_nothing` is True only for what this backend never writes); a held `/unique` is undone on the record alone."""

    def setUp(self) -> None:
        UndoSite.setUp(self)
        vat = {"id": "vat_number", "type": "string", "labels": {"en": "vat_number", "ar": "vat_number"},
               "required": False, "unique": False}
        self.legacy_site([[entity_add({**entity("customer"), "fields": [vat]})]], old_code=False)
        self.alias = self.backend.site_resolver.resolve(bpl027.TENANT)

    def compensate(self, steps: list, key: str) -> dict:
        undo = [prop_step(i, s["params"]["property"], s["params"]["after"], s["params"]["before"])
                for i, s in enumerate(reversed(steps), 1)]
        fail = full_step(len(steps) + 1, "location.disable", "/locations/wh_a", WAREHOUSE, 17)
        inverse = artifact([full_step(1, "location.upsert", "/locations/wh_a", WAREHOUSE, 3),
                            *[{**u, "seq": i} for i, u in enumerate(undo, 2)]],
                           kind="inverse", base=revision(self.revision + 1), target=self.revision)
        fwd = artifact([*steps, fail], base=revision(self.revision), target=self.revision + 1, inverse=inverse)
        self.adapter.fault("execute", step_seq=len(steps) + 1)
        return self.run_artifact(fwd, key)

    def test_a_written_label_and_required_step_are_undone_on_the_engine(self) -> None:
        """The engine reads as before: the field shows its old label and is not mandatory (the undo writes the old values
        as property setters, so the setter list itself is not compared)."""
        before, record = field_meta(self.eng, *FIELD), copy.deepcopy(self.adapter.store.get_site(bpl027.TENANT).config)
        out = self.compensate([prop_step(1, "/labels/en", "vat_number", "y"), prop_step(2, "/required", False, True)],
                              "idemp_bpl033_s2_fix2_written")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual([s["status"] for s in out["steps"]], ["compensated", "compensated", "failed"], out)
        self.assertEqual(field_meta(self.eng, *FIELD), before, "a written step was undone on the record alone")
        self.assertEqual(self.adapter.store.get_site(bpl027.TENANT).config, record)

    def test_a_held_unique_is_undone_on_the_record_alone(self) -> None:
        self.field_row()["unique"] = 1  # the engine field already holds unique; the record says not
        before, record = engine_view(self.eng), copy.deepcopy(self.adapter.store.get_site(bpl027.TENANT).config)
        out = self.compensate([prop_step(1, "/unique", False, True)], "idemp_bpl033_s2_fix2_unique")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual(engine_view(self.eng), before)
        self.assertEqual(self.field_row()["unique"], 1)
        self.assertEqual(self.adapter.store.get_site(bpl027.TENANT).config, record)


TIER = {"id": "tier", "type": "select", "labels": {"en": "tier", "ar": "tier"}, "default": "gold",
        "options": [{"value": "gold", "labels": {"en": "gold", "ar": "gold"}}, {"value": "silver", "labels": {"en": "silver", "ar": "silver"}}]}
ACTIVE = {"id": "active", "type": "boolean", "labels": {"en": "active", "ar": "active"}, "default": False}
TIER_FIELD = ("Customer", "custom_tier")
ACTIVE_FIELD = ("Customer", "custom_active")


def choices(*values: str) -> list:
    return [{"value": v, "labels": {"en": v, "ar": v}} for v in values]


def option_step(seq: int, kind: str, value: str | None = None, order: list | None = None, previous: list | None = None
                ) -> dict:
    """An option step as the compiler emits it (phases of artifact schema 0.1.0 to 0.3.0)."""
    pointer = "/entities/customer/fields/tier/options" + (f"/{value}" if value else "")
    phase = {"option.add": 5, "option.reorder": 6, "option.quarantine": 15}[kind]
    step = full_step(seq, kind, pointer, {"value": value, "labels": {"en": value, "ar": value}} if value else {}, phase,
                     parent="customer", impact="destructive" if kind == "option.quarantine" else "config")
    if value:
        step["subject"] = {"kind": "option", "id": value, "parents": [{"kind": "entity", "id": "customer"},
                                                                      {"kind": "field", "id": "tier"}]}
    else:
        step["subject"] = {"kind": "field", "id": "tier", "parents": [{"kind": "entity", "id": "customer"}]}
        step["params"] = {"order": order, "previousOrder": previous if previous is not None else order}
    return step


class TestADefaultTheEngineWouldRefuse(UndoSite):
    """Eldon 18, 25 (High) and 21, 30, 32 on #938: a choice default outside the choices, or a yes/no default other than
    unset, true, false, 0, 1, '0' or '1', is refused at plan, at readiness and on execute, before any write, on the field
    as the earlier steps of the same plan leave it; a yes/no default "on" is written as 1. The simulated engine runs the
    engine's own default check (`check_illegal_default`), so a step that slips through fails at the write."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add({**entity("customer"), "fields": [TIER, ACTIVE]})]], old_code=False)

    def fwd(self, steps: list, undo: list) -> dict:
        inverse = artifact([{**u, "seq": i} for i, u in enumerate(undo, 1)], kind="inverse",
                           base=revision(self.revision + 1), target=self.revision)
        return artifact([{**s, "seq": i} for i, s in enumerate(steps, 1)], base=revision(self.revision),
                        target=self.revision + 1, inverse=inverse)

    def tier(self) -> tuple:
        held = self.eng.get_meta(TIER_FIELD[0]).get_field(TIER_FIELD[1])
        return getattr(held, "options", None), getattr(held, "default", None)

    def active_default(self):
        return getattr(self.eng.get_meta(ACTIVE_FIELD[0]).get_field(ACTIVE_FIELD[1]), "default", None)

    def assert_refused_everywhere(self, steps: list, undo: list) -> None:
        before = engine_view(self.eng), self.tier()
        plan = self.call("plan", {"artifact": self.fwd(steps, undo)})
        self.assertEqual(plan["verdict"], "rejected", plan)
        self.assertIn(("blocked", "unsupported_value_type"), [(s["disposition"], s.get("reasonCode")) for s in plan["steps"]])
        with self.assertRaises(FrappeBackendError) as ready:
            self.backend.check_ready(bpl027.TENANT, steps)
        self.assertEqual(ready.exception.details.get("reasonCode"), "unsupported_value_type")
        self.assertTrue(ready.exception.side_effect_free)
        self.assertEqual((engine_view(self.eng), self.tier()), before)

    def assert_execute_refuses(self, step: dict) -> None:
        before = engine_view(self.eng), self.tier()
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, step)
        self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type")
        self.assertEqual((engine_view(self.eng), self.tier()), before)

    def test_a_default_outside_the_choices_is_refused_everywhere(self) -> None:
        step = prop_step(1, "/default", "gold", "lead", "tier")
        self.assert_refused_everywhere([step], [prop_step(1, "/default", "lead", "gold", "tier")])
        self.assert_execute_refuses(step)

    def test_new_choices_without_the_current_default_are_refused_everywhere(self) -> None:
        step = prop_step(1, "/options", choices("gold", "silver"), choices("silver", "bronze"), "tier")
        self.assert_refused_everywhere([step], [prop_step(1, "/options", choices("silver", "bronze"), choices("gold", "silver"), "tier")])
        self.assert_execute_refuses(step)

    def test_choices_taken_away_while_the_default_stands_are_refused_everywhere(self) -> None:
        step = option_step(1, "option.quarantine", "gold")
        self.assert_refused_everywhere([step], [option_step(1, "option.add", "gold"),
                                                option_step(2, "option.reorder", order=["gold", "silver"])])
        self.assert_execute_refuses(step)
        self.assert_execute_refuses(prop_step(1, "/options", None, None, "tier"))  # an unset leaves no choices

    def test_a_yes_no_default_other_than_on_or_off_is_refused_everywhere(self) -> None:
        for value in ("yes", "True", "2", 2, -1, 0.5):
            with self.subTest(default=value):
                step = prop_step(1, "/default", False, value, "active")
                self.assert_refused_everywhere([step], [prop_step(1, "/default", value, False, "active")])
                self.assert_execute_refuses(step)

    def test_the_predicate_follows_the_engine_rule(self) -> None:
        from change_engine.adapter.frappe_backend import illegal_default
        for value in (None, "", True, False, 0, 1, "0", "1"):
            self.assertFalse(illegal_default("Check", None, value), value)
        for value in ("yes", "True", "2", 2, 0.5, [1]):
            self.assertTrue(illegal_default("Check", None, value), value)
        self.assertFalse(illegal_default("Select", "a\nb", "b"))
        self.assertFalse(illegal_default("Select", "gold\nsilver", ""))
        self.assertTrue(illegal_default("Select", "gold\nsilver", "bronze"))
        self.assertTrue(illegal_default("Select", "", "gold"))
        self.assertTrue(illegal_default("Select", "1\n2", 1))
        self.assertFalse(illegal_default("Data", None, "anything"))

    def test_an_added_choice_then_that_default_passes_and_rolls_back(self) -> None:
        steps = [option_step(1, "option.add", "bronze"), option_step(2, "option.reorder", order=["gold", "silver", "bronze"], previous=["gold", "silver", "bronze"]),
                 prop_step(3, "/default", "gold", "bronze", "tier")]
        undo = [prop_step(1, "/default", "bronze", "gold", "tier"),  # BPL-050: the forward reorder's partner below
                option_step(2, "option.reorder", order=["gold", "silver", "bronze"]), option_step(3, "option.quarantine", "bronze")]
        self.assertEqual(self.backend.default_refusals(bpl027.TENANT, [steps[0], steps[2]]), set(), "the add alone counts")
        self.backend.check_ready(bpl027.TENANT, steps)
        fwd = self.fwd(steps, undo)
        out = self.run_artifact(fwd, "idemp_bpl033_s2_fix2_addc")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual(self.tier(), ("gold\nsilver\nbronze", "bronze"))
        back = self.run_artifact(fwd, "idemp_bpl033_s2_fix2_addc_back", operation="rollback")
        self.assertEqual((back["status"], back["site"]["state"]), ("applied", "ready"), back)
        self.assertEqual(self.tier(), ("gold\nsilver", "gold"))

    def test_the_default_moved_first_lets_the_old_choice_go(self) -> None:
        # BPL-050: the inverse reorder has its forward partner at the same pointer (reorders come in pairs)
        steps = [prop_step(1, "/default", "gold", "silver", "tier"),
                 option_step(2, "option.reorder", order=["silver", "gold"], previous=["gold", "silver"]),
                 option_step(3, "option.quarantine", "gold")]
        undo = [option_step(1, "option.add", "gold"), option_step(2, "option.reorder", order=["gold", "silver"]),
                prop_step(3, "/default", "silver", "gold", "tier")]
        self.backend.check_ready(bpl027.TENANT, steps)
        out = self.run_artifact(self.fwd(steps, undo), "idemp_bpl033_s2_fix2_moved")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual(self.tier(), ("silver", "silver"))

    def test_a_field_added_then_its_default_set_in_one_list(self) -> None:
        """`field.add` then `/default` of that field in one list: readiness and the plan's read judge the default on the
        field as the add defines it. (The plan itself answers `subject_missing` for a `set_property` of a field the same
        artifact adds, as before this round: the compiler folds such a default into the definition.)"""
        level = {"id": "level", "type": "select", "labels": {"en": "level", "ar": "level"}, "options": choices("low", "high")}
        add = full_step(1, "field.add", "/entities/customer/fields/level", level, 5, parent="customer",
                        impact="data_shape", ddl="additive")
        for value, ok in (("high", True), ("lead", False)):
            with self.subTest(default=value):
                steps = [add, prop_step(2, "/default", None, value, "level")]
                self.assertEqual(self.backend.default_refusals(bpl027.TENANT, steps), set() if ok else {1})
                if ok:
                    self.backend.check_ready(bpl027.TENANT, steps)
                else:
                    with self.assertRaises(FrappeBackendError) as err:
                        self.backend.check_ready(bpl027.TENANT, steps)
                    self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type")
        bad = full_step(1, "field.add", "/entities/customer/fields/level", {**level, "default": "lead"}, 5,
                        parent="customer", impact="data_shape", ddl="additive")
        self.assertEqual(self.backend.default_refusals(bpl027.TENANT, [bad]), {0})
        self.assert_execute_refuses(bad)

    def test_compensation_goes_back_to_the_old_default_without_a_lock(self) -> None:
        """The default moves to b and the choices become b, c; a later step fails: the choices come back first, then the
        old default a, so no write meets a default that is not a choice."""
        steps = [prop_step(1, "/default", "gold", "silver", "tier"),
                 prop_step(2, "/options", choices("gold", "silver"), choices("silver", "bronze"), "tier"),
                 full_step(3, "location.disable", "/locations/wh_a", WAREHOUSE, 17)]
        undo = [full_step(1, "location.upsert", "/locations/wh_a", WAREHOUSE, 3),
                prop_step(2, "/options", choices("silver", "bronze"), choices("gold", "silver"), "tier"),
                prop_step(3, "/default", "silver", "gold", "tier")]
        before = self.tier()
        self.adapter.fault("execute", step_seq=3)
        out = self.run_artifact(self.fwd(steps, undo), "idemp_bpl033_s2_fix2_comp")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual(self.tier(), before)

    def test_a_rollback_that_would_meet_an_old_default_is_refused_at_plan(self) -> None:
        """The same forward, but its stored inverse puts the default back before the choices: the rollback would write a
        default that is not a choice, so the forward is refused at plan (and the inverse alone at readiness)."""
        steps = [prop_step(1, "/default", "gold", "silver", "tier"),
                 prop_step(2, "/options", choices("gold", "silver"), choices("silver", "bronze"), "tier")]
        undo = [prop_step(1, "/default", "silver", "gold", "tier"),
                prop_step(2, "/options", choices("silver", "bronze"), choices("gold", "silver"), "tier")]
        plan = self.call("plan", {"artifact": self.fwd(steps, undo)})
        self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]],
                         [("blocked", "unsupported_value_type")] * 2)
        self.backend.check_ready(bpl027.TENANT, steps)  # the forward alone is fine
        for step in steps:
            self.backend.execute_step(bpl027.TENANT, step)
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.check_ready(bpl027.TENANT, undo)
        self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type")

    def test_a_step_whose_undo_writes_a_default_that_is_no_choice_is_refused(self) -> None:
        """Its `before` is where its undo puts the field back: a `before` outside the choices would lock compensation."""
        step = prop_step(1, "/default", "zz", "silver", "tier")
        self.assert_refused_everywhere([step], [prop_step(1, "/default", "silver", "zz", "tier")])

    def test_a_yes_no_default_on_is_written_as_1_and_rolled_back_to_0(self) -> None:
        from change_engine.adapter.simulated_frappe import engine_cint
        self.assertEqual(engine_cint(self.active_default()), 0)
        steps, undo = [prop_step(1, "/default", False, True, "active")], [prop_step(1, "/default", True, False, "active")]
        fwd = self.fwd(steps, undo)
        out = self.run_artifact(fwd, "idemp_bpl033_s2_fix2_on")
        self.assertEqual(out["status"], "applied", out)
        self.assertEqual((engine_cint(self.active_default()), str(self.active_default())), (1, "1"))
        back = self.run_artifact(fwd, "idemp_bpl033_s2_fix2_on_back", operation="rollback")
        self.assertEqual(back["status"], "applied", back)
        self.assertEqual((engine_cint(self.active_default()), str(self.active_default())), (0, "0"))

    def test_a_new_yes_no_field_on_by_default_holds_1(self) -> None:
        from change_engine.adapter.simulated_frappe import engine_cint
        flag = {"id": "flag", "type": "boolean", "labels": {"en": "flag", "ar": "flag"}, "default": True}
        self.backend.execute_step(bpl027.TENANT, full_step(1, "field.add", "/entities/customer/fields/flag", flag, 5,
                                                           parent="customer", impact="data_shape", ddl="additive"))
        held = getattr(self.eng.get_meta("Customer").get_field("custom_flag"), "default", None)
        self.assertEqual((engine_cint(held), str(held)), (1, "1"))


class TestSlice3Defaults(UndoSite):
    """BPL-033 slice 3, N1 and N2 of the #938 fix-check. N1: an `entity.add` of a new type with a default the engine would
    refuse is refused at plan, at readiness and before the write, and the simulated engine itself refuses such a type (it
    checks every field of the type, as the engine does). N2: a restore writes no default, so a yes/no field holding an
    older "True" (the engine reads it as 0) is put back, judged by the engine's own rule, not refused."""

    BAD_FIELDS = {
        "choice default outside the choices": {"id": "stage", "type": "select", "labels": LABELS, "default": "lead",
                                               "options": choices("new", "won")},
        "yes/no default 2": {"id": "vip", "type": "boolean", "labels": LABELS, "default": "2"},
        "yes/no default yes": {"id": "vip", "type": "boolean", "labels": LABELS, "default": "yes"},
    }

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add({**entity("customer"), "fields": [TIER, ACTIVE]})]], old_code=False)

    # the site and helpers of the class above, without running its tests again
    fwd = TestADefaultTheEngineWouldRefuse.fwd
    tier = TestADefaultTheEngineWouldRefuse.tier
    active_default = TestADefaultTheEngineWouldRefuse.active_default
    assert_execute_refuses = TestADefaultTheEngineWouldRefuse.assert_execute_refuses

    def widget(self, field: dict) -> dict:
        return {**entity("widget"), "fields": [{"id": "note", "type": "string", "labels": LABELS}, field], "relations": []}

    def test_a_new_type_with_a_default_the_engine_refuses_is_refused_everywhere(self) -> None:
        for name, field in self.BAD_FIELDS.items():
            with self.subTest(name):
                step = entity_add(self.widget(field), seq=1)
                before = engine_view(self.eng)
                plan = self.call("plan", {"artifact": self.fwd([step], [])})
                self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]],
                                 [("blocked", "unsupported_value_type")], plan)
                for check in (self.backend.check_ready, lambda t, steps: self.backend.execute_step(t, steps[0])):
                    with self.assertRaises(FrappeBackendError) as err:
                        check(bpl027.TENANT, [step])
                    self.assertEqual((err.exception.code, err.exception.details.get("reasonCode")),
                                     ("plan_rejected", "unsupported_value_type"))
                    self.assertTrue(err.exception.side_effect_free)
                self.assertEqual(engine_view(self.eng), before)
                self.assertNotIn("Widget", before["types"])

    def test_the_simulated_engine_refuses_such_a_type_itself(self) -> None:
        """With the adapter's own checks off, the engine model still refuses the type at the write (it checks every field
        of a new type, as `validate_fields_for_doctype` does), so a step that slips through never answers applied. ("yes"
        is left out: the engine stores it and reads it as 0; only our stricter rule refuses it.)"""
        for name, field in self.BAD_FIELDS.items():
            if name == "yes/no default yes":
                continue
            with self.subTest(name), \
                    mock.patch.object(FrappeRuntimeBackend, "_definition_default_illegal", return_value=False), \
                    mock.patch.object(FrappeRuntimeBackend, "_default_refusals", return_value=set()):
                with self.assertRaises(Exception):
                    self.backend.execute_step(bpl027.TENANT, entity_add(self.widget(field), seq=1))
                self.assertNotIn("Widget", engine_view(self.eng)["types"])

    def test_the_simulated_engine_checks_every_field_of_the_type(self) -> None:
        """A property setter on one field is refused when another field of the type holds a default the engine refuses."""
        site = self.eng.current_site_db()
        row = next(r for r in site.rows["tabCustom Field"].values() if (r["dt"], r["fieldname"]) == TIER_FIELD)
        row["default"] = "lead"  # placed on the engine by hand, outside any save
        with self.assertRaises(ValueError):
            self.eng.get_doc({"doctype": "Property Setter", "doc_type": "Customer", "field_name": "custom_active",
                              "property": "hidden", "value": "1", "property_type": "Check"}).insert()

    def older_true(self) -> None:
        site = self.eng.current_site_db()
        row = next(r for r in site.rows["tabCustom Field"].values() if (r["dt"], r["fieldname"]) == ACTIVE_FIELD)
        row["default"] = "True"  # an older site: the word the engine reads as 0

    def quarantine_and_restore(self) -> tuple[dict, dict]:
        pointer = "/entities/customer/fields/active"
        return (full_step(1, "field.quarantine", pointer, ACTIVE, 15, parent="customer", impact="destructive"),
                full_step(1, "field.add", pointer, ACTIVE, 5, parent="customer", impact="data_shape", ddl="additive"))

    def active_view(self) -> tuple:
        """The field as the engine shows it (a quarantine and its restore leave property setters, by design) and the
        engine's fields and types."""
        view = engine_view(self.eng)
        return field_meta(self.eng, *ACTIVE_FIELD), view["fields"], view["types"]

    def test_a_restore_of_an_older_yes_no_default_rolls_back(self) -> None:
        self.older_true()
        removal, restore = self.quarantine_and_restore()
        self.assertEqual(self.backend.default_refusals(bpl027.TENANT, [restore]), set(), "a restore writes no default")
        before = self.active_view()
        fwd = self.fwd([removal], [restore])
        self.assertEqual(self.run_artifact(fwd, "idemp_bpl033_s3_true")["status"], "applied")
        back = self.run_artifact(fwd, "idemp_bpl033_s3_true_back", operation="rollback")
        self.assertEqual((back["status"], back["site"]["state"]), ("applied", "ready"), back)
        self.assertEqual((self.active_view(), self.active_default()), (before, "True"), "put back, default untouched")

    def test_a_restore_of_an_older_yes_no_default_compensates(self) -> None:
        self.older_true()
        removal, restore = self.quarantine_and_restore()
        before = self.active_view()
        fwd = self.fwd([removal, full_step(2, "location.disable", "/locations/wh_a", WAREHOUSE, 17)],
                       [full_step(1, "location.upsert", "/locations/wh_a", WAREHOUSE, 3), restore])
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(fwd, "idemp_bpl033_s3_true_comp")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual(self.active_view(), before)

    def test_a_held_yes_no_default_too_big_for_a_number_restores(self) -> None:
        """Fix round 1 (L2 of the #953 review): "inf", "Infinity" and "1e999" overflowed our reading of the engine's rule
        (an error, so the restore failed); the engine's `cint` reads them as 0 and passes them, and so do we now."""
        from change_engine.adapter.frappe_backend import engine_refuses_default
        from change_engine.adapter.simulated_frappe import engine_cint
        _, restore = self.quarantine_and_restore()
        site = self.eng.current_site_db()
        row = next(r for r in site.rows["tabCustom Field"].values() if (r["dt"], r["fieldname"]) == ACTIVE_FIELD)
        for value in ("inf", "Infinity", "-inf", "1e999"):
            with self.subTest(value):
                self.assertEqual((engine_refuses_default("Check", None, value), engine_cint(value)), (False, 0))
                row["default"] = value
                self.assertEqual(self.backend.default_refusals(bpl027.TENANT, [restore]), set())

    def test_a_held_yes_no_default_2_is_refused_when_the_field_is_put_back(self) -> None:
        """Fix round 2 (Eldon's change 3): the engine's own rule still refuses a yes/no default it reads as 2, so a field
        that holds "2" is not put back (the engine would refuse every later save of the type)."""
        _, restore = self.quarantine_and_restore()
        site = self.eng.current_site_db()
        row = next(r for r in site.rows["tabCustom Field"].values() if (r["dt"], r["fieldname"]) == ACTIVE_FIELD)
        row["default"] = "2"
        self.assertEqual(self.backend.default_refusals(bpl027.TENANT, [restore]), {0})

    def test_a_new_field_with_that_default_is_still_refused(self) -> None:
        """Control: only a restore is judged by the engine's rule; a new field still meets the stricter one."""
        flag = {"id": "flag", "type": "boolean", "labels": LABELS, "default": "True"}
        add = full_step(1, "field.add", "/entities/customer/fields/flag", flag, 5, parent="customer",
                        impact="data_shape", ddl="additive")
        self.assertEqual(self.backend.default_refusals(bpl027.TENANT, [add]), {0})
        self.assert_execute_refuses(add)
        site = self.eng.current_site_db()
        row = next(r for r in site.rows["tabCustom Field"].values() if (r["dt"], r["fieldname"]) == TIER_FIELD)
        row["default"] = "lead"  # a held choice default the engine itself refuses: its restore is refused too
        tier_restore = full_step(1, "field.add", "/entities/customer/fields/tier", TIER, 5, parent="customer",
                                 impact="data_shape", ddl="additive")
        self.assertEqual(self.backend.default_refusals(bpl027.TENANT, [tier_restore]), {0})


# --- Fix round 3 of #938 (Eldon's change A): a field that a step only puts back is not judged ---------------------------

MEMO = {"id": "memo", "type": "string", "labels": {"en": "memo", "ar": "memo"}, "default": "d"}
UNJUDGED = mock.patch.object(FrappeRuntimeBackend, "_default_refusals", lambda *a, **k: set())


def older_site_takes_default():
    """How an older site took a default: neither the plan nor the write judged it (before fix round 2)."""
    stack = contextlib.ExitStack()
    stack.enter_context(UNJUDGED)
    stack.enter_context(mock.patch.object(FrappeRuntimeBackend, "_refuse_illegal_default", lambda *a, **k: None))
    return stack


def field_step(seq: int, kind: str, field: dict, phase: int) -> dict:
    return full_step(seq, kind, f"/entities/customer/fields/{field['id']}", field, phase, parent="customer",
                     impact="destructive" if kind.endswith("quarantine") else "data_shape",
                     ddl="additive" if kind.endswith(".add") else "none")


class TestAFieldOnlyPutBackIsNotJudged(UndoSite):
    """Eldon's change A on #938: a removal on an older site whose record (or engine) holds a default the engine would
    refuse, then a later step fails: the way back only puts the field back (no default is written), so it is not judged
    on that default and the site never locks. A field the step really makes is still judged (the N1 tests below)."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[entity_add({**entity("customer"), "fields": [ACTIVE, MEMO]})]], old_code=False)

    def older(self, step: dict, back: dict, key: str, patches) -> None:
        art = artifact([step], base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact([back], kind="inverse", base=revision(self.revision + 1), target=self.revision))
        with patches:
            out = self.run_artifact(art, key)
        self.assertEqual(out["status"], "applied", out)
        self.revision += 1

    def older_yes(self) -> None:
        """The record holds the yes/no default "yes" (the engine reads it as 0 and stores it)."""
        self.older(prop_step(1, "/default", False, "yes", "active"), prop_step(1, "/default", "yes", False, "active"),
                   "idemp_bpl033_s2_fix3_yes", older_site_takes_default())
        self.assertEqual(record_field(self, "customer", "active")["default"], "yes")

    def older_type(self, to: str) -> None:
        """A text field with a default took `/type` to yes/no or choices, and the old code wrote nothing."""
        step = full_step(1, "field.set_property", "/entities/customer/fields/memo", {}, 6, parent="customer",
                         impact="data_shape", ddl="semantic")
        step["params"] = {"property": "/type", "before": "string", "after": to}
        back = {**step, "params": {"property": "/type", "before": to, "after": "string"}}
        stack = contextlib.ExitStack()
        stack.enter_context(OLD_CODE)
        stack.enter_context(older_engine_takes_type())
        stack.enter_context(UNJUDGED)
        self.older(step, back, f"idemp_bpl033_s2_fix3_type_{to}", stack)
        self.assertEqual((record_field(self, "customer", "memo")["type"], record_field(self, "customer", "memo")["default"]),
                         (to, "d"))

    def removal(self, field_id: str) -> dict:
        held = record_field(self, "customer", field_id)
        return self.forward(field_step(1, "field.quarantine", held, 15), field_step(2, "field.add", held, 5))

    def seen(self, field_id: str) -> tuple:
        """The field as the engine shows it (a restore writes hidden, mandatory and read only as setters), and the record."""
        return field_meta(self.eng, "Customer", f"custom_{field_id}"), copy.deepcopy(
            self.adapter.store.get_site(bpl027.TENANT).config)

    def assert_comp(self, field_id: str, key: str) -> None:
        before = self.seen(field_id)
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(self.removal(field_id), key)
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual(self.seen(field_id), before)

    def assert_back(self, field_id: str, key: str) -> None:
        before, fwd = self.seen(field_id), self.removal(field_id)
        self.assertEqual(self.run_artifact(fwd, key)["status"], "applied")
        self.assertEqual(field_meta(self.eng, "Customer", f"custom_{field_id}")["hidden"], 1)
        out = self.run_artifact(fwd, key + "_back", operation="rollback")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertEqual(self.seen(field_id)[0], before[0])

    def test_a_recorded_yes_no_default_yes_compensates(self) -> None:
        self.older_yes()
        self.assert_comp("active", "idemp_bpl033_s2_fix3_c_yes")

    def test_a_recorded_yes_no_default_yes_rolls_back(self) -> None:
        self.older_yes()
        self.assert_back("active", "idemp_bpl033_s2_fix3_b_yes")

    def test_an_older_type_change_to_yes_no_or_choices_on_a_text_field_compensates(self) -> None:
        for to in ("boolean", "select"):
            with self.subTest(type=to):
                self.setUp()
                self.older_type(to)
                self.assert_comp("memo", f"idemp_bpl033_s2_fix3_c_{to}")

    def test_an_older_type_change_rolls_back(self) -> None:
        for to in ("boolean", "select"):
            with self.subTest(type=to):
                self.setUp()
                self.older_type(to)
                self.assert_back("memo", f"idemp_bpl033_s2_fix3_b_{to}")

    def test_an_engine_holding_the_word_true_rolls_back(self) -> None:
        """Eldon's third case: the engine still holds "True" (an older write); the removal and its rollback apply."""
        self.older(prop_step(1, "/default", False, True, "active"), prop_step(1, "/default", True, False, "active"),
                   "idemp_bpl033_s2_fix3_true", contextlib.nullcontext())
        rows = self.eng.current_site_db().rows["tabProperty Setter"]
        row = next(r for r in rows.values() if (r.get("field_name"), r.get("property")) == ("custom_active", "default"))
        row["value"] = "True"
        self.assertEqual(self.eng.get_meta(ACTIVE_FIELD[0]).get_field(ACTIVE_FIELD[1]).default, "True")
        self.assert_back("active", "idemp_bpl033_s2_fix3_b_true")

    def test_the_failing_step_last_then_a_second_plan_applies(self) -> None:
        """Brief item 4: the removal, a label step, and the failing step last; compensated and ready. A second plan of
        the same removal then applies (the field still counts as placed by the adapter)."""
        self.older_yes()
        held = record_field(self, "customer", "active")
        label = prop_step(2, "/labels/en", "memo", "note", "memo")
        inverse = artifact([full_step(1, "location.upsert", "/locations/wh_a", WAREHOUSE, 3),
                            prop_step(2, "/labels/en", "note", "memo", "memo"), field_step(3, "field.add", held, 5)],
                           kind="inverse", base=revision(8), target=self.revision)
        fwd = artifact([field_step(1, "field.quarantine", held, 15), label,
                        full_step(3, "location.disable", "/locations/wh_a", WAREHOUSE, 17)],
                       base=revision(self.revision), target=8, inverse=inverse)
        before = self.seen("active"), field_meta(self.eng, "Customer", "custom_memo")
        self.adapter.fault("execute", step_seq=3)
        out = self.run_artifact(fwd, "idemp_bpl033_s2_fix3_last")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual((self.seen("active"), field_meta(self.eng, "Customer", "custom_memo")), before)
        again = self.run_artifact(self.removal("active"), "idemp_bpl033_s2_fix3_again")
        self.assertEqual((again["status"], again["site"]["state"]), ("applied", "ready"), again)
        self.assertEqual(self.eng.get_meta(ACTIVE_FIELD[0]).get_field(ACTIVE_FIELD[1]).hidden, 1)

    def test_two_adds_of_one_field_judge_only_the_first(self) -> None:
        """The second add of a field the first add makes only puts it back: not judged; the first add still is."""
        good = {"id": "level", "type": "boolean", "labels": {"en": "level", "ar": "level"}, "default": False}
        bad = {**good, "default": "yes"}
        self.assertEqual(self.backend.default_refusals(
            bpl027.TENANT, [field_step(1, "field.add", good, 5), field_step(2, "field.add", bad, 5)]), set())
        self.assertEqual(self.backend.default_refusals(
            bpl027.TENANT, [field_step(1, "field.add", bad, 5), field_step(2, "field.add", good, 5)]), {0})

    def test_a_field_the_engine_holds_is_not_judged_but_a_new_one_is(self) -> None:
        """Point 1 on execute: a `field.add` of a held field with a refused default restores it, writing no default; a
        new field with that default is refused before any write."""
        self.older_yes()
        held = record_field(self, "customer", "active")
        self.backend.execute_step(bpl027.TENANT, field_step(1, "field.quarantine", held, 15))
        self.backend.execute_step(bpl027.TENANT, field_step(1, "field.add", held, 5))
        self.assertEqual(self.eng.get_meta(ACTIVE_FIELD[0]).get_field(ACTIVE_FIELD[1]).hidden, 0)
        before = engine_view(self.eng)
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.execute_step(bpl027.TENANT, field_step(1, "field.add", {**held, "id": "fresh"}, 5))
        self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type")
        self.assertEqual(engine_view(self.eng), before)

    def test_a_native_field_of_the_bare_id_is_left_alone_and_not_judged(self) -> None:
        """The way back of a built-in type (the undo of `entity.quarantine`) names a field the type holds natively under
        its bare id (`customer_name`), with a default an older record may hold: `entity.add` leaves that field alone, so
        it is not judged at plan, at readiness or at the write; a field of a new id with that default still is."""
        native = {"id": "customer_name", "type": "boolean", "labels": {"en": "n", "ar": "n"}, "default": "yes"}
        step = entity_add({**entity("customer"), "fields": [native]}, seq=1)
        before = engine_view(self.eng)
        self.assertEqual(self.backend.default_refusals(bpl027.TENANT, [step]), set())
        self.backend.check_ready(bpl027.TENANT, [step])
        self.backend.execute_step(bpl027.TENANT, step)
        self.assertEqual(engine_view(self.eng), before)
        fresh = entity_add({**entity("customer"), "fields": [{**native, "id": "fresh"}]}, seq=1)
        self.assertEqual(self.backend.default_refusals(bpl027.TENANT, [fresh]), {0})


class TestABuiltInTypeNextToAHandField(UndoSite):
    """Eldon's fourth case: a built-in type is added next to a hand-made field with a text default: accepted, and the
    field is left alone."""

    def test_accepted_and_left_alone(self) -> None:
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            f.get_doc({"doctype": "Custom Field", "dt": "Customer", "fieldname": "custom_flag", "label": "flag",
                       "fieldtype": "Check", "default": "True"}).insert(ignore_permissions=True)
        self.legacy_site([[entity_add({**entity("customer", ("flag", "boolean"), ("vat_number", "string"))})]],
                         old_code=False)
        held = self.eng.get_meta("Customer").get_field("custom_flag")
        self.assertEqual((held.fieldtype, held.default), ("Check", "True"))
        self.assertIsNotNone(self.eng.get_meta("Customer").get_field("custom_vat_number"))


BAD_FIELDS = {"choice": {"id": "stage", "type": "select", "labels": {"en": "stage", "ar": "stage"}, "default": "lead",
                         "options": choices("open", "won")},
              "yesno": {"id": "vip", "type": "boolean", "labels": {"en": "vip", "ar": "vip"}, "default": "yes"}}


class TestAnEntityAddWithARefusedDefault(UndoSite):
    """N1 of our fix check 2: `entity.add` of a new type and of a built-in type with a choice default outside its choices
    or a yes/no default "yes" is refused at plan, at readiness and at the write, nothing written."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[]], old_code=False)

    def test_refused_at_plan_at_readiness_and_at_the_write(self) -> None:
        for entity_id in ("widget", "customer"):
            for name, fld in BAD_FIELDS.items():
                with self.subTest(entity=entity_id, field=name):
                    step = entity_add({**entity(entity_id, ("note", "string")), "fields": [fld], "relations": []}, seq=1)
                    before = engine_view(self.eng)
                    plan = self.call("plan", {"artifact": artifact([step], base=revision(self.revision),
                                                                   target=self.revision + 1)})
                    self.assertEqual(plan["verdict"], "rejected", plan)
                    self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]],
                                     [("blocked", "unsupported_value_type")])
                    for check in (lambda: self.backend.check_ready(bpl027.TENANT, [step]),
                                  lambda: self.backend.execute_step(bpl027.TENANT, step)):
                        with self.assertRaises(FrappeBackendError) as err:
                            check()
                        self.assertEqual(err.exception.details.get("reasonCode"), "unsupported_value_type")
                        self.assertTrue(err.exception.side_effect_free)
                    self.assertEqual(engine_view(self.eng), before)

    def test_the_simulated_engine_refuses_a_new_type_holding_a_choice_outside_its_choices(self) -> None:
        """N1: the simulated engine runs the engine's check on every field of a new type at its insert, as the engine
        does (`validate_fields`); a yes/no "yes" passes there, as the engine reads it as 0."""
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            fields = [{"fieldname": "custom_note", "fieldtype": "Data"},
                      {"fieldname": "custom_stage", "fieldtype": "Select", "options": "open\nwon", "default": "lead"}]
            with self.assertRaises(ValueError):
                f.get_doc({"doctype": "DocType", "name": "Gadget", "module": "x", "custom": 1,
                           "fields": fields}).insert(ignore_permissions=True)
            self.assertNotIn("Gadget", f.current_site_db().doctype_meta)
            f.get_doc({"doctype": "DocType", "name": "Gizmo", "module": "x", "custom": 1,
                       "fields": [{"fieldname": "custom_vip", "fieldtype": "Check", "default": "yes"}]}
                      ).insert(ignore_permissions=True)

    def test_the_simulated_engine_checks_every_field_of_the_type_on_a_custom_field_save(self) -> None:
        """N1: a Custom Field insert or a Property Setter save is refused while another field of the type holds a choice
        default outside its choices (the engine validates the whole type on each save)."""
        with self.backend._site_session(bpl027.TENANT) as (f, _):
            f.current_site_db().rows["tabCustom Field"]["Customer-custom_stage"] = {
                "name": "Customer-custom_stage", "dt": "Customer", "fieldname": "custom_stage", "fieldtype": "Select",
                "options": "open\nwon", "default": "lead"}
            for doc in ({"doctype": "Custom Field", "dt": "Customer", "fieldname": "custom_other", "fieldtype": "Data"},
                        {"doctype": "Property Setter", "doc_type": "Customer", "field_name": "customer_name",
                         "property": "hidden", "value": 1, "property_type": "Check"}):
                with self.subTest(doctype=doc["doctype"]), self.assertRaises(ValueError):
                    f.get_doc(doc).insert(ignore_permissions=True)


class TestANativeFieldOfTheBareIdIsCheckedByTheEngineRule(UndoSite):
    """Merge of #938 into slice 3 (5b of fix round 1): a field of an `entity.add` that the engine holds natively under its
    bare id (`customer_type`, a choice field of Customer) is only put back, so it is checked by the engine's rule on what
    the engine holds, at plan and at readiness: a held default outside its choices is refused, a legal one passes."""

    def setUp(self) -> None:
        super().setUp()
        self.legacy_site([[]], old_code=False)

    def hold(self, default: str) -> None:
        fields = self.eng.current_site_db().doctype_meta["Customer"]["fields"]
        next(f for f in fields if f["fieldname"] == "customer_type").update(options="Company\nIndividual", default=default)

    @staticmethod
    def step() -> dict:
        legal = {"id": "customer_type", "type": "select", "labels": LABELS, "options": choices("Company", "Individual")}
        return entity_add({**entity("customer"), "fields": [legal]}, seq=1)

    def test_a_held_default_outside_its_choices_is_refused_at_plan_and_readiness(self) -> None:
        self.hold("Partnership")
        step = self.step()
        self.assertEqual(self.backend.default_refusals(bpl027.TENANT, [step]), {0})
        plan = self.call("plan", {"artifact": artifact([step], base=revision(self.revision), target=self.revision + 1)})
        self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]],
                         [("blocked", "unsupported_value_type")], plan)
        with self.assertRaises(FrappeBackendError) as err:
            self.backend.check_ready(bpl027.TENANT, [step])
        self.assertEqual((err.exception.details.get("reasonCode"), err.exception.side_effect_free),
                         ("unsupported_value_type", True))

    def test_a_legal_held_default_passes(self) -> None:
        self.hold("Company")
        self.assertEqual(self.backend.default_refusals(bpl027.TENANT, [self.step()]), set())
        self.backend.check_ready(bpl027.TENANT, [self.step()])
