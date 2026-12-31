"""BPL-033, fix round 2 of #1171: the inverse check of held point 2 on one large element (security, Tier 3).

M2: many steps on one element (a role, a workflow, an entity's own properties, fields under an entity whose own property
   is set or whose fields are reordered in full, the options of one field) cost about linear: each state of an element is
   kept once by its content, each undo of a state is run once and each state judged once (`_inverse_widens`). Pinned by
   counts of `_exec` runs and `_wider` judgements, which grew with the square of the steps before.
   The judgement stays the full walk's: `full_walk` of fix round 1 against `_inverse_widens` on 2,400 seeded plans,
   a third of them many steps on one element, with honest inverses (each step's undo read from the record before it),
   shuffled, cut short or missing ones.
Point 2: a put-aside entry under an entity no longer makes the entity one part (an entity put aside whole, a field, a
   relation, an option, a role and a workflow put aside are among the seeded sites).
Offline, on the simulated engine; synthetic data.
"""
from __future__ import annotations

import copy
import random
import unittest
from unittest import mock

from change_engine.adapter.engine import ChangeEngineAdapter, _MISSING, _content_key, _copy_part, _segs, _walk
from change_engine.adapter.storage import SiteRecord
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    entity, role, setUpModule, tearDownModule)
from change_engine.tests.test_bpl_033_held_points import LOC, widened
from change_engine.tests.test_bpl_033_held_points_fix1 import FLOW, LOOSE, NARROW, TestM2TheCheckElementByElement, _Flows, \
    full_walk, off, up
from change_engine.tests.test_bpl_033_held_points import relation_add
from change_engine.tests.test_bpl_033_nothing_ignored import CUSTOMER_REPORT, full_step
from change_engine.tests.test_bpl_033_slice4_clean_refusal import report_upsert
from change_engine.tests.test_bpl_033_unenforced_settings import field_add, role_up

TIER = {"id": "tier", "type": "select", "labels": {"en": "t"},
        "options": [{"value": v, "labels": {"en": v}} for v in ("gold", "silver")]}
APPROVAL = {"id": "big_order", "entity": "customer", "approverRoles": ["mgr"], "labels": {"en": "a"}}
GADGET = {**entity("gadget", ("memo", "string")), "relations": []}
BACK = {"add": "quarantine", "upsert": "disable", "enable": "disable", "quarantine": "add", "disable": "upsert"}
OFF_OF = {"component": "enable", "binding": "add"}  # a disable whose kind adds back otherwise


def label(value: str, prop: str = "/labels/en") -> dict:
    return full_step(1, "entity.set_property", "/entities/customer", {}, 6) | {"params": {"property": prop, "after": value}}


def field_prop(field: str, prop: str, after=_MISSING) -> dict:
    step = full_step(1, "field.set_property", f"/entities/customer/fields/{field}", {}, 6, parent="customer")
    step["params"] = {"property": prop, **({} if after is _MISSING else {"after": after})}
    return step


def reorder(order: list, part: str = "fields") -> dict:
    return {**full_step(1, "field.reorder", f"/entities/customer/{part}", {}, 6), "params": {"order": order}}


def option(kind: str, value: str = "", order: list | None = None) -> dict:
    ptr = "/entities/customer/fields/tier/options" + (f"/{value}" if value else "")
    step = full_step(1, kind, ptr, {"value": value, "labels": {"en": value}} if value else {}, 5, parent="customer")
    return step | {"params": {"order": order}} if order is not None else step


def honest(adapter: ChangeEngineAdapter, site: SiteRecord, fwd: list) -> list | None:
    """Each forward step's undo read from the record just before it (the element's definition, the property's value, the
    list's order), in reverse order; None when the forward cannot run on a copy."""
    rec, out = copy.deepcopy(site), []
    for step in fwd:
        kind, segs, params = step["kind"], _segs(step["pointer"]), step["params"]
        node = _walk(rec.config["settings"] if kind == "settings.set" else rec.config, segs)
        head, verb = kind.split(".")
        undo = copy.deepcopy(step)
        if verb in ("set", "set_property", "configure"):
            was = _walk(node, _segs(params["property"])) if node is not _MISSING else _MISSING
            undo["params"] = {"property": params["property"], **({} if was is _MISSING else {"after": copy.deepcopy(was)})}
        elif verb == "reorder":
            holder = segs[-1]
            undo["params"] = {"order": [str(x.get("value") if holder == "options" else x.get("id")) for x in node]
                              if isinstance(node, list) else []}
        elif verb in ("add", "upsert", "enable"):
            if node is _MISSING:
                undo["kind"] = f"{head}.{BACK[verb]}"
            else:
                undo["params"] = {"definition": copy.deepcopy(node)}
        else:
            undo["kind"] = f"{head}.{OFF_OF.get(head, BACK[verb]) if verb == 'disable' else BACK[verb]}"
            undo["params"] = {"definition": copy.deepcopy(node) if node is not _MISSING else params.get("definition")}
        out.append(undo)
        try:
            adapter._sim(rec, step)
        except Exception:  # noqa: BLE001
            return None
    return out[::-1]


class _Pool(_Flows):
    def sites(self) -> list:
        base = copy.deepcopy(self.site_record())
        customer = next(e for e in base.config["entities"] if e["id"] == "customer")
        customer["fields"].append(copy.deepcopy(TIER))
        customer.setdefault("relations", [])
        flowed = copy.deepcopy(base)
        flowed.config["workflows"] = [copy.deepcopy(FLOW)]
        flowed.config["approvals"] = [copy.deepcopy(APPROVAL)]
        twice = copy.deepcopy(flowed)
        twice.config["workflows"].append(copy.deepcopy(NARROW))
        selfwide = copy.deepcopy(base)
        selfwide.config["roles"][0]["permissions"].append({"entity": "customer", "actions": ["read", "delete"]})
        aside = copy.deepcopy(flowed)
        aside.retained.update({
            "/entities/customer/fields/extra": {"state": "quarantined", "index": 3,
                                                "definition": {"id": "extra", "type": "string", "labels": {"en": "x"}}},
            "/entities/gadget": {"state": "quarantined", "index": 1, "definition": copy.deepcopy(GADGET)},
            "/entities/customer/relations/buyer": {"state": "quarantined", "index": 0,
                                                   "definition": relation_add(1, "buyer")["params"]["definition"]},
            "/entities/customer/fields/tier/options/bronze": {"state": "quarantined", "index": 2,
                                                              "definition": {"value": "bronze", "labels": {"en": "b"}}},
            "/roles/clerk": {"state": "disabled", "index": 1, "definition": role("clerk", "customer")},
            "/workflows/loose_flow": {"state": "disabled", "index": 1, "definition": copy.deepcopy(LOOSE)},
        })
        moved = copy.deepcopy(base)  # a put-aside entry under another id than its pointer's: the record is one part
        moved.retained["/entities/customer/fields/old"] = {"state": "quarantined", "index": 0, "definition": {
            "id": "secret", "type": "string", "labels": {"en": "s"}, "visibleToRoles": ["owner", "viewer"]}}
        doubled = copy.deepcopy(base)  # one field id twice: the entity is one part by its data
        next(e for e in doubled.config["entities"] if e["id"] == "customer")["fields"].append(
            {"id": "tier", "type": "string", "labels": {"en": "t2"}})
        return [base, flowed, twice, selfwide, aside, moved, doubled]

    def pool(self) -> dict:
        """Steps by the element they change, so a plan can be drawn on one element."""
        extra = {"id": "extra", "type": "string", "labels": {"en": "extra"}}
        names = ["vat_number", "secret", "note", "tier", "extra", "memo", "f0", "f1"]
        return {
            "role": [role_up(1, widened()), role_up(1, widened(scope="company")), role_up(1, widened(hidden=())),
                     role_up(1, widened(hidden=("secret", "note"))), role_up(1, role("viewer", "customer", "secret")),
                     {**full_step(1, "role.disable", "/roles/viewer", widened(), 14), "impact": "access"}],
            "clerk": [role_up(1, role("clerk", "customer", "secret")), role_up(1, role("clerk", "customer")),
                      {**full_step(1, "role.disable", "/roles/clerk", role("clerk", "customer"), 14), "impact": "access"},
                      role_up(1, role("boss", "customer")) | {"pointer": "/roles/clerk"},
                      full_step(1, "field.add", "/entities/customer/fields/old", {"id": "secret"}, 5, parent="customer")],
            "flow": [up(1, FLOW), up(1, LOOSE), up(1, NARROW), off(1, FLOW), off(1, LOOSE), off(1, NARROW),
                     up(1, {**FLOW, "labels": {"en": "f2"}}), up(1, LOOSE) | {"pointer": "/workflows/customer_flow"}],
            "entity": [label("a"), label("b"), label("c", "/pluralLabels/en"), label("x", "/fields"),
                       reorder(names), reorder(names[::-1]), reorder(["vat_number", "secret"]), reorder(["buyer"], "relations"),
                       reorder([n for n in names if n != "extra"]),  # leaves out a field the site holds aside
                       full_step(1, "entity.quarantine", "/entities/customer", {"id": "customer"}, 16), label("gadget", "/id")],
            "fields": [field_add(1, extra), field_add(1, {**extra, "labels": {"en": "e2"}}), field_add(1),
                       field_add(1, {"id": "f0", "type": "string", "labels": {"en": "f"}}),
                       field_add(1, {"id": "f1", "type": "string", "labels": {"en": "f"}}),
                       field_add(1, {"id": "memo", "type": "string"}),
                       # an element placed under another id than its pointer's: the whole record is one part (`_moves`)
                       {**field_add(1, {"id": "memo", "type": "string"}), "pointer": "/entities/customer/fields/f1"},
                       full_step(1, "field.quarantine", "/entities/customer/fields/extra", extra, 15, parent="customer"),
                       full_step(1, "field.quarantine", "/entities/customer/fields/secret", {"id": "secret"}, 15,
                                 parent="customer"),
                       field_prop("secret", "/visibleToRoles", ["owner", "viewer"]), field_prop("secret", "/visibleToRoles"),
                       field_prop("secret", "/readOnly", True), field_prop("note", "/readOnly"),
                       field_prop("note", "/id", "memo")],
            "relation": [relation_add(1, "buyer"), relation_add(1, "seller"),
                         full_step(1, "relation.quarantine", "/entities/customer/relations/buyer", {"id": "buyer"}, 15,
                                   parent="customer")],
            "option": [option("option.add", "bronze"), option("option.add", "gold"), option("option.quarantine", "gold"),
                       option("option.quarantine", "bronze"), option("option.reorder", order=["silver", "gold", "bronze"])],
            "other": [LOC, report_upsert(1, CUSTOMER_REPORT), report_upsert(1, {**CUSTOMER_REPORT, "visibleToRoles": []}),
                      full_step(1, "approval.upsert", "/approvals/big_order", APPROVAL, 9),
                      full_step(1, "approval.upsert", "/approvals/big_order", {**APPROVAL, "approverRoles": []}, 9),
                      full_step(1, "approval.disable", "/approvals/big_order", APPROVAL, 12),
                      full_step(1, "entity.add", "/entities/gadget", GADGET, 4),
                      full_step(1, "settings.set", "/company", {}, 1) | {"params": {"property": "/name", "after": "x"}}],
        }


class TestM2SameVerdictAsTheFullWalk(_Pool):
    """2,400 seeded plans: `_inverse_widens` gives the full walk's index on each."""

    SEED, CASES = 1171_2, 2400

    def plan(self, rng: random.Random, pool: dict, site: SiteRecord) -> tuple[list, dict | None, str]:
        flat = [s for steps in pool.values() for s in steps]
        if rng.random() < 0.35:  # many steps on one element
            group = rng.choice(["role", "flow", "entity", "fields", "option", "clerk"])
            fwd = [copy.deepcopy(rng.choice(pool[group])) for _ in range(rng.randint(3, 9))]
        else:
            fwd = [copy.deepcopy(rng.choice(flat)) for _ in range(rng.randint(1, 5))]
        roll = rng.random()
        inv = honest(self.adapter, site, fwd) if roll < 0.5 else None
        if roll < 0.5 and inv is not None:
            shape = "honest"
            if rng.random() < 0.3:
                rng.shuffle(inv)
                shape = "shuffled"
            if rng.random() < 0.25 and inv:
                del inv[rng.randrange(len(inv))]
                shape += ", one missing"
        elif roll < 0.6:
            return fwd, None, "none stored"
        else:
            shape = "hand-made"
            inv = [copy.deepcopy(rng.choice(flat)) for _ in range(rng.randint(0, 4))]
            inv += [TestM2TheCheckElementByElement._undo(s) for s in rng.sample(fwd, rng.randint(0, len(fwd)))]
            rng.shuffle(inv)
        return fwd, {"steps": inv}, shape

    def test_it_gives_the_full_walks_index_on_seeded_plans(self) -> None:
        rng, pool, sites = random.Random(self.SEED), self.pool(), self.sites()
        seen: dict[str, int] = {}
        for case in range(self.CASES):
            site = rng.choice(sites)
            fwd, inv, shape = self.plan(rng, pool, site)
            for n, s in enumerate(fwd + (inv or {"steps": []})["steps"]):
                s["seq"] = n + 1
            with self.subTest(case=case, shape=shape):
                want = full_walk(self.adapter, site, fwd, inv)
                self.assertEqual(self.adapter._inverse_widens(site, fwd, inv), want, (fwd, inv))
            split = self.adapter._split(site, [*fwd, *(inv or {"steps": []})["steps"]])
            parts = "unread" if split is None else "the record in one part" if split[0] is None \
                else "an entity in one part" if split[0] else "every entity split"
            for key in (shape, "refused" if want is not None else "passed", parts):
                seen[key] = seen.get(key, 0) + 1
        self.assertGreater(min(seen[k] for k in ("refused", "passed", "honest", "hand-made", "none stored")), 150, seen)
        self.assertGreater(min(seen[k] for k in ("an entity in one part", "every entity split", "the record in one part")),
                           150, seen)

    def test_a_field_there_at_the_stop_but_seen_by_more_roles_is_refused(self) -> None:
        """Two plans of other seeds: the field is at the stop as well, only its `visibleToRoles` or `readOnly` differ; the
        shortcut for an entity must compare them, not only the field being there."""
        sites = self.sites()
        plans = [
            (sites[1], [field_prop("secret", "/visibleToRoles"), field_prop("secret", "/readOnly", True)],
             [field_prop("secret", "/visibleToRoles", ["owner"]), field_prop("secret", "/readOnly")]),
            (sites[2], [field_prop("note", "/readOnly"), field_prop("secret", "/readOnly", True),
                        field_prop("secret", "/visibleToRoles", ["owner", "viewer"]), field_prop("secret", "/visibleToRoles")],
             [field_prop("secret", "/visibleToRoles", ["owner", "viewer"]), field_prop("secret", "/visibleToRoles", ["owner"]),
              field_prop("secret", "/readOnly"), field_prop("note", "/readOnly")]),
        ]
        for n, (site, fwd, inv) in enumerate(plans):
            for k, s in enumerate(fwd + inv):
                s["seq"] = k + 1
            with self.subTest(plan=n):
                want = full_walk(self.adapter, site, fwd, {"steps": inv})
                self.assertIsNotNone(want)
                self.assertEqual(self.adapter._inverse_widens(site, fwd, {"steps": inv}), want)


class TestM2ManyStepsOnOneElement(_Pool):
    """n forward and n inverse steps on one element: the runs and judgements grow with n, not with its square (before this
    round, 250 steps of `field.add` under an entity whose label a step sets took 22 s through a plan, 499 took 155 s)."""

    def shapes(self, n: int) -> dict:
        site = self.sites()[1]
        fields = [field_add(1, {"id": f"f{i}", "type": "string", "labels": {"en": "x"}}) for i in range(n - 1)]
        names = [x["id"] for x in next(e for e in site.config["entities"] if e["id"] == "customer")["fields"]]
        return {
            "one role": [role_up(1, widened(hidden=("secret",) if i % 2 else ("secret", "note"))) for i in range(n)],
            "one workflow": [up(1, {**FLOW, "labels": {"en": f"w{i}"}}) for i in range(n)],
            "an entity's label": [label(f"c{i}") for i in range(n)],
            "fields under an entity whose label is set": [label("c")] + fields,
            "fields, then a full reorder": fields + [reorder(names + [f"f{i}" for i in range(n - 1)])],
            "one field's label": [field_prop("secret", "/labels/en", f"s{i}") for i in range(n)],
            "options of one field": [option("option.add", f"o{i}") for i in range(n)],
        }

    def count(self, fwd: list) -> tuple[int, int, int | None]:
        site = self.sites()[1]
        inv = honest(self.adapter, site, fwd)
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

    def test_runs_and_judgements_grow_with_the_steps(self) -> None:
        for name, fwd in self.shapes(120).items():
            with self.subTest(shape=name):
                runs, judgements, bad = self.count(fwd)
                self.assertIsNone(bad, "an honest inverse")
                # before this round: 7,500 runs and 15,003 judgements for each of these shapes; now at most 479 and 961
                self.assertLessEqual(runs, 5 * 120, runs)
                self.assertLessEqual(judgements, 9 * 120, judgements)

    def test_the_same_with_the_steps_in_their_own_parts(self) -> None:
        """Each field of an entity whose own label is set, or whose fields a step reorders in full, is its own part."""
        site, shapes = self.sites()[1], self.shapes(4)
        for name in ("fields under an entity whose label is set", "fields, then a full reorder"):
            with self.subTest(shape=name):
                coarse, _ = self.adapter._split(site, shapes[name])
                self.assertEqual(coarse, set())
        names = ["vat_number"]  # a reorder that leaves out a field the list may hold keeps the entity whole
        self.assertEqual(self.adapter._split(site, [*shapes["fields, then a full reorder"][:-1], reorder(names)])[0],
                         {"customer"})
        self.assertEqual(self.adapter._split(site, [label("x", "/fields")])[0], {"customer"})


class TestTheStateKeyAndCopy(unittest.TestCase):
    def test_values_that_compare_equal_but_differ_in_type_get_two_keys(self) -> None:
        for a, b in ((True, 1), ([1], (1,)), (0.0, -0.0), (1, 1.0), ({"a": 1, "b": 2}, {"b": 2, "a": 1}), ({1: 0}, {"1": 0})):
            with self.subTest(a=a, b=b):
                self.assertNotEqual(_content_key(a), _content_key(b))
        self.assertEqual(_content_key({"a": [1, {"b": None}]}), _content_key({"a": [1, {"b": None}]}))

    def test_the_copy_is_a_deep_copy(self) -> None:
        shared = {"x": [1]}
        value = {"a": shared, "b": shared, "t": (1, 2.5, True, None), "s": frozenset({None, "w"})}
        copied = _copy_part(value)
        self.assertEqual(copied, value)
        self.assertIsNot(copied["a"], shared)
        self.assertIs(copied["a"], copied["b"])
        self.assertEqual(type(copied["t"]), tuple)
        copied["a"]["x"].append(2)
        self.assertEqual(shared, {"x": [1]})


if __name__ == "__main__":
    unittest.main()
