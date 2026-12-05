"""Split Link cycles, round 2 of the #391 review (BPL-051, ADR-0075): the split needs an adapter that states
`features.splitLinkCycles` (else CMP-ART-007), a split compensates after its steps ran, an identical cycle is re-added
after quarantine or rollback, and the split stays fast on a dense graph. Synthetic data only."""
import copy
import random
import time

import cmp_helpers as H
from compiler import compile_blueprint
from compiler.steps import _closing_links, _edges, _graph, _reaches, order_by_links
from test_cmp_incremental import _fake, _inputs
from test_cmp_link_order import _cyc2, _ent

SPLIT = {"splitLinkCycles": True}  # the fake adapter's feature (contract 5.1, ADR-0075)


def _compile(target, base, reg, mp, features=SPLIT):
    r = compile_blueprint(target, reg, mp, environment="sandbox", base=base, adapter_features=features)
    assert r.ok, [str(i) for i in r.errors]
    return r.artifact


def _revs():
    h, tk, adapter_id = _fake()
    rev1, reg, mp = _inputs(adapter_id)
    rev2 = copy.deepcopy(rev1)
    rev2["meta"]["revision"] = 2
    rev2["entities"] += [_cyc2("bb_cyc", "aa_cyc"), _cyc2("aa_cyc", "bb_cyc")]
    return h, tk, rev1, rev2, reg, mp


def _start(h, tk, bp, art):
    assert tk.provision(h, blueprint_id=bp["meta"]["id"], target=art["engineTarget"], site_class="sandbox")["ok"]


def _ok(out):
    return out["ok"] and out["result"]["status"] == "applied"


# ------------------------------------------------------------------ the capability gate (round 1 Medium 3)
def test_a_split_needs_an_adapter_that_states_the_feature():
    _, _, rev1, rev2, reg, mp = _revs()
    for base in (None, rev1):
        for features in (None, {}, {"splitLinkCycles": False}, {"signatureVerification": False}):
            r = compile_blueprint(rev2, reg, mp, environment="sandbox", base=base, adapter_features=features)
            assert H.codes(r) == {"CMP-ART-007"}
            assert [i.path for i in r.errors] == ["/entities/aa_cyc/fields/to_bb_cyc"]
        assert _compile(rev2, base, reg, mp)["steps"]
    # no cycle, no feature needed: the default compile is unchanged
    assert compile_blueprint(rev1, reg, mp, environment="sandbox").ok
    assert compile_blueprint(rev1, reg, mp, environment="sandbox", adapter_features={}).artifact == \
        compile_blueprint(rev1, reg, mp, environment="sandbox", adapter_features=SPLIT).artifact


def test_the_fake_adapter_states_the_split_feature():
    from adapter import fake
    assert fake.COMPILER_FEATURES == SPLIT


# ------------------------------------------------------------------ finding 1: compensation of a split
def test_a_fault_after_an_initial_split_compensates():
    h, tk, _, rev2, reg, mp = _revs()
    a = _compile(rev2, None, reg, mp)
    assert {"field.add", "field.reorder"} <= {s["kind"] for s in a["steps"]}
    _start(h, tk, rev2, a)
    before = tk.export(h)["exportHash"]
    h.fault("reconcile")
    out = tk.apply_artifact(h, a)
    assert out["result"]["status"] == "compensated", out["result"].get("error")
    assert tk.export(h)["exportHash"] == before


def test_a_fault_after_an_incremental_split_compensates():
    h, tk, rev1, rev2, reg, mp = _revs()
    a1, a2 = _compile(rev1, None, reg, mp), _compile(rev2, rev1, reg, mp)
    assert {"field.add", "field.reorder"} <= {s["kind"] for s in a2["steps"]}
    _start(h, tk, rev1, a1)
    assert _ok(tk.apply_artifact(h, a1))
    before = tk.export(h)["exportHash"]
    h.fault("reconcile")
    out = tk.apply_artifact(h, a2)
    assert out["result"]["status"] == "compensated", out["result"].get("error")
    assert tk.export(h)["exportHash"] == before
    assert _ok(tk.apply_artifact(h, a2))  # the compensated leftovers restore cleanly


def test_a_fault_inside_a_split_compensates_and_the_retry_restores():
    # #391 line-by-line item 6: a fault at a split field.add or at its field.reorder retains a partial entity (no
    # closing Link, or the Link in appended order); the same artifact must still restore it (5.6.3, ADP-C-073).
    for kind in ("field.add", "field.reorder"):
        h, tk, rev1, rev2, reg, mp = _revs()
        a1, a2 = _compile(rev1, None, reg, mp), _compile(rev2, rev1, reg, mp)
        adds = {s["pointer"] for s in a2["steps"] if s["kind"] == "entity.add"}
        seq = next(s["seq"] for s in a2["steps"] if s["kind"] == kind
                   and s["pointer"].rsplit("/fields", 1)[0] in adds)
        _start(h, tk, rev1, a1)
        assert _ok(tk.apply_artifact(h, a1))
        before = tk.export(h)["exportHash"]
        h.fault("execute", seq)
        out = tk.apply_artifact(h, a2)
        assert out["result"]["status"] == "compensated", (kind, out["result"].get("error"))
        assert tk.export(h)["exportHash"] == before
        p = tk.plan(h, a2)
        assert p["ok"] and p["result"]["verdict"] != "rejected", (kind, p["result"])
        assert _ok(tk.apply_artifact(h, a2)), kind


def test_a_partial_split_entity_with_a_different_definition_still_conflicts():
    # A retained entity that is not a leading part of the split (here: a changed head field) is still refused.
    h, tk, rev1, rev2, reg, mp = _revs()
    a1, a2 = _compile(rev1, None, reg, mp), _compile(rev2, rev1, reg, mp)
    adds = {s["pointer"] for s in a2["steps"] if s["kind"] == "entity.add"}
    seq = next(s["seq"] for s in a2["steps"] if s["kind"] == "field.add" and s["pointer"].rsplit("/fields", 1)[0] in adds)
    _start(h, tk, rev1, a1)
    assert _ok(tk.apply_artifact(h, a1))
    h.fault("execute", seq)
    assert tk.apply_artifact(h, a2)["result"]["status"] == "compensated"
    other = copy.deepcopy(rev2)
    next(e for e in other["entities"] if e["id"] == "aa_cyc")["fields"][1]["labels"]["en"] = "Other"  # [0] is the split Link
    p = tk.plan(h, _compile(other, rev1, reg, mp))
    assert p["ok"] and p["result"]["verdict"] == "rejected"
    assert "definition_conflict" in {s.get("reasonCode") for s in p["result"]["steps"]}


# ------------------------------------------------------------------ finding 2: re-add after quarantine or rollback
def test_an_identical_cycle_is_re_added_after_quarantine():
    h, tk, rev1, rev2, reg, mp = _revs()
    rev3 = copy.deepcopy(rev1)
    rev3["meta"]["revision"] = 3
    rev4 = copy.deepcopy(rev2)
    rev4["meta"]["revision"] = 4
    arts = [_compile(rev1, None, reg, mp), _compile(rev2, rev1, reg, mp), _compile(rev3, rev2, reg, mp),
            _compile(rev4, rev3, reg, mp)]
    _start(h, tk, rev1, arts[0])
    for a in arts[:2]:
        assert _ok(tk.apply_artifact(h, a))
    rev2_sections = tk.export(h)["export"]["sections"]
    assert _ok(tk.apply_artifact(h, arts[2]))
    p = tk.plan(h, arts[3])
    assert p["ok"] and p["result"]["verdict"] != "rejected", p["result"]
    out = tk.apply_artifact(h, arts[3])
    assert _ok(out), out["result"].get("error")
    assert tk.export(h)["export"]["sections"] == rev2_sections  # same configuration; only the revision differs


def test_an_identical_cycle_is_re_applied_after_rollback():
    h, tk, rev1, rev2, reg, mp = _revs()
    a1, a2 = _compile(rev1, None, reg, mp), _compile(rev2, rev1, reg, mp)
    _start(h, tk, rev1, a1)
    assert _ok(tk.apply_artifact(h, a1)) and _ok(tk.apply_artifact(h, a2))
    rev2_hash = tk.export(h)["exportHash"]
    back = tk.rollback(h, a2)
    assert _ok(back), back
    p = tk.plan(h, a2)
    assert p["ok"] and p["result"]["verdict"] != "rejected", p["result"]
    assert _ok(tk.apply_artifact(h, a2))
    assert tk.export(h)["exportHash"] == rev2_hash


def test_a_restored_entity_with_a_different_definition_still_conflicts():
    h, tk, rev1, rev2, reg, mp = _revs()
    a1, a2 = _compile(rev1, None, reg, mp), _compile(rev2, rev1, reg, mp)
    _start(h, tk, rev1, a1)
    assert _ok(tk.apply_artifact(h, a1)) and _ok(tk.apply_artifact(h, a2))
    assert _ok(tk.rollback(h, a2))
    other = copy.deepcopy(rev2)
    next(e for e in other["entities"] if e["id"] == "aa_cyc")["fields"][1]["labels"]["en"] = "Other"
    p = tk.plan(h, _compile(other, rev1, reg, mp))
    assert p["ok"] and p["result"]["verdict"] == "rejected"
    assert "definition_conflict" in {s.get("reasonCode") for s in p["result"]["steps"]}


def test_a_link_field_id_that_starts_with_fields_is_re_planned_after_rollback():
    """Round 3 Low 2: the fake split the pointer on "/fields", so a field id like `fieldset_bb` was cut in the middle."""
    h, tk, rev1, rev2, reg, mp = _revs()
    for e in rev2["entities"]:
        if e["id"] == "aa_cyc":
            e["fields"][0]["id"] = "fieldset_bb"  # the field the split moves (smallest pointer)
    a1, a2 = _compile(rev1, None, reg, mp), _compile(rev2, rev1, reg, mp)
    assert any(s["kind"] == "field.add" and s["pointer"].endswith("/fields/fieldset_bb") for s in a2["steps"])
    _start(h, tk, rev1, a1)
    assert _ok(tk.apply_artifact(h, a1)) and _ok(tk.apply_artifact(h, a2))
    assert _ok(tk.rollback(h, a2))
    p = tk.plan(h, a2)
    assert p["ok"] and p["result"]["verdict"] != "rejected", p["result"]


# ------------------------------------------------------------------ finding 3: bounded work on a dense graph
def _old_closing_links(by_id):
    """The round-1 algorithm, kept as the reference: the smallest-pointer edge on any cycle, one at a time."""
    hard, _ = _edges(by_id)
    out = []
    while True:
        after = _graph(by_id, hard, [])
        on_cycle = [edge for edge in hard if _reaches(after, edge[2], edge[1])]
        if not on_cycle:
            return sorted(out)
        out.append(on_cycle[0])
        hard.remove(on_cycle[0])


def test_the_split_picks_the_same_links_as_the_reference_on_random_graphs():
    rnd = random.Random(391)
    for _ in range(60):
        ids = [f"e{i}" for i in range(rnd.randint(2, 9))]
        steps = [_ent(e, *[t for t in ids if t != e and rnd.random() < 0.35]) for e in ids]
        by_id = {s["subject"]["id"]: s for s in steps}
        assert sorted(_closing_links(by_id)) == _old_closing_links(by_id)


def test_a_dense_mutually_linked_group_splits_fast():
    # 40 entities: about 0.2 s here, the round-1 algorithm about 14 s; a 10 s bound keeps that guard without
    # flaking on a slow runner (#391 line-by-line item 36).
    ids = [f"e{i:02d}" for i in range(40)]
    steps = [_ent(e, *[t for t in ids if t != e]) for e in ids]  # 1560 Link fields, all on cycles
    t0 = time.perf_counter()
    out, issues = order_by_links(steps)
    assert time.perf_counter() - t0 < 10.0 and issues == []
    adds = [s["subject"]["id"] for s in out if s["kind"] == "entity.add"]
    assert len([s for s in out if s["kind"] == "field.add"]) == 780  # half the Links move; the rest form a DAG
    pos = {e: i for i, e in enumerate(adds)}
    for s in out:
        if s["kind"] == "entity.add":
            for f in s["params"]["definition"]["fields"]:
                assert pos[f["target"]] < pos[s["subject"]["id"]]
