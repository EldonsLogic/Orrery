"""validator/accepted.py: one build reads a document against a contract schema once, and nothing else changes."""
import copy
import json
import re
import sys
import threading
from pathlib import Path

import pytest

import validator
from adapter import contract
from registry import Registry, admission
from registry.store import RawManifest
from compiler import artifact as art
from validator import accepted, schema_step, versions
from validator.accepted import remembered

REPO = Path(__file__).resolve().parents[3]
PLAN = json.loads((REPO / "services/blueprint/fixtures/trading-distribution.blueprint.json").read_text(encoding="utf-8"))
ARTIFACT = json.loads((REPO / "contracts/examples/compiled-artifact-v0-4-initial-build.json").read_text(encoding="utf-8"))
PREVIEW = contract.schema_urn("preview") + "#/$defs/request"


@pytest.fixture(autouse=True)
def reads(monkeypatch):
    """How often a schema was really read, by name."""
    seen, real = [], accepted.errors

    def counted(schema, document, check):
        return real(schema, document, lambda d: (seen.append(schema), check(d))[1])
    accepted._seen.clear()
    monkeypatch.setattr(accepted, "errors", counted)
    yield seen
    accepted._seen.clear()


def codes(plan):
    return [(i.code, i.path, i.message) for i in validator.validate(plan).errors]


def test_a_plan_is_read_once_in_one_build_and_each_time_outside_it(reads):
    codes(PLAN), codes(PLAN)
    assert reads == ["blueprint"] * 2 and not accepted._seen
    with remembered():
        codes(PLAN), codes(copy.deepcopy(PLAN))
    assert reads == ["blueprint"] * 3
    codes(PLAN)
    assert reads == ["blueprint"] * 4


def test_a_decision_reads_the_plan_itself_and_only_notes_the_result(reads):
    with remembered():
        codes(PLAN)
        with remembered(read=False):
            codes(PLAN), codes(PLAN)
        codes(PLAN)
    assert reads == ["blueprint"] * 3
    accepted._seen.clear(), reads.clear()
    with remembered(read=False):
        codes(PLAN)
    with remembered():
        codes(PLAN)
    assert reads == ["blueprint"]


@pytest.mark.parametrize("change", [
    lambda p: p["meta"].update(revision=float(p["meta"]["revision"]) + 0.5), lambda p: p["meta"].update(revision=True),
    lambda p: p["company"].pop("country"), lambda p: p.update(entities=tuple(p["entities"])), lambda p: p.update(more=1), lambda p: p["company"].update({1: "x"})])
def test_any_other_content_is_read_and_refused_in_the_same_words(change, reads):
    other = copy.deepcopy(PLAN)
    change(other)
    want = codes(other)
    with remembered():
        codes(PLAN)
        assert want and codes(other) == want and codes(other) == want  # a refusal is never kept
    assert reads == ["blueprint"] * 4


def test_the_other_rules_of_the_validator_run_each_time(monkeypatch):
    ran = []
    monkeypatch.setattr(sys.modules["validator.validate"], "RULES", [("counted", lambda *_: ran.append(1))])
    with remembered():
        codes(PLAN), codes(PLAN)
    assert ran == [1, 1]


def test_a_plan_checked_against_another_schema_is_not_taken_as_accepted(reads):
    strict = {**schema_step.load_schema(None, PLAN), "required": ["nothingHasThis"]}
    with remembered():
        codes(PLAN)
        report = validator.report.Report()
        schema_step.run_schema(PLAN, strict, report)
    assert [i.code for i in report.errors] == ["BP-SCHEMA-001"] and reads == ["blueprint"]


@pytest.mark.parametrize("version", versions.known_versions())
def test_the_memory_answers_only_for_the_schema_of_the_version_the_plan_names(version, tmp_path, reads):
    plan = {**PLAN, "meta": {**PLAN["meta"], "schemaVersion": version}}
    strict = tmp_path / "strict.json"
    strict.write_text(json.dumps({**versions.schema_of(plan), "required": ["nothingHasThis"]}), encoding="utf-8")

    def against(schema):
        report = validator.report.Report()
        schema_step.run_schema(plan, schema, report)
        return [i.path for i in report.errors]
    with remembered():
        for _ in range(2):  # neither answers for another schema, nor remembers what another schema said
            assert "BP-SCHEMA-001" not in {code for code, *_ in codes(plan)}
            for other, schema in versions.load_versions().items():
                assert against(schema) == ([] if other == version else ["/meta/schemaVersion"])
            told = validator.validate(plan, validator.ValidationContext(schema_path=strict)).errors
            assert "'nothingHasThis' is a required property" in {i.message for i in told}
    assert reads == ["blueprint"] and len(accepted._seen) == 1


@pytest.mark.parametrize("version", ["9.9.9", "not a version", None])
def test_a_plan_whose_version_is_refused_is_neither_remembered_nor_answered_from_memory(version, reads):
    plan = {**PLAN, "meta": {**PLAN["meta"], "schemaVersion": version}}

    def against(schema):
        report = validator.report.Report()
        schema_step.run_schema(plan, schema, report)
        return [i.path for i in report.errors]
    with remembered():
        for _ in range(2):
            assert against({}) == [] and against(versions.schema_of(PLAN)) == ["/meta/schemaVersion"]  # {} accepts everything
    assert not reads and not accepted._seen


def test_the_compiled_plan_is_read_once_by_the_compiler_and_the_stand_in_together(reads):
    ask = {"input": {"artifact": ARTIFACT}, "context": {}}
    outside = [e.json_path for e in contract.validator_for(PREVIEW).iter_errors(ask)]
    reads.clear()
    with remembered():
        assert not [i for i in art.check(copy.deepcopy(ARTIFACT)) if i.message.startswith("artifact schema")]
        for _ in range(3):
            assert [e.json_path for e in contract.validator_for(PREVIEW).iter_errors(ask)] == outside  # the rest of the request is read each time
    assert reads == ["compiled-artifact"]


def test_a_changed_compiled_plan_is_refused_by_both():
    bad = copy.deepcopy(ARTIFACT)
    bad["steps"][0]["kind"] = "no.such.step"
    with remembered():
        art.check(ARTIFACT)
        for _ in range(2):
            assert any(i.message.startswith("artifact schema") for i in art.check(bad))
            assert any("artifact" in e.json_path for e in contract.validator_for(PREVIEW).iter_errors({"input": {"artifact": bad}, "context": {}}))


def test_the_parts_library_is_read_once_in_one_build_and_a_changed_part_is_refused(reads):
    parts = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((REPO / "services/blueprint/fixtures/registry").glob("*.json"))]
    Registry.from_manifests(parts), Registry.from_manifests(parts)
    assert parts and reads == ["component-manifest"] * 2 * len(parts) and not accepted._seen
    reads.clear()
    with remembered():
        known = [Registry.from_manifests(copy.deepcopy(parts)) for _ in range(3)]
        assert reads == ["component-manifest"] * len(parts) and len({len(r.issues) for r in known}) == 1
        bad = {**parts[0], "id": "Not An Id"}
        said = [admission._schema_issues(RawManifest("bad", bad), str(admission.SCHEMA_PATH)) for _ in range(2)]
        assert said[0] and said[0] == said[1]


def test_what_one_schema_accepted_another_one_reads():
    with remembered():
        assert accepted.errors("one", {"a": 1}, lambda d: []) == [] and accepted.errors("two", {"a": 1}, lambda d: ["refused"]) == ["refused"]


def test_a_part_checked_against_another_schema_is_not_taken_as_accepted(reads, tmp_path):
    other = tmp_path / "other.schema.json"
    other.write_text('{"type": "object", "required": ["never"]}')
    with remembered():
        assert not admission._schema_issues(RawManifest("a", {"never": 1}), str(other)) and admission._schema_issues(RawManifest("a", {}), str(other))
    assert not reads and not accepted._seen


def test_what_one_thread_remembers_is_no_rule_for_another(reads):
    with remembered():
        codes(PLAN)
        other = threading.Thread(target=codes, args=(PLAN,))
        other.start(), other.join()
    assert reads == ["blueprint"] * 2


def test_the_numbers_of_adr_0175_are_the_ones_in_the_code():
    """At most 500 digests, and at most 8 seconds. Only the text of `online_practice.py` is read: this package does not import the studio."""
    waits = re.findall(r"^YIELDS\b[^#\n]*", (REPO / "services/studio/online_practice.py").read_text(encoding="utf-8"), re.M)
    assert accepted.MOST == 500 and [w.strip() for w in waits] == ["YIELDS = 8.0"]  # the whole line up to its comment, and only one


def test_the_memory_never_grows_past_its_limit():
    with remembered():
        for n in range(1500):
            accepted.errors("s", {"n": n}, lambda _: [])
    assert len(accepted._seen) == 500


def test_the_memory_is_short_and_holds_no_word_of_a_plan(monkeypatch):
    monkeypatch.setattr(accepted, "MOST", 2)
    with remembered():
        for n in range(4):
            accepted.errors("s", {"n": n}, lambda _: [])
        with pytest.raises(ZeroDivisionError), remembered(read=False):
            raise ZeroDivisionError
        assert accepted._moment.mode == "read"
    assert len(accepted._seen) == 2 and all(type(k) is bytes and len(k) == 32 and v is None for k, v in accepted._seen.items())
    assert not accepted._moment.mode
