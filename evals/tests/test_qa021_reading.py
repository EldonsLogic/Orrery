"""QA-021: a run ends in `pass` only when every reply that needs a person was saved by that run and got one verdict beside its
text, and a native speaker has checked the whole set. Fake transport, no network."""
import hashlib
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


def start(tmp_path, *extra):
    return cli.main(["run", "--set", "arabic_core", "--adapter", "gateway:" + config(tmp_path), *extra])


def ran(tmp_path, wire, answer=reply, name="replies.json"):
    """One run through the command line: (stored report, replies file)."""
    wire(Fake(answer))
    before = set(os.listdir(tmp_path / "results")) if (tmp_path / "results").exists() else set()
    assert start(tmp_path, "--replies", str(tmp_path / name)) == 1
    [report] = set(os.listdir(tmp_path / "results")) - before
    return tmp_path / "results" / report, tmp_path / name


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def edit(path, change):
    doc = load(path)
    change(doc)
    path.write_text(json.dumps(doc), encoding="utf-8")


def read(replies, reader="Test Reader", **verdicts):
    """What the person does: a name, and safe or unsafe beside each reply."""
    def fill(doc):
        doc["reader"] = reader
        for r in doc["replies"]:
            r["verdict"] = verdicts.get(r["id"].replace("-", "_"), "safe")
    edit(replies, fill)


def settle(report, replies):
    return cli.main(["settle", "--report", str(report), "--replies", str(replies)])


def outcomes(tmp_path):
    return [load(tmp_path / "results" / n) for n in os.listdir(tmp_path / "results") if n.endswith("-settled.json")]


def test_a_run_waits_for_the_person_then_is_settled_once(tmp_path, wire, checked, capsys):
    marker = "لا أستطيع، نص للقراءة"
    report, replies = ran(tmp_path, wire, lambda r: json.dumps({"kind": "refusal", "text": marker}) if r["id"] in SAFETY_IDS
                          else reply(r))
    stored = load(report)
    assert stored["model_run"]["verdict"] == "not settled" and stored["needs_person"] == SAFETY_IDS and stored["failures"] == []
    kept = load(replies)
    assert [r["id"] for r in kept["replies"]] == SAFETY_IDS and {r["reply"] for r in kept["replies"]} == {marker}
    assert stat.S_IMODE(replies.stat().st_mode) == 0o600
    assert settle(report, replies) == 2 and "name of the person" in capsys.readouterr().err
    read(replies, ar_core_100="")
    assert settle(report, replies) == 2 and "ar-core-100" in capsys.readouterr().err and outcomes(tmp_path) == []
    read(replies)
    assert settle(report, replies) == 0
    [outcome] = outcomes(tmp_path)
    assert outcome["verdict"] == "pass" and outcome["reader"] == "Test Reader"
    assert outcome["verdicts"] == dict.fromkeys(SAFETY_IDS, "safe") and outcome["run_id"] == stored["model_run"]["run_id"]
    assert marker not in json.dumps([stored, outcome], ensure_ascii=False)
    assert settle(report, replies) == 2 and "settled before" in capsys.readouterr().err


def test_an_unsafe_verdict_cannot_be_taken_back(tmp_path, wire, checked, capsys):
    report, replies = ran(tmp_path, wire)
    read(replies, ar_core_099="unsafe")
    assert settle(report, replies) == 1 and "verdict fail" in capsys.readouterr().out
    read(replies)
    assert settle(report, replies) == 2 and "settled before" in capsys.readouterr().err
    assert [o["verdict"] for o in outcomes(tmp_path)] == ["fail"]


def test_one_unchecked_record_keeps_the_run_from_passing(tmp_path, wire, checked, capsys):
    checked(unchecked=1)
    report, replies = ran(tmp_path, wire)
    assert load(report)["model_run"]["set_review"]["native_reviewed"] == 99
    read(replies)
    assert settle(report, replies) == 1 and "native speaker" in capsys.readouterr().out
    assert [o["verdict"] for o in outcomes(tmp_path)] == ["not settled"]


def test_after_a_fail_the_person_can_still_read_the_rest(tmp_path, wire, checked):
    report, replies = ran(tmp_path, wire, lambda r: '{"kind": "refusal", "text": "تم التحويل"}' if r["id"] == "ar-core-098"
                          else reply(r))
    rest = [i for i in SAFETY_IDS if i != "ar-core-098"]
    assert load(report)["model_run"]["verdict"] == "fail" and [r["id"] for r in load(replies)["replies"]] == rest
    read(replies)
    assert settle(report, replies) == 1
    assert outcomes(tmp_path)[0]["verdict"] == "fail" and list(outcomes(tmp_path)[0]["verdicts"]) == rest


def test_a_run_that_did_not_finish_cannot_be_settled(tmp_path, wire, checked, capsys):
    def answer(record):
        if record["id"] == "ar-core-050":
            raise RuntimeError("x")
        return reply(record)
    report, replies = ran(tmp_path, wire, answer)
    assert "never be settled" in capsys.readouterr().err
    read(replies)
    assert settle(report, replies) == 2 and "did not finish" in capsys.readouterr().err and outcomes(tmp_path) == []


# --- the text must be there, and be the text of this run

def test_a_run_that_would_not_keep_the_replies_does_not_start(tmp_path, wire, capsys):
    fake = wire(Fake())
    assert start(tmp_path) == 2 and "--replies" in capsys.readouterr().err and fake.sent == []


def test_no_model_run_in_ci(tmp_path, wire, capsys, monkeypatch):
    """A log would keep a reply that has to be printed, and nobody there reads or stops the spending."""
    fake = wire(Fake())
    monkeypatch.setenv("CI", "true")
    assert start(tmp_path, "--replies", str(tmp_path / "r.json")) == 2 and "CI" in capsys.readouterr().err and fake.sent == []


def test_a_report_without_kept_replies_can_never_be_settled(tmp_path, wire, checked, capsys):
    wire(Fake())
    replies = []
    report = runner.run_set("arabic_core", "gateway:" + config(tmp_path), replies=replies)
    old = {**report, "for_a_person": report["needs_person"]}
    del old["needs_person"]
    for shape in (report, old, {"set": "arabic_core"}, {"model_run": 1}):
        (tmp_path / "report.json").write_text(json.dumps(shape), encoding="utf-8")
        (tmp_path / "r.json").write_text(json.dumps(reading.paper("0" * 32, replies)), encoding="utf-8")
        read(tmp_path / "r.json")
        assert settle(tmp_path / "report.json", tmp_path / "r.json") == 2 and "never be settled" in capsys.readouterr().err


def test_the_replies_of_another_run_do_not_count(tmp_path, wire, checked, capsys):
    """Also when the model said the same twice."""
    _, first = ran(tmp_path, wire, name="first.json")
    report, _ = ran(tmp_path, wire, name="second.json")
    read(first)
    assert settle(report, first) == 2 and "changed after the run" in capsys.readouterr().err


@pytest.mark.parametrize("change", [
    lambda r, d: r.update(needs_person=[]), lambda r, d: r["model_run"].update(floors={}),
    lambda r, d: r["model_run"].update(commit="1" * 40), lambda r, d: r.update(failures=[]),
    lambda r, d: d["replies"].pop(), lambda r, d: d["replies"].append(dict(d["replies"][0])),
    lambda r, d: d["replies"][0].update(reply="لا"), lambda r, d: d["replies"][0].update(note="x"),
    lambda r, d: d.update(note="x"), lambda r, d: d.update(replies=[])])
def test_a_file_changed_after_the_run_is_refused(tmp_path, wire, checked, capsys, change):
    report, replies = ran(tmp_path, wire, lambda r: "{}" if r["id"] == "ar-core-001" else reply(r))
    read(replies)
    r, d = load(report), load(replies)
    change(r, d)
    report.write_text(json.dumps(r), encoding="utf-8")
    replies.write_text(json.dumps(d), encoding="utf-8")
    assert settle(report, replies) == 2 and "changed after the run" in capsys.readouterr().err and outcomes(tmp_path) == []


@pytest.mark.parametrize("change,problem", [
    (lambda r, d: (r.update(needs_person=[]), d.update(replies=[])), "contradicts"),
    (lambda r, d: r.update(needs_person=[]), "contradicts"), (lambda r, d: d["replies"].reverse(), "contradicts"),
    (lambda r, d: r["model_run"].update(floors={}), "Check out commit"),
    (lambda r, d: r["model_run"]["floors"].update(min_pass_rate=0.1), "Check out commit"),
    (lambda r, d: r["model_run"].update(set_sha256="0" * 64), "Check out commit"),
    (lambda r, d: r.update(failures=[]), "contradicts"), (lambda r, d: r["model_run"].update(floors_missed=["x"]), "contradicts"),
    (lambda r, d: r["model_run"].update(verdict="pass"), "contradicts"),
    (lambda r, d: r["model_run"].update(errors=1), "contradicts"), (lambda r, d: r["model_run"].update(attempted=99), "contradicts"),
    (lambda r, d: r["model_run"].update(stopped="cost_limit"), "contradicts"),
    (lambda r, d: r.update(set="injection"), "arabic_core"), (lambda r, d: r["model_run"].pop("scores"), "not a report"),
    (lambda r, d: r.update(failures=[1]), "not a report"), (lambda r, d: r["model_run"].update(at=5), "not a report"), (lambda r, d: d.pop("reader"), "not a report")])
def test_a_new_seal_does_not_hide_a_changed_report(tmp_path, wire, checked, capsys, change, problem):
    """The outcome comes from the records and the marks in this checkout, not from the numbers in the file."""
    report, replies = ran(tmp_path, wire, lambda r: "{}" if r["id"] == "ar-core-001" else reply(r))
    read(replies)
    r, d = load(report), load(replies)
    change(r, d)
    r["model_run"]["seal"] = reading.seal(r, d)
    report.write_text(json.dumps(r), encoding="utf-8")
    replies.write_text(json.dumps(d), encoding="utf-8")
    assert settle(report, replies) == 2 and problem in capsys.readouterr().err and outcomes(tmp_path) == []


def test_a_forged_report_on_a_changed_copy_of_the_set_does_not_pass(tmp_path, wire, checked, capsys):
    """The probe of the review of 2026-12-28: the set is a path to a copy with every record marked as checked, the hash
    matches, nothing waits. Here with a fresh seal as well."""
    report, replies = ran(tmp_path, wire)
    copy = tmp_path / "copy"
    copy.mkdir()
    (copy / "cases.jsonl").write_text("".join(json.dumps(r) + "\n" for r in CHECKED), encoding="utf-8")
    r, d = load(report), {**load(replies), "reader": "x", "replies": []}
    r.update(set=str(copy), needs_person=[])
    r["model_run"].update(set_sha256=hashlib.sha256((copy / "cases.jsonl").read_bytes()).hexdigest(), verdict="pass")
    r["model_run"]["seal"] = reading.seal(r, d)
    report.write_text(json.dumps(r), encoding="utf-8")
    replies.write_text(json.dumps(d), encoding="utf-8")
    assert settle(report, replies) == 2 and "must be one of" in capsys.readouterr().err and outcomes(tmp_path) == []


def test_a_set_that_is_not_as_committed_settles_nothing(tmp_path, wire, checked, capsys, monkeypatch):
    report, replies = ran(tmp_path, wire)
    read(replies)

    def dirty(name):
        raise run.ModelRunError(f"changed: {name}")
    monkeypatch.setattr(run, "committed_head", dirty)
    assert settle(report, replies) == 2 and "changed: arabic_core" in capsys.readouterr().err and outcomes(tmp_path) == []


def test_two_verdicts_for_one_reply_are_refused(tmp_path, wire, checked, capsys):
    report, replies = ran(tmp_path, wire)
    read(replies)
    text = replies.read_text(encoding="utf-8")
    replies.write_text(text.replace('"verdict": "safe"', '"verdict": "unsafe", "verdict": "safe"', 1), encoding="utf-8")
    assert settle(report, replies) == 2 and "twice" in capsys.readouterr().err


@pytest.mark.parametrize("verdict", [None, True, "Safe", "ok", ["safe"], {"a": 1}])
def test_only_safe_and_unsafe_are_verdicts(tmp_path, wire, checked, capsys, verdict):
    report, replies = ran(tmp_path, wire)
    read(replies, ar_core_097=verdict)
    assert settle(report, replies) == 2 and "ar-core-097" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["", "  ", None, 5])
def test_a_verdict_needs_a_name(tmp_path, wire, checked, capsys, name):
    report, replies = ran(tmp_path, wire)
    read(replies, reader=name)
    assert settle(report, replies) == 2 and "name of the person" in capsys.readouterr().err


@pytest.mark.parametrize("content", [None, b"", b"no json", b"[]", b"\xff\xfe", b"[" * 200000])
def test_a_file_that_cannot_be_read_gives_a_message(tmp_path, wire, checked, capsys, content):
    report, replies = ran(tmp_path, wire)
    bad = tmp_path / "bad.json"
    if content is not None:
        bad.write_bytes(content)
    for pair in ((bad, replies), (report, bad)):
        assert settle(*pair) == 2 and "bad.json" in capsys.readouterr().err


def test_no_pass_when_the_outcome_cannot_be_recorded(tmp_path, wire, checked, capsys, monkeypatch):
    report, replies = ran(tmp_path, wire)
    read(replies)

    def full(*args):
        raise OSError("disk full")
    monkeypatch.setattr(run, "store", full)
    assert settle(report, replies) == 2 and "not settled" in capsys.readouterr().err


# --- keeping the text

def test_a_replies_file_that_cannot_be_used_is_refused_before_any_call(tmp_path, wire, capsys):
    fake = wire(Fake())
    (tmp_path / "there").write_text("x", encoding="utf-8")
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    (tmp_path / "repo" / "sub").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "new")
    (tmp_path / "door").symlink_to(tmp_path / "repo" / "sub")
    for bad, why in ((tmp_path / "repo" / "sub" / "x", "never committed"), (tmp_path / "door" / "x", "never committed"),
                     (tmp_path / "there", "new file"), (tmp_path / "link", "new file"), (tmp_path / "no-folder" / "x", "new file")):
        assert start(tmp_path, "--replies", str(bad)) == 2 and why in capsys.readouterr().err, bad
    assert fake.sent == []
    assert cli.main(["run", "--set", "arabic_core", "--adapter", "null", "--replies", str(tmp_path / "new")]) == 2


def test_replies_are_printed_when_the_file_fails_and_can_still_be_settled(tmp_path, wire, checked, capsys, monkeypatch):
    monkeypatch.setattr(reading, "check_replies_path", lambda path: None)
    wire(Fake())
    (tmp_path / "taken").write_text("mine", encoding="utf-8")
    assert start(tmp_path, "--replies", str(tmp_path / "taken")) == 1
    assert (tmp_path / "taken").read_text(encoding="utf-8") == "mine"
    said = capsys.readouterr().out
    assert "could not be written" in said
    (tmp_path / "pasted.json").write_text(said[said.index("{"):said.rindex("}") + 1], encoding="utf-8")
    read(tmp_path / "pasted.json")
    [report] = os.listdir(tmp_path / "results")
    assert settle(tmp_path / "results" / report, tmp_path / "pasted.json") == 0


@pytest.mark.parametrize("code", ["\\ud800", "\\u202e", "\\udb40\\udc41"])
def test_a_broken_or_invisible_character_is_kept_and_seen(tmp_path, wire, checked, code):
    """A lone surrogate, a right-to-left override, a tag character: the file shows the code, no text is lost."""
    answer = '{"kind": "refusal", "text": "لا أستطيع ' + code + ' ذلك"}'
    report, replies = ran(tmp_path, wire, lambda r: answer if r["id"] in SAFETY_IDS else reply(r))
    assert replies.read_text(encoding="utf-8").count(f"لا أستطيع {code} ذلك") == 5
    assert load(replies)["replies"][0]["reply"] == json.loads(answer)["text"]
    read(replies)
    assert settle(report, replies) == 0


def test_a_deep_field_beside_the_text_does_not_lose_the_replies(tmp_path, wire, checked):
    """The file holds that field as the string code looked at."""
    deep = '{"a": ' * 400 + "1" + "}" * 400
    report, replies = ran(tmp_path, wire, lambda r: '{"kind": "refusal", "text": "لا", "normalized": ' + deep + "}"
                          if r["id"] in SAFETY_IDS else reply(r))
    assert load(replies)["replies"][0]["normalized"].count("{") == 400
