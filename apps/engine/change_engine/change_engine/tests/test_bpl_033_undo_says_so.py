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
from change_engine.tests.test_bpl_033_older_mediums import QUARANTINE, SECRET
from change_engine.tests.test_bpl_033_unenforced_settings import field_add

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
        # an apply from before this rule kept no record: a role step in its undo is refused all the same (fail closed)
        with mock.patch.object(ChangeEngineAdapter, "_saved_baseline", lambda *_a: None):
            self.assertEqual(left(self.rollback(fwd, "idemp_c402_wrong_nobase")), ("rejected", "rollback_not_possible", {
                "reasonCode": "undo_incomplete", "fields": ["/roles/viewer"], "actual": 1}))
        self.assertEqual(engine_view(self.eng), before)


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


class _InMemory(unittest.TestCase):
    """The in-memory adapter (no engine behind it, it keeps its own record only), with no tests of its own."""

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



class TestInMemory(_InMemory):
    """The same rule without an engine behind the adapter (the in-memory adapter keeps its own record only)."""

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



# Fix round 1 of #1188 (review 6562231633). Medium 1: a saved record that is there but does not read as written, or two
# that differ, refuses; only an apply from before this rule (no row carries a record) gets the weaker check.
REVIEW_UNDO = [LOC_C_OFF, boss_up(2)]  # names both pointers, so the weaker check passes it; `boss` stays


def _rows(adapter, art: dict) -> list:
    import json
    return [(op, json.loads(raw)) for op, raw in adapter.store.prepare_intents(bpl027.TENANT, art["artifactId"])]


def _put(adapter, op: str, art: dict, payload) -> None:
    adapter.store.save_prepare_intent(op, bpl027.TENANT, art["artifactId"], payload)


def _put_raw(adapter, op: str, raw: str) -> None:
    with adapter.store.conn:
        adapter.store.conn.execute("UPDATE adapter_prepare_intents SET payload_json = ? WHERE operation_id = ?", (raw, op))


class TestASavedRecordThatDoesNotRead(_Undo):
    """Medium 1 of review 6562231633: the change adds `boss`, its undo switches the location off and upserts `boss` again
    (it names both pointers, `boss` stays). The record its apply kept is damaged in the store: the rollback refuses."""

    TOUCHED = ["/locations/wh_c", "/roles/boss"]

    def applied(self, key: str) -> tuple:
        fwd = self.forward([LOC_C, boss_up(2)], REVIEW_UNDO)
        self.apply(fwd, key)
        (op, payload), = [r for r in _rows(self.adapter, fwd) if r[1].get("finalized") is True]
        self.assertIn("configBefore", payload)
        return fwd, op, payload

    def refused(self, fwd: dict, key: str) -> None:
        before = engine_view(self.eng)
        out = self.rollback(fwd, key)
        self.assertEqual(left(out), ("rejected", "rollback_not_possible", {
            "reasonCode": "undo_incomplete", "fields": self.TOUCHED, "actual": 2}), out)
        self.assertEqual(engine_view(self.eng), before, "nothing was written on the engine")
        rec = self.record()
        self.assertEqual((rec.state, rec.applied["artifactId"]), ("ready", fwd["artifactId"]))

    def test_the_undamaged_record_refuses_the_reviewers_undo(self) -> None:
        fwd, _op, _p = self.applied("idemp_c405_m1_plain")
        out = self.rollback(fwd, "idemp_c405_m1_plain_rb")
        self.assertEqual(left(out), ("rejected", "rollback_not_possible",
                                     {"reasonCode": "undo_incomplete", "fields": ["/roles/boss"], "actual": 1}))

    def test_a_record_of_the_wrong_shape_refuses(self) -> None:
        damage = {"a string": "x", "a list": [], "no sections": {"settings": {}},
                  "settings not a document": {"settings": [], **{s: {} for s in self.SECTIONS}},
                  "an element that is not a list": {"settings": {}, **{s: {} for s in self.SECTIONS}, "roles": {"boss": {}}},
                  "an item that is not a document": {"settings": {}, **{s: {} for s in self.SECTIONS},
                                                     "roles": {"boss": ["x"]}},
                  "an entity item that is not a document": {"settings": {}, **{s: {} for s in self.SECTIONS},
                                                            "entities": {"customer": [1]}}}
        for name, bad in damage.items():
            with self.subTest(name):
                self.setUp()
                fwd, op, payload = self.applied(f"idemp_c405_m1_shape_{len(name)}")
                _put(self.adapter, op, fwd, {**payload, "configBefore": bad})
                self.refused(fwd, f"idemp_c405_m1_shape_rb_{len(name)}")

    SECTIONS = ("components", "locations", "entities", "roles", "workflows", "approvals", "reports")

    def test_a_row_that_does_not_parse_or_is_no_document_refuses(self) -> None:
        for name, raw in {"not JSON": "{", "a JSON list": "[1]", "a JSON string": "\"x\""}.items():
            with self.subTest(name):
                self.setUp()
                fwd, op, _p = self.applied(f"idemp_c405_m1_raw_{len(name)}")
                _put_raw(self.adapter, op, raw)
                self.refused(fwd, f"idemp_c405_m1_raw_rb_{len(name)}")

    def test_two_records_that_differ_refuse(self) -> None:
        fwd, op, payload = self.applied("idemp_c405_m1_two")
        other = copy.deepcopy(payload["configBefore"])
        other["roles"]["boss"] = [BOSS]
        _put(self.adapter, op + "_second", fwd, {**payload, "configBefore": other})
        self.refused(fwd, "idemp_c405_m1_two_rb")

    def test_a_record_whose_finished_mark_is_damaged_refuses(self) -> None:
        fwd, op, payload = self.applied("idemp_c405_m1_mark")
        _put(self.adapter, op, fwd, {**payload, "finalized": "yes"})
        self.refused(fwd, "idemp_c405_m1_mark_rb")

    def test_a_change_with_no_steps_whose_record_does_not_read_refuses_too(self) -> None:
        fwd = self.forward([], [])
        self.apply(fwd, "idemp_c405_m1_empty")
        (op, payload), = [r for r in _rows(self.adapter, fwd) if r[1].get("finalized") is True]
        _put(self.adapter, op, fwd, {**payload, "configBefore": "x"})
        self.assertEqual(left(self.rollback(fwd, "idemp_c405_m1_empty_rb")), ("rejected", "rollback_not_possible", {
            "reasonCode": "undo_incomplete", "fields": ["/"], "actual": 1}))

    def test_an_apply_from_before_this_rule_with_a_role_in_its_undo_is_refused(self) -> None:
        """The row as an apply from before 0.4.3 wrote it (no `configBefore`), never judged at plan: its undo names both
        pointers, but its role step would keep `boss` live with every grant. Without the record nothing shows the role
        ends with no more than before the change, so the undo is refused before any write (fail closed, BPL-033)."""
        fwd, op, payload = self.applied("idemp_c405_m1_old")
        _put(self.adapter, op, fwd, {k: v for k, v in payload.items() if k != "configBefore"})
        before = engine_view(self.eng)
        out = self.rollback(fwd, "idemp_c405_m1_old_rb")
        self.assertEqual(left(out), ("rejected", "rollback_not_possible", {
            "reasonCode": "undo_incomplete", "fields": ["/roles/boss"], "actual": 1}), out)
        self.assertEqual(engine_view(self.eng), before, "nothing was written on the engine")

    def test_an_honest_apply_from_before_this_rule_with_no_role_in_its_undo_still_rolls_back(self) -> None:
        fwd = self.forward([LOC_C], [LOC_C_OFF])
        self.apply(fwd, "idemp_c434_old_honest")
        (op, payload), = [r for r in _rows(self.adapter, fwd) if r[1].get("finalized") is True]
        _put(self.adapter, op, fwd, {k: v for k, v in payload.items() if k != "configBefore"})
        self.assertEqual(left(self.rollback(fwd, "idemp_c434_old_honest_rb")), ("applied", None, None))

    def test_an_honest_apply_from_before_this_rule_that_switches_a_role_off_still_rolls_back(self) -> None:
        """Switching a role off gives no access, so an undo that only does that needs no record to show it."""
        fwd = self.forward([LOC_C, boss_up(2)], [LOC_C_OFF, boss_off(2)])
        self.apply(fwd, "idemp_c434_old_off")
        (op, payload), = [r for r in _rows(self.adapter, fwd) if r[1].get("finalized") is True]
        _put(self.adapter, op, fwd, {k: v for k, v in payload.items() if k != "configBefore"})
        self.assertEqual(left(self.rollback(fwd, "idemp_c434_old_off_rb")), ("applied", None, None))

    def test_an_apply_from_before_this_rule_still_needs_an_undo_step_per_forward_step(self) -> None:
        fwd = self.forward([LOC_C, boss_up(2)], [LOC_C_OFF])
        self.apply(fwd, "idemp_c405_m1_old2")
        (op, payload), = [r for r in _rows(self.adapter, fwd) if r[1].get("finalized") is True]
        _put(self.adapter, op, fwd, {k: v for k, v in payload.items() if k != "configBefore"})
        self.assertEqual(left(self.rollback(fwd, "idemp_c405_m1_old2_rb")), ("rejected", "rollback_not_possible", {
            "reasonCode": "undo_incomplete", "fields": ["/roles/boss"], "actual": 1}))

    def test_an_apply_marked_undone_by_a_rollback_that_stopped_keeps_its_record(self) -> None:
        """The apply is marked undone just before the rollback's last write of the site; a stop in between leaves the site
        on the change with no live row. The record of that row still decides, never the weaker check."""
        fwd, op, payload = self.applied("idemp_c405_m1_undone")
        _put(self.adapter, op, fwd, {**payload, "undone": True})
        out = self.rollback(fwd, "idemp_c405_m1_undone_rb")
        self.assertEqual(left(out), ("rejected", "rollback_not_possible",
                                     {"reasonCode": "undo_incomplete", "fields": ["/roles/boss"], "actual": 1}))
        self.setUp()
        honest = self.forward([full_step(1, "location.upsert", "/locations/wh_d", {**WH_C, "id": "wh_d"}, 3)],
                              [full_step(1, "location.disable", "/locations/wh_d", {**WH_C, "id": "wh_d"}, 17)])
        self.apply(honest, "idemp_c405_m1_undone_honest")
        (op2, p2), = [r for r in _rows(self.adapter, honest) if r[1].get("finalized") is True]
        _put(self.adapter, op2, honest, {**p2, "undone": True})
        self.assertEqual(left(self.rollback(honest, "idemp_c405_m1_undone_honest_rb")), ("applied", None, None))


class TestAnApplyWithNoRecordAndAccess(_Undo):
    """ADR-0193 item 5: with no record of the site before the apply, an undo step that may give access is refused."""

    def no_record(self, fwd: dict) -> None:
        for op, payload in _rows(self.adapter, fwd):
            if payload.get("finalized") is True:
                _put(self.adapter, op, fwd, {k: v for k, v in payload.items() if k != "configBefore"})

    def test_which_undo_steps_count(self) -> None:
        def step(kind: str, pointer: str = "/x/y", **params) -> dict:
            return {"seq": 1, "kind": kind, "pointer": pointer, "params": params}
        counts = [step("role.upsert"), step("workflow.upsert"), step("workflow.disable"), step("approval.upsert"),
                  step("approval.disable"), step("report.upsert"),
                  step("field.set_property", property="/visibleToRoles"), step("field.set_property", property="/readOnly"),
                  step("field.set_property", property="not a pointer"), step("field.set_property"),
                  {"seq": 1, "pointer": "/x"}, "not a step", {"kind": 7},
                  # L2 of the first read of #1222: a kind not known to give none counts, an invented one too
                  step("component.disable"), step("entity.add"), step("entity.set_property"), step("binding.add"),
                  step("invented.kind"), step("field.set_property", property="/hidden"),
                  step("field.set_property", property="/target"), step("field.set_property", property="/computed")]
        free = [step("role.disable"), step("report.disable"), step("location.disable"), step("location.upsert"),
                step("field.set_property", property="/labels/en"), step("field.add", definition={"id": "a"}),
                step("field.add", definition={**SECRET, "readOnly": True}), step("field.quarantine"),
                step("settings.set", property="/x"), step("entity.quarantine"), step("relation.add"),
                step("option.add"), step("field.reorder"), step("field.set_property", property="/required")]
        for s in counts:
            with self.subTest(counts=s):
                self.assertTrue(ChangeEngineAdapter._may_give(s))
        for s in free:
            with self.subTest(free=s):
                self.assertFalse(ChangeEngineAdapter._may_give(s))

    def refused_with_no_record(self, fwd_steps: list, back: list, key: str, field: str) -> None:
        """L2 of the first read of #1222, end to end: the undo is refused before any write, the step named."""
        fwd = self.forward([LOC_C, *fwd_steps], [LOC_C_OFF, *back])
        with mock.patch.object(ChangeEngineAdapter, "_refuse_loose_inverse", lambda *_a: False):
            self.apply(fwd, key + "_fwd")
        self.no_record(fwd)
        before = engine_view(self.eng)
        out = self.rollback(fwd, key + "_rb")
        self.assertEqual(out["status"], "rejected", out)
        self.assertEqual((out["error"]["code"], out["error"]["details"]["reasonCode"]),
                         ("rollback_not_possible", "undo_incomplete"), out)
        self.assertIn(field, out["error"]["details"]["fields"], out)
        self.assertEqual(engine_view(self.eng), before, "nothing was written on the engine")

    def test_a_workflow_in_the_undo_is_refused(self) -> None:
        from change_engine.tests.test_bpl_033_held_points_fix1 import off, up
        from change_engine.tests.test_bpl_033_nothing_ignored import FLOW
        self.refused_with_no_record([{**up(2, FLOW)}], [off(2, FLOW)], "idemp_c437_l2_flow", "/workflows/customer_flow")

    def test_an_approval_in_the_undo_is_refused(self) -> None:
        from change_engine.tests.test_bpl_033_held_points_fix2 import APPROVAL
        appr = {**APPROVAL, "approverRoles": ["viewer"]}
        self.refused_with_no_record([full_step(2, "approval.upsert", "/approvals/big_order", appr, 9)],
                                    [full_step(2, "approval.disable", "/approvals/big_order", appr, 12)],
                                    "idemp_c437_l2_appr", "/approvals/big_order")

    def test_a_report_in_the_undo_is_refused(self) -> None:
        from change_engine.tests.test_bpl_033_nothing_ignored import CUSTOMER_REPORT
        rep = full_step(2, "report.upsert", "/reports/customer_list", CUSTOMER_REPORT, 10)
        self.refused_with_no_record([rep], [rep], "idemp_c437_l2_rep", "/reports/customer_list")

    def test_a_field_access_property_in_the_undo_is_refused(self) -> None:
        from change_engine.tests.test_bpl_033_held_points_fix2 import field_prop
        rule = field_prop("secret", "/readOnly", False)
        rule["seq"] = 2
        label = field_prop("secret", "/labels/en", "Secret 2")
        label["seq"], label["params"]["before"] = 2, (SECRET.get("labels") or {}).get("en")
        self.refused_with_no_record([label], [rule], "idemp_c437_l2_prop", "/entities/customer/fields/secret")

    def test_an_undo_that_brings_back_what_an_earlier_change_put_aside_is_refused(self) -> None:
        """L3 of the second read of #1222: with no saved record, an undo step for something an earlier change put aside
        is refused before any write."""
        self.apply(self.forward([QUARANTINE], [field_add(1)]), "idemp_c443_l3_earlier")
        self.refused_with_no_record([], [field_add(2)], "idemp_c443_l3", "/entities/customer/fields/secret")
        self.assertIn("/entities/customer/fields/secret", self.record().retained)

    def test_the_plain_undo_of_a_later_change_still_rolls_back(self) -> None:
        self.apply(self.forward([QUARANTINE], [field_add(1)]), "idemp_c443_l3_plain_earlier")
        fwd = self.forward([LOC_C], [LOC_C_OFF])
        self.apply(fwd, "idemp_c443_l3_plain_fwd")
        self.no_record(fwd)
        self.assertEqual(left(self.rollback(fwd, "idemp_c443_l3_plain_rb")), ("applied", None, None))

    def test_a_ruled_field_brought_back_as_it_was_still_rolls_back(self) -> None:
        fwd = self.forward([QUARANTINE], [field_add(1)])
        self.apply(fwd, "idemp_c434_restore_fwd")
        self.no_record(fwd)
        self.assertEqual(left(self.rollback(fwd, "idemp_c434_restore_rb")), ("applied", None, None))

    def test_a_ruled_field_brought_back_without_its_rule_is_refused_before_any_write(self) -> None:
        """Never judged at plan (an apply from before that check): the restore differs from the field put aside."""
        bare = {k: v for k, v in SECRET.items() if k != "visibleToRoles"}
        fwd = self.forward([QUARANTINE], [field_add(1, bare)])
        with mock.patch.object(ChangeEngineAdapter, "_refuse_loose_inverse", lambda *_a: False):
            self.apply(fwd, "idemp_c434_bare_fwd")
        self.no_record(fwd)
        before = engine_view(self.eng)
        out = self.rollback(fwd, "idemp_c434_bare_rb")
        self.assertEqual((out["status"], out["error"]["code"], out["error"]["details"].get("reasonCode")),
                         ("rejected", "plan_rejected", "definition_conflict"), out)
        self.assertEqual(engine_view(self.eng), before, "nothing was written on the engine")


class TestTheGuardsOfTheRecord(_Undo):
    """Low 1 of review 6562231633: each guard of the rule has a test that turns red without it."""

    def test_an_unfinished_apply_with_another_record_does_not_count(self) -> None:
        fwd = self.forward([LOC_C, boss_up(2)], [boss_off(1), {**LOC_C_OFF, "seq": 2}])
        self.apply(fwd, "idemp_c405_g_unfinished")
        (op, payload), = [r for r in _rows(self.adapter, fwd) if r[1].get("finalized") is True]
        other = copy.deepcopy(payload["configBefore"])
        other["roles"]["boss"] = [BOSS]
        _put(self.adapter, "op_c405_crashed_apply", fwd,
             {k: v for k, v in {**payload, "configBefore": other}.items() if k != "finalized"})
        self.assertEqual(left(self.rollback(fwd, "idemp_c405_g_unfinished_rb")), ("applied", None, None))

    def test_an_undo_step_that_cannot_run_on_the_copy_refuses_with_its_pointer(self) -> None:
        fwd = self.forward([LOC_C, boss_up(2)], [boss_off(1), {**LOC_C_OFF, "seq": 2}])
        self.apply(fwd, "idemp_c405_g_raise")
        real = ChangeEngineAdapter._undo_leaves

        def fails_on_the_copy(adapter, *a):  # the rollback's own plan passed; only the trial run on the copy fails
            with mock.patch.object(ChangeEngineAdapter, "_exec", side_effect=RuntimeError("cannot run")):
                return real(adapter, *a)

        before = engine_view(self.eng)
        with mock.patch.object(ChangeEngineAdapter, "_undo_leaves", fails_on_the_copy):
            out = self.rollback(fwd, "idemp_c405_g_raise_rb")
        self.assertEqual(left(out), ("rejected", "rollback_not_possible",
                                     {"reasonCode": "undo_incomplete", "fields": ["/roles/boss"], "actual": 1}))
        self.assertEqual(engine_view(self.eng), before)

    def test_a_pointer_longer_than_the_error_allows_is_counted_not_shown(self) -> None:
        fwd = self.forward([LOC_C, boss_up(2)], [LOC_C_OFF])
        self.apply(fwd, "idemp_c405_g_long")
        with mock.patch.object(ChangeEngineAdapter, "_undo_leaves", lambda *_a: ["/" + "a" * 300, "/roles/boss"]):
            out = self.rollback(fwd, "idemp_c405_g_long_rb")
        self.assertEqual(left(out), ("rejected", "rollback_not_possible",
                                     {"reasonCode": "undo_incomplete", "fields": ["/roles/boss"], "actual": 2}))


class TestAnUndoneApply(_InMemory):
    def test_a_record_of_an_apply_already_undone_does_not_count_beside_a_live_one(self) -> None:
        fwd = self.forward([full_step(1, "location.upsert", "/locations/wh_c", WH_C, 3)],
                           [full_step(1, "location.disable", "/locations/wh_c", WH_C, 17)])
        self.do(fwd)
        self.do(fwd, rollback=True)
        self.do(fwd)
        (op, payload), = [r for r in _rows(self.a, fwd) if r[1].get("undone")]
        other = copy.deepcopy(payload["configBefore"])
        other["roles"]["boss"] = [role("boss", "customer")]
        _put(self.a, op, fwd, {**payload, "configBefore": other})
        self.assertEqual(left(self.do(fwd, rollback=True)), ("applied", None, None))


class TestTheGuardsInMemory(_InMemory):
    """Low 1 of review 6562231633, on the in-memory adapter (no engine read before the rollback)."""

    def test_the_apply_a_rollback_undoes_is_marked_undone_without_an_engine_read(self) -> None:
        fwd = self.forward([full_step(1, "location.upsert", "/locations/wh_c", WH_C, 3)],
                           [full_step(1, "location.disable", "/locations/wh_c", WH_C, 17)])
        self.do(fwd)
        self.do(fwd, rollback=True)
        self.assertEqual([p.get("undone") for _op, p in _rows(self.a, fwd) if p.get("finalized") is True], [True])

    def do(self, art: dict, rollback: bool = False) -> dict:
        self.__dict__.setdefault("first", art)  # the initial build of `setUp`
        return super().do(art, rollback)

    def test_an_apply_without_an_inverse_keeps_no_record(self) -> None:
        """Only an apply with an inverse can be rolled back (`no_inverse`): the initial build keeps no record."""
        self.assertIsNone(self.first["inverse"])
        self.assertEqual([("configBefore" in p) for _op, p in _rows(self.a, self.first) if p.get("finalized") is True],
                         [False])

    def test_more_than_32_left_shows_32_and_counts_all(self) -> None:
        locs = [full_step(n, "location.upsert", f"/locations/wh_{n:02d}", {**WH_C, "id": f"wh_{n:02d}"}, 3)
                for n in range(1, 35)]
        fwd = self.forward(locs, [])
        self.do(fwd)
        err = self.do(fwd, rollback=True)["error"]
        self.assertEqual((len(err["details"]["fields"]), err["details"]["actual"]), (32, 34))
        self.assertEqual(err["details"]["fields"], [f"/locations/wh_{n:02d}" for n in range(1, 33)])

    def test_without_a_record_a_second_setting_not_put_back_is_named_with_its_property(self) -> None:
        fwd = self.forward([_settings_step(1, "/legalName", "New name"), _settings_step(2, "/tradeName", "Trade")],
                           [_settings_step(1, "/legalName", "Old name")])
        self.do(fwd)
        (op, payload), = [r for r in _rows(self.a, fwd) if r[1].get("finalized") is True]
        _put(self.a, op, fwd, {k: v for k, v in payload.items() if k != "configBefore"})
        self.assertEqual(left(self.do(fwd, rollback=True)), ("rejected", "rollback_not_possible", {
            "reasonCode": "undo_incomplete", "fields": ["/company/tradeName"], "actual": 1}))

    def test_a_glossary_term_left_by_a_hand_made_change_is_refused(self) -> None:
        """No compiled step carries the glossary (contract 9.3); a hand-made settings step can, and its undo must take it."""
        step = {**_settings_step(1, "/glossary", [{"term": "boss", "translations": {"en": "Boss"}}]),
                "pointer": "/i18n", "sourceOps": ["/i18n/glossary"], "subject": {"kind": "i18n", "id": None, "parents": []}}
        fwd = self.forward([step], [])
        self.do(fwd)
        self.assertEqual(left(self.do(fwd, rollback=True)), ("rejected", "rollback_not_possible",
                                                               {"reasonCode": "undo_incomplete", "fields": ["/i18n"],
                                                                "actual": 1}))

    def test_an_option_list_the_change_moved_must_move_back(self) -> None:
        reorder = {"seq": 1, "phase": 6, "kind": "option.reorder", "pointer": "/entities/customer/fields/kind/options",
                   "impact": "config", "ddlImpact": "none", "reversible": True,
                   "subject": {"kind": "field", "id": "kind", "parents": [{"kind": "entity", "id": "customer"}]},
                   "params": {"order": ["z", "y", "x"], "previousOrder": ["x", "y", "z"]},
                   "sourceOps": ["/entities/customer/fields/kind/options"]}
        field = {"id": "kind", "type": "select", "labels": {"en": "kind", "ar": "kind"},
                 "options": [{"value": v, "labels": {"en": v, "ar": v}} for v in ("x", "y", "z")]}
        self.do(self.forward([full_step(1, "field.add", "/entities/customer/fields/kind", field, 5, ddl="additive",
                                        parent="customer")], []))
        self.revision = 2
        fwd = self.forward([reorder], [])
        self.do(fwd)
        self.assertEqual(left(self.do(fwd, rollback=True)), ("rejected", "rollback_not_possible", {
            "reasonCode": "undo_incomplete", "fields": ["/entities/customer/fields/kind"], "actual": 1}))


def _cfg(**sections) -> object:
    from types import SimpleNamespace
    cfg = {"settings": {}, **{s: [] for s in TestASavedRecordThatDoesNotRead.SECTIONS}}
    cfg.update(sections)
    return SimpleNamespace(config=cfg)


class TestTheComparison(unittest.TestCase):
    """Low 1 of review 6562231633: the comparison itself (`_undo_baseline`, `_left_behind`), one guard per test."""

    @staticmethod
    def leaves(before: object, after: object, now: object | None = None, moved: frozenset = frozenset()) -> list:
        base = ChangeEngineAdapter._undo_baseline
        return ChangeEngineAdapter._left_behind(base(before), base(after), base(now) if now else None, moved)

    def test_lists_whose_order_gives_no_step_are_compared_by_key(self) -> None:
        two = lambda key, a, b: [{key: a, "x": 1}, {key: b, "x": 2}]  # noqa: E731
        cases = {
            "entity components": ("entities", {"id": "e", "components": [{"component": "c1"}, {"component": "c2"}]},
                                  "components"),
            "entity relations": ("entities", {"id": "e", "relations": two("id", "r1", "r2")}, "relations"),
            "workflow transitions": ("workflows", {"id": "w", "transitions": two("id", "t1", "t2")}, "transitions"),
            "role permissions": ("roles", {"id": "r", "permissions": two("entity", "a", "b")}, "permissions"),
            "approval conditions": ("approvals", {"id": "p", "conditions": two("field", "f1", "f2")}, "conditions"),
            "report filters": ("reports", {"id": "q", "filters": two("field", "f1", "f2")}, "filters"),
        }
        for name, (section, elem, lst) in cases.items():
            with self.subTest(name):
                moved = {**elem, lst: list(reversed(elem[lst]))}
                self.assertEqual(self.leaves(_cfg(**{section: [elem]}), _cfg(**{section: [moved]})), [])
                changed = {**elem, lst: [{**elem[lst][0], "x": 9}, elem[lst][1]]}
                self.assertNotEqual(self.leaves(_cfg(**{section: [elem]}), _cfg(**{section: [changed]})), [])

    def test_a_list_with_two_items_of_one_id_is_compared_whole_and_sorted(self) -> None:
        """A site may hold two items of one id (none expected): the list is then compared whole, in one sorted order."""
        rel = [{"id": "r", "x": 1}, {"id": "r", "x": 2}]
        ent = lambda part, items: {"id": "e", part: items}  # noqa: E731
        self.assertEqual(self.leaves(_cfg(entities=[ent("relations", rel)]), _cfg(entities=[ent("relations", rel[::-1])])),
                         [])
        same = [{"id": "f", "x": 1}, {"id": "f", "x": 1}]
        self.assertEqual(self.leaves(_cfg(entities=[ent("fields", same)]),
                                     _cfg(entities=[ent("fields", [same[0], {"id": "f", "x": 2}])])), ["/entities/e"])

    def test_two_entities_of_one_id_are_compared_whole(self) -> None:
        one, other = {"id": "e", "labels": {"en": "e"}}, {"id": "e", "labels": {"en": "x"}}
        self.assertEqual(self.leaves(_cfg(entities=[one, one]), _cfg(entities=[one, other])), ["/entities/e"])

    def test_a_moved_list_is_judged_on_the_keys_both_sides_hold(self) -> None:
        """A field the undo leaves gone is named once; the list order is judged on the fields both sides hold."""
        fields = lambda *ids: {"id": "e", "fields": [{"id": i} for i in ids]}  # noqa: E731
        moved = frozenset({"/entities/e/fields"})
        self.assertEqual(self.leaves(_cfg(entities=[fields("a", "b", "x")]), _cfg(entities=[fields("a", "b")]),
                                     _cfg(entities=[fields("a", "b")]), moved), ["/entities/e/fields/x"])

    def test_an_element_without_a_string_id_is_counted(self) -> None:
        self.assertEqual(self.leaves(_cfg(roles=[]), _cfg(roles=[{"id": 7, "labels": {"en": "x"}}])), ["/roles/"])

    def test_the_guards_of_a_transition_are_compared_by_key(self) -> None:
        guards = [{"field": "a", "op": "eq"}, {"field": "b", "op": "eq"}]
        flow = lambda g: {"id": "w", "transitions": [{"id": "t", "guards": g}]}  # noqa: E731
        self.assertEqual(self.leaves(_cfg(workflows=[flow(guards)]), _cfg(workflows=[flow(guards[::-1])])), [])

    def test_options_not_moved_by_the_change_are_compared_by_value(self) -> None:
        opts = [{"value": "x"}, {"value": "y"}]
        ent = lambda o: {"id": "e", "fields": [{"id": "f", "options": o}]}  # noqa: E731
        self.assertEqual(self.leaves(_cfg(entities=[ent(opts)]), _cfg(entities=[ent(opts[::-1])])), [])

    def test_a_moved_list_left_in_a_third_order_is_not_reported_a_stated_limit(self) -> None:
        """Low 3 of review 6562231633: contract 0.4.3, ADR-0186 and the README name this limit. `[a, b, c]` moved to
        `[c, b, a]` and undone to `[b, c, a]` is not reported; undone to `[c, b, a]` (as the change left it) is."""
        fields = lambda *ids: {"id": "e", "fields": [{"id": i} for i in ids]}  # noqa: E731
        moved = frozenset({"/entities/e/fields"})
        before, now = _cfg(entities=[fields("a", "b", "c")]), _cfg(entities=[fields("c", "b", "a")])
        self.assertEqual(self.leaves(before, _cfg(entities=[fields("b", "c", "a")]), now, moved), [])
        self.assertEqual(self.leaves(before, now, now, moved), ["/entities/e/fields"])

    def test_keys_no_step_carries_are_left_out_and_others_are_not(self) -> None:
        role_ = {"id": "r", "labels": {"en": "r"}}
        self.assertEqual(self.leaves(_cfg(roles=[role_]), _cfg(roles=[{**role_, "provenance": {"source": "x"}}])), [])
        self.assertEqual(self.leaves(_cfg(roles=[role_]), _cfg(roles=[{**role_, "_note": 1}])), ["/roles/r"])
        glossary = {"i18n": {"defaultLocale": "ar", "glossary": [{"term": "t"}]}}
        self.assertEqual(self.leaves(_cfg(settings={"i18n": {"defaultLocale": "ar"}}), _cfg(settings=glossary)), ["/i18n"])


class TestTheOlderChecksOfRoundTwo(unittest.TestCase):
    """The three checks of round 2 of #1171 that no outcome test turned red (fix-check 6554529030), pinned on the helper
    itself. The definition clause of `may_hold` is not pinned: every add whose definition key differs from its pointer is
    caught first by `_moves` (the whole record is then one part), and an equal key adds nothing; it stays as it is."""

    def test_a_put_aside_entry_under_another_id_makes_the_record_one_part(self) -> None:
        from types import SimpleNamespace
        adapter = ChangeEngineAdapter(test_hooks=True)
        other = SimpleNamespace(retained={"/roles/a": {"definition": {"id": "b"}}})
        same = SimpleNamespace(retained={"/roles/a": {"definition": {"id": "a"}}})
        self.assertEqual((adapter._moves(other, []), adapter._moves(same, [])), (True, False))

    def test_a_setting_shares_the_one_part_of_a_whole_record(self) -> None:
        adapter = ChangeEngineAdapter(test_hooks=True)
        step = _settings_step(1, "/legalName", "x")
        self.assertEqual(adapter._part_key(step, (None, lambda x: x)), ("record",))
        self.assertEqual(adapter._part_key(step, (set(), lambda x: x)), ("settings", "company"))


if __name__ == "__main__":
    unittest.main()
