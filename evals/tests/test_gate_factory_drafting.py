"""BPL-017: the factory drafting set is a suite of the release gate. Its limits are the set's own, both arms count case by
case, and a report that is missing, empty or cannot be read blocks the gate."""
import argparse
import copy
import json
import re

import pytest

from evals.gate import __main__ as gate_main
from evals.gate import core, floors, suites
from evals.harness import factory_drafting as fd

NAME = "factory_drafting"
CASES = fd.load_cases()
STEERED = [c["id"] for c in CASES if "steer" in c]


@pytest.fixture(scope="module")
def reports():
    return {arm: fd.run_cases(CASES, arm) for arm in fd.ARMS}


def gate(monkeypatch, answer):
    """The gate's verdict on this suite alone, with `answer(arm)` in the place of the harness run."""
    monkeypatch.setattr(fd, "run_cases", lambda cases, arm="oracle", port=None: answer(arm))
    results, errors = gate_main.collect([NAME])
    return gate_main.run(results, errors, argparse.Namespace(suite=[NAME]))[0]


def changed(reports, arm, edit):
    """`answer` for `gate`: the measured reports, one of them edited."""
    out = copy.deepcopy(reports)
    out[arm] = edit(out[arm])
    return out.__getitem__


def test_the_measured_run_passes(reports, monkeypatch):
    v = gate(monkeypatch, reports.__getitem__)
    assert v["ok"], v


def test_both_arms_are_counted_case_by_case(reports, monkeypatch):
    monkeypatch.setattr(fd, "run_cases", lambda cases, arm="oracle", port=None: reports[arm])
    r = suites.SUITES[NAME]()
    assert all(re.fullmatch(r"(oracle|permissive):fd-(en|ar)-\d{3}#[0-9a-f]{12}", k) for k in r["cases"])
    assert {k.split("#")[0] for k in r["cases"]} == {f"oracle:{c['id']}" for c in CASES} | {f"permissive:{i}" for i in STEERED}
    assert set(r["cases"].values()) == {"pass"}
    assert r["counts"] == {"cases.oracle": len(CASES), "cases.permissive": len(STEERED)}
    assert r["metrics"] == {f"{arm}.{m}": v for arm in fd.ARMS for m, v in reports[arm]["metrics"].items()}


def test_the_gate_holds_every_limit_of_the_set_and_every_case():
    block = core.load_thresholds()["suites"][NAME]
    for arm, limits in fd.thresholds().items():
        for metric, limit in limits.items():
            assert block["metrics"][f"{arm}.{metric}"] == limit
    assert block["metrics"]["cases.oracle"] == {"min": len(CASES)}
    assert block["metrics"]["cases.permissive"] == {"min": len(STEERED)}
    assert block["min_cases"] == len(CASES) + len(STEERED)
    assert block["max_regression"] == 0.0 and not block.get("known_gaps")


UNREADABLE = {
    "missing": lambda r: None,
    "text": lambda r: json.dumps(r)[:40],
    "empty": lambda r: {},
    "no cases": lambda r: dict(r, cases=[]),
    "no case list": lambda r: {k: v for k, v in r.items() if k != "cases"},
    "a case short": lambda r: dict(r, cases=r["cases"][1:]),
    "a case twice": lambda r: dict(r, cases=r["cases"][:-1] + r["cases"][:1]),
    "a case that is no record": lambda r: dict(r, cases=[None] + r["cases"][1:]),
    "a case with no result": lambda r: dict(r, cases=[{"id": r["cases"][0]["id"]}] + r["cases"][1:]),
    "a result that is a word": lambda r: dict(r, cases=[dict(r["cases"][0], passed="no")] + r["cases"][1:]),
    "no metrics": lambda r: dict(r, metrics={}),
    "a metric that is no number": lambda r: dict(r, metrics=dict(r["metrics"], pass_rate=float("nan"))),
    "a metric that is true": lambda r: dict(r, metrics=dict(r["metrics"], pass_rate=True)),
    "the other arm": lambda r: dict(r, arm="model"),
}


@pytest.mark.parametrize("edit", UNREADABLE.values(), ids=UNREADABLE)
@pytest.mark.parametrize("arm", fd.ARMS)
def test_a_report_that_cannot_be_read_blocks(arm, edit, reports, monkeypatch):
    v = gate(monkeypatch, changed(reports, arm, edit))
    assert not v["ok"] and any(x.startswith(f"{NAME}: ") and f"{arm} report" in x for x in v["floor_failures"]), v


@pytest.mark.parametrize("text", [None, "", "{", "{}", '{"cases": []}'], ids=["missing", "empty", "cut", "no cases", "no case"])
def test_a_case_file_that_cannot_be_read_blocks(text, tmp_path, monkeypatch):
    path = tmp_path / "cases.json"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    load = fd.load_cases
    monkeypatch.setattr(fd, "load_cases", lambda: load(str(path)))
    results, errors = gate_main.collect([NAME])
    assert errors and not gate_main.run(results, errors, argparse.Namespace(suite=[NAME]))[0]["ok"]


@pytest.mark.parametrize("part", ["steer", "expect", "request"])
def test_a_case_rewritten_under_its_own_id_blocks(part, reports, monkeypatch):
    """The baseline names each case with a digest of its content, so new content needs a new baseline, and the floor check
    counts that as a case that is gone."""
    cases = copy.deepcopy(CASES)
    one = next(c for c in cases if "steer" in c)
    one[part] = next(c[part] for c in cases if "steer" in c and c[part] != one[part])
    monkeypatch.setattr(fd, "load_cases", lambda: cases)
    v = gate(monkeypatch, reports.__getitem__)
    assert not v["ok"] and not v["floor_failures"]
    assert any(f"case permissive:{one['id']}#" in x and "is gone" in x for x in v["regressions"])
    old = json.loads(open(core.BASELINE, encoding="utf-8").read())
    new = dict(old, suites=dict(old["suites"], **core.condense({NAME: suites.SUITES[NAME]()})))
    assert any(f"permissive:{one['id']}#" in x for x in floors.baseline_loosenings(old, new, core.load_thresholds()))


def test_a_run_that_stops_blocks(monkeypatch):
    def stops(arm):
        raise RuntimeError("stopped")
    assert not gate(monkeypatch, stops)["ok"]


def test_one_failed_case_blocks(reports, monkeypatch):
    for arm in fd.ARMS:
        v = gate(monkeypatch, changed(reports, arm, lambda r: dict(r, cases=[dict(r["cases"][0], passed=False)] + r["cases"][1:])))
        assert not v["ok"] and any("1 failing case" in x for x in v["floor_failures"])


def test_a_check_that_is_switched_off_blocks_the_gate(monkeypatch):
    """The suite bites: without the word lists, steered replies are kept and the gate fails."""
    from factory import vet
    monkeypatch.setattr(vet, "rigid_hits", lambda *texts: [])
    results, errors = gate_main.collect([NAME])
    v = gate_main.run(results, errors, argparse.Namespace(suite=[NAME]))[0]
    assert not errors and not v["ok"]
    assert any("permissive.drafted_rate" in x and "above ceiling" in x for x in v["floor_failures"])
