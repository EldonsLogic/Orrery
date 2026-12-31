"""BPL-033, the five held points of the engine adapter's field rules (security, Tier 3).

1. Two field or relation ids that the engine stores in one field (`secret`, `secret_`; a field and a relation of one id;
   a contract's native field) are refused at plan (`definition_conflict`), as two ids of one type are (N1 of #1118).
2. A stored inverse is judged at the forward's plan, before any write: run whole (a rollback) and walked back step by
   step (a compensation), it may leave no access wider than the record before the forward.
3. The read saved for a rollback is bound to the tenant; with point 2, its roles cannot be given a wider record scope.
4. On an older site a plan gives no write on a closed field (slice F); the guard is turned round once here.
5. A restored ruled field keeps the level its role hides put it on while it was put aside: no role outside its rule
   reads it between the restore and the role step, nor after a stop between the two.

Offline, on the simulated engine; synthetic data.
"""
from __future__ import annotations

import unittest
from unittest import mock

from change_engine.adapter.engine import ChangeEngineAdapter
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.adapter.storage import SQLiteAdapterStore
from change_engine.adapter.mapping import engine_role_name, engine_state_name
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    entity, role, setUpModule, tearDownModule)
from change_engine.tests.test_bpl_033_nothing_ignored import CUSTOMER_REPORT, FLOW, UndoSite, artifact, full_step, revision
from change_engine.tests.test_bpl_033_slice4_clean_refusal import report_upsert
from change_engine.tests.test_bpl_033_older_mediums import BUILT, MGR, MGR_PLAIN, QUARANTINE, rebuild
from change_engine.tests.test_bpl_033_unenforced_settings import SECRET, _RoleSite, ent_add, field_add, reads, role_up

SECRET_ = {"id": "secret_", "type": "string", "labels": {"en": "secret 2"}}
CONFLICT = [(1, "definition_conflict")]


def relation_add(seq: int, rel_id: str, parent: str = "customer") -> dict:
    return full_step(seq, "relation.add", f"/entities/{parent}/relations/{rel_id}", {
        "id": rel_id, "target": "customer", "cardinality": "one", "kind": "reference", "labels": {"en": rel_id}},
        5, impact="data_shape", ddl="additive", parent=parent)


class _Built(_RoleSite):
    """`customer.secret` is ruled for `owner`; `viewer` and the company role `mgr` hide it (`BUILT`)."""

    def setUp(self) -> None:
        super().setUp()
        self.site(BUILT, old=False)

    def applies(self, steps: list, key: str, inverse: list | None = None) -> dict:
        inv = artifact(inverse, kind="inverse", base=revision(self.revision + 1), target=self.revision) if inverse else None
        art = artifact(steps, base=revision(self.revision), target=self.revision + 1, inverse=inv)
        out = self.run_artifact(art, key)
        self.assertEqual(out["status"], "applied", out)
        self.revision += 1
        return art

    def quarantined(self) -> None:
        """`secret` put aside the way an owner deletes it: `mgr` drops the hide in the same plan."""
        self.applies([role_up(1, MGR_PLAIN), QUARANTINE], "idemp_c386_quarantine", [field_add(1), role_up(2, MGR)])


class TestPoint1OneEngineFieldForTwoIds(_Built):
    def test_a_second_id_for_the_column_is_refused_live_or_put_aside(self) -> None:
        UndoSite.setUp(self)  # `customer` with a relation list, so a reference can be added to it
        self.legacy_site([[ent_add(3, {**entity("customer", ("vat_number", "string")), "relations": []})], BUILT],
                         old_code=False)
        self.assertEqual(self.blocked([field_add(1, SECRET_)]), CONFLICT)
        self.assertEqual(self.blocked([relation_add(1, "secret")]), CONFLICT)  # a reference of the same id: one field
        self.assertEqual(self.blocked([relation_add(1, "secret_")]), CONFLICT)
        self.assertEqual(self.blocked([relation_add(1, "buyer")]), [], "another id is no pair")
        self.quarantined()
        self.assertEqual(self.blocked([field_add(1, SECRET_)]), CONFLICT)
        self.assertEqual(self.blocked([field_add(1, {**SECRET_, "visibleToRoles": ["owner"]})]), CONFLICT)

    def test_both_ids_new_in_one_plan_or_in_one_entity_are_refused(self) -> None:
        note_ = {"id": "note_", "type": "string", "labels": {"en": "n"}}
        self.assertEqual(self.blocked([field_add(1, {**note_, "id": "memo"}), field_add(2, {**note_, "id": "memo_"})]),
                         [(1, "definition_conflict"), (2, "definition_conflict")])
        pair = {**entity("gadget", ("memo", "string")), "fields": [{**note_, "id": "memo"}, {**note_, "id": "memo_"}]}
        self.assertEqual(self.blocked([ent_add(1, pair)]), CONFLICT)
        self.assertEqual(self.blocked([ent_add(1, entity("gadget", ("memo", "string")))]), [])

    def test_a_contract_native_field_is_one_with_its_engine_name(self) -> None:
        supplier = {**entity("supplier", ("vat_number", "string")), "relations": []}
        self.assertEqual(self.blocked([ent_add(1, supplier)]), [])
        both = {**supplier, "fields": [*supplier["fields"], {"id": "tax_id", "type": "string", "labels": {"en": "t"}}]}
        self.assertEqual(self.blocked([ent_add(1, both)]), CONFLICT)

    def test_a_site_that_holds_both_is_not_stuck(self) -> None:
        with mock.patch.object(ChangeEngineAdapter, "_refuse_column_aliases", lambda *_a: None):
            self.applies([field_add(1, SECRET_)], "idemp_c386_both_held")
        self.assertEqual(self.blocked([full_step(1, "location.upsert", "/locations/wh_b",
                                                 {"id": "wh_b", "kind": "warehouse", "labels": {"en": "b"}}, 3)]), [])
        self.assertEqual(self.blocked([role_up(1, MGR)]), [])
        # fix round 1 (L2 of review 6552261300): a step that names one of the pair the site holds still plans
        label = full_step(1, "field.set_property", "/entities/customer/fields/secret_", {}, 6, parent="customer")
        label["params"] = {"property": "/labels", "before": SECRET_["labels"], "after": {"en": "secret two"}}
        back = {**label, "params": {"property": "/labels", "before": {"en": "secret two"}, "after": SECRET_["labels"]}}
        inv = artifact([back], kind="inverse", base=revision(self.revision + 1), target=self.revision)
        self.assertEqual([s["disposition"] for s in self.plan([label], inverse=inv)["steps"]], ["ok"])

    def test_role_and_state_names_stay_one_to_one(self) -> None:
        """A role or a workflow state is named on the engine by its id with the `bp-` prefix, so two ids never meet in one
        engine name, trailing `_` included. (A report and a workflow are named by their id as written: by reading.)"""
        for name in (engine_role_name, engine_state_name):
            self.assertEqual(len({name(i) for i in ("mgr", "mgr_", "mgr__", "m_gr")}), 4)


WH_B = {"id": "wh_b", "kind": "warehouse", "labels": {"en": "b"}}
LOC = full_step(1, "location.upsert", "/locations/wh_b", WH_B, 3)
LOC_OFF = full_step(1, "location.disable", "/locations/wh_b", WH_B, 17)
VIEWER = role("viewer", "customer", "secret")


def widened(**changes) -> dict:
    out = role("viewer", "customer", *changes.pop("hidden", ("secret",)), scope=changes.pop("scope", "own_records"))
    out["permissions"][0]["actions"] = changes.pop("actions", ["read"])
    return out


class TestPoint2AHandMadeInverse(_Built):
    """The inverse travels in the artifact; a rollback runs it whole, a compensation step by step."""

    def blocked_with(self, steps: list, inverse: list) -> list:
        inv = artifact(inverse, kind="inverse", base=revision(self.revision + 1), target=self.revision)
        return [(s["seq"], s.get("reasonCode")) for s in self.plan(steps, inverse=inv)["steps"] if s["disposition"] == "blocked"]

    def test_an_inverse_that_gives_a_role_more_than_it_had_does_not_plan(self) -> None:
        """The case of Low 2 of review 6523108469 on #1118 and its siblings: each inverse would leave `viewer` wider
        than before the forward, which never touched it."""
        for name, change in (("the hide dropped", widened(hidden=())), ("the company", widened(scope="company")),
                             ("an action", widened(actions=["read", "delete"])),
                             ("a new grant", {**widened(), "permissions": [*widened()["permissions"],
                                                                           {"entity": "item", "actions": ["read"]}]}),
                             ("made an admin", {**widened(), "isAdmin": True})):
            with self.subTest(name):
                self.assertEqual(self.blocked_with([LOC], [LOC_OFF, role_up(2, change)]), CONFLICT)
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF, role_up(2, role("clerk", "customer", "secret"))]),
                         CONFLICT, "a role the record did not hold")
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF]), [], "the plain inverse")
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF, role_up(2, widened(hidden=("secret", "note")))]), [],
                         "narrower than before is no widening")

    def test_a_ruled_field_or_a_put_aside_one_cannot_come_back_wider(self) -> None:
        rule = full_step(2, "field.set_property", "/entities/customer/fields/secret", {}, 6, parent="customer")
        for after in (["owner", "viewer"], None):  # a role added to the rule, or the rule gone
            rule["params"] = {"property": "/visibleToRoles", "before": ["owner"], **({"after": after} if after else {})}
            with self.subTest(after=after):
                self.assertEqual(self.blocked_with([LOC], [LOC_OFF, rule]), CONFLICT)
        self.quarantined()
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF, field_add(2)]), CONFLICT, "a restore nobody asked for")

    def test_a_compensation_that_picks_a_wider_undo_does_not_plan(self) -> None:
        """Two inverse steps on one role: run in order they end as before, but a compensation takes the first one
        (`_undo_for`), and a rollback passes through it."""
        narrow = role_up(1, widened(hidden=("secret", "note")))
        self.assertEqual(self.blocked_with([narrow, {**LOC, "seq": 2}],
                                           [role_up(1, widened(scope="company")), role_up(2, VIEWER), LOC_OFF]),
                         CONFLICT)
        # an inverse step the record cannot run first: a rollback would stop there, a compensation still takes the role
        gone = full_step(1, "field.quarantine", "/entities/customer/fields/gone", {"id": "gone", "type": "string"}, 15,
                         impact="destructive", parent="customer")
        self.assertEqual(self.blocked_with([narrow, {**LOC, "seq": 2}],
                                           [gone, role_up(2, widened(scope="company")), LOC_OFF]), CONFLICT)

    def test_where_it_ends_is_never_wider_than_before_the_forward(self) -> None:
        """An inverse that leaves a forward's change in place, or puts back only part of a removal: each state on the
        way is no wider than the forward's, but the end is wider than before it."""
        note = {"id": "note", "type": "string", "labels": {"en": "note"}}
        UndoSite.setUp(self)  # `mgr` hides `note` too, a field with no rule
        self.site(BUILT, [role_up(1, role("mgr", "customer", "secret", "note", scope="company"))])
        for name, fwd, inv in (
                ("the ruled field only", [role_up(1, MGR_PLAIN), QUARANTINE], [field_add(1)]),
                ("a field with no rule", [role_up(1, MGR), {**QUARANTINE, "pointer": "/entities/customer/fields/note",
                                                            "params": {"definition": note},
                                                            "subject": {**QUARANTINE["subject"], "id": "note"}}],
                 [field_add(1, note)]),
                ("a widening left in place", [role_up(1, widened(actions=["read", "export"])), {**LOC, "seq": 2}],
                 [LOC_OFF])):
            with self.subTest(name):
                self.assertEqual(self.blocked_with(fwd, inv), CONFLICT)

    def test_what_the_forward_only_added_stays_no_wider_than_the_forward_left_it(self) -> None:
        """A new field the forward adds and hides from `mgr`: an undo may leave the field (contract 5.6), not the field
        without the hide. Once at the rollback's end, once where a compensation stops for want of an undo."""
        extra = {"id": "extra", "type": "string", "labels": {"en": "extra"}}
        fwd = [field_add(1, extra), role_up(2, role("mgr", "customer", "secret", "extra", scope="company"))]
        self.assertEqual(self.blocked_with(fwd, [role_up(1, MGR)]), CONFLICT, "the rollback's end")
        self.assertEqual(self.blocked_with(fwd, [role_up(1, fwd[1]["params"]["definition"]), role_up(2, MGR)]),
                         CONFLICT, "the rollback's end only: a compensation takes the first step on the role")
        self.assertEqual(self.blocked_with(fwd, [role_up(1, MGR), role_up(2, fwd[1]["params"]["definition"])]),
                         CONFLICT, "the compensation's stop")
        self.assertEqual(self.blocked_with(fwd, [role_up(1, role("mgr", "customer", "secret", "extra",
                                                                 scope="company"))]), [], "the field left, hidden")

    def test_an_undo_that_cannot_run_or_a_guard_taken_away_does_not_plan(self) -> None:
        narrow = role_up(1, widened(hidden=("secret", "note")))
        self.assertEqual(self.blocked_with([narrow], [full_step(1, "role.upsert", "/roles/viewer", {"labels": {"en": "no id"}}, 7,
                                                                                impact="access")]), CONFLICT)
        self.applies([full_step(1, "workflow.upsert", "/workflows/customer_flow", FLOW, 8)], "idemp_c386_flow_guard",
                     [full_step(1, "workflow.disable", "/workflows/customer_flow", FLOW, 13)])
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF, full_step(2, "workflow.disable", "/workflows/customer_flow",
                                                                      FLOW, 13)]), CONFLICT)

    def test_a_workflow_or_report_comes_back_no_wider(self) -> None:
        flow = full_step(1, "workflow.upsert", "/workflows/customer_flow", FLOW, 8)
        rep = report_upsert(2, CUSTOMER_REPORT)
        self.applies([flow, rep], "idemp_c386_flow_report", [full_step(1, "workflow.disable", "/workflows/customer_flow",
                     FLOW, 13), full_step(2, "report.disable", "/reports/customer_list", CUSTOMER_REPORT, 11)])
        more = {**FLOW, "transitions": [{**FLOW["transitions"][0], "allowedRoles": ["viewer", "mgr"]}]}
        fewer = {**FLOW, "transitions": []}
        for name, undo, want in (
                ("a role on a move", full_step(2, "workflow.upsert", "/workflows/customer_flow", more, 8), CONFLICT),
                ("a move taken away", full_step(2, "workflow.upsert", "/workflows/customer_flow", fewer, 8), []),
                ("a reader more", report_upsert(2, {**CUSTOMER_REPORT, "visibleToRoles": ["viewer", "mgr"]}), CONFLICT),
                ("no reader", report_upsert(2, {**CUSTOMER_REPORT, "visibleToRoles": []}), CONFLICT),
                ("a reader less", report_upsert(2, {**CUSTOMER_REPORT, "visibleToRoles": ["viewer", "viewer"][:1]}), [])):
            with self.subTest(name):
                self.assertEqual(self.blocked_with([LOC], [LOC_OFF, undo]), want)

    def test_the_inverse_that_runs_at_rollback_is_the_one_judged(self) -> None:
        """The artifact id is the hash of the whole artifact, inverse included: a forward sent again with another
        inverse is another artifact, refused before any step."""
        good = self.applies([LOC], "idemp_c386_judged", [LOC_OFF])
        swapped = artifact([LOC], base=revision(self.revision - 1), target=self.revision, inverse=artifact(
            [LOC_OFF, role_up(2, widened(scope="company"))], kind="inverse", base=revision(self.revision),
            target=self.revision - 1))
        self.assertNotEqual(swapped["artifactId"], good["artifactId"])
        out = self.rollback(swapped, "idemp_c386_swapped")
        self.assertEqual((out["status"], out["error"]["code"]), ("rejected", "artifact_not_found"), out)
        held = next(r for r in self.adapter.store.get_site(bpl027.TENANT).config["roles"] if r["id"] == "viewer")
        self.assertEqual(held["scope"], {"type": "own_records"})


class TestPoint3TheSavedRead(_Built):
    def test_it_is_read_for_its_own_tenant_only(self) -> None:
        """On an unbound store (the tenant filter of the read is the only guard): another tenant's intent for the same
        artifact id is never read, and the saved read carries ids only."""
        store = SQLiteAdapterStore()
        store.save_prepare_intent("op_a", "tenant_a", "art_same", {"finalized": True, "closedReads": [["mgr", "customer", "secret"]]})
        store.save_prepare_intent("op_b", "tenant_b", "art_same", {"finalized": True, "closedReads": []})
        self.assertEqual([op for op, _ in store.prepare_intents("tenant_b", "art_same")], ["op_b"])
        self.assertEqual(store.prepare_intents("tenant_c", "art_same"), [])

    def test_a_child_field_with_no_column_is_read_by_nobody_through_its_holder(self) -> None:
        """The second Low of review 6532130523: a ruled field of a child entity whose column the engine does not hold
        yet is not counted as read by a reader of its holder, so a rollback cannot give that read back later."""
        rows = self.eng.current_site_db().rows.setdefault("tabCustom DocPerm", {})
        rows["c386_clerk"] = {"name": "c386_clerk", "role": "bp-clerk", "parent": "Sales Order", "parenttype": "DocType",
                              "parentfield": "permissions", "permlevel": 0, "read": 1}
        site = self.adapter.store.get_site(bpl027.TENANT)
        for fid, column in (("margin", False), ("quantity", True)):  # `quantity` is the line's `qty`; `margin` none
            ruled = [("sales_order_line", fid, {"owner"}, frozenset({"sales_order"}))]
            with self.subTest(fid=fid):
                closed = self.adapter._closed_reads(site, ["clerk"], ruled)[1]
                self.assertEqual(("clerk", "sales_order_line", fid) in closed, column)


class TestPoint5TheRestoredField(_Built):
    """README "Inside one apply": between `field.add` (a restore) and the role step that hides the field again."""

    def watched(self, steps: list, key: str, role_name: str = "bp-mgr", fieldname: str = "custom_secret") -> tuple:
        """(status, the role's read before the run, after each engine step, after the run)."""
        seen, orig = [], type(self.backend).execute_step

        def spy(backend, tenant, step, *a, **k):
            out = orig(backend, tenant, step, *a, **k)
            seen.append(reads(self.eng, role_name, fieldname=fieldname))
            return out

        before = reads(self.eng, role_name, fieldname=fieldname)
        art = artifact(steps, base=revision(self.revision), target=self.revision + 1)
        with mock.patch.object(type(self.backend), "execute_step", spy):
            out = self.run_artifact(art, key)
        return out["status"], before, seen, reads(self.eng, role_name, fieldname=fieldname)

    def test_a_restored_ruled_field_keeps_its_closed_level_between_the_steps(self) -> None:
        self.quarantined()
        self.assertEqual(self.watched([field_add(1), role_up(2, MGR)], "idemp_c386_restore"),
                         ("applied", False, [False, False], False))

    def test_a_stop_between_the_two_steps_leaves_it_closed(self) -> None:
        self.quarantined()
        for during, status in ((False, "compensated"), (True, "recovery_required")):
            with self.subTest(failed_compensation=during):
                if during:
                    rebuild(self, BUILT)
                    self.quarantined()
                self.adapter.fault("execute", step_seq=2, during_compensation=during)
                art = artifact([field_add(1), role_up(2, MGR)], base=revision(self.revision), target=self.revision + 1)
                out = self.run_artifact(art, f"idemp_c386_stop_{during}")
                self.assertEqual((out["status"], reads(self.eng, "bp-mgr"), reads(self.eng, "bp-viewer")),
                                 (status, False, False), out)

    def test_the_restores_that_find_the_field_on_level_0_add_no_read(self) -> None:
        """Where the restored field sits on level 0, a role outside it read the column before the plan already: an
        unruled field whose only hide was dropped with it, and a site whose roles were written before the added hides
        (N4). That the engine's `hidden` mark stops no record read is shown on the real bench
        (`TestBpl033HiddenMarkOnLevel0` in `test_bpl_068_real_bench.py`)."""
        note_hidden = role("mgr", "customer", "secret", "note", scope="company")
        UndoSite.setUp(self)
        self.site(BUILT, [role_up(1, note_hidden)])
        note = {"id": "note", "type": "string", "labels": {"en": "note"}}
        self.applies([role_up(1, MGR), full_step(2, "field.quarantine", "/entities/customer/fields/note", note, 15,
                                                 impact="destructive", parent="customer")],
                     "idemp_c386_note_q", [field_add(1, note), role_up(2, note_hidden)])
        self.assertEqual(self.watched([field_add(1, note), role_up(2, note_hidden)], "idemp_c386_note_r",
                                      fieldname="custom_note"), ("applied", True, [True, False], False))
        rebuild(self, BUILT)
        with mock.patch.object(ChangeEngineAdapter, "_quarantined_rules", lambda *_a, **_k: []):
            self.quarantined()
        self.assertEqual(self.watched([field_add(1), role_up(2, MGR)], "idemp_c386_pre_n4"),
                         ("applied", True, [True, False], False))


if __name__ == "__main__":
    unittest.main()
