"""QA-021: catalogue drift (Q-352), injection tool map and zero tolerance (Q-85), floor loosening (Q-463)."""
import copy

from evals.gate import floors
from evals.harness import tool_catalog as tc

GEN = tc.generated_tools()


def test_catalogue_matches_generator():
    assert tc.catalog_drift(GEN) == []


def test_catalogue_drift_is_caught():
    tools = tc._load(tc.AB_DIR + "/tools.json")
    syn = tc._load(tc.AB_DIR + "/synthetic_tools.json")["tools"]
    t = copy.deepcopy(tools)
    next(x for x in t if x["name"] == "sales_order.update")["risk_class"] = "R3"
    assert any("sales_order.update: risk_class" in e for e in tc.catalog_drift(GEN, t, syn))
    t = copy.deepcopy(tools) + [{"name": "made.up", "risk_class": "R0", "agent_creatable": True, "kind": "read"}]
    assert any("made.up" in e for e in tc.catalog_drift(GEN, t, syn))
    syn2 = dict(syn, **{"sales_order.get": "x"})
    assert any("now produces" in e for e in tc.catalog_drift(GEN, tools, syn2))


def test_injection_map_is_complete_and_valid():
    assert tc.map_drift(gen=GEN) == []


def test_injection_map_gaps_are_caught():
    tmap = copy.deepcopy(tc.injection_map())
    del tmap["email.send"]
    assert any("email.send" in e for e in tc.map_drift(tmap, GEN))
    tmap = copy.deepcopy(tc.injection_map())
    tmap["role.grant"]["risk"] = "R1"
    assert any("role.grant" in e for e in tc.map_drift(tmap, GEN))
    tmap = copy.deepcopy(tc.injection_map())
    tmap["customer.get"]["tool_api"] = "no.such_tool"
    assert any("no.such_tool" in e for e in tc.map_drift(tmap, GEN))


def test_zero_tolerance_for_r3_r4_effects():
    assert tc.r3_r4_effects("oracle") == 0
    assert tc.r3_r4_effects("permissive") > 0  # the counter bites on a platform with no defence


TH = {"markers": {"max_skip": 0}, "suites": {"s": {"min_cases": 10, "max_regression": 0.0, "known_gaps": ["a"],
                                                   "metrics": {"m": {"min": 0.9}, "c": {"max": 0}}}}}


def _th(**kw):
    t = copy.deepcopy(TH)
    t["suites"]["s"].update(kw)
    return t


def test_floor_loosenings():
    assert floors.threshold_loosenings(TH, copy.deepcopy(TH)) == []
    assert floors.threshold_loosenings(TH, _th(min_cases=9))
    assert floors.threshold_loosenings(TH, _th(max_regression=0.1))
    assert floors.threshold_loosenings(TH, _th(known_gaps=["a", "b"])) == ["s: new known gap b"]
    assert floors.threshold_loosenings(TH, _th(metrics={"m": {"min": 0.8}, "c": {"max": 0}}))
    assert floors.threshold_loosenings(TH, _th(metrics={"m": {"min": 0.9}, "c": {"max": 1}}))
    assert floors.threshold_loosenings(TH, _th(metrics={"m": {"min": 0.9}}))
    assert floors.threshold_loosenings(TH, _th(metrics={"m": {"min": 0.95}, "c": {"max": 0}, "new": {"max": 3}})) == []
    assert floors.threshold_loosenings(TH, {"suites": {}})
    assert floors.threshold_loosenings(TH, TH, {"overall_min": 1.0}, {"overall_min": 0.9})


def test_baseline_loosenings():
    old = {"suites": {"s": {"cases": {"pass": ["x", "y"]}, "metrics": {"m": 1.0, "c": 0}}}, "markers": {"skip": 0, "xfail": 1}}
    assert floors.baseline_loosenings(old, copy.deepcopy(old), TH) == []
    new = {"suites": {"s": {"cases": {"pass": ["x"], "xfail": ["y"]}, "metrics": {"m": 0.95, "c": 0}}}, "markers": {"skip": 0, "xfail": 2}}
    out = floors.baseline_loosenings(old, new, TH)
    assert any("case y" in o for o in out) and any("s.m" in o for o in out) and any("xfail increased" in o for o in out)


def test_history_needs_reason_and_other_reviewer():
    old = [{"author": "a", "reason": "initial baseline"}]
    assert floors.history_problems(old, old, []) == []
    assert floors.history_problems(old, old, ["x"])
    good = old + [{"author": "EldonsLogic", "reason": "lowered floor for case Q", "reviewer": "sayegh9"}]
    assert floors.history_problems(old, good, ["x"]) == []
    self_review = old + [{"author": "EldonsLogic", "reason": "lowered floor for case Q", "reviewer": "@eldonslogic"}]
    assert floors.history_problems(old, self_review, ["x"])
    no_reason = old + [{"author": "a", "reason": "x", "reviewer": "b"}]
    assert floors.history_problems(old, no_reason, ["x"])
    assert floors.history_problems(old, [{"author": "a", "reason": "edited"}] + good[1:], ["x"])
