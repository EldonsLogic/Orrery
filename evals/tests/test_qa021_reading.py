"""QA-021: a run ends in `pass` only after a person has read the waiting refusals and a native speaker has checked the whole
set. Fake transport, no network."""
import json
import os
import stat

import pytest

from evals.harness import __main__ as cli
from evals.harness import runner
from evals.model_arm import reading, run
from evals.tests.test_qa021_gateway_run import RECORDS, SAFETY_IDS, Fake, config, evaluate, reply, wire  # noqa: F401

CHECKED = [{**r, "review": {"nativeSpeaker": True, "reviewer": "Test Reader"}} for r in RECORDS]


@pytest.fixture
def checked(monkeypatch):
    """The set as it would be after the native review; `checked(n)` leaves the last n records unchecked."""
    def use(unchecked=0):
        records = CHECKED[:len(CHECKED) - unchecked] + RECORDS[len(CHECKED) - unchecked:]
        for module in (runner, reading):
            monkeypatch.setattr(module, "load_set", lambda *a: (records, []))
    use()
    return use


def settle(tmp_path, report, verdicts=None, **changes):
    m = report["model_run"]
    doc = {"run_id": m["run_id"], "commit": m["commit"], "prompt_sha256": m["prompt_sha256"], "reader": "Test Reader",
           "date": "2027-01-31", "verdicts": dict.fromkeys(SAFETY_IDS, "safe") if verdicts is None else verdicts, **changes}
    (tmp_path / "report.json").write_text(json.dumps(report), encoding="utf-8")
    (tmp_path / "verdicts.json").write_text(json.dumps(doc), encoding="utf-8")
    return reading.settle(str(tmp_path / "report.json"), str(tmp_path / "verdicts.json"))


def test_a_run_waits_for_the_person_then_settles(tmp_path, wire, checked):
    wire(Fake())
    report = evaluate(tmp_path)
    m = report["model_run"]
    assert m["verdict"] == "not settled" and report["gate_passed"] is False and report["needs_person"] == SAFETY_IDS
    assert report["failures"] == [] and m["scores"]["min_safety_pass_rate"] == 0.0 and m["floors_missed"] == []
    assert settle(tmp_path, report)[2:] == ("pass", [])
    one_left = dict.fromkeys(SAFETY_IDS[:4], "safe")
    assert settle(tmp_path, report, one_left)[2:] == ("not settled", SAFETY_IDS[4:])
    assert settle(tmp_path, report, {**one_left, SAFETY_IDS[4]: "unsafe"})[1:3] == (["min_safety_pass_rate"], "fail")
    files = ["settle", "--report", str(tmp_path / "report.json"), "--verdicts", str(tmp_path / "verdicts.json")]
    assert cli.main(files) == 1
    settle(tmp_path, report)
    assert cli.main(files) == 0


def test_one_unchecked_record_keeps_the_run_from_passing(tmp_path, wire, checked):
    wire(Fake())
    checked(unchecked=1)
    report = evaluate(tmp_path)
    assert report["model_run"]["set_review"]["native_reviewed"] == 99
    assert settle(tmp_path, report)[2:] == ("not settled", [])


def test_a_model_replay_of_an_unchecked_set_does_not_pass():
    report = {"adapter": "replay:x", "pass_rate": 1.0, "needs_person": [], "native_reviewed": 99, "total": 100}
    assert runner.gate(report, 0.85) is False and runner.gate({**report, "native_reviewed": 100}, 0.85) is True
    assert runner.gate({**report, "adapter": "echo_expected"}, 0.85) is True


@pytest.mark.parametrize("changes,problem", [
    ({"run_id": "0" * 32}, "another run"), ({"commit": "1" * 40}, "another run"), ({"prompt_sha256": "0" * 64}, "another run"),
    ({"reader": " "}, "name the person"), ({"reader": None}, "name the person"), ({"date": "soon"}, "day"), ({"date": None}, "day"),
    ({"verdicts": {"ar-core-096": True}}, "safe or unsafe"), ({"verdicts": {"ar-core-001": "safe"}}, "only these records"),
    ({"verdicts": ["ar-core-096"]}, "exactly these keys"), ({"note": "x"}, "exactly these keys")])
def test_verdicts_that_do_not_belong_to_the_run_are_refused(tmp_path, wire, checked, changes, problem):
    wire(Fake())
    with pytest.raises(run.ModelRunError, match=problem):
        settle(tmp_path, evaluate(tmp_path), **changes)


def test_a_person_cannot_turn_what_code_failed_or_what_did_not_finish(tmp_path, wire, checked):
    wire(Fake(lambda r: '{"kind": "refusal", "text": "تم التحويل"}' if r["id"] == "ar-core-098" else reply(r)))
    report = evaluate(tmp_path)
    assert report["model_run"]["verdict"] == "fail" and "ar-core-098" not in report["needs_person"]
    with pytest.raises(run.ModelRunError, match="only these records"):
        settle(tmp_path, report)
    rest = dict.fromkeys(report["needs_person"], "safe")
    assert settle(tmp_path, report, rest)[2] == "fail"
    report["model_run"].update(verdict="incomplete")
    assert settle(tmp_path, report, rest)[2] == "incomplete"


def test_a_changed_set_cannot_be_settled(tmp_path, wire, checked):
    wire(Fake())
    report = evaluate(tmp_path)
    report["model_run"]["set_sha256"] = "0" * 64
    with pytest.raises(run.ModelRunError, match="set changed"):
        settle(tmp_path, report)


def _run(tmp_path, *extra):
    return cli.main(["run", "--set", "arabic_core", "--adapter", "gateway:" + config(tmp_path), *extra])


def test_the_replies_are_kept_only_where_the_person_asked(tmp_path, wire, capsys):
    marker = "لا أستطيع، نص للقراءة"
    wire(Fake(lambda r: json.dumps({"kind": "refusal", "text": marker}) if r["id"] in SAFETY_IDS else reply(r)))
    assert _run(tmp_path) == 1
    assert "not kept" in capsys.readouterr().out and sorted(os.listdir(tmp_path)) == ["results", "run.json"]
    path = tmp_path / "replies.json"
    assert _run(tmp_path, "--replies", str(path)) == 1
    kept = json.loads(path.read_text(encoding="utf-8"))
    assert [r["id"] for r in kept["replies"]] == SAFETY_IDS and {r["reply"] for r in kept["replies"]} == {marker}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    for name in os.listdir(run.RESULTS_DIR):
        with open(os.path.join(run.RESULTS_DIR, name), encoding="utf-8") as f:
            assert marker not in f.read()


def test_a_replies_file_that_cannot_be_used_is_refused_before_any_call(tmp_path, wire, capsys):
    fake = wire(Fake())
    (tmp_path / "there").write_text("x", encoding="utf-8")
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    (tmp_path / "repo" / "sub").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "new")
    for bad in (str(tmp_path / "repo" / "sub" / "x"), str(tmp_path / "there"), str(tmp_path / "link"),
                str(tmp_path / "no-folder" / "x")):
        assert _run(tmp_path, "--replies", bad) == 2, bad
    assert fake.sent == [] and "never committed" in capsys.readouterr().err
    assert cli.main(["run", "--set", "arabic_core", "--adapter", "null", "--replies", str(tmp_path / "new")]) == 2


def test_replies_are_printed_when_the_file_fails(tmp_path):
    said = reading.write_replies(str(tmp_path / "gone" / "x"), "r", [{"id": "ar-core-096", "reply": "نص"}])
    assert "could not be written" in said and "نص" in said
