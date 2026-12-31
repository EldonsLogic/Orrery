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
    UNDO_PHASE, UndoSite, artifact, child_lines, engine_view, full_step, revision)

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


LIMITS = ("branch", "warehouse", "department")


def scoped(role_id: str, scope: str, *hidden: str) -> dict:
    out = role(role_id, "customer", *hidden, scope=scope)
    if scope in LIMITS:
        out["scope"]["values"] = ["wh_a"]
    return out


def reads(eng, role_name: str, doctype: str = "Customer", fieldname: str = "custom_secret") -> bool:
    """Read on the engine: a rule of the role reads the field on the permission level the field sits on."""
    level = int(getattr(eng.get_meta(doctype).get_field(fieldname), "permlevel", 0) or 0)
    return any(r.get("role") == role_name and r.get("parent") == doctype and int(r.get("permlevel") or 0) == level
               and int(r.get("read") or 0) for r in eng.current_site_db().rows.get("tabCustom DocPerm", {}).values())


def perm_rows(eng) -> list:
    """Every rule that gives something, without its generated name."""
    flags = ("read", "write", "create", "delete", "submit", "cancel", "amend", "export", "if_owner")
    return sorted((r.get("role"), r.get("parent"), int(r.get("permlevel") or 0), *(int(r.get(k) or 0) for k in flags))
                  for r in eng.current_site_db().rows.get("tabCustom DocPerm", {}).values() if int(r.get("read") or 0))


VIEWER_HIDES = role("viewer", "customer", "secret")


class _RoleSite(_Site):
    """The helpers of the role tests, with no test of their own (fix round 2: subclassed twice)."""

    def fresh(self, built: list, old: bool = True) -> None:
        self.setUp()
        self.site(built, old=old)

    def rollback(self, fwd: dict, key: str) -> dict:
        """A rollback of a role step: the gate approval as well (role steps are gated)."""
        return self.call("rollback", {"idempotencyKey": key, "forwardArtifact": fwd, "reason": "owner_request",
                                      "approvals": {"rollbackApproved": "01J00000000000000000000060",
                                                    "gateApproved": "01J00000000000000000000061"}})

    def assert_refused_everywhere(self, steps: list) -> None:
        art = artifact(steps, base=revision(self.revision), target=self.revision + 1)
        self.assertEqual(self.call("preview", {"artifact": art})["verdict"], "rejected")
        rules = perm_rows(self.eng)
        self.assert_refused_at_plan(art)
        self.assertEqual(perm_rows(self.eng), rules)


class TestWideningARole(_RoleSite):
    """Fix round 1, M1: a role kept from every record (a branch, warehouse or department limit, or a hidden field the
    engine cannot keep from it) counts as a reader. On a site from before this slice, where such a role reads a field
    outside its rule, a role step that would give it its first real read of that field is refused at plan, preview and
    apply; a step that gives it nothing new passes, and every undo runs."""

    def test_a_limited_role_widened_to_records_is_refused(self) -> None:
        for limit in LIMITS:  # `assigned_records` is refused when a role is written, so no site holds such a role
            for wider in ("company", "own_records"):
                with self.subTest(limit=limit, wider=wider):
                    self.fresh([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, scoped("mgr", limit))])
                    self.assertFalse(reads(self.eng, "bp-mgr"))
                    self.assert_refused_everywhere([role_up(1, scoped("mgr", wider))])
                    self.assertFalse(reads(self.eng, "bp-mgr"))

    def test_own_records_widened_to_the_company_is_refused(self) -> None:
        self.fresh([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, scoped("mgr", "own_records"))])
        self.assertTrue(reads(self.eng, "bp-mgr"))  # the old gap: its own records
        self.assert_refused_everywhere([role_up(1, scoped("mgr", "company"))])  # every record: more than it had

    def test_a_grant_withheld_for_an_unmaskable_hidden_field_cannot_drop_it(self) -> None:
        clerk = role("clerk", "customer", "customer_name", scope="company")  # a native field on level 0: grant withheld
        self.fresh([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, clerk)])
        self.assertFalse(reads(self.eng, "bp-clerk"))
        self.assert_refused_everywhere([role_up(1, role("clerk", "customer", scope="company"))])
        self.assertEqual(self.blocked([role_up(1, role("clerk", "customer", "customer_name", "vat_number",
                                                       scope="company"))]), [])  # one more hidden field gives nothing

    def test_a_hidden_field_that_gains_its_place_later_cannot_open_the_field(self) -> None:
        """The advisor's sequence: a company role hides a field the type does not have yet, so its grant is withheld;
        the field is added; writing the role again with an unrelated change would give it its first read of `secret`.
        Judged on the engine's rules (`role_gives_first_read`), not on the definition, which did not widen."""
        self.fresh([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, role("mgr", "customer", "later", scope="company"))])
        later = {"id": "later", "type": "string", "labels": {"en": "later"}}
        self.assertEqual(self.run_artifact(artifact([field_add(1, later)], base=revision(self.revision),
                                                    target=self.revision + 1), "idemp_c341_later")["status"], "applied")
        self.revision += 1
        self.assertFalse(reads(self.eng, "bp-mgr"))
        mgr = role("mgr", "customer", "later", scope="company")
        mgr["permissions"].append({"entity": "item", "actions": ["read"]})
        self.assert_refused_everywhere([role_up(1, mgr)])
        self.assertFalse(reads(self.eng, "bp-mgr"))
        self.assertEqual(self.blocked([role_up(1, role("mgr", "customer", "later", "secret", scope="company"))]), [])

    def test_on_a_new_site_a_limited_role_counts_as_a_reader(self) -> None:
        for limit in LIMITS:
            with self.subTest(limit=limit):
                self.fresh([role_up(1, scoped("mgr", limit))], old=False)
                self.assertEqual(self.blocked([field_add(1), role_up(2, VIEWER_HIDES)]), [(1, "unsupported_value_type")])
                self.assertEqual(self.blocked([field_add(1), role_up(2, VIEWER_HIDES),
                                               role_up(3, scoped("mgr", limit, "secret"))]), [])
                self.fresh([field_add(1), role_up(2, VIEWER_HIDES)], old=False)
                self.assert_refused_everywhere([role_up(1, scoped("mgr", limit))])

    def test_what_gives_no_new_read_passes_and_every_undo_runs(self) -> None:
        for limit in LIMITS:
            other = next(x for x in LIMITS if x != limit)
            with self.subTest(limit=limit):
                self.fresh([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, scoped("mgr", limit))])
                elsewhere = scoped("mgr", limit)
                elsewhere["permissions"].append({"entity": "item", "actions": ["read"]})  # a grant on another entity
                for step in (scoped("mgr", limit), scoped("mgr", other), scoped("mgr", "company", "secret"), elsewhere):
                    self.assertEqual(self.blocked([role_up(1, step)]), [], step["scope"])
                fwd = self.forward(role_up(1, scoped("mgr", "company", "secret")), role_up(2, scoped("mgr", limit)))
                self.assertEqual(self.run_artifact(fwd, "idemp_c341_widen_hidden")["status"], "applied")
                self.assertFalse(reads(self.eng, "bp-mgr"))
                out = self.rollback(fwd, "idemp_c341_widen_back")
                self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
                self.fresh([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, scoped("mgr", limit))])
                rules = perm_rows(self.eng)
                self.adapter.fault("execute", step_seq=2)
                out = self.run_artifact(self.forward(role_up(1, scoped("mgr", "company", "secret")),
                                                     role_up(2, scoped("mgr", limit))), "idemp_c341_widen_comp")
                self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
                self.assertEqual(perm_rows(self.eng), rules)

    def assert_applies_and_undoes(self, fwd: dict, key: str) -> None:
        """Applied then rolled back, and (on a copy of the same site) compensated when its second step fails: each ends
        ready, and the rules on the engine are what they were before."""
        rules = perm_rows(self.eng)
        self.assertEqual(self.run_artifact(fwd, key)["status"], "applied")
        out = self.rollback(fwd, key + "_back")  # an undo is never judged
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertEqual(perm_rows(self.eng), rules)

    def test_narrowing_a_real_reader_passes_and_its_undo_widens_it_back(self) -> None:
        built = [field_add(1), role_up(2, VIEWER_HIDES), role_up(3, scoped("clerk", "company"))]
        for limit in LIMITS:
            with self.subTest(limit=limit):
                self.fresh(built)
                self.assertTrue(reads(self.eng, "bp-clerk"))
                elsewhere = scoped("clerk", "company")
                elsewhere["permissions"].append({"entity": "item", "actions": ["read"]})
                self.assertEqual(self.blocked([role_up(1, elsewhere)]), [])  # the old gap left as it was
                narrow = self.forward(role_up(1, scoped("clerk", limit)), role_up(2, scoped("clerk", "company")))
                self.assert_applies_and_undoes(narrow, "idemp_c341_narrow")
                self.assertTrue(reads(self.eng, "bp-clerk"))  # widened back by the rollback, as the site held it
                self.fresh(built)
                rules = perm_rows(self.eng)
                self.adapter.fault("execute", step_seq=2)
                out = self.run_artifact(narrow, "idemp_c341_narrow_comp")
                self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
                self.assertEqual(perm_rows(self.eng), rules)

    def test_on_a_new_site_a_limited_role_that_hides_the_field_applies_and_undoes(self) -> None:
        for limit in LIMITS:
            with self.subTest(limit=limit):
                self.fresh([field_add(1), role_up(2, VIEWER_HIDES)], old=False)
                fwd = self.forward(role_up(1, scoped("mgr", limit, "secret")),
                                   full_step(2, "role.disable", "/roles/mgr", scoped("mgr", limit, "secret"), 14,
                                             impact="access"))
                self.assertEqual(self.blocked(fwd["steps"]), [])
                self.assert_applies_and_undoes(fwd, "idemp_c341_new_limited")
                self.fresh([field_add(1), role_up(2, VIEWER_HIDES)], old=False)
                rules = perm_rows(self.eng)
                self.adapter.fault("execute", step_seq=2)
                out = self.run_artifact(fwd, "idemp_c341_new_limited_comp")
                self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
                self.assertEqual(perm_rows(self.eng), rules)


class TestReadWidens(unittest.TestCase):
    def test_each_way_a_step_can_give_a_read(self) -> None:
        from change_engine.adapter.frappe_backend import read_widens

        cfg = {"entities": [{"id": "customer", "relations": [{"id": "l", "kind": "child_table", "target": "lines"}]},
                            {"id": "lines", "kind": "child"}, {"id": "item"}]}

        def grants(scope: str, *perms: tuple) -> dict:
            return {"id": "r", "scope": {"type": scope},
                    "permissions": [{"entity": e, "actions": list(a), "hiddenFields": list(h)} for e, a, h in perms]}

        cust = ("customer", ["read"], ["customer_name"])
        for before, after, widens in (
                (grants("branch", cust), grants("company", cust), True),
                (grants("own_records", cust), grants("company", cust), True),
                (grants("company", cust), grants("department", cust), False),
                (grants("company", cust), grants("company", ("customer", ["read"], [])), True),  # a hidden field dropped
                (grants("company", cust), grants("company", ("customer", ["read"], ["customer_name", "x"])), False),
                (grants("company", ("customer", ["create"], [])), grants("company", ("customer", ["read"], [])), True),
                (grants("company", cust), grants("company", cust, ("item", ["read"], [])), False),  # unrelated
                (grants("company", ("lines", ["create"], [])), grants("company", ("lines", ["read"], [])), True),
                (grants("company", cust, ("lines", ["read"], [])), grants("company", cust), True),  # a child grant gone
                (grants("company", cust, ("item", ["read"], [])), grants("company", cust), False),
                (None, grants("branch", cust), True)):
            with self.subTest(before=before, after=after):
                self.assertEqual(read_widens(before, after, cfg, {"lines"}), widens)


class TestFixRoundLows(_Site):
    def test_low_1_a_malformed_rule_is_a_refusal_never_a_retry(self) -> None:
        self.site()
        for bad in ([["owner"]], [{"id": "owner"}], "owner", ["owner", 3]):
            with self.subTest(value=bad):
                self.assertEqual(self.blocked([field_add(1, {**SECRET, "visibleToRoles": bad})]),
                                 [(1, "unsupported_value_type")])
                widget = {**entity("widget", ("note", "string")), "fields": [{**SECRET, "visibleToRoles": bad}]}
                self.assertEqual(self.blocked([ent_add(1, widget)]), [(1, "unsupported_value_type")])  # no reader

    def test_low_1_a_site_that_holds_one_is_not_stuck(self) -> None:
        self.site([field_add(1, {**SECRET, "visibleToRoles": [["owner"]]}), role_up(2, VIEWER_HIDES)], old=True)
        self.assertEqual(self.blocked([full_step(1, "location.upsert", "/locations/wh_b", WH_B, 3)]), [])
        self.assertEqual(self.blocked([role_up(1, VIEWER_HIDES)]), [])

    def test_fix_round_2_low_2_a_role_named_twice_is_a_list_of_ids(self) -> None:
        self.site()
        hidden = role_up(2, VIEWER_HIDES)
        self.assertEqual(self.blocked([field_add(1, {**SECRET, "visibleToRoles": ["owner", "owner"]}), hidden]), [])
        self.assertEqual(self.blocked([field_add(1, {**SECRET, "visibleToRoles": ["owner", "viewer", "viewer"]})]), [])

    def test_low_5_a_child_field_rule_is_refused_whatever_holds_it(self) -> None:
        self.site()
        lines = {**entity("lines", ("qty", "integer")), "kind": "child", "fields": [SECRET]}
        supplier = {**entity("supplier", ("memo", "string")), "relations": [child_lines("lines")]}
        self.assertIn((1, "unsupported_value_type"), self.blocked([ent_add(1, lines), ent_add(2, supplier)]))

    def test_low_6_preview_is_judged(self) -> None:
        self.site()
        art = artifact([field_add(1)], base=revision(self.revision), target=self.revision + 1)
        self.assertEqual(self.call("preview", {"artifact": art})["verdict"], "rejected")
        hidden = artifact([field_add(1), role_up(2, VIEWER_HIDES)], base=revision(self.revision), target=self.revision + 1)
        self.assertNotEqual(self.call("preview", {"artifact": hidden})["verdict"], "rejected")


LATER = {"id": "later", "type": "string", "labels": {"en": "later"}}
MGR_LATER = role("mgr", "customer", "later", scope="company")  # hides a field the type does not hold: grant withheld


def with_read(definition: dict, entity_id: str) -> dict:
    out = copy.deepcopy(definition)
    out["permissions"].append({"entity": entity_id, "actions": ["read"]})
    return out


class TestOrdersInOnePlan(_RoleSite):
    """Fix round 2 (M1 and Low 4 of the RULES 42 review on #1118): a role step is judged on what the plan will have made
    by then, not on the engine as it stands before the plan; and on its own definition, not on the role the plan ends
    with. Each order is run through preview, plan and apply on the engine; the README table names every order."""

    def assert_refused_in_one_plan(self, steps: list, blocked: list) -> None:
        art = artifact(steps, base=revision(self.revision), target=self.revision + 1)
        rules, held = perm_rows(self.eng), engine_view(self.eng)
        self.assertEqual(self.call("preview", {"artifact": art})["verdict"], "rejected")
        plan = self.call("plan", {"artifact": art})
        self.assertEqual([(s["seq"], s.get("reasonCode")) for s in plan["steps"] if s["disposition"] == "blocked"],
                         blocked, plan)
        out = self.run_artifact(art, "idemp_c343_refused")
        self.assertEqual((out["status"], out["error"]["details"].get("reasonCode")), ("rejected", blocked[0][1]), out)
        self.assertEqual((perm_rows(self.eng), engine_view(self.eng), self.site_state()), (rules, held, "ready"))

    def applies(self, steps: list, key: str) -> None:
        art = artifact(steps, base=revision(self.revision), target=self.revision + 1)
        self.assertEqual(self.run_artifact(art, key)["status"], "applied")
        self.revision += 1

    def test_a_hidden_field_added_earlier_in_the_same_plan_cannot_open_the_field(self) -> None:
        """The reader's sequence: on an older site a company role hides a field the type does not hold, so it reads
        nothing; one plan adds that field (as a field or as a reference) and writes the
        role again unchanged. Each step passes alone; together they would give the first read of `secret`."""
        built = [field_add(1), role_up(2, VIEWER_HIDES), role_up(3, MGR_LATER)]
        ref = {"id": "later", "target": "customer", "cardinality": "one", "kind": "reference", "labels": {"en": "l"}}
        rel = full_step(1, "relation.add", "/entities/customer/relations/later", ref, 5, impact="data_shape",
                        ddl="additive", parent="customer")
        for name, first in (("field", field_add(1, LATER)), ("reference", rel)):
            with self.subTest(added=name):
                self.setUp()
                with OLD_VISIBILITY:  # `customer` with a relation list, so a reference can be added to it
                    self.legacy_site([[ent_add(3, {**entity("customer", ("vat_number", "string")), "relations": []})],
                                      built], old_code=False)
                self.assertFalse(reads(self.eng, "bp-mgr"))
                self.assert_refused_in_one_plan([first, role_up(2, MGR_LATER)], [(2, "unsupported_value_type")])
                self.assertFalse(reads(self.eng, "bp-mgr"))
        with self.subTest(added="another spelling of the hidden field"):  # `later_` and `later`: one engine field
            self.fresh([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, role("mgr", "customer", "later_",
                                                                                scope="company"))])
            self.assertFalse(reads(self.eng, "bp-mgr"))
            self.assert_refused_in_one_plan([field_add(1, LATER), role_up(2, role("mgr", "customer", "later_",
                                                                                  scope="company"))],
                                            [(2, "unsupported_value_type")])
            self.assertFalse(reads(self.eng, "bp-mgr"))
        with self.subTest(added="by disable, add, restore"):
            self.fresh(built)
            self.assert_refused_in_one_plan([full_step(1, "role.disable", "/roles/mgr", MGR_LATER, 14, impact="access"),
                                             field_add(2, LATER), role_up(3, MGR_LATER)], [(3, "unsupported_value_type")])
            self.assertFalse(reads(self.eng, "bp-mgr"))
        with self.subTest(way_on="hide secret too"):
            self.fresh(built)
            self.applies([field_add(1, LATER), role_up(2, role("mgr", "customer", "later", "secret", scope="company"))],
                         "idemp_c343_way_on")
            self.assertFalse(reads(self.eng, "bp-mgr"))
            self.assertFalse(reads(self.eng, "bp-mgr", fieldname="custom_later"))  # hidden from it too

    def test_a_type_added_under_another_spelling_cannot_give_the_hidden_field_its_place(self) -> None:
        """`widget_` and `widget` are one engine type: the entity.add of `widget_` with a field `later` gives the place
        to the field a role hides on `widget`, so it is counted as added there (compared by the engine's names)."""
        widget = {**entity("widget", ("note", "string")), "fields": [SECRET]}
        mgr = role("mgr", "widget", "later", scope="company")
        self.fresh([ent_add(1, widget), role_up(2, role("viewer", "widget", "secret")), role_up(3, mgr)])
        self.assertFalse(reads(self.eng, "bp-mgr", doctype="Widget"))
        self.assertEqual(self.blocked([ent_add(1, entity("widget_", ("later", "string"))), role_up(2, mgr)]),
                         [(1, "definition_conflict"), (2, "definition_conflict")])  # N1 of #1118: refused at plan

    def test_a_malformed_hidden_field_is_never_a_retry(self) -> None:
        self.fresh([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, MGR_LATER)])
        bad = copy.deepcopy(MGR_LATER)
        bad["permissions"][0]["hiddenFields"] = [["later"], {"x": 1}, "later"]
        art = artifact([field_add(1, LATER), role_up(2, bad)], base=revision(self.revision), target=self.revision + 1)
        res = self.adapter.call("plan", bpl027.ctx(), {"artifact": art})
        self.assertTrue(res["ok"], res)  # never `engine_unavailable`
        out = self.run_artifact(art, "idemp_c343_malformed")
        self.assertIn(out["status"], ("applied", "rejected"), out)
        self.assertFalse(reads(self.eng, "bp-mgr"))  # whatever the answer, `secret` is not opened

    def test_drop_then_hide_in_one_plan_is_judged_step_by_step(self) -> None:
        """The first step alone writes the role without the hide; the second puts it back. Judged on its own definition,
        the first is refused, on a new site and on an older one where the role hid the field; where the role already read
        it (an older site's gap) nothing new is opened and the plan passes."""
        hides, plain = role("mgr", "customer", "secret", scope="company"), role("mgr", "customer", scope="company")
        for old in (False, True):
            with self.subTest(old=old):
                self.fresh([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, hides)], old=old)
                self.assertFalse(reads(self.eng, "bp-mgr"))
                self.assertEqual(self.blocked([role_up(1, hides), role_up(2, plain)]), [(2, "unsupported_value_type")])
                self.assert_refused_in_one_plan([role_up(1, plain), role_up(2, hides)], [(1, "unsupported_value_type")])
                self.assertFalse(reads(self.eng, "bp-mgr"))
        self.fresh([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, plain)])
        self.assertTrue(reads(self.eng, "bp-mgr"))
        self.assertEqual(self.blocked([role_up(1, plain), role_up(2, hides)]), [])
        self.assertEqual(self.blocked([role_up(1, hides), role_up(2, plain)]), [])  # back to the old gap, nothing new

    def test_a_role_that_drops_the_hide_with_the_field_quarantined_is_not_stuck(self) -> None:
        """How an owner deletes a ruled field: the hide goes with it. The field is gone from the end state."""
        self.fresh([field_add(1), role_up(2, VIEWER_HIDES)], old=False)
        quarantine = full_step(2, "field.quarantine", "/entities/customer/fields/secret", SECRET, 15,
                               impact="destructive", parent="customer")
        inverse = artifact([field_add(1), role_up(2, VIEWER_HIDES)], kind="inverse", base=revision(self.revision + 1),
                           target=self.revision)
        plan = self.plan([role_up(1, role("viewer", "customer")), quarantine], inverse=inverse)
        self.assertEqual([s for s in plan["steps"] if s["disposition"] == "blocked"], [], plan)

    def test_a_rule_set_later_on_a_field_is_refused(self) -> None:
        """`field.set_property /visibleToRoles` is not written by this backend: refused at plan, so it opens nothing."""
        self.fresh([field_add(1, {**SECRET, "visibleToRoles": []})], old=False)
        step = full_step(1, "field.set_property", "/entities/customer/fields/secret", {}, 6, parent="customer")
        step["params"] = {"property": "/visibleToRoles", "before": [], "after": ["owner"]}
        back = {**copy.deepcopy(step), "params": {"property": "/visibleToRoles", "before": ["owner"], "after": []}}
        plan = self.plan([step], inverse=artifact([back], kind="inverse", base=revision(self.revision + 1),
                                                  target=self.revision))
        self.assertEqual([(s["seq"], s.get("reasonCode")) for s in plan["steps"] if s["disposition"] == "blocked"],
                         [(1, "unsupported_value_type")])

    def test_a_new_type_and_a_read_on_it_in_one_plan_is_not_refused(self) -> None:
        """Low 4: the engine question no longer fails on a type an earlier step adds. Applied; a real reader's read of
        `secret` is unchanged, a withheld one still reads nothing, and the widget grant is written."""
        widget = entity("widget", ("note", "string"))
        for held, before in ((role("mgr", "customer", scope="company"), True), (MGR_LATER, False)):
            with self.subTest(reads_before=before):
                self.fresh([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, held)])
                self.assertEqual(reads(self.eng, "bp-mgr"), before)
                self.applies([ent_add(1, widget), role_up(2, with_read(held, "widget"))], "idemp_c343_widget")
                self.assertEqual(reads(self.eng, "bp-mgr"), before)
                self.assertIn(("bp-mgr", "Widget"), {(r[0], r[1]) for r in perm_rows(self.eng)})

    def test_another_roles_step_in_between_opens_nothing(self) -> None:
        hides = role("mgr", "customer", "secret", scope="company")  # a live grant that hides `secret`
        clerk = role("clerk", "customer", "secret", "vat_number", scope="company")
        for steps in ([role_up(1, clerk), role_up(2, hides)],
                      [full_step(1, "role.disable", "/roles/viewer", VIEWER_HIDES, 14, impact="access"),
                       role_up(2, with_read(hides, "item"))]):
            with self.subTest(first=steps[0]["kind"]):
                self.fresh([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, hides)])
                self.assertFalse(reads(self.eng, "bp-mgr"))
                self.applies(steps, "idemp_c343_first")
                self.assertFalse(reads(self.eng, "bp-mgr"))
        viewer = role("viewer", "customer", "secret", "vat_number")
        for steps in ([role_up(1, MGR_LATER), role_up(2, viewer)],
                      [role_up(1, with_read(MGR_LATER, "item")),
                       full_step(2, "role.disable", "/roles/viewer", VIEWER_HIDES, 14, impact="access")]):
            with self.subTest(steps=[s["kind"] for s in steps]):
                self.fresh([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, MGR_LATER)])
                self.applies(steps, "idemp_c343_between")
                self.assertFalse(reads(self.eng, "bp-mgr"))


class TestTheEngineQuestion(_Site):
    """Fix round 2, Lows 5 and 6: a role step that reaches the engine question (its gap is old, its definition gives
    nothing new) on an older site where the role reads nothing of `customer`."""

    def setUp(self) -> None:
        super().setUp()
        self.site([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, MGR_LATER)], old=True)
        self.art = artifact([role_up(1, MGR_LATER)], base=revision(self.revision), target=self.revision + 1)
        self.assertEqual(self.blocked([role_up(1, MGR_LATER)]), [])  # the control: nothing opens, it passes

    def test_low_5_an_error_in_the_question_is_retryable_never_allowed(self) -> None:
        from change_engine.adapter.frappe_backend import FrappeBackendError, FrappeRuntimeBackend

        token = self.call("plan", {"artifact": self.art})["planToken"]
        rules = perm_rows(self.eng)
        with mock.patch.object(FrappeRuntimeBackend, "_role_grants", side_effect=RuntimeError("engine fault")):
            for op in ("plan", "preview"):
                res = self.adapter.call(op, bpl027.ctx(), {"artifact": self.art})
                with self.subTest(op=op):
                    self.assertFalse(res["ok"], res)
                    self.assertEqual((res["error"]["code"], res["error"]["retryable"]), ("engine_unavailable", True))
            out = self.call("apply", {"idempotencyKey": "idemp_c343_fault", "artifact": self.art, "planToken": token,
                                      "approvals": bpl027_approvals()})
        self.assertEqual((out["status"], out["error"]["code"], out["site"]["state"]),
                         ("failed_clean", "engine_unavailable", "ready"), out)
        self.assertEqual(perm_rows(self.eng), rules)
        refusal = FrappeBackendError("subject_missing")  # an answer the write would meet as well: refused, fail closed
        with mock.patch.object(FrappeRuntimeBackend, "_role_grants", side_effect=refusal):
            self.assertEqual(self.blocked([role_up(1, MGR_LATER)]), [(1, "unsupported_value_type")])

    def test_low_6_a_backend_without_the_question_refuses(self) -> None:
        from change_engine.adapter.frappe_backend import FrappeRuntimeBackend

        with mock.patch.object(FrappeRuntimeBackend, "role_gives_first_read", None):
            self.assertEqual(self.blocked([role_up(1, MGR_LATER)]), [(1, "unsupported_value_type")])


def bpl027_approvals() -> dict:
    from change_engine.tests.test_bpl_033_nothing_ignored import APPROVALS
    return APPROVALS


# Fix round 1 (M2 of the RULES 42 review on #1118): every setting of the Blueprint schema a step can carry is written,
# refused, metadata, or named by `not_written_settings`; a new setting fails `test_every_schema_setting_is_classified`.
# Paths are schema paths with arrays left out ("/transitions/guards" is every transition's guards). Written (or refused at
# plan or readiness when not held), each read in the backend's code:
SCHEMA = json.loads((Path(__file__).resolve().parents[5] / "contracts" / "blueprint.schema.json").read_text())
DEFS = SCHEMA["$defs"]
_FIELD_WRITTEN = {"/id", "/type", "/labels", "/required", "/unique", "/readOnly", "/default", "/options/value", "/target",
                  "/precision", "/maxLength", "/visibleToRoles"}  # labels: the English one; visibleToRoles: by the roles
WRITTEN = {
    "field": _FIELD_WRITTEN,
    "relation": {"/id", "/target", "/cardinality", "/kind", "/required", "/onDelete", "/labels"},  # non-defaults refused
    "entity": {"/id", "/provenance", *("/fields" + p for p in _FIELD_WRITTEN)},
    "report": {"/id", "/entity", "/visibleToRoles", "/metrics/groupBy", "/provenance"},  # groupBy: the columns
    "location": {"/id", "/kind"},
    "role": {"/id", "/scope/type", "/permissions/entity", "/permissions/actions", "/permissions/hiddenFields",
             "/permissions/readOnlyFields", "/provenance"},  # actions: those `rule_flags` gives (the rest listed)
    "workflow": {"/id", "/entity", "/states/id", "/states/kind", "/transitions/id", "/transitions/from", "/transitions/to",
                 "/transitions/actionLabels", "/transitions/allowedRoles", "/provenance"},  # actionLabels: the English one;
    # the ids are identifiers (a transition's id names the action only when it has no English name)
    "option": {"/value"},
}
WRITTEN_SETTINGS = {("i18n", "/defaultLocale"), ("compliance", "/country")}
ELEMENT_OF = {"entity.add": "entity", "field.add": "field", "relation.add": "relation", "location.upsert": "location",
              "role.upsert": "role", "workflow.upsert": "workflow", "report.upsert": "report", "option.add": "option"}
POINTER_OF = {"entity.add": "/entities/customer", "field.add": "/entities/widget/fields/x",
              "relation.add": "/entities/customer/relations/x", "option.add": "/entities/widget/fields/x/options/x"}
BASE = {"location": {"kind": "warehouse"}, "report": {"entity": "customer"},
        "role": {"scope": {"type": "company"}, "permissions": [{"entity": "x", "actions": ["read"]}]}}
DESCEND = {"field", "relation", "scope"}  # element types held inside another; any other `$ref` is one setting


def _node(node: dict) -> dict:
    name = node.get("$ref", "").rsplit("/", 1)[-1]
    return DEFS[name] if name in DESCEND else node


def schema_paths(node: dict, prefix: str = "") -> list[str]:
    node = _node(node)
    if node.get("type") == "array" and isinstance(node.get("items"), dict):
        return schema_paths(node["items"], prefix)
    if isinstance(node.get("properties"), dict) and not node.get("$ref"):
        return [p for k, sub in node["properties"].items() for p in schema_paths(sub, f"{prefix}/{k}")] or [prefix]
    return [prefix]


def sample(node: dict):
    """A value of the setting that is not its default, so a setting listed only when set is listed."""
    name = node.get("$ref", "").rsplit("/", 1)[-1]
    if name and name not in DESCEND:
        return {"localizedText": {"en": "e", "ar": "a"}, "guard": {"field": "x", "op": "eq", "value": 1}}.get(name, "x")
    node = _node(node)
    if "enum" in node:
        return node["enum"][-1]
    kind = node.get("type")
    if kind == "array":
        return [sample(node["items"])] if isinstance(node.get("items"), dict) else ["x"]
    if kind == "boolean":
        return not node.get("default", False)
    if kind in ("integer", "number"):
        return 1
    if kind == "object":
        return {k: sample(v) for k, v in (node.get("properties") or {}).items()} or {"x": 1}
    return "x"


def holding(node: dict, segs: list[str], value):
    """`value` at `segs` inside a definition of `node`, every list holding one item and every object an id of "x"."""
    node = _node(node)
    if node.get("type") == "array":
        return [holding(node["items"], segs, value)]
    if not segs:
        return value
    out = {k: "x" for k in ("id", "entity") if k in (node.get("properties") or {})}
    out[segs[0]] = holding(node["properties"][segs[0]], segs[1:], value)
    return out


def element_def(element: str) -> dict:
    return DEFS["field"]["properties"]["options"]["items"] if element == "option" else DEFS[element]


def listed_paths(step: dict) -> set[str]:
    """Each note of `step` as a schema path: the element below the step's pointer, then the setting, ids of "x" left out."""
    out = set()
    for where, setting, _ in not_written_settings(step):
        rel = where[len(step["pointer"]):] if where.startswith(step["pointer"]) else where
        out.add("/" + "/".join(s for s in (rel + setting).split("/") if s and s != "x"))
    return out


def covered(path: str, listed: set[str]) -> bool:
    return any(n == path or path.startswith(n + "/") or n.startswith(path + "/") for n in listed)


class TestTheOneList(unittest.TestCase):
    def test_every_schema_setting_is_classified(self) -> None:
        """Walks the Blueprint schema from its root: a section no step kind may point at carries nothing a plan answers;
        each step kind of a section is a no-write kind (listed whole), an element kind (every setting written or
        listed), a property kind (written, held only, refused or listed), or a removal or reorder (no setting)."""
        from change_engine.adapter.engine import ALLOWED_POINTER_ROOTS, KIND_ROOTS, SETTINGS
        from change_engine.adapter.frappe_backend import (
            ENGINE_NO_WRITE_KINDS, HELD_ONLY_PROPERTIES, WRITTEN_PROPERTIES, engine_accepts_step_kind,
            unbuilt_definition_reason)

        for element, written in WRITTEN.items():  # no stale entry: each written path is a setting of the schema
            self.assertEqual(written - set(schema_paths(element_def(element))), set(), element)
        skipped = {root for root in SCHEMA["properties"] if root not in ALLOWED_POINTER_ROOTS}
        # no step kind may point there (SEC-022), so no plan answers them; a new section must be classified here
        self.assertEqual(skipped, {"$schema", "meta", "integrations", "branding", "assistants", "modules"})
        for root in SCHEMA["properties"]:
            if root in skipped:
                continue
            if root in SETTINGS:
                for path in schema_paths(DEFS[root]):
                    step = {"kind": "settings.set", "pointer": f"/{root}", "params": {"property": path, "after": 1}}
                    with self.subTest(root=root, setting=path):
                        self.assertEqual(not not_written_settings(step), (root, path) in WRITTEN_SETTINGS)
                continue
            for kind in sorted(k for k, roots in KIND_ROOTS.items() if roots == {root}):
                if not engine_accepts_step_kind(kind, production=False):
                    continue
                pointer = POINTER_OF.get(kind, f"/{root}/x")
                if kind in ENGINE_NO_WRITE_KINDS:
                    step = {"kind": kind, "pointer": pointer, "params": {"definition": {"id": "x"}}}
                    with self.subTest(kind=kind):
                        self.assertIn("nothing_written", [c for _, _, c in not_written_settings(step)])
                elif kind in ELEMENT_OF:
                    element = ELEMENT_OF[kind]
                    for path in schema_paths(element_def(element)):
                        segs = path.strip("/").split("/")
                        leaf = element_def(element)
                        for seg in segs:
                            leaf = _node(leaf)
                            leaf = (leaf.get("items") if leaf.get("type") == "array" else leaf)
                            leaf = _node(leaf)["properties"][seg]
                        defn = holding(element_def(element), segs, sample(leaf))
                        for k, v in BASE.get(element, {}).items():
                            defn.setdefault(k, v)
                        if element == "role" and segs[0] == "scope" and segs[1:] != ["type"]:
                            defn["scope"]["type"] = "company"  # fix round 2, Low 1: not covered by the withheld note
                        step = {"kind": kind, "pointer": pointer, "params": {"definition": defn}}
                        with self.subTest(kind=kind, setting=path):
                            self.assertTrue(path in WRITTEN[element] or covered(path, listed_paths(step)),
                                            (path, listed_paths(step)))
                elif kind in WRITTEN_PROPERTIES:
                    element = kind.split(".")[0]
                    for prop in DEFS[element]["properties"]:
                        value = sample(DEFS[element]["properties"][prop])
                        step = {"kind": kind, "pointer": f"/entities/customer/{element}s/x",
                                "params": {"property": f"/{prop}", "before": value, "after": value}}
                        with self.subTest(kind=kind, setting=prop):
                            self.assertTrue(f"/{prop}" in WRITTEN_PROPERTIES[kind] or f"/{prop}" in HELD_ONLY_PROPERTIES
                                            or unbuilt_definition_reason(step) or not_written_settings(step), prop)
                else:
                    with self.subTest(kind=kind):
                        self.assertTrue(kind.endswith((".quarantine", ".disable", ".reorder")), kind)

    def test_workflow_and_role_settings_not_written_are_named(self) -> None:
        """M2: a guard, an approval, people to notify, a step kind and an editing lock on a workflow; a role's name,
        function, home view, admin mark, chat restriction, the right to approve, and the rights a masked grant drops."""
        wf = {"id": "wf", "entity": "customer", "labels": {"en": "w", "ar": "w"},
              "states": [{"id": "a", "labels": {"en": "a"}, "kind": "initial", "locksEditing": True},
                         {"id": "b", "labels": {"en": "b"}, "kind": "final"}],
              "transitions": [{"id": "go", "from": "a", "to": "b", "actionLabels": {"en": "Go", "ar": "g"},
                               "allowedRoles": ["viewer"], "guards": [{"field": "vat_number", "op": "eq", "value": 1}],
                               "approval": "big", "notify": ["viewer"], "kind": "approve"}]}
        step = {"kind": "workflow.upsert", "pointer": "/workflows/wf", "params": {"definition": wf}}
        got = {(w, s, c) for w, s, c in not_written_settings(step)}
        for want in (("/workflows/wf/transitions/go", "/guards", "workflow_guards"),
                     ("/workflows/wf/transitions/go", "/approval", "workflow_approval"),
                     ("/workflows/wf/transitions/go", "/notify", "workflow_notify"),
                     ("/workflows/wf/transitions/go", "/kind", "workflow_step_kind"),
                     ("/workflows/wf/transitions/go", "/actionLabels/ar", "arabic_label"),
                     ("/workflows/wf/states/a", "/locksEditing", "workflow_locks_editing"),
                     ("/workflows/wf", "/labels", "workflow_names")):
            self.assertIn(want, got)
        self.assertNotIn("/workflows/wf/states/b", {w for w, s, _ in got if s == "/locksEditing"})
        clerk = {**role("clerk", "customer", "vat_number", scope="company"), "function": "sales",
                 "homeView": {"layout": "task_list"}, "isAdmin": True, "canUseChatActions": False}
        clerk["permissions"][0]["actions"] = ["read", "create", "update", "approve", "export"]
        notes = {(s, c) for _, s, c in not_written_settings({"kind": "role.upsert", "pointer": "/roles/clerk",
                                                             "params": {"definition": clerk}})}
        for want in (("/labels", "role_details"), ("/function", "role_details"), ("/homeView", "role_details"),
                     ("/isAdmin", "role_details"), ("/canUseChatActions", "role_details"),
                     ("/permissions/customer/actions/approve", "role_action_not_given"),
                     ("/permissions/customer/actions/create", "role_action_not_given"),
                     ("/permissions/customer/actions/update", "role_action_not_given")):
            self.assertIn(want, notes)
        # ERP-008 S2 (ADR-0039 items 23 and 24): export is not given on a masked grant, so the plan names it
        self.assertIn(("/permissions/customer/actions/export", "role_action_not_given"), notes)
        plain = {**clerk, "isAdmin": False, "canUseChatActions": True}
        self.assertFalse({s for _, s, _ in not_written_settings({"kind": "role.upsert", "pointer": "/roles/clerk",
                                                                 "params": {"definition": plain}})}
                         & {"/isAdmin", "/canUseChatActions"})
        for text in NOT_WRITTEN_SETTINGS.values():
            self.assertFalse("frappe" in text.lower() or "erpnext" in text.lower(), text)
        self.assertIn("does not check", NOT_WRITTEN_SETTINGS["workflow_guards"])
        self.assertIn("does not ask", NOT_WRITTEN_SETTINGS["workflow_approval"])

    def test_malformed_items_never_crash_the_list(self) -> None:
        for defn in ({"id": "r", "scope": "company", "permissions": ["read", {"entity": ["x"], "actions": "read"}]},
                     {"id": "w", "states": ["a", {"id": 1}], "transitions": [None, {"guards": 1}]}):
            kind = "role.upsert" if defn["id"] == "r" else "workflow.upsert"
            not_written_settings({"kind": kind, "pointer": "/x/y", "params": {"definition": defn}})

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
        values = role("clerk", "item", scope="company")
        values["scope"]["values"] = ["wh_a"]  # fix round 2, Low 1: a company role reads no places
        self.assertIn(("/roles/clerk", "/scope/values", "role_scope_values"), not_written_settings(
            {"kind": "role.upsert", "pointer": "/roles/clerk", "params": {"definition": values}}))
        for scope, codes in (("branch", ["role_scope_withheld"]), ("company", [])):
            step = {"kind": "role.upsert", "pointer": "/roles/clerk", "params": {"definition": role("clerk", "item", scope=scope)}}
            self.assertEqual([c for _, _, c in not_written_settings(step) if c != "role_details"], codes)
        for filters, codes in (([{"field": "vat_number", "type": "text"}], ["report_filters"]), ([], [])):
            step = {"kind": "report.upsert", "pointer": "/reports/r",
                    "params": {"definition": {"id": "r", "entity": "customer", "filters": filters}}}
            self.assertEqual([c for _, _, c in not_written_settings(step)], codes)
        self.assertIn("filters", NOT_WRITTEN_SETTINGS["report_filters"])


class TestReportFilters(_Site):
    """Q-961 option 1 (both founders 2026-12-24): a report filter nothing enforces is refused (`_refuse_unenforced`)."""

    FILTER = [{"field": "vat_number", "op": "eq", "value": "x"}]

    def rep(self, seq: int, **extra) -> dict:
        from change_engine.tests.test_bpl_033_nothing_ignored import CUSTOMER_REPORT
        return full_step(seq, "report.upsert", "/reports/customer_list", {**CUSTOMER_REPORT, **extra}, 10)

    def test_a_report_with_filters_is_refused_with_nothing_written(self) -> None:
        self.site()
        art = artifact([self.rep(1, filters=self.FILTER)], base=revision(self.revision), target=self.revision + 1)
        self.assertEqual(self.call("preview", {"artifact": art})["verdict"], "rejected")
        self.assert_refused_at_plan(art)
        with mock.patch("change_engine.adapter.engine.ChangeEngineAdapter._refuse_unenforced", lambda *_a: None):
            self.assertEqual(self.blocked([self.rep(1, filters=self.FILTER)]), [], "red without the refusal")

    def test_no_filters_or_an_empty_list_plans(self) -> None:
        self.site()
        self.assertEqual(self.blocked([self.rep(1)]), [])
        self.assertEqual(self.blocked([self.rep(1, filters=[])]), [])

    def test_a_site_that_already_holds_the_filter_is_not_stuck(self) -> None:
        with mock.patch("change_engine.adapter.engine.ChangeEngineAdapter._refuse_unenforced", lambda *_a: None):
            self.site([self.rep(3, filters=self.FILTER)])  # built before this rule
        self.assertEqual(self.blocked([self.rep(1, filters=self.FILTER, labels={"en": "new", "ar": "new"})]), [])
        other = [{"field": "vat_number", "op": "eq", "value": "y"}]
        self.assertEqual(self.blocked([self.rep(1, filters=other)]), [(1, "unsupported_value_type")])
        self.assertEqual(self.blocked([full_step(1, "location.upsert", "/locations/wh_b", WH_B, 3)]), [])

    def test_the_same_filters_with_anything_else_changed_but_the_labels_are_refused(self) -> None:
        """M2 of the first read of #1222: only a definition equal to the held one but for its labels is let through;
        more readers, other columns or another entity with the same filters open more than the site held."""
        from change_engine.tests.test_bpl_033_nothing_ignored import CUSTOMER_REPORT
        with mock.patch("change_engine.adapter.engine.ChangeEngineAdapter._refuse_unenforced", lambda *_a: None):
            self.site([self.rep(3, filters=self.FILTER)])  # built before this rule
        readers = [*(CUSTOMER_REPORT.get("visibleToRoles") or []), "boss"]
        for extra in ({"visibleToRoles": readers}, {"metrics": [*(CUSTOMER_REPORT.get("metrics") or []), "credit_limit"]},
                      {"entity": "item"}):
            with self.subTest(extra=extra):
                self.assertEqual(self.blocked([self.rep(1, filters=self.FILTER, **extra)]), [(1, "unsupported_value_type")])
        self.assertEqual(self.blocked([self.rep(1, filters=self.FILTER, labels={"en": "n", "ar": "n"})]), [],
                         "a change of its labels only still plans")


if __name__ == "__main__":
    unittest.main()
