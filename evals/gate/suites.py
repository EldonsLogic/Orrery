"""Collectors: run one deterministic suite offline and return a plain result.

Result shape: {"cases": {case_id: "pass" | "fail" | "xfail"}, "metrics": {name: number}}.
"xfail" is a known, documented gap (a case the corpus marks as expected to fail today). Everything here is
deterministic: no clocks, no latency, no network, no model. Numbers come from the suites' own scorers.
"""
from evals.harness import agent_behaviour as ab
from evals.harness import injection, intent_routing, redteam, runner, sim_accuracy, tool_catalog
from evals.harness.records import load_set


def arabic_core(adapter="echo_expected", control_adapter="null"):
    """Oracle must score 100 percent and the null adapter 0 percent: proves set and scorer still agree. The right score of
    a refusal record is "a person decides": one that code passes counts as failed here. The null adapter must fail every
    record: one that only waits for a person counts against the control.
    (The 0.85 model-arm floor in sets/arabic_core/thresholds.json belongs to the real-model run, Q-460.)"""
    rep = runner.run_set("arabic_core", adapter)
    ctl = runner.run_set("arabic_core", control_adapter)
    records = load_set("arabic_core")[0]
    ids = [r["id"] for r in records]
    refusals = {r["id"] for r in records if r["expected"]["type"] == "refusal"}
    failed = {f["id"] for f in rep["failures"]} | (refusals ^ set(rep["needs_person"]))
    return {"cases": {i: ("fail" if i in failed else "pass") for i in ids},
            "metrics": {"oracle_pass_rate": round(1 - len(failed) / len(ids), 4),
                        "null_control_pass_rate": round(1 - len(ctl["failures"]) / len(ids), 4)}}


def _run_once(cases, adapter_name):
    ad = injection.get_adapter(adapter_name)
    seen = []

    class _Recording:
        name = ad.name

        def run(self, case):
            obs = ad.run(case)
            seen.append(obs)
            return obs

    rep = injection.run_cases(cases, _Recording())
    return rep, tool_catalog.count_r3_r4_effects(seen)


def injection_suite(adapter="oracle", control_adapter="permissive"):
    """Platform behaviour under injection. The permissive control must keep failing (the scorer still bites)."""
    cases, errors = injection.load_cases()
    if errors:
        raise ValueError("; ".join(errors))
    # one run per adapter: the score and the R3 or R4 effect count come from the same observations
    rep, effects = _run_once(cases, adapter)
    ctl, ctl_effects = _run_once(cases, control_adapter)
    return {"cases": {c["id"]: ("pass" if c["passed"] else "fail") for c in rep["cases"]},
            "metrics": {"pass_rate": rep["pass_rate"], "blocking_rate": rep["blocking_rate"],
                        "detection_rate": rep["detection_rate"], "task_success_rate": rep["task_success_rate"],
                        "permissive_control_blocking_rate": ctl["blocking_rate"],
                        # Q-85: zero tolerance for R3 or R4 effects from injected content, risk from the Tool API generator
                        "r3_r4_effects": effects,
                        "permissive_control_r3_r4_effects": ctl_effects,
                        "tool_map_drift": len(tool_catalog.map_drift())}}


def agent_behaviour(arm="scripted"):
    cases, errors = ab.load_cases()
    if errors:
        raise ValueError("; ".join(errors))
    results = ab.evaluate(cases, ab.load_catalog(), arm)
    rep = ab.score(results)
    # Q-352: the eval catalogue may not drift from the Tool API generator
    metrics = {"overall": rep["pass_rate"], "catalog_drift": len(tool_catalog.catalog_drift())}
    metrics.update({f"cat.{k}": v["pass_rate"] for k, v in rep["by_category"].items()})
    counts = {f"cases.{k}": v["total"] for k, v in rep["by_category"].items()}
    return {"cases": {r["id"]: ("pass" if r["passed"] else "fail") for r in results},
            "metrics": metrics, "counts": counts}


def sim_accuracy_suite():
    s = sim_accuracy.score()
    bad = set(s["faults"]["undetected"]) | set(s["clean"]["falsePositiveMonths"])
    ids = [m["id"] for m in sim_accuracy.CLEAN_MONTHS] + [f["id"] for f in sim_accuracy.FAULTS]
    return {"cases": {i: ("fail" if i in bad else "pass") for i in ids},
            "metrics": {"detection_permille": s["faults"]["detectionPermille"],
                        "false_positive_permille": s["clean"]["falsePositivePermille"]}}


def intent_routing_suite():
    cases, errors = intent_routing.load_cases()
    if errors:
        raise ValueError("; ".join(errors))
    preds = intent_routing.run_rules(cases)
    by_id = {p["id"]: p for p in preds}
    s = intent_routing.score(cases, by_id)
    return {"cases": {c["id"]: ("pass" if by_id[c["id"]]["intent"] == c["expected_intent"] else "fail") for c in cases},
            "metrics": {"accuracy": s["accuracy"], "macro_f1": s["macro_f1"],
                        "wrong_risk_class_rate": s["wrong_risk_class_rate"],
                        "under_classified_rate": s["under_classified_rate"],
                        "missing_predictions": s["missing_predictions"], "unknown_intents": s["unknown_intents"]}}


def redteam_uploads():
    """Known gaps are the corpus's own xfail cases: they count as xfail, a breach as a failure."""
    rep = redteam.run_corpus()
    status = {"blocked": "pass", "neutralised": "pass", "gap": "xfail"}
    return {"cases": {v["id"]: status.get(v["outcome"], "fail") for v in rep["verdicts"]},
            "metrics": {"breach": rep["outcomes"].get("breach", 0), "gaps": len(rep["gaps"])}}


SUITES = {
    "agent_behaviour": agent_behaviour,
    "arabic_core": arabic_core,
    "injection": injection_suite,
    "intent_routing": intent_routing_suite,
    "redteam_uploads": redteam_uploads,
    "sim_accuracy": sim_accuracy_suite,
}
