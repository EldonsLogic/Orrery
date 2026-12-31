"""BPL-033, fix round 1 of #1171 (review 6552261300): the inverse check of held point 2, after the read (security, Tier 3).

M1 (a): the engine keeps one active workflow per type (`_deploy_workflow` switches off the one active there before), the
   record keeps every workflow by id; an inverse or a plan that leaves a type with no workflow, or with another one, or
   two live on one type, is refused at plan. (b): a workflow is judged on what the engine writes of it (`_flow_view`).
M2: the check runs element by element; the full walk on whole copies of the record is kept here (`full_walk`) and the
   two are compared on seeded random plans, honest and hostile; the copies and judgements are counted.
L1: a list where a name belongs is refused at plan, `definition_conflict`, never a retryable error.
L2: `secret` beside `custom_secret` stays refused: the engine stores them in two columns, but reads a hide by its raw id.
L3: each guard that stayed green when turned off alone is pinned (review 6552261300 and M1 of Eldon's review).
Eldon's review of #1171: H1, a restore takes the definition held aside (contract 5.6 restore rule); H2, an empty or missing inverse is judged; L2, a locking state removed counts as wider.
Offline, on the simulated engine; synthetic data.
"""
from __future__ import annotations

import copy
import random
import unittest
from unittest import mock

from change_engine.adapter.engine import ChangeEngineAdapter, _MISSING, _flow_view
from change_engine.adapter.frappe_backend import FrappeRuntimeBackend
from change_engine.adapter.mapping import _sanitize_custom_fieldname, engine_role_name, engine_state_name
from change_engine.adapter.storage import SiteRecord
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    entity, role, setUpModule, tearDownModule)
from change_engine.tests.test_bpl_033_held_points import CONFLICT, LOC, LOC_OFF, VIEWER, _Built, widened
from change_engine.tests.test_bpl_033_nothing_ignored import APPROVALS, CUSTOMER_REPORT, FLOW, artifact, full_step, revision
from change_engine.tests.test_bpl_033_slice4_clean_refusal import report_upsert
from change_engine.tests.test_bpl_033_unenforced_settings import field_add, perm_rows, role_up

ADDS = (".add", ".upsert", ".enable")


def up(seq: int, defn: dict) -> dict:
    return full_step(seq, "workflow.upsert", f"/workflows/{defn['id']}", defn, 8)


def off(seq: int, defn: dict) -> dict:
    return full_step(seq, "workflow.disable", f"/workflows/{defn['id']}", defn, 13)


LOOSE = {**FLOW, "id": "loose_flow", "transitions": [{**FLOW["transitions"][0], "allowedRoles": ["viewer", "mgr"]}]}
NARROW = {**FLOW, "id": "other_flow"}  # the same moves as `customer_flow`, by another id


def full_walk(adapter: ChangeEngineAdapter, site: SiteRecord, fwd_steps: list, inverse: dict | None) -> int | None:
    """The judgement of held point 2 walked on whole copies of the record, as before fix round 1 (with the rules of fix
    round 1: the engine's active workflow per type, a step that cannot be read refused, a forward that cannot run on a
    copy refused; a restore with another definition than the one held aside refused; an empty or missing inverse
    judged).
    `_inverse_widens` must give the same index on every plan it does not refuse for its shape."""
    a = adapter
    if not all(a._step_readable(s) for s in [*fwd_steps, *(inverse or {"steps": []})["steps"]]):
        return 0
    states, trial = [], copy.deepcopy(site)
    try:
        for step in fwd_steps:
            a._sim(trial, step)
            states.append(copy.deepcopy(trial))
    except Exception:  # noqa: BLE001
        return 0
    end = states[-1] if states else copy.deepcopy(site)
    stop = copy.deepcopy(end)
    for step in inverse["steps"] if inverse is not None else ():
        try:
            a._sim(stop, step)
        except Exception:  # noqa: BLE001
            break
        if a._wider(site, stop) & a._wider(end, stop):
            return 0
    else:
        if inverse is not None and a._ends_wider(site, end, stop):
            return 0
    for last, state in enumerate(states):
        at_stop, used = copy.deepcopy(state), set()
        for index in range(last, -1, -1):
            try:
                undo = a._undo_for({"step": fwd_steps[index], "before": _MISSING}, inverse, used)
            except RuntimeError:
                if a._stops_wider(site, at_stop, state):
                    return index
                break
            held = state.retained.get(undo["pointer"]) if undo["kind"].endswith(ADDS) else None
            if held is not None:
                undo = {**undo, "params": {**undo["params"], "definition": copy.deepcopy(held["definition"])}}
            try:
                a._sim(state, undo)
            except Exception:  # noqa: BLE001
                if undo["kind"].endswith((*ADDS, ".set_property")):
                    return index
                if a._stops_wider(site, at_stop, state):
                    return index
                break
            if a._wider(site, state) & a._wider(at_stop, state):
                return index
        else:
            if a._ends_wider(site, at_stop, state):
                return last
    return None


class _Flows(_Built):
    def blocked_with(self, steps: list, inverse: list) -> list:
        inv = artifact(inverse, kind="inverse", base=revision(self.revision + 1), target=self.revision)
        return [(s["seq"], s.get("reasonCode")) for s in self.plan(steps, inverse=inv)["steps"] if s["disposition"] == "blocked"]

    def flows(self) -> dict:
        return {k: (v.get("document_type"), v.get("is_active"))
                for k, v in self.eng.current_site_db().rows.get("tabWorkflow", {}).items()}

    def site_record(self) -> SiteRecord:
        return self.adapter.store.get_site(bpl027.TENANT)


class TestM1aOneActiveWorkflowPerType(_Flows):
    """`customer_flow` (moves by `viewer`) is the workflow of `customer`."""

    def setUp(self) -> None:
        super().setUp()
        self.applies([up(1, FLOW)], "idemp_c388_fix1_flow_key", [off(1, FLOW)])

    def test_an_inverse_that_adds_a_second_workflow_does_not_plan(self) -> None:
        """The reviewer's case (a): applied and rolled back, the engine kept `loose_flow` and switched `customer_flow`
        off. Refused whatever the second one allows: the guard on the type is replaced."""
        for flow in (LOOSE, NARROW):
            with self.subTest(flow=flow["id"]):
                self.assertEqual(self.blocked_with([LOC], [LOC_OFF, up(2, flow)]), CONFLICT)

    def test_a_second_workflow_and_its_plain_undo_do_not_plan(self) -> None:
        """Both rules on their own: the plan's end holds two on one type, and the undo of the new one leaves the type
        with none on the engine (its deploy switched `customer_flow` off; a disable switches nothing on)."""
        self.assertEqual(self.blocked_with([up(1, LOOSE)], [off(1, LOOSE)]), CONFLICT)
        with mock.patch.object(ChangeEngineAdapter, "_refuse_flow_pairs", lambda *_a: None):  # card 52: the undo
            # alone writes `customer_flow` back as it switches `loose_flow` off (`_flow_fallback`), so it plans
            self.assertEqual(self.blocked_with([up(1, LOOSE)], [off(1, LOOSE)]), [], "the undo alone")
        with mock.patch.object(ChangeEngineAdapter, "_refuse_loose_inverse", lambda *_a: None):
            self.assertEqual(self.blocked_with([up(1, LOOSE)], [off(1, LOOSE)]), CONFLICT, "the pair alone")

    def test_a_workflow_moved_or_switched_off_by_the_inverse_does_not_plan(self) -> None:
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF, up(2, {**FLOW, "entity": "item"})]), CONFLICT)
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF, off(2, FLOW)]), CONFLICT)

    def test_a_replacement_in_one_plan_plans_and_the_engine_stays_guarded(self) -> None:
        """Forward `loose_flow` in, `customer_flow` out. Before fix round 1 a stop after the first step undid it with
        `loose_flow`'s disable and left no workflow active on `customer`; since card 52 that undo writes `customer_flow`
        back in the same commit, so the swap plans and the stop ends guarded (test_bpl_033_rule_swap.py)."""
        swap, back = [up(1, LOOSE), off(2, FLOW)], [up(1, FLOW), off(2, LOOSE)]
        self.assertEqual(self.blocked_with(swap, back), [])
        self.assertEqual(self.blocked_with([off(1, FLOW), up(2, LOOSE)], [off(1, LOOSE), up(2, FLOW)]), CONFLICT,
                         "the other order: its undo has a moment with none")
        self.adapter.fault("execute", step_seq=2)
        art = artifact(swap, base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact(back, kind="inverse", base=revision(self.revision + 1), target=self.revision))
        out = self.run_artifact(art, "idemp_c388_fix1_swap_key")
        self.assertEqual((out["status"], self.flows()["customer_flow"]), ("compensated", ("Customer", 1)), out)

    def test_a_replacement_in_two_plans_still_plans(self) -> None:
        self.assertEqual(self.blocked_with([off(1, FLOW)], [up(1, FLOW)]), [])
        self.applies([off(1, FLOW)], "idemp_c388_fix1_flow_off_key", [up(1, FLOW)])
        self.assertEqual(self.blocked_with([up(1, LOOSE)], [off(1, LOOSE)]), [])

    def test_an_update_in_place_still_plans(self) -> None:
        self.assertEqual(self.blocked_with([up(1, LOOSE | {"id": "customer_flow"})], [up(1, FLOW)]), [])

    def test_a_site_that_holds_two_on_one_type_is_not_stuck(self) -> None:
        with mock.patch.object(ChangeEngineAdapter, "_refuse_flow_pairs", lambda *_a: None), \
                mock.patch.object(ChangeEngineAdapter, "_refuse_loose_inverse", lambda *_a: None):
            self.applies([up(1, NARROW)], "idemp_c388_fix1_pair_key")
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF]), [])
        self.assertEqual(self.blocked_with([up(1, LOOSE | {"id": "customer_flow"})], [up(1, FLOW)]), [])
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF, off(2, NARROW)]), CONFLICT, "either may be the active one")


class TestM1aTwoInOnePlan(_Flows):
    def test_two_workflows_on_one_type_in_one_plan_do_not_plan(self) -> None:
        both = [up(1, FLOW), up(2, NARROW)]
        self.assertEqual(self.blocked_with(both, [off(1, NARROW), off(2, FLOW)]),
                         [(1, "definition_conflict"), (2, "definition_conflict")])
        self.assertEqual(self.blocked_with([up(1, FLOW)], [off(1, FLOW)]), [], "the first workflow of a type")


FLOW2 = {"id": "order_flow", "entity": "customer", "labels": FLOW["labels"],
         "states": [{"id": "draft", "kind": "initial"}, {"id": "review", "kind": "normal"},
                    {"id": "done", "kind": "final"}, {"id": "rejected", "kind": "final"}],
         "transitions": [{"id": "submit", "from": "draft", "to": "review", "allowedRoles": ["mgr", "viewer"]},
                         {"id": "approve", "from": "review", "to": "done", "allowedRoles": ["mgr"]},
                         {"id": "reject", "from": "review", "to": "rejected", "allowedRoles": ["mgr"]}]}


def variant(**change) -> dict:
    out = copy.deepcopy(FLOW2)
    for sid, kind in change.pop("kinds", {}).items():
        next(s for s in out["states"] if s["id"] == sid)["kind"] = kind
    if "roles" in change:
        out["transitions"][0]["allowedRoles"] = change.pop("roles")
    if "moves" in change:
        keep = change.pop("moves")
        out["transitions"] = [t for t in out["transitions"] if t["id"] in keep]
    if "states" in change:
        keep = change.pop("states")
        out["states"] = [s for s in out["states"] if s["id"] in keep]
        out["transitions"] = [t for t in out["transitions"] if t["from"] in keep and t["to"] in keep]
    out["states"] += change.pop("extra", [])
    assert not change, change
    return out


class TestM1bWhatTheEngineWritesOfAWorkflow(_Flows):
    def setUp(self) -> None:
        super().setUp()
        self.applies([up(1, FLOW2)], "idemp_c388_fix1_flow2_key", [off(1, FLOW2)])

    def test_a_state_made_editable_or_an_editor_changed_does_not_plan(self) -> None:
        """The reviewer's case (b) and its class: what decides who may edit, submit or cancel a document."""
        for name, flow in (("final to normal: done documents are drafts again", variant(kinds={"done": "normal"})),
                           ("the first role of the first move edits the state", variant(roles=["viewer", "mgr"])),
                           ("a narrower role list that hands editing on", variant(roles=["viewer"])),
                           ("another first state", variant(kinds={"draft": "normal", "review": "initial"})),
                           ("a state gone", variant(states={"draft", "review", "done"}))):
            with self.subTest(name):
                self.assertEqual(self.blocked_with([LOC], [LOC_OFF, up(2, flow)]), CONFLICT)

    def test_a_narrower_workflow_still_plans(self) -> None:
        for name, flow in (("a move taken away: the state is edited by the System Manager only", variant(
                                moves={"approve", "reject"})),
                           ("a state nobody reaches", variant(extra=[{"id": "parked", "kind": "normal"}])),
                           ("the same", variant())):
            with self.subTest(name):
                self.assertEqual(self.blocked_with([LOC], [LOC_OFF, up(2, flow)]), [])

    def test_the_view_is_what_the_simulated_engine_writes(self) -> None:
        """`_flow_view` is a copy of `_deploy_workflow`'s rules: compared here with the Workflow row the backend wrote."""
        cases = [FLOW2, variant(kinds={"draft": "normal"}), variant(roles=["viewer", "mgr"]), variant(roles=["viewer"]),
                 {**FLOW2, "transitions": [*FLOW2["transitions"],
                                           {"id": "drop", "from": "draft", "to": "rejected", "allowedRoles": ["viewer"]}]},
                 {**FLOW2, "states": [*FLOW2["states"][:3], {"id": "rejected", "kind": "final"}],
                  "transitions": [*FLOW2["transitions"][:2], {"id": "close", "from": "done", "to": "rejected",
                                                            "allowedRoles": ["mgr"]}]}]
        prev = FLOW2
        for n, flow in enumerate(cases):
            with self.subTest(n=n):
                self.applies([up(1, flow)], f"idemp_c388_fix1_view_{n}_key", [up(1, prev)])
                prev = flow
                row = self.eng.current_site_db().rows["tabWorkflow"]["order_flow"]
                first, states = _flow_view(flow)
                self.assertEqual(row["states"][0]["state"], engine_state_name(first))
                written = {s["state"]: (s["doc_status"], s["allow_edit"]) for s in row["states"]}
                self.assertEqual(written, {engine_state_name(sid): (status, "System Manager" if editor is None
                                                                    else engine_role_name(editor))
                                           for sid, (status, editor) in states.items()})


class TestL1AListWhereANameBelongs(_Flows):
    def setUp(self) -> None:
        super().setUp()
        self.applies([up(1, FLOW)], "idemp_c388_fix1_l1_flow_key", [off(1, FLOW)])

    def test_it_is_refused_at_plan_never_retryable(self) -> None:
        """The reviewer's case: before, plan and preview answered `engine_unavailable`, retryable."""
        grant = widened()
        for name, bad in (("a grant's entity", {**grant, "permissions": [{**grant["permissions"][0], "entity": ["customer"]}]}),
                          ("a list inside hiddenFields", {**grant, "permissions": [{**grant["permissions"][0],
                                                                                    "hiddenFields": [["secret"]]}]}),
                          ("a scope type", {**grant, "scope": {"type": ["company"]}})):
            with self.subTest(name):
                self.assertEqual(self.blocked_with([LOC], [LOC_OFF, role_up(2, bad)]), CONFLICT)
        flow = {**FLOW, "transitions": [{**FLOW["transitions"][0], "id": ["finish"]}]}
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF, up(2, flow)]), CONFLICT, "a move's id")
        rep = report_upsert(2, {**CUSTOMER_REPORT, "metrics": 7})
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF, rep]), CONFLICT, "a report's columns")

    def test_a_step_the_check_cannot_read_or_place_is_refused(self) -> None:
        site = self.site_record()
        inverse = {"steps": [{**LOC_OFF, "params": []}]}
        self.assertEqual(self.adapter._inverse_widens(site, [LOC], inverse), 0)
        misplaced = {**role_up(1, widened()), "pointer": "/locations/viewer"}
        self.assertEqual(self.adapter._inverse_widens(site, [LOC], {"steps": [misplaced]}), 0)
        setting = full_step(1, "settings.set", "/roles", {}, 1)
        self.assertEqual(self.adapter._inverse_widens(site, [LOC], {"steps": [setting]}), 0)


class TestL2SecretAndCustomSecret(_Built):
    def test_two_columns_on_the_engine_but_one_field_for_a_hide(self) -> None:
        """`custom_secret` is stored in `custom_custom_secret`, `secret` in `custom_secret`: two columns. But a hide or a
        read of `custom_secret` is looked up by its raw id first (`_hidden_fields`: the raw id as a field of the type),
        which is `secret`'s column: a rule on one would be laid out on the other's column. So the pair stays refused."""
        self.assertNotEqual(_sanitize_custom_fieldname("secret"), _sanitize_custom_fieldname("custom_secret"))
        meta = self.eng.get_meta("Customer")
        names = {d.fieldname for d in meta.fields}
        self.assertIn(_sanitize_custom_fieldname("secret"), names)
        level = int(getattr(meta.get_field("custom_secret"), "permlevel", 0) or 0)
        for moved in (level, 0):  # where `secret`'s column sits decides the hide of the other id
            with mock.patch.object(meta.get_field("custom_secret"), "permlevel", moved):
                self.assertEqual(FrappeRuntimeBackend._hidden_fields(meta, names, "customer", ["custom_secret"]) is None,
                                 moved < 1, moved)
        twin = {"id": "custom_secret", "type": "string", "labels": {"en": "c"}}
        self.assertEqual(self.blocked([field_add(1, twin)]), CONFLICT)


class TestM2TheCheckElementByElement(_Flows):
    """The element-by-element count gives the full walk's index on random plans, and grows with the steps."""

    POOL_SEED = 1171

    def pool(self) -> list:
        loose_item = {**FLOW, "id": "item_flow", "entity": "item"}
        gadget = {**entity("gadget", ("memo", "string")), "relations": []}
        extra = {"id": "extra", "type": "string", "labels": {"en": "extra"}}
        rule = lambda after: full_step(1, "field.set_property", "/entities/customer/fields/secret",  # noqa: E731
                                       {}, 6, parent="customer") | {
            "params": {"property": "/visibleToRoles", "before": ["owner"], **({"after": after} if after else {})}}
        dup = widened()
        dup["permissions"] = [*dup["permissions"], {"entity": "customer", "actions": ["read", "delete"]}]
        steps = [
            LOC, LOC_OFF, full_step(1, "location.upsert", "/locations/wh_a", {"id": "wh_a", "kind": "warehouse"}, 3),
            role_up(1, widened()), role_up(1, widened(scope="company")), role_up(1, widened(hidden=())),
            role_up(1, widened(hidden=("secret", "note"))), role_up(1, dup), role_up(1, role("clerk", "customer", "secret")),
            {**full_step(1, "role.disable", "/roles/viewer", widened(), 14), "impact": "access"},
            {**full_step(1, "role.disable", "/roles/clerk", role("clerk", "customer"), 14), "impact": "access"},
            role_up(1, role("mgr", "customer", "secret", "extra", scope="company")),
            field_add(1, extra), field_add(1), full_step(1, "field.quarantine", "/entities/customer/fields/extra", extra, 15,
                                                         impact="destructive", parent="customer"),
            full_step(1, "field.quarantine", "/entities/customer/fields/secret", {"id": "secret"}, 15, parent="customer"),
            rule(["owner", "viewer"]), rule(None), rule(["owner"]),
            up(1, FLOW), up(1, LOOSE), up(1, NARROW), up(1, loose_item), up(1, variant(kinds={"done": "normal"})),
            off(1, FLOW), off(1, LOOSE), off(1, NARROW), off(1, loose_item),
            report_upsert(1, CUSTOMER_REPORT), report_upsert(1, {**CUSTOMER_REPORT, "visibleToRoles": []}),
            full_step(1, "report.disable", "/reports/customer_list", CUSTOMER_REPORT, 11),
            full_step(1, "entity.add", "/entities/gadget", gadget, 4), field_add(1, {"id": "memo_", "type": "string"}, "gadget"),
            full_step(1, "entity.quarantine", "/entities/gadget", gadget, 16),
            full_step(1, "settings.set", "/company", {}, 1) | {"params": {"property": "/name", "after": "x"}},
        ]
        return steps

    def sites(self) -> list:
        base = copy.deepcopy(self.site_record())
        flowed = copy.deepcopy(base)
        flowed.config["workflows"] = [copy.deepcopy(FLOW)]
        twice = copy.deepcopy(flowed)
        twice.config["workflows"].append(copy.deepcopy(NARROW))
        selfwide = copy.deepcopy(base)
        selfwide.config["roles"][0]["permissions"].append({"entity": "customer", "actions": ["read", "delete"]})
        aside = copy.deepcopy(base)
        aside.retained["/entities/customer/fields/extra"] = {
            "state": "quarantined", "definition": {"id": "extra", "type": "string", "labels": {"en": "extra"}}, "index": 3}
        return [base, flowed, twice, selfwide, aside]

    def test_it_gives_the_full_walks_index_on_random_plans(self) -> None:
        rng, pool, sites = random.Random(self.POOL_SEED), self.pool(), self.sites()
        seen = {"refused": 0, "passed": 0}
        for case in range(600):
            site = rng.choice(sites)
            fwd = [copy.deepcopy(rng.choice(pool)) for _ in range(rng.randint(1, 5))]
            if rng.random() < 0.4:  # honest: each forward step's own undo, in reverse
                inv = [self._undo(s) for s in reversed(fwd)]
                if rng.random() < 0.3:
                    del inv[rng.randrange(len(inv))]  # a missing undo
            else:
                inv = [copy.deepcopy(rng.choice(pool)) for _ in range(rng.randint(0, 5))]
                inv += [self._undo(s) for s in rng.sample(fwd, rng.randint(0, len(fwd)))]
                rng.shuffle(inv)
            for n, s in enumerate(fwd + inv):
                s["seq"] = n + 1
            with self.subTest(case=case):
                want = full_walk(self.adapter, site, fwd, {"steps": inv})
                self.assertEqual(self.adapter._inverse_widens(site, fwd, {"steps": inv}), want, (fwd, inv))
                seen["refused" if want is not None else "passed"] += 1
        self.assertGreater(min(seen.values()), 100, seen)

    @staticmethod
    def _undo(step: dict) -> dict:
        kind = step["kind"]
        if kind.endswith(".add"):
            return {**copy.deepcopy(step), "kind": kind[:-4] + ".quarantine"}
        if kind.endswith(".upsert"):
            return {**copy.deepcopy(step), "kind": kind[:-7] + ".disable"}
        if kind.endswith((".quarantine", ".disable")):
            return {**copy.deepcopy(step), "kind": kind.rsplit(".", 1)[0] + (".add" if kind.endswith(".quarantine") else ".upsert")}
        return copy.deepcopy(step)

    def count(self, n: int) -> tuple[int, int, int | None]:
        site = self.site_record()
        fwd = [full_step(i + 1, "location.upsert", f"/locations/w{i}", {"id": f"w{i}", "kind": "warehouse"}, 3) for i in range(n)]
        fwd += [role_up(n + i + 1, role(f"r{i}", "customer", "secret")) for i in range(n)]
        inv = [self._undo(s) for s in reversed(fwd)]
        calls = {"exec": 0, "wider": 0}
        run, judge = ChangeEngineAdapter._exec, ChangeEngineAdapter._wider

        def counted_exec(*a, **k):
            calls["exec"] += 1
            return run(*a, **k)

        def counted_wider(*a, **k):
            calls["wider"] += 1
            return judge(*a, **k)

        with mock.patch.object(ChangeEngineAdapter, "_exec", counted_exec), \
                mock.patch.object(ChangeEngineAdapter, "_wider", counted_wider):
            bad = self.adapter._inverse_widens(site, fwd, {"steps": inv})
        return calls["exec"], calls["wider"], bad

    def test_the_copies_and_judgements_grow_with_the_steps(self) -> None:
        """2n steps on 2n elements: each runs once forward, once in the rollback, once in its compensation (6n runs),
        and each state is judged twice (the full walk: n(2n+1) runs and twice as many judgements of the whole record)."""
        for n in (25, 50):
            with self.subTest(n=n):
                self.assertEqual(self.count(n), (6 * n, 16 * n + 1, None))



class TestL3EachGuardOnItsOwn(_Flows):
    """L2 of review 6552261300 (point 5 of the brief): each guard that stayed green when turned off alone, pinned."""

    def judge(self, site: SiteRecord, fwd: list, inv: list) -> int | None:
        got = self.adapter._inverse_widens(site, fwd, {"steps": inv})
        self.assertEqual(got, full_walk(self.adapter, site, fwd, {"steps": inv}))
        return got

    def test_a_forward_state_wider_than_itself_is_refused_at_the_first_undo(self) -> None:
        """A compensation's state is judged whole: an element the walk has not reached yet, wider than the site and
        than the stop (a role with two grants on one entity is wider than itself), refuses at the first undo."""
        dup = widened()
        dup["permissions"] = [{"entity": "customer", "actions": ["read", "delete"]}, *dup["permissions"]]
        gone = full_step(1, "field.quarantine", "/entities/customer/fields/gone", {"id": "gone"}, 15, parent="customer")
        self.assertEqual(self.judge(self.site_record(), [role_up(1, dup), {**LOC, "seq": 2}],
                                    [gone, role_up(2, widened()), LOC_OFF]), 1)

    def test_a_state_that_no_longer_locks_editing_is_wider(self) -> None:
        locked = copy.deepcopy(FLOW)
        locked["states"][1]["locksEditing"] = True
        self.applies([up(1, locked)], "idemp_c388_fix1_locked_key", [up(1, FLOW)])
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF, up(2, FLOW)]), CONFLICT)

    def test_a_field_no_longer_read_only_and_a_report_with_more_columns_are_wider(self) -> None:
        base = copy.deepcopy(self.site_record())
        base.config["entities"][0]["fields"][2]["readOnly"] = True
        base.config["reports"] = [copy.deepcopy(CUSTOMER_REPORT)]
        left = copy.deepcopy(base)
        left.config["entities"][0]["fields"][2]["readOnly"] = False
        left.config["reports"][0]["metrics"].append({"ref": "customer.count", "display": "table"})
        self.assertEqual(self.adapter._wider(base, left), {"/entities/customer/fields/note", "/reports/customer_list"})
        self.assertEqual(self.adapter._wider(left, base), set(), "the other way round is narrower")

    def test_a_compensation_restores_the_put_aside_definition(self) -> None:
        """An undo that brings back a put-aside element runs with the record's definition (as `_compensate` gives the
        engine), so an inverse step without one is not refused for it in a compensation (a step that cannot run first
        stops the rollback here; the rollback's own plan refuses such a step, `TestH1ARestoreTakesTheDefinitionHeldAside`)."""
        disable = {**full_step(1, "role.disable", "/roles/viewer", widened(), 14), "impact": "access"}
        bare = {**role_up(1, widened()), "params": {}}
        gone = full_step(1, "field.quarantine", "/entities/customer/fields/gone", {"id": "gone"}, 15, parent="customer")
        self.assertEqual(self.judge(self.site_record(), [disable], [gone, bare]), None)

    def test_an_undo_that_could_give_and_cannot_run_is_refused(self) -> None:
        """Not judged first: on the engine it may run. A removal that cannot run stops the compensation instead."""
        quarantine = full_step(1, "field.quarantine", "/entities/customer/fields/note", {"id": "note"}, 15,
                               impact="destructive", parent="customer")
        broken = full_step(1, "field.set_property", "/entities/customer/fields/note", {}, 6, parent="customer")
        broken["params"] = {}
        self.assertEqual(self.judge(self.site_record(), [quarantine], [broken]), 0)

    def test_a_removal_that_cannot_run_stops_the_compensation_there(self) -> None:
        """M1 of Eldon's review (the stop at a failed removal): a compensation whose removal cannot run stops there
        (`recovery_required`), so an earlier step's undo, which would widen, never runs and is not judged."""
        narrow = widened(hidden=("secret", "note"))
        note = full_step(2, "field.quarantine", "/entities/customer/fields/note", {"id": "note"}, 15, parent="customer")
        fwd = [role_up(1, narrow), note, role_up(3, narrow)]
        inv = [note, role_up(2, narrow), role_up(3, WIDE)]  # the note's undo removes it again: it cannot run
        self.assertIsNone(self.judge(self.site_record(), fwd, inv))

    def test_a_plan_already_refused_is_not_judged_again(self) -> None:
        """The check runs only when every step plans: it adds no second refusal to a plan refused already."""
        protected = full_step(2, "entity.add", "/entities/gl_entry", entity("gl_entry", ("x", "string")), 4,
                              impact="data_shape", ddl="additive")
        own = self.blocked_with([LOC, protected], [LOC_OFF, role_up(2, widened(scope="company"))])
        self.assertEqual([seq for seq, _ in own], [2], own)

    def test_a_list_inside_read_only_fields_is_refused(self) -> None:
        grant = widened()
        bad = {**grant, "permissions": [{**grant["permissions"][0], "readOnlyFields": [["note"]]}]}
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF, role_up(2, bad)]), CONFLICT)

    def test_a_type_left_with_another_workflow_at_the_end_is_refused(self) -> None:
        """The type the record held a workflow on counts as held before the forward: an inverse that leaves the forward's
        second workflow active (its own state, no wider than the stop) still ends wider than before."""
        self.applies([up(1, FLOW)], "idemp_c388_fix1_held_slot_key", [off(1, FLOW)])
        self.assertEqual(self.judge(self.site_record(), [up(1, NARROW), {**LOC, "seq": 2}], [LOC_OFF]), 0)

    def test_a_restored_field_beside_its_alias_is_caught_by_the_plans_end(self) -> None:
        """`_column_members(trial)`: a field that only the plan's end holds (no step names it, the site does not hold
        it) still meets its alias. No compiled input found reaches it (a restore brings back the definition its step
        names, contract 5.6); it stays as the guard of that rule, pinned here on a hand-made end state."""
        site = self.site_record()
        trial = copy.deepcopy(site)
        trial.config["entities"][0]["fields"].append({"id": "memo", "type": "string"})
        steps = [field_add(1, {"id": "memo_", "type": "string", "labels": {"en": "m"}})]
        verdicts = [{"seq": 1, "disposition": "ok", "ddlImpact": "additive"}]
        self.adapter._refuse_column_aliases(site, steps, verdicts, trial)
        self.assertEqual(verdicts[0].get("reasonCode"), "definition_conflict")


WIDE = widened(scope="company", actions=["read", "delete", "export"])


def aside_then_restore(kind: str, pointer: str, held: dict, given: dict, phase_off: int, phase_on: int, **kw) -> list:
    """An element set aside with the definition `held`, then restored with `given`, as two steps (contract 5.6 restore
    rule: the restore must give the definition held)."""
    prefix, back = kind.split(".")
    return [full_step(1, f"{prefix}.{'quarantine' if back == 'add' else 'disable'}", pointer, held, phase_off, **kw),
            full_step(2, kind, pointer, given, phase_on, **kw)]


class TestH1ARestoreTakesTheDefinitionHeldAside(_Flows):
    """H1 of Eldon's review of #1171: a restore of an element held aside takes the definition held. After every step the
    record and the engine hold one definition of an element: the contract 5.6 restore rule (`definition_conflict`)
    holds before any write, at the plan of a forward and of a rollback."""

    def setUp(self) -> None:
        super().setUp()
        self.rep = {**CUSTOMER_REPORT, "visibleToRoles": ["viewer"]}
        self.applies([up(1, FLOW), report_upsert(2, self.rep)], "idemp_c388_fix1_h1_built_key", [off(1, FLOW),
                     full_step(2, "report.disable", "/reports/customer_list", self.rep, 11)])

    def pairs(self) -> dict:
        site = self.site_record().config
        wh = next(loc for loc in site["locations"] if loc["id"] == "wh_a")
        note = next(f for f in site["entities"][0]["fields"] if f["id"] == "note")
        return {  # kind: (definition held aside, another definition given at the restore)
            "role": (lambda h, g: aside_then_restore("role.upsert", "/roles/viewer", h, g, 14, 7, impact="access"), VIEWER, WIDE),
            "report": (lambda h, g: aside_then_restore("report.upsert", "/reports/customer_list", h, g, 11, 10),
                       self.rep, {**self.rep, "visibleToRoles": ["viewer", "mgr"]}),
            "workflow": (lambda h, g: aside_then_restore("workflow.upsert", "/workflows/customer_flow", h, g, 13, 8),
                         FLOW, {**LOOSE, "id": "customer_flow"}),
            "location": (lambda h, g: aside_then_restore("location.upsert", "/locations/wh_a", h, g, 17, 3),
                         wh, {**wh, "labels": {"en": "other", "ar": "other"}}),
            "field": (lambda h, g: aside_then_restore("field.add", "/entities/customer/fields/note", h, g, 15, 5, parent="customer"),
                      note, {**note, "labels": {"en": "other"}})}

    def test_a_restore_with_another_definition_does_not_plan_for_five_kinds(self) -> None:
        none = artifact([], kind="inverse", base=revision(self.revision + 1), target=self.revision)  # nothing to undo
        for name, (make, held, given) in self.pairs().items():
            with self.subTest(name):
                out = self.plan(make(held, given), inverse=none)
                self.assertEqual(out["verdict"], "rejected")
                if name == "field":  # refused before: a field the site holds is not added again in one plan
                    self.assertEqual(self.blocked_with(make(held, given), []), [(2, "subject_exists")])
                    continue
                self.assertIn((2, "definition_conflict"),
                              [(s["seq"], s.get("reasonCode")) for s in out["steps"] if s["disposition"] == "blocked"])
                with mock.patch.object(ChangeEngineAdapter, "_refuse_flow_gaps", lambda *_a: None):  # card 52: a
                    # workflow switched off and put back in one plan has a moment with none (test_bpl_033_rule_swap.py)
                    self.assertNotIn("definition_conflict", [s.get("reasonCode") for s in
                                                             self.plan(make(held, held), inverse=none)["steps"]],
                                     "an equal definition plans")

    def test_a_rollback_restoring_another_definition_is_refused_before_any_write(self) -> None:
        for n, name in enumerate(("role", "report")):
            make, held, given = self.pairs()[name]
            with self.subTest(name):
                inv = artifact([*make(held, given), {**LOC_OFF, "seq": 3}], kind="inverse",
                               base=revision(self.revision + 1), target=self.revision)
                fwd = artifact([LOC], base=revision(self.revision), target=self.revision + 1, inverse=inv)
                self.assertEqual(self.run_artifact(fwd, f"idemp_c388_fix1_h1_fwd_{n}_key")["status"], "applied")
                self.revision += 1
                rules, reports = perm_rows(self.eng), copy.deepcopy(self.eng.current_site_db().rows.get("tabReport"))
                record = copy.deepcopy(self.site_record().config)
                out = self.call("rollback", {"idempotencyKey": f"idemp_c388_fix1_h1_back_{n}_key", "forwardArtifact": fwd,
                                             "reason": "owner_request", "approvals": {
                                                 "rollbackApproved": "01J00000000000000000000060",
                                                 "gateApproved": "01J00000000000000000000061"}})
                self.assertEqual((out["status"], out["error"]["code"], out["error"]["details"]["reasonCode"]),
                                 ("rejected", "plan_rejected", "definition_conflict"))
                self.assertEqual(perm_rows(self.eng), rules)
                self.assertEqual(self.eng.current_site_db().rows.get("tabReport"), reports)
                self.assertEqual(self.site_record().config, record)

    def test_the_restore_is_refused_before_the_engine_runs_it(self) -> None:
        site = self.site_record()
        make, held, given = self.pairs()["role"]
        disable, back = make(held, given)
        self.adapter._exec(site, disable, persist_storage=False)
        with mock.patch.object(self.adapter.frappe_backend, "execute_step") as engine:
            with self.assertRaises(Exception) as raised:
                self.adapter._exec(site, back)
        self.assertEqual((raised.exception.code, raised.exception.details), ("plan_rejected",
                                                                          {"reasonCode": "definition_conflict"}))
        self.assertTrue(raised.exception.side_effect_free)
        engine.assert_not_called()
        self.assertEqual(site.retained["/roles/viewer"]["definition"], VIEWER, "the record still holds it aside")


class TestH2AnEmptyOrMissingInverseIsJudged(_Flows):
    """H2 of Eldon's review: an inverse with no step, a forward with no step, and no inverse at all are judged too."""

    def test_an_empty_inverse_after_a_widening_forward_is_refused(self) -> None:
        self.assertEqual(self.blocked_with([role_up(1, WIDE)], []), CONFLICT)
        self.assertEqual(self.blocked_with([role_up(1, widened(hidden=("secret", "note")))], []), [],
                         "a narrowing forward with an empty inverse still plans")

    def test_a_forward_with_no_step_and_a_widening_inverse_is_rejected(self) -> None:
        inv = artifact([role_up(1, WIDE)], kind="inverse", base=revision(self.revision + 1), target=self.revision)
        out = self.plan([], inverse=inv)
        self.assertEqual(out["verdict"], "rejected", out)
        rules = perm_rows(self.eng)
        applied = self.call("apply", {"idempotencyKey": "idemp_c388_fix1_h2_apply_key", "artifact": self.art,
                                      "planToken": out["planToken"], "approvals": APPROVALS})
        self.assertEqual((applied["status"], applied["error"]["code"], applied["error"]["details"]),
                         ("rejected", "plan_rejected", {"reasonCode": "definition_conflict"}))
        self.assertEqual(perm_rows(self.eng), rules)
        honest = artifact([role_up(1, widened(hidden=("secret", "note")))], kind="inverse",
                          base=revision(self.revision + 1), target=self.revision)
        self.assertNotEqual(self.plan([], inverse=honest)["verdict"], "rejected")

    def test_a_missing_inverse_is_judged_on_a_site_that_holds_something(self) -> None:
        """Only a first build (no base) may carry no inverse, and a site that holds something refuses it
        (`base_revision_mismatch`); the check still judges a missing inverse there, as a compensation with no stored
        inverse, and passes over it only on a site that holds nothing."""
        art = artifact([LOC], base=None, target=self.revision + 1)
        art["inverse"] = None
        self.assertEqual(self.adapter.call("plan", bpl027.ctx(), {"artifact": art})["error"]["code"], "base_revision_mismatch")
        verdicts = [{"seq": 1, "disposition": "ok", "ddlImpact": "none"}]
        with mock.patch.object(ChangeEngineAdapter, "_inverse_widens", autospec=True, return_value=0) as judged:
            self.assertFalse(self.adapter._refuse_loose_inverse(self.site_record(), {"steps": [LOC]}, verdicts))
        self.assertIsNone(judged.call_args.args[3], "judged as a compensation with no stored inverse")
        self.assertEqual(verdicts[0]["reasonCode"], "definition_conflict")
        empty = SiteRecord.__new__(SiteRecord)
        empty.config, empty.retained = {}, {}
        with mock.patch.object(ChangeEngineAdapter, "_inverse_widens", autospec=True) as judged:
            self.assertFalse(self.adapter._refuse_loose_inverse(empty, {"steps": [LOC]},
                                                                 [{"seq": 1, "disposition": "ok", "ddlImpact": "none"}]))
        judged.assert_not_called()


class TestEldonL2ALockingStateRemoved(_Flows):
    def test_a_locking_state_removed_altogether_is_wider(self) -> None:
        locked = copy.deepcopy(FLOW)
        locked["states"].insert(1, {"id": "held", "labels": FLOW["labels"], "kind": "normal", "locksEditing": True})
        locked["transitions"] = [{**FLOW["transitions"][0], "id": "hold", "to": "held"},
                                 {**FLOW["transitions"][0], "id": "finish", "from": "held"}]
        self.applies([up(1, locked)], "idemp_c388_fix1_lock_gone_key", [off(1, locked)])
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF, up(2, FLOW)]), CONFLICT)
        self.assertEqual(self.blocked_with([LOC], [LOC_OFF, up(2, locked)]), [], "the same workflow put back plans")


class TestEldonM1EachGuardOnItsOwn(_Flows):
    """M1 of Eldon's review of #1171: the guards that stayed green when taken out alone, each pinned on `_wider` (the
    others of that list are pinned in `TestL3EachGuardOnItsOwn` and the classes above)."""

    def pair(self, section: str, node: dict, changed: dict) -> tuple[SiteRecord, SiteRecord]:
        base = copy.deepcopy(self.site_record())
        base.config[section] = [n for n in base.config.get(section, []) if n["id"] != node["id"]] + [copy.deepcopy(node)]
        left = copy.deepcopy(base)
        left.config[section][-1] = copy.deepcopy(changed)
        return base, left

    def test_each_change_is_wider_and_putting_it_back_is_not(self) -> None:
        grant = widened(scope="company")
        report = copy.deepcopy(CUSTOMER_REPORT)
        approval = {"id": "big_order", "entity": "customer", "labels": {"en": "big"}, "steps": [{"role": "mgr"}]}
        cases = {
            "a role's scope at the same reach": ("roles", grant, {**grant, "scope": {"type": "company", "only": "wh_a"}}),
            "another key of a grant": ("roles", grant, {**grant, "permissions": [{**grant["permissions"][0], "rows": "all"}]}),
            "a workflow's entity (one engine type)": ("workflows", FLOW, {**FLOW, "entity": "customer_"}),
            "another key of a report": ("reports", report, {**report, "kind": "list"}),
            "an approval changed": ("approvals", approval, {**approval, "steps": [{"role": "viewer"}]}),
            "another key of a move": ("workflows", FLOW, {**FLOW, "transitions": [{**FLOW["transitions"][0],
                                                                                    "condition": "doc.total > 0"}]}),
        }
        self.assertEqual(self.adapter._flow_type(FLOW), self.adapter._flow_type({**FLOW, "entity": "customer_"}))
        for name, (section, node, changed) in cases.items():
            with self.subTest(name):
                base, left = self.pair(section, node, changed)
                self.assertEqual(self.adapter._wider(base, left), {f"/{section}/{node['id']}"})
                self.assertEqual(self.adapter._wider(base, copy.deepcopy(base)), set(), "unchanged is no widening")
                labels = {**node, "labels": {"en": "renamed"}}
                self.assertEqual(self.adapter._wider(*self.pair(section, node, labels)), set(), "labels alone")

    def test_a_guard_gone_is_wider(self) -> None:
        approval = {"id": "big_order", "entity": "customer", "labels": {"en": "big"}, "steps": [{"role": "mgr"}]}
        base, _ = self.pair("approvals", approval, approval)
        left = copy.deepcopy(base)
        left.config["approvals"] = []
        self.assertEqual(self.adapter._wider(base, left), {"/approvals/big_order"})
        self.assertEqual(self.adapter._wider(left, base), set(), "a guard that comes is no widening")

    def test_with_no_stored_inverse_there_is_no_rollback_to_judge(self) -> None:
        """No inverse, no rollback (contract 5.7, `no_inverse`): a forward that widens a role is judged only as its
        compensation, which switches the role off (`_undo_for`), and plans."""
        site = self.site_record()
        fwd = [role_up(1, WIDE)]
        self.assertIsNone(self.adapter._inverse_widens(site, fwd, None))
        self.assertIsNone(full_walk(self.adapter, site, fwd, None))
        self.assertEqual(self.adapter._inverse_widens(site, fwd, {"steps": []}), 0, "an empty inverse is a rollback")


if __name__ == "__main__":
    unittest.main()
