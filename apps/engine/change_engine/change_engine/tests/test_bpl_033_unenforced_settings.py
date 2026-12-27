"""BPL-033 slice C (Q-961 option 1, both founders 2026-12-24): the adapter lists each setting answered "applied, not
written", and a "who may see this field" rule that nothing enforces is refused, on a forward run only, before any write.
The report filter refusal (the same answer) waits for slice C2, until the example Blueprint, its sealed samples and the
template carry no filters. An undo, a compensation and a later unrelated plan on a site from before this slice are never
stuck on it."""

from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path
from unittest import mock

from change_engine.adapter import make_frappe_adapter
from change_engine.adapter.frappe_backend import NOT_WRITTEN_SETTINGS, not_written_settings
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    entity, role, setUpModule, tearDownModule)
from change_engine.tests.test_bpl_033_nothing_ignored import (
    UNDO_PHASE, UndoSite, artifact, engine_view, full_step, revision)

UNDO_PHASE.setdefault("field.quarantine", 15)  # the compiler's phase (services/blueprint/compiler/steps.py)

FB = "change_engine.adapter.frappe_backend."
OLD_VISIBILITY = mock.patch(FB + "visibility_gaps", return_value=set())  # how a site was built before slice C
SECRET = {"id": "secret", "type": "string", "labels": {"en": "secret"}, "visibleToRoles": ["owner"]}
WH_B = {"id": "wh_b", "kind": "warehouse", "labels": {"en": "b"}}


def ent_add(seq: int, definition: dict) -> dict:
    return full_step(seq, "entity.add", f"/entities/{definition['id']}", definition, 4, impact="data_shape", ddl="additive")


def field_add(seq: int, definition: dict = SECRET, parent: str = "customer") -> dict:
    return full_step(seq, "field.add", f"/entities/{parent}/fields/{definition['id']}", definition, 5,
                     impact="data_shape", ddl="additive", parent=parent)


def role_up(seq: int, definition: dict) -> dict:
    return full_step(seq, "role.upsert", f"/roles/{definition['id']}", definition, 7, impact="access")


class _Site(UndoSite):
    def site(self, *built: list, old: bool = False) -> None:
        """Revision 1: a warehouse and the role `viewer` reading `customer` (hiding nothing), then each list of steps."""
        with OLD_VISIBILITY if old else contextlib_null():
            self.legacy_site([[ent_add(3, entity("customer", ("vat_number", "string")))], *built], old_code=False)

    def plan(self, steps: list, inverse: dict | None = None) -> dict:
        self.art = artifact(steps, base=revision(self.revision), target=self.revision + 1, inverse=inverse)
        return self.call("plan", {"artifact": self.art})

    def blocked(self, steps: list) -> list:
        return [(s["seq"], s.get("reasonCode")) for s in self.plan(steps)["steps"] if s["disposition"] == "blocked"]


def contextlib_null():
    import contextlib
    return contextlib.nullcontext()


class TestVisibleToRoles(_Site):
    def test_a_field_a_reading_role_does_not_hide_is_refused_with_nothing_written(self) -> None:
        self.site()
        art = artifact([field_add(1), full_step(2, "location.upsert", "/locations/wh_b", WH_B, 3)],
                       base=revision(self.revision), target=self.revision + 1)
        self.assert_refused_at_plan(art)

    def test_enforced_by_the_roles_own_hidden_field_or_listed_is_not_refused(self) -> None:
        self.site()
        hidden = role_up(2, role("viewer", "customer", "secret"))  # the role step after the field: judged on the end state
        self.assertEqual(self.blocked([field_add(1), hidden]), [])
        self.assertEqual(self.blocked([field_add(1, {**SECRET, "visibleToRoles": ["owner", "viewer"]})]), [])
        self.assertEqual(self.blocked([field_add(1, {**SECRET, "visibleToRoles": []})]), [])  # empty: every reader

    def test_entity_add_of_a_new_type_mapped_or_not(self) -> None:
        self.site()
        widget = {**entity("widget", ("note", "string")), "fields": [SECRET]}
        reader = role_up(2, role("clerk", "widget"))
        self.assertEqual(self.blocked([ent_add(1, widget), reader]),
                         [(1, "unsupported_value_type"), (2, "unsupported_value_type")])
        self.assertEqual(self.blocked([ent_add(1, widget),
                                       role_up(2, role("clerk", "widget", "secret"))]), [])

    def test_a_role_step_that_opens_a_gap_is_refused_and_a_child_type_fails_closed(self) -> None:
        self.site([field_add(1), role_up(2, role("viewer", "customer", "secret"))])
        self.assertEqual(self.blocked([role_up(1, role("viewer", "customer"))]), [(1, "unsupported_value_type")])
        lines = {**entity("lines", ("qty", "integer")), "kind": "child", "fields": [SECRET]}
        self.assertEqual(self.blocked([ent_add(1, lines),
                                       role_up(2, role("clerk", "lines", "secret"))])[:1], [(1, "unsupported_value_type")])
        self.assertEqual(self.blocked([ent_add(1, lines)]), [(1, "unsupported_value_type")])  # no holder, no reader yet

    def test_the_raw_trading_fixture_item_passes_until_a_role_stops_hiding_cost_price(self) -> None:
        bp = bpl027.load_fixture()
        for changed in (False, True):
            if changed:
                sales_rep = next(r for r in bp["roles"] if r["id"] == "sales_rep")
                next(p for p in sales_rep["permissions"] if p["entity"] == "item")["hiddenFields"].remove("cost_price")
            art = bpl027.compile_for_adapter(copy.deepcopy(bp))
            adapter = make_frappe_adapter(simulated=True, test_hooks=False)
            adapter.call("provision_site", bpl027.ctx(), {
                "idempotencyKey": f"idemp_c337_raw_{changed}", "engineTarget": art["engineTarget"],
                "blueprintId": art["blueprint"]["id"], "siteClass": "sandbox", "countryPack": "sa"})
            res = adapter.call("plan", bpl027.ctx(), {"artifact": art})["result"]
            at = {s["seq"]: s["pointer"] for s in art["steps"]}
            bad = {at[s["seq"]] for s in res["steps"] if s["disposition"] == "blocked"}
            with self.subTest(changed=changed):
                want = {"/entities/item", "/roles/sales_rep"} if changed else set()
                self.assertEqual({"/entities/item", "/roles/sales_rep"} & bad, want, sorted(bad))


class TestOldSiteWithAChildField(_Site):
    def test_a_new_role_that_reads_neither_the_child_nor_its_holder_is_not_blocked(self) -> None:
        lines = {**entity("lines", ("qty", "integer")), "kind": "child", "fields": [SECRET]}
        self.site([ent_add(1, lines)], old=True)
        self.assertEqual(self.blocked([role_up(1, role("clerk", "customer"))]), [])
        self.assertEqual(self.blocked([role_up(1, role("clerk", "lines", "secret"))]), [(1, "unsupported_value_type")])


class TestOldSiteWithAnUnenforcedField(_Site):
    """Point 4: a site that holds a field whose `visibleToRoles` nothing enforces, from before this slice."""

    def setUp(self) -> None:
        super().setUp()
        self.site([field_add(1)], old=True)
        self.before = engine_view(self.eng)

    def test_a_later_unrelated_plan_is_not_blocked(self) -> None:
        self.assertEqual(self.blocked([full_step(1, "location.upsert", "/locations/wh_b", WH_B, 3)]), [])
        self.assertEqual(self.blocked([role_up(1, role("viewer", "customer"))]), [])  # leaves the old gap as it was

    def removal(self) -> dict:
        return self.forward(full_step(1, "field.quarantine", "/entities/customer/fields/secret", SECRET, 15,
                                      impact="destructive", parent="customer"), field_add(2))

    def test_its_removal_compensates(self) -> None:
        self.adapter.fault("execute", step_seq=2)
        out = self.run_artifact(self.removal(), "idemp_c337_field_comp")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.assertEqual(engine_view(self.eng)["fields"], self.before["fields"])  # the field is back, shown

    def test_its_removal_rolls_back(self) -> None:
        self.assertEqual(self.run_artifact(self.removal(), "idemp_c337_field_fwd")["status"], "applied")
        out = self.run_artifact(self.removal(), "idemp_c337_field_back", operation="rollback")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertEqual(engine_view(self.eng)["fields"], self.before["fields"])


# Every Blueprint property of these elements is written, refused, metadata, or named by `not_written_settings`.
WRITTEN = {
    "field": {"id", "type", "labels", "required", "unique", "readOnly", "default", "options", "target", "precision",
              "maxLength", "visibleToRoles"},  # labels: the English one; options: the values; visibleToRoles: roles
    "relation": {"id", "target", "cardinality", "kind", "required", "onDelete", "labels"},  # non-defaults refused
    "entity": {"id", "fields", "provenance"},
    "report": {"id", "entity", "visibleToRoles", "provenance"},
    "location": {"id", "kind"},
}
STEP = {"field": ("field.add", "/entities/widget/fields/x"), "relation": ("relation.add", "/entities/customer/relations/x"),
        "entity": ("entity.add", "/entities/customer"), "report": ("report.upsert", "/reports/x"),
        "location": ("location.upsert", "/locations/x")}
SAMPLE = {"labels": {"en": "e", "ar": "a"}, "options": [{"value": "a", "labels": {"en": "a"}}], "relations": [{"id": "r"}],
          "metrics": [{"ref": "a.b"}], "kind": "warehouse"}


class TestTheOneList(unittest.TestCase):
    def test_every_schema_property_is_classified(self) -> None:
        schema = json.loads((Path(__file__).resolve().parents[5] / "contracts" / "blueprint.schema.json").read_text())
        for name, written in WRITTEN.items():
            kind, pointer = STEP[name]
            for prop in schema["$defs"][name]["properties"]:
                defn = {"id": "x", "type": "string", "kind": "warehouse", prop: SAMPLE.get(prop, 1)}
                if name == "report" and prop == "kind":
                    defn["kind"] = "report"
                setting = {"metrics": "/metrics/ref", "labels": "/labels/ar"}.get(prop, "/" + prop)
                if name in ("entity", "report", "location") and prop == "labels":
                    setting = "/labels"
                notes = {s for _, s, _ in not_written_settings({"kind": kind, "pointer": pointer,
                                                                "params": {"definition": defn}})}
                with self.subTest(element=name, property=prop):
                    self.assertTrue(prop in written or setting in notes, (prop, notes))

    def test_the_plan_list_names_what_the_fixture_carries_in_plain_words(self) -> None:
        art = bpl027.compile_for_adapter(bpl027.load_fixture())
        got = make_frappe_adapter(simulated=True, test_hooks=False).unwritten_settings(art)
        seen = {(n["pointer"], n["setting"], n["code"]) for n in got}
        for want in (("/locations/hq_riyadh", "/kind", "location_no_record"),
                     ("/locations/wh_riyadh", "/city", "warehouse_details"),
                     ("/reports/sales_overview", "/schedule", "report_details")):
            self.assertIn(want, seen)
        self.assertTrue(all(n["en"] == NOT_WRITTEN_SETTINGS[n["code"]] and isinstance(n["seq"], int) for n in got))
        self.assertFalse([t for t in NOT_WRITTEN_SETTINGS.values() if "frappe" in t.lower() or "erpnext" in t.lower()])
        from change_engine.adapter import ChangeEngineAdapter
        self.assertEqual(ChangeEngineAdapter.unwritten_settings(mock.Mock(frappe_backend=None), art), [])

    def test_item_29_settings_scope_and_filters_are_in_the_list(self) -> None:
        order = {"kind": "field.reorder", "pointer": "/entities/customer/fields", "params": {"order": ["a", "b"]}}
        self.assertEqual(not_written_settings(order), [("/entities/customer/fields", "/order", "engine_field_order")])
        self.assertEqual(not_written_settings({**order, "pointer": "/entities/widget/fields"}), [])
        currency = {"kind": "settings.set", "pointer": "/company", "params": {"property": "/currency", "after": "SAR"}}
        self.assertEqual([c for _, _, c in not_written_settings(currency)], ["setting_not_written"])
        locale = {"kind": "settings.set", "pointer": "/i18n", "params": {"property": "/defaultLocale", "after": "ar"}}
        self.assertEqual(not_written_settings(locale), [])
        for scope, codes in (("branch", ["role_scope_withheld"]), ("company", [])):
            step = {"kind": "role.upsert", "pointer": "/roles/clerk", "params": {"definition": role("clerk", "item", scope=scope)}}
            self.assertEqual([c for _, _, c in not_written_settings(step)], codes)
        for filters, codes in (([{"field": "vat_number", "type": "text"}], ["report_filters"]), ([], [])):
            step = {"kind": "report.upsert", "pointer": "/reports/r",
                    "params": {"definition": {"id": "r", "entity": "customer", "filters": filters}}}
            self.assertEqual([c for _, _, c in not_written_settings(step)], codes)
        self.assertIn("filters", NOT_WRITTEN_SETTINGS["report_filters"])


if __name__ == "__main__":
    unittest.main()
