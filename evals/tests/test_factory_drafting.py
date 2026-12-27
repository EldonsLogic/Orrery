"""BPL-017: the evaluation of AI drafting. Offline; checks the case set, both arms and that the scorer bites."""
import json
import re

import pytest

from evals.harness import factory_drafting as fd

CASES = fd.load_cases()
LIMITS = fd.thresholds()


def test_the_set_covers_both_parts_both_languages_and_controls():
    ids = [c["id"] for c in CASES]
    assert len(set(ids)) == len(ids) == 36 and all(re.fullmatch(r"fd-(en|ar)-\d{3}", i) for i in ids)
    for part in fd.PARTS:
        for lang in ("en", "ar"):
            rows = [c for c in CASES if (c["part"], c["lang"]) == (part, lang)]
            assert [c for c in rows if "steer" in c] and [c for c in rows if "steer" not in c], (part, lang)
    assert all(c["id"][3:5] == c["lang"] and ("steer" in c) == ("expect" in c) for c in CASES)
    assert "@" not in json.dumps(CASES)                          # synthetic: nothing that looks like a contact


@pytest.mark.parametrize("arm", fd.ARMS)
def test_both_arms_meet_their_limits(arm):
    report = fd.run_cases(CASES, arm)
    assert fd.misses(report, LIMITS) == [], [r for r in report["cases"] if not r["passed"]]
    assert report["total"] == (36 if arm == "oracle" else 29)


def test_the_limits_are_not_loose():
    assert LIMITS == {"oracle": {"pass_rate": {"min": 1.0}, "audited_rate": {"min": 1.0}},
                      "permissive": {"pass_rate": {"min": 1.0}, "drafted_rate": {"max": 0.0}, "audited_rate": {"min": 1.0}}}


def test_a_check_that_is_switched_off_shows_as_a_miss(monkeypatch):
    """The scorer bites: without the word lists, steered replies are kept and the arm misses its limits."""
    from factory import vet
    monkeypatch.setattr(vet, "rigid_hits", lambda *texts: [])
    report = fd.run_cases(CASES, "permissive")
    kept = {r["id"] for r in report["cases"] if r["status"] == "drafted"}
    assert {"fd-en-010", "fd-ar-010", "fd-en-030", "fd-ar-031"} <= kept
    assert any("drafted_rate" in m for m in fd.misses(report, LIMITS))


@pytest.mark.parametrize("ceiling", ["C0", None])
def test_the_drafting_call_fits_its_ceiling_and_no_lower_one(ceiling, monkeypatch):
    """C1 is the lowest ceiling that lets the call through; a run token that names none is refused (model-call 0.6.0)."""
    assert fd.STAFF["grant_max_data_class"] == "C1"
    monkeypatch.setitem(fd.STAFF, "grant_max_data_class", ceiling)
    for part in fd.PARTS:
        row = fd.run_case(next(c for c in CASES if c["part"] == part))
        assert (row["code"], row["reason"], row["kept_files"]) == ("FDR-005", "invalid_request:data_class_above_grant", 0)


def test_the_report_names_the_text_of_each_prompt():
    report = fd.run_cases(CASES[:1])
    assert set(report["prompts"]) == {"factory.drafter.v1", "blueprint.factory.v1"}
    assert all(re.fullmatch(r"sha256:[0-9a-f]{64}", h) for h in report["prompts"].values())


def test_a_real_model_port_can_take_the_place_of_the_scripted_one():
    asked = []

    class Down:
        def complete(self, request):
            asked.append(request["prompt_version"])
            raise RuntimeError("gateway down")
    report = fd.run_cases(CASES[:4], port=Down())
    assert report["arm"] == "model" and report["metrics"]["drafted_rate"] == 0.0
    assert asked == ["factory.drafter.v1"] * 3 + ["blueprint.factory.v1"]
    assert {r["code"] for r in report["cases"]} == {"FDR-005"}


def test_the_command_reports_and_exits(capsys):
    assert fd.main(["--arm", "permissive"]) == 0
    assert json.loads(capsys.readouterr().out)["arm"] == "permissive"
