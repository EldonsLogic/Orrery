"""Two plans instead of one (engine-adapter.md 9.5, ADR-0192 Proposed) on the test adapter, end to end: what cannot be undone
runs first, and the module steps after it can be rolled back."""
import copy
import random

import pytest

from adapter import testkit as t
from compiler import compile_plans, core
from compiler.split import revision_between
from module_build import KEYS, H, M, apply, compiled, gives_mapping, judged, modules, new_site, plan, revision, rollback, rollback_call, send, through

REGISTRY = H.registry(M.manifests())


def _name(bp):
    return bp["entities"][0]["fields"][0]


def _pair(on=("projects",), was=()):
    base, target = revision(was, 1), revision(on, 3)
    _name(base)["maxLength"], _name(target)["maxLength"] = 40, 60
    return base, target


def _in_two(base, target):
    r = revision_between(base, target, REGISTRY)
    assert r.ok and r.blueprint, r.errors
    return r.blueprint, compiled(r.blueprint, base), compiled(target, r.blueprint)


@pytest.mark.parametrize("was,on", [((), ("projects",)), ((), ("manufacturing",)), (("crm",), ())], ids=["on", "on, certified", "off"])
def test_the_first_plan_stays_and_the_second_can_be_rolled_back(was, on):
    base, target = _pair(on, was)
    h, _ = through(base)
    between, first, second = _in_two(base, target)
    gives_mapping(h, between), gives_mapping(h, target)
    early = send(h, "plan", second)
    assert t.code_of(early) == "base_revision_mismatch"  # the second waits for the first
    assert apply(h, first)["status"] == "applied"
    middle = t.export(h)["export"]
    assert "cannotBeUndone" not in plan(h, second)
    assert apply(h, second)["status"] == "applied" and set(modules(h) or {}) == set(on)
    assert rollback(h, second)["status"] == "applied" and t.export(h)["export"] == middle
    before = t.snapshot(h)
    out = rollback_call(h, first)["result"]
    assert (out["status"], out["error"]["details"]["reasonCode"]) == ("rejected", "irreversible_step")
    assert t.snapshot(h) == before


def test_the_owner_can_be_told_before_the_first_approval():
    """The first plan has no module step and an older version, and yet the site says that it cannot be undone (5.3)."""
    base, target = _pair()
    h, _ = through(base)
    between, first, _ = _in_two(base, target)
    gives_mapping(h, between)
    assert first["artifactSchema"] == "0.4.0" and first["inverse"]["risk"]["irreversibleSteps"] == 1
    assert plan(h, first)["cannotBeUndone"] is True


# --- the site can still refuse the second plan
def _wanted():
    """(site, base, target): manufacturing goes off beside a longer field, and a work order is open."""
    base, target = _pair((), ("manufacturing",))
    h, _ = through(base)
    h.adapter.open_document("t_alpha", "work_order", "WO-1", "not_started")
    return h, base, target


def _plans(base, target):
    return compile_plans(base, target, REGISTRY, M.mapping_for(target), environment="sandbox", base_mapping=M.mapping_for(base),
                         artifact_schemas=["0.3.0", "0.4.0", "0.5.0"], adapter_features={"splitLinkCycles": True})


def test_the_second_plan_can_be_refused_when_the_first_has_run_and_the_first_stays_for_good():
    h, base, target = _wanted()
    r = _plans(base, target)
    first, second = r.artifacts
    gives_mapping(h, r.between), gives_mapping(h, target)
    assert apply(h, first)["status"] == "applied"
    assert set(judged(h, second).values()) == {"subject_in_use"} and apply(h, second)["status"] == "rejected"
    assert rollback(h, first)["error"]["details"]["reasonCode"] == "irreversible_step"
    assert set(modules(h)) == {"manufacturing"} and t.export(h)["export"]["revision"]["revision"] == r.between["meta"]["revision"]


def test_open_work_can_be_asked_for_before_the_first_yes():
    """9.5: `ahead`, what the second plan holds, compiled from the revision the site is on, goes to `plan` and nowhere else."""
    h, base, target = _wanted()
    ahead = _plans(base, target).ahead
    gives_mapping(h, target)
    before = t.snapshot(h)
    assert judged(h, ahead) == {("module.disable", "/modules/manufacturing"): "subject_in_use"}
    assert t.snapshot(h) == before


def test_the_question_before_the_first_yes_is_about_the_whole_second_plan():
    """A role that goes with the module, and that somebody has: the refusal is known before the plan that stays for good."""
    base, target = _pair((), ("projects",))
    target["roles"] = [r for r in target["roles"] if r["id"] != "sales_rep"]
    h, _ = through(base)
    r = _plans(base, target)
    assert r.ok, r.errors
    first, second = r.artifacts
    gives_mapping(h, r.between), gives_mapping(h, target)
    h.adapter.sites["t_alpha"].members["m_aaaaaaaa"] = {"memberRef": "m_aaaaaaaa", "roleIds": ["sales_rep"], "status": "active"}
    in_use = {("role.disable", "/roles/sales_rep"): "subject_in_use"}
    assert judged(h, r.ahead) == in_use
    assert apply(h, first)["status"] == "applied" and judged(h, second) == in_use  # and this is what would have come after it


# --- any change: the same site at the end, and a module step can always go back
def _some(rng, share):
    """A random set of modules; marketing asks crm for its audience, so it never stands without it."""
    on = {k for k in KEYS if rng.random() < share}
    return tuple(k for k in KEYS if k in on and (k != "marketing" or "crm" in on))


def _change(rng):
    """Two revisions with random modules and random edits, each of which the compiler takes."""
    base, target = revision(_some(rng, .4), 1), revision(_some(rng, .5), 3)
    texts = [(e["id"], f["id"]) for e in base["entities"] for f in e["fields"] if f["type"] == "string"]
    for entity, name in rng.sample(texts, rng.randint(0, 3)):
        was, then = rng.sample((None, 20, 40, 60, 140), 2)
        for bp, value in ((base, was), (target, then)):
            if value:
                next(f for e in bp["entities"] if e["id"] == entity for f in e["fields"] if f["id"] == name)["maxLength"] = value
    for entity in rng.sample(target["entities"], rng.randint(0, 2)):
        entity["labels"]["en"] += " new"
    if rng.random() < .4:
        target["entities"][0]["fields"].append({"id": "note", "type": "string", "labels": {"ar": "ملاحظة", "en": "Note"}, "maxLength": 30})
    for key in sorted(target.get("modules", {}).keys() & base.get("modules", {}).keys()):
        if key == "projects" and rng.random() < .7:
            target["modules"][key]["taskStatuses"][1].update(rng.choice(({"labels": {"ar": "جار", "en": "Doing"}}, {"engineStatus": "pending_review"})))
    return base, target


def _applied(h, art):
    done = apply(h, art)
    assert done["status"] == "applied", done
    return done


SEEDS = range(60)


@pytest.mark.parametrize("seed", SEEDS)
def test_two_plans_end_as_one_would_and_a_module_step_goes_back_at_once(seed, monkeypatch):
    base, target = _change(random.Random(seed))
    r = revision_between(base, target, REGISTRY)
    if not r.ok:  # crm binds the campaign that marketing brings: it cannot go first, and nothing is made of it
        assert {(e.code, e.path) for e in r.errors} >= {("CMP-ART-011", "/modules/crm")}
        return
    way = [base, r.blueprint, target] if r.blueprint else [base, target]
    h, before = through(base)[0], None
    for was, now in zip(way, way[1:]):
        gives_mapping(h, now)
        art, before = compiled(now, was), t.export(h)["export"]
        _applied(h, art)
        own = [s for s in art["steps"] if s["subject"]["kind"] == "module"]
        if any(s["reversible"] for s in own) and all(s["reversible"] for s in own):
            assert rollback(h, art)["status"] == "applied" and t.export(h)["export"] == before
            _applied(h, copy.deepcopy(compiled(now, was)))
    fresh = new_site(target)
    gives_mapping(fresh, target)
    _applied(fresh, compiled(target))
    assert t.export(h)["exportHash"] == t.export(fresh)["exportHash"]
    if not r.blueprint:
        return
    monkeypatch.setattr(core, "refusals", lambda *_: [])  # as one plan, which the compiler refuses to make
    single = through(base)[0]
    gives_mapping(single, target)
    art = compiled(target, base)
    if blocked := judged(single, art):  # a field whose mapping entry goes with a module: only two plans can change it
        assert set(blocked.values()) == {"unsupported_value_type"}
        return
    _applied(single, art)
    assert t.export(h)["exportHash"] == t.export(single)["exportHash"]


def test_the_seeds_reach_every_way():
    ways = [("no", "two", "one")[r.ok + (r.ok and not r.blueprint)] for r in (
        revision_between(*_change(random.Random(n)), REGISTRY) for n in SEEDS)]
    assert ways.count("two") > 10 and ways.count("one") > 10 and ways.count("no") > 0


def test_a_longer_field_on_an_entity_that_comes_back_with_its_module_follows_the_module():
    """The known limit of 9.5: without the module no mapping entry says how the field is built (9.4 item 8), so the adapter refuses
    the first plan before it runs. The module comes on first then, and the longer field follows."""
    def limited(on, number, length):
        bp = revision(on, number)
        next(e for e in bp["entities"] if e["id"] == "bom")["fields"][0]["maxLength"] = length
        return bp
    on, off = limited(("manufacturing",), 1, 40), limited((), 2, 40)
    h, _ = through(on, off)
    between, first, _ = _in_two(off, limited(("manufacturing",), 4, 60))
    gives_mapping(h, between)
    assert judged(h, first) == {("field.set_property", "/entities/bom/fields/bom_item"): "unsupported_value_type"}
    for was, now in ((off, limited(("manufacturing",), 3, 40)), (limited(("manufacturing",), 3, 40), limited(("manufacturing",), 4, 60))):
        gives_mapping(h, now)
        _applied(h, compiled(now, was))
