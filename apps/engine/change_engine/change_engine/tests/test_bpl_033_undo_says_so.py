"""BPL-033: an undo that leaves something behind may not say "done" (security, Tier 3).

Both founders: Eldon 2026-12-30 (comment 8202827930) answered "No" to "may a rollback answer `applied` while something
the change added, such as an admin role, stays"; the partner 2026-12-29 (comment 8202925967, cards 38 and 45): "It may
not answer "done": it says what is left and that a person is needed." Contract 5.7 since 0.4.3: before any write the
rollback runs the stored inverse on a copy of the record and compares the end with the record its apply kept; what
differs is refused, `rollback_not_possible` with `undo_incomplete`, the pointers in `details.fields`.
The case is the High of review 6553914842 on #1171. Offline, on the simulated engine and the in-memory adapter;
synthetic data.
"""
from __future__ import annotations

import copy
import unittest
from unittest import mock

from change_engine.adapter.engine import ChangeEngineAdapter
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    role, setUpModule, tearDownModule)
from change_engine.tests.test_bpl_033_held_points import VIEWER, _Built
from change_engine.tests.test_bpl_033_nothing_ignored import (
    APPROVALS, TARGET, artifact, engine_view, entity, full_step, revision)

WH_C = {"id": "wh_c", "kind": "warehouse", "labels": {"en": "c"}}
LOC_C = full_step(1, "location.upsert", "/locations/wh_c", WH_C, 3)
LOC_C_OFF = full_step(1, "location.disable", "/locations/wh_c", WH_C, 17)
BOSS = role("boss", "customer", "secret", scope="company")  # company-wide, and hides the ruled field so it plans
BOSS["permissions"][0]["actions"] = ["read", "create", "update", "delete"]


def boss_up(seq: int) -> dict:
    return full_step(seq, "role.upsert", "/roles/boss", BOSS, 7, impact="access")


def boss_off(seq: int) -> dict:
    return full_step(seq, "role.disable", "/roles/boss", BOSS, 14, impact="access")


def left(out: dict) -> tuple:
    err = out.get("error") or {}
    return out["status"], err.get("code"), err.get("details")


class _Undo(_Built):
    def forward(self, steps: list, inverse: list | None) -> dict:
        inv = artifact(inverse, kind="inverse", base=revision(self.revision + 1), target=self.revision) \
            if inverse is not None else None
        return artifact(steps, base=revision(self.revision), target=self.revision + 1, inverse=inv)

    def apply(self, fwd: dict, key: str) -> None:
        out = self.run_artifact(fwd, key)
        self.assertEqual(out["status"], "applied", out)
        self.revision += 1

    def rollback(self, fwd: dict, key: str) -> dict:
        return self.call("rollback", {"idempotencyKey": key, "forwardArtifact": fwd, "reason": "owner_request",
                                      "approvals": {"rollbackApproved": APPROVALS["changeApproved"],
                                                    "gateApproved": APPROVALS["gateApproved"]}})

    def failed_events(self) -> int:
        return sum(1 for e in self.adapter.events(bpl027.TENANT) if e.get("type") == "blueprint.apply_failed")

    def record(self):
        return self.adapter.store.get_site(bpl027.TENANT)


class TestTheReviewersCase(_Undo):
    """A change adds a location and a company-wide role that reads, creates, updates and deletes customers; its stored
    undo only switches the location off, or has no steps. Before: `applied`, no error, the revision went back, the role
    stayed (reproduced at d224f937 for both forms)."""

    FORMS = {"switches the location off only": [LOC_C_OFF], "has no steps": []}
    LEFT = {"switches the location off only": ["/roles/boss"], "has no steps": ["/locations/wh_c", "/roles/boss"]}

    def test_both_forms_are_refused_before_any_write_and_say_what_is_left(self) -> None:
        for name, inverse in self.FORMS.items():
            with self.subTest(name):
                self.setUp()
                fwd = self.forward([LOC_C, boss_up(2)], inverse)
                self.apply(fwd, f"idemp_c402_case_{len(inverse)}")
                before, events = engine_view(self.eng), self.failed_events()
                out = self.rollback(fwd, f"idemp_c402_case_rb_{len(inverse)}")
                self.assertEqual(left(out), ("rejected", "rollback_not_possible", {
                    "reasonCode": "undo_incomplete", "fields": self.LEFT[name], "actual": len(self.LEFT[name])}), out)
                self.assertEqual([s["status"] for s in out["steps"]], ["not_run"] * len(inverse))
                self.assertEqual(engine_view(self.eng), before, "nothing was written on the engine")
                rec = self.record()
                self.assertEqual((rec.state, rec.applied["artifactId"]), ("ready", fwd["artifactId"]),
                                 "the site stays on the change, open for a new one")
                self.assertIn("boss", [r["id"] for r in rec.config["roles"]])
                self.assertEqual(self.failed_events(), events + 1)

    def test_a_new_change_that_takes_the_rest_away_applies_after_the_refusal(self) -> None:
        fwd = self.forward([LOC_C, boss_up(2)], [LOC_C_OFF])
        self.apply(fwd, "idemp_c402_way_out")
        self.assertEqual(left(self.rollback(fwd, "idemp_c402_way_out_rb"))[0], "rejected")
        self.apply(self.forward([boss_off(1), {**LOC_C_OFF, "seq": 2}], [boss_up(1), LOC_C]), "idemp_c402_way_out_new")
        self.assertNotIn("boss", [r["id"] for r in self.record().config["roles"]])

    def test_without_the_saved_record_every_forward_step_must_have_its_undo(self) -> None:
        """An apply from before this rule kept no record: then a forward step that no inverse step names is left."""
        for name, inverse in self.FORMS.items():
            with self.subTest(name):
                self.setUp()
                fwd = self.forward([LOC_C, boss_up(2)], inverse)
                self.apply(fwd, f"idemp_c402_nobase_{len(inverse)}")
                with mock.patch.object(ChangeEngineAdapter, "_saved_baseline", lambda *_a: None):
                    out = self.rollback(fwd, f"idemp_c402_nobase_rb_{len(inverse)}")
                self.assertEqual(left(out)[:2], ("rejected", "rollback_not_possible"))
                self.assertEqual(out["error"]["details"]["fields"], self.LEFT[name])


class TestWhatIsNotLeft(_Undo):
    def test_the_plain_undo_rolls_back_and_what_it_puts_aside_is_not_left(self) -> None:
        fwd = self.forward([LOC_C, boss_up(2)], [boss_off(1), {**LOC_C_OFF, "seq": 2}])
        self.apply(fwd, "idemp_c402_plain")
        out = self.rollback(fwd, "idemp_c402_plain_rb")
        self.assertEqual(left(out), ("applied", None, None), out)
        self.assertEqual({p: r["state"] for p, r in self.record().retained.items() if p in ("/roles/boss", "/locations/wh_c")},
                         {"/roles/boss": "disabled", "/locations/wh_c": "disabled"})

    def test_the_plain_undo_without_the_saved_record_rolls_back(self) -> None:
        fwd = self.forward([LOC_C, boss_up(2)], [boss_off(1), {**LOC_C_OFF, "seq": 2}])
        self.apply(fwd, "idemp_c402_plain_nobase")
        with mock.patch.object(ChangeEngineAdapter, "_saved_baseline", lambda *_a: None):
            self.assertEqual(left(self.rollback(fwd, "idemp_c402_plain_nobase_rb")), ("applied", None, None))

    def test_apply_rollback_apply_again_rollback_again(self) -> None:
        fwd = self.forward([LOC_C, boss_up(2)], [boss_off(1), {**LOC_C_OFF, "seq": 2}])
        for n in range(2):
            self.apply(fwd, f"idemp_c402_again_{n}")
            self.assertEqual(left(self.rollback(fwd, f"idemp_c402_again_rb_{n}")), ("applied", None, None))
            self.revision -= 1


class TestAChangedPartThatDoesNotGoBack(_Undo):
    def test_an_undo_step_at_the_right_place_with_the_wrong_definition_is_refused(self) -> None:
        """Narrower than before, so held point 2 lets it plan; its rollback would leave `viewer` other than it was."""
        relabel = {**VIEWER, "labels": {"en": "seen", "ar": "seen"}}
        wrong = {**VIEWER, "labels": {"en": "gone", "ar": "gone"}}
        fwd = self.forward([full_step(1, "role.upsert", "/roles/viewer", relabel, 7, impact="access")],
                           [full_step(1, "role.upsert", "/roles/viewer", wrong, 7, impact="access")])
        self.apply(fwd, "idemp_c402_wrong")
        before = engine_view(self.eng)
        out = self.rollback(fwd, "idemp_c402_wrong_rb")
        self.assertEqual(left(out), ("rejected", "rollback_not_possible",
                                     {"reasonCode": "undo_incomplete", "fields": ["/roles/viewer"], "actual": 1}))
        self.assertEqual(engine_view(self.eng), before)
        # the stated limit: an apply from before this rule kept no record, and a wrong step at the right pointer passes
        with mock.patch.object(ChangeEngineAdapter, "_saved_baseline", lambda *_a: None):
            self.assertEqual(left(self.rollback(fwd, "idemp_c402_wrong_nobase"))[0], "applied")


    def test_a_field_label_not_put_back_is_refused_and_nothing_is_written(self) -> None:
        """The shape the slice 2 fixture had: its undo set the label to one the site never held."""
        field = next(f for e in self.record().config["entities"] if e["id"] == "customer"
                     for f in e["fields"] if f["id"] == "secret")

        def label(before: str, after: str) -> dict:
            step = full_step(1, "field.set_property", "/entities/customer/fields/secret", {}, 6, parent="customer")
            step["params"] = {"property": "/labels/en", "before": before, "after": after}
            return step

        fwd = self.forward([label(field["labels"]["en"], "y")], [label("y", "x")])
        self.apply(fwd, "idemp_c402_label")
        before = engine_view(self.eng)
        self.assertEqual(left(self.rollback(fwd, "idemp_c402_label_rb")), ("rejected", "rollback_not_possible", {
            "reasonCode": "undo_incomplete", "fields": ["/entities/customer/fields/secret"], "actual": 1}))
        self.assertEqual(engine_view(self.eng), before)


def _settings_step(seq: int, prop: str, after) -> dict:
    return {"seq": seq, "phase": 1, "kind": "settings.set", "pointer": "/company", "impact": "config", "ddlImpact": "none",
            "reversible": True, "params": {"property": prop, "after": after}, "sourceOps": ["/company" + prop],
            "subject": {"kind": "company", "id": None, "parents": []}}


def _reorder(seq: int, order: list, previous: list) -> dict:
    return {"seq": seq, "phase": 6, "kind": "field.reorder", "pointer": "/entities/customer/fields", "impact": "data_shape",
            "ddlImpact": "none", "subject": {"kind": "entity", "id": "customer", "parents": []}, "reversible": True,
            "params": {"order": order, "previousOrder": previous}, "sourceOps": ["/entities/customer/fields"]}


class TestInMemory(unittest.TestCase):
    """The same rule without an engine behind the adapter (the in-memory adapter keeps its own record only)."""

    def setUp(self) -> None:
        self.a = ChangeEngineAdapter(test_hooks=True)
        self.n = 0
        res = self.a.call("provision_site", bpl027.ctx(), {
            "idempotencyKey": "idemp_c402_mem_prov", "engineTarget": TARGET, "blueprintId": "bp-offline",
            "siteClass": "sandbox", "countryPack": "sa"})
        self.assertTrue(res["ok"], res)
        customer = entity("customer", ("a", "string"), ("b", "string"), ("c", "string"))
        viewer = {**role("viewer", "customer"), "provenance": {"source": "template", "humanEdited": False}}
        viewer["permissions"].append({"entity": "vendor", "actions": ["read"], "hiddenFields": []})
        self.revision = 0
        self.do(artifact([_settings_step(1, "/legalName", "Old name"),
                           full_step(2, "entity.add", "/entities/customer", customer, 4, ddl="additive"),
                           full_step(3, "entity.add", "/entities/vendor", entity("vendor", ("v", "string")), 4,
                                     ddl="additive"),
                           full_step(4, "role.upsert", "/roles/viewer", viewer, 7, impact="access")], target=1))
        self.viewer = viewer
        self.revision = 1

    def call(self, op: str, inp: dict) -> dict:
        self.n += 1
        res = self.a.call(op, bpl027.ctx(), {"idempotencyKey": f"idemp_c402_mem_{self.n}", **inp})
        self.assertTrue(res["ok"], res)
        return res["result"]

    def do(self, art: dict, rollback: bool = False) -> dict:
        if rollback:
            return self.call("rollback", {"forwardArtifact": art, "reason": "owner_request",
                                          "approvals": {"rollbackApproved": APPROVALS["changeApproved"],
                                                        "gateApproved": APPROVALS["gateApproved"]}})
        plan = self.a.call("plan", bpl027.ctx(), {"artifact": art})
        self.assertTrue(plan["ok"], plan)
        out = self.call("apply", {"artifact": art, "planToken": plan["result"]["planToken"], "approvals": APPROVALS})
        self.assertEqual(out["status"], "applied", out)
        return out

    def forward(self, steps: list, inverse: list) -> dict:
        inv = artifact(inverse, kind="inverse", base=revision(self.revision + 1), target=self.revision)
        return artifact(steps, base=revision(self.revision), target=self.revision + 1, inverse=inv)

    def test_a_setting_not_put_back_is_refused(self) -> None:
        fwd = self.forward([_settings_step(1, "/legalName", "New name")], [_settings_step(1, "/legalName", "Other name")])
        self.do(fwd)
        self.assertEqual(left(self.do(fwd, rollback=True)), ("rejected", "rollback_not_possible",
                                                               {"reasonCode": "undo_incomplete", "fields": ["/company"],
                                                                "actual": 1}))
        self.assertEqual(self.a.store.get_site(bpl027.TENANT).config["settings"]["company"]["legalName"], "New name")

    def test_the_reviewers_case_without_an_engine(self) -> None:
        loc = full_step(1, "location.upsert", "/locations/wh_c", WH_C, 3)
        boss = full_step(2, "role.upsert", "/roles/boss", role("boss", "customer", scope="company"), 7, impact="access")
        fwd = self.forward([loc, boss], [full_step(1, "location.disable", "/locations/wh_c", WH_C, 17)])
        self.do(fwd)
        self.assertEqual(left(self.do(fwd, rollback=True)), ("rejected", "rollback_not_possible",
                                                               {"reasonCode": "undo_incomplete", "fields": ["/roles/boss"],
                                                                "actual": 1}))

    def test_a_field_list_the_change_moved_must_move_back(self) -> None:
        fwd = self.forward([_reorder(1, ["c", "b", "a"], ["a", "b", "c"])], [])
        self.do(fwd)
        self.assertEqual(left(self.do(fwd, rollback=True))[2]["fields"], ["/entities/customer/fields"])
        self.revision = 2  # the refused rollback left the site on the change: [c, b, a]
        honest = self.forward([_reorder(1, ["b", "a", "c"], ["c", "b", "a"])], [_reorder(1, ["c", "b", "a"], ["b", "a", "c"])])
        self.do(honest)
        self.assertEqual(left(self.do(honest, rollback=True)), ("applied", None, None))

    def test_a_change_of_provenance_alone_does_not_stop_a_later_rollback(self) -> None:
        """The compiler skips `provenance` (contract 9.3), so the record keeps the old one; a later change of `viewer`
        carries the new one in its forward and its inverse. The rollback is whole."""
        new = {"source": "template", "humanEdited": True}
        base = {**copy.deepcopy(self.viewer), "provenance": new}
        relabel = {**base, "labels": {"en": "seen", "ar": "seen"}}
        fwd = self.forward([full_step(1, "role.upsert", "/roles/viewer", relabel, 7, impact="access")],
                           [full_step(1, "role.upsert", "/roles/viewer", base, 7, impact="access")])
        self.do(fwd)
        self.assertEqual(left(self.do(fwd, rollback=True)), ("applied", None, None))

    def test_a_list_whose_order_gives_no_step_does_not_stop_a_later_rollback(self) -> None:
        """Role permissions are not order-significant (bpdiff): the owner reordered them only, so the record keeps the old
        order, and a later change of `viewer` carries the new one in its forward and its inverse. The rollback is whole."""
        base = {**copy.deepcopy(self.viewer), "permissions": list(reversed(self.viewer["permissions"]))}
        relabel = {**base, "labels": {"en": "seen", "ar": "seen"}}
        fwd = self.forward([full_step(1, "role.upsert", "/roles/viewer", relabel, 7, impact="access")],
                           [full_step(1, "role.upsert", "/roles/viewer", base, 7, impact="access")])
        self.do(fwd)
        self.assertEqual(left(self.do(fwd, rollback=True)), ("applied", None, None))

    def test_apply_rollback_apply_again_rollback_again(self) -> None:
        fwd = self.forward([full_step(1, "location.upsert", "/locations/wh_c", WH_C, 3)],
                           [full_step(1, "location.disable", "/locations/wh_c", WH_C, 17)])
        for _ in range(2):
            self.do(fwd)
            self.assertEqual(left(self.do(fwd, rollback=True)), ("applied", None, None))
        self.assertEqual(copy.deepcopy(self.a.store.get_site(bpl027.TENANT).retained)["/locations/wh_c"]["state"], "disabled")


if __name__ == "__main__":
    unittest.main()
