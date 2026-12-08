"""BPL-079 (ADR-0075 known limit, partner's #391 round-3 Medium): an incremental field.add that closes a hard Link
cycle between entities that already exist, and the same revision compiled with no base (a Studio rebuild), agree.
Without `features.splitLinkCycles` both refuse CMP-ART-007; with it both compile and apply. Synthetic data only."""
import copy

import cmp_helpers as H
from compiler import compile_blueprint
from test_cmp_incremental import _fake, _inputs
from test_cmp_link_order import _cyc, _cyc2

SPLIT = {"splitLinkCycles": True}
NO_FEATURE = (None, {}, {"splitLinkCycles": False})


def _link(bp, eid, tgt):
    next(e for e in bp["entities"] if e["id"] == eid)["fields"].append(
        {"id": "to_" + tgt, "type": "link", "target": tgt, "labels": {"ar": "س", "en": "Ref"}})


def _revs(adapter_id=None):
    """rev 1: aa_cyc -> bb_cyc (no cycle). rev 2: adds bb_cyc -> aa_cyc, closing the cycle with one field.add."""
    rev1, reg, mp = _inputs(adapter_id)
    rev1["entities"] += [_cyc("bb_cyc"), _cyc("aa_cyc")]
    _link(rev1, "aa_cyc", "bb_cyc")
    rev2 = copy.deepcopy(rev1)
    rev2["meta"]["revision"] = 2
    _link(rev2, "bb_cyc", "aa_cyc")
    return rev1, rev2, reg, mp


def _run(bp, reg, mp, base, features):
    return compile_blueprint(bp, reg, mp, environment="sandbox", base=base, adapter_features=features)


def test_without_the_feature_the_incremental_close_and_the_rebuild_both_refuse():
    rev1, rev2, reg, mp = _revs()
    assert _run(rev1, reg, mp, None, None).ok  # no cycle yet: no feature needed
    for features in NO_FEATURE:
        inc, full = _run(rev2, reg, mp, rev1, features), _run(rev2, reg, mp, None, features)
        assert H.codes(inc) == H.codes(full) == {"CMP-ART-007"}
        assert [i.path for i in inc.errors] == ["/entities/bb_cyc/fields/to_aa_cyc"]  # the Link this change adds


def test_with_the_feature_the_incremental_close_and_the_rebuild_both_compile_and_apply():
    h, tk, adapter_id = _fake()
    rev1, rev2, reg, mp = _revs(adapter_id)
    a1, a2 = _run(rev1, reg, mp, None, SPLIT), _run(rev2, reg, mp, rev1, SPLIT)
    full = _run(rev2, reg, mp, None, SPLIT)
    assert a1.ok and a2.ok and full.ok, [str(i) for r in (a1, a2, full) for i in r.errors]
    assert ("field.add", "/entities/bb_cyc/fields/to_aa_cyc") in [(s["kind"], s["pointer"]) for s in a2.artifact["steps"]]
    assert tk.provision(h, blueprint_id=rev1["meta"]["id"], target=a1.artifact["engineTarget"], site_class="sandbox")["ok"]
    for a in (a1.artifact, a2.artifact):
        out = tk.apply_artifact(h, a)
        assert out["ok"] and out["result"]["status"] == "applied"
    incremental = tk.export(h)["export"]["sections"]["entities"]
    # the rebuild on an empty site ends with the same entities and fields
    h2, tk2, _ = _fake()
    assert tk2.provision(h2, blueprint_id=rev2["meta"]["id"], target=full.artifact["engineTarget"],
                         site_class="sandbox")["ok"]
    out = tk2.apply_artifact(h2, full.artifact)
    assert out["ok"] and out["result"]["status"] == "applied"
    rebuilt = tk2.export(h2)["export"]["sections"]["entities"]
    ids = lambda ents: {e["id"]: [f["id"] for f in e["fields"]] for e in ents}  # noqa: E731
    assert ids(incremental) == ids(rebuilt)


def test_a_cycle_already_in_the_base_does_not_refuse_an_unrelated_change():
    """The gate is for the change that closes a cycle: a later revision that only edits a label is not refused."""
    rev1, rev2, reg, mp = _revs()
    rev3 = copy.deepcopy(rev2)
    rev3["meta"]["revision"] = 3
    next(e for e in rev3["entities"] if e["id"] == "aa_cyc")["labels"]["en"] = "Renamed"
    r = _run(rev3, reg, mp, rev2, None)
    assert r.ok, [str(i) for i in r.errors]


def test_retargeting_an_existing_link_onto_a_cycle_refuses_without_the_feature():
    """Not only a new field: changing a Link's target so it closes a cycle is the same close."""
    rev1, _, reg, mp = _revs()
    rev1["entities"].append(_cyc("cc_cyc"))
    _link(rev1, "bb_cyc", "cc_cyc")
    rev2 = copy.deepcopy(rev1)
    rev2["meta"]["revision"] = 2
    f = next(f for e in rev2["entities"] if e["id"] == "bb_cyc" for f in e["fields"] if f["id"] == "to_cc_cyc")
    f["target"] = "aa_cyc"
    r = _run(rev2, reg, mp, rev1, None)
    assert not r.ok and "CMP-ART-007" in H.codes(r)


def test_a_cycle_through_a_new_entity_and_an_existing_one_refuses_at_the_existing_link():
    """aa_cyc exists; the change adds cc_new -> aa_cyc and aa_cyc -> cc_new. The new entity needs no split in the
    incremental compile (its target exists), but the rebuild splits it, so the existing entity's new Link refuses."""
    rev1, reg, mp = _inputs()
    rev1["entities"].append(_cyc("aa_cyc"))
    rev2 = copy.deepcopy(rev1)
    rev2["meta"]["revision"] = 2
    rev2["entities"].append(_cyc2("cc_new", "aa_cyc"))
    _link(rev2, "aa_cyc", "cc_new")
    r = _run(rev2, reg, mp, rev1, None)
    assert H.codes(r) == {"CMP-ART-007"} and [i.path for i in r.errors] == ["/entities/aa_cyc/fields/to_cc_new"]
    assert H.codes(_run(rev2, reg, mp, None, None)) == {"CMP-ART-007"}
    assert _run(rev2, reg, mp, rev1, SPLIT).ok
