"""One registry of Blueprint schema versions (validator/versions.py, BPL-047, ADR-0144 Proposed; Q-88, Q-89)."""
import copy
import json
import re
from pathlib import Path

import pytest

from validator import validate, versions
from validator.schema_step import load_schema

REPO = Path(__file__).resolve().parents[3]
C = REPO / "contracts"
SAMPLES = [C / "examples" / "blueprint-trading-minimal.json", C / "examples" / "blueprint-modules-minimal.json",
           REPO / "services" / "blueprint" / "fixtures" / "trading-distribution.blueprint.json"]
BAD = json.loads((C / "examples" / "invalid" / "blueprint-schema-version-cases.json").read_text(encoding="utf-8"))["cases"]
CODES = {"missing": "BP-VER-001", "malformed": "BP-VER-001", "unknown": "BP-VER-002", "newer": "BP-VER-003"}


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _with(case):
    doc = _load(SAMPLES[0])
    if "remove" in case:
        del doc["meta"]["schemaVersion"]
    else:
        doc["meta"]["schemaVersion"] = case["set"]["/meta/schemaVersion"]
    return doc


def test_the_registry_knows_every_version_and_the_current_one():
    assert versions.known_versions() == ("0.1.0", "0.16.0") and versions.current_version() == "0.16.0"
    assert versions.current_version() == _load(C / "blueprint.schema.json")["version"]


@pytest.mark.parametrize("path", SAMPLES, ids=lambda p: p.stem)
def test_todays_samples_are_read_under_the_version_they_name(path):
    doc = _load(path)
    assert load_schema(None, doc) == _load(C / "blueprint-versions" / "blueprint-0.1.0.schema.json")
    assert not {i.code for i in validate(doc).errors} & {"BP-SCHEMA-001", "BP-VER-001", "BP-VER-002", "BP-VER-003"}


def test_the_schema_is_picked_by_the_document_never_by_trying_one():
    """The same content under each version gives the same findings, each against its own schema file."""
    old, new = _load(SAMPLES[2]), _load(SAMPLES[2])
    new["meta"]["schemaVersion"] = "0.16.0"
    assert load_schema(None, old)["$id"].endswith(":0.15.0") and load_schema(None, new)["$id"].endswith(":0.16.0")
    assert validate(old) == validate(new)
    for doc in (old, new):
        doc["meta"]["revision"] = 0
        assert ("BP-SCHEMA-001", "/meta/revision") in {(i.code, i.path) for i in validate(doc).errors}


@pytest.mark.parametrize("case", BAD, ids=lambda c: c["name"])
def test_a_bad_version_is_the_one_error_and_names_the_field_and_the_fix(case):
    doc = _with(case)
    doc["company"] = "broken"  # never reported: without a version there is no schema to check against
    before = copy.deepcopy(doc)
    (issue,) = validate(doc).errors
    assert (issue.code, issue.path) == (CODES[case["kind"]], "/meta/schemaVersion")
    assert issue.message.startswith("meta.schemaVersion ") and doc == before
    fix = "Open it with the release that wrote it" if case["kind"] == "newer" else "0.1.0 or 0.16.0"
    assert fix in issue.message
    with pytest.raises(versions.VersionRefused) as e:
        versions.schema_of(doc)
    assert e.value.kind == case["kind"] and str(e.value) == issue.message


def test_a_message_repeats_a_version_number_only_never_other_text():
    doc = _with({"set": {"/meta/schemaVersion": "<b>hello\u202e</b>"}})
    assert "hello" not in validate(doc).errors[0].message
    doc["meta"]["schemaVersion"] = "0.99.0"
    assert "0.99.0" in validate(doc).errors[0].message


@pytest.mark.parametrize("bad", [None, [], "x", {}, {"meta": None}, {"meta": []}, {"meta": {}}])
def test_a_document_without_a_version_is_refused(bad):
    with pytest.raises(versions.VersionRefused) as e:
        versions.schema_of(bad)
    assert e.value.kind == "missing"


def _registry(tmp_path, change):
    """A copy of the list and its schema files, changed by `change(rows, folder)`."""
    (tmp_path / "blueprint-versions").mkdir()
    for name in ("blueprint.schema.json", "blueprint-versions/blueprint-0.1.0.schema.json"):
        (tmp_path / name).write_bytes((C / name).read_bytes())
    data = _load(C / "blueprint-versions.json")
    change(data["versions"], tmp_path)
    (tmp_path / "blueprint-versions.json").write_text(json.dumps(data), encoding="utf-8")
    return tmp_path / "blueprint-versions.json"


def _edit(name, old, new):
    def change(rows, folder):
        text = (folder / name).read_text(encoding="utf-8")
        assert old in text
        (folder / name).write_text(text.replace(old, new, 1), encoding="utf-8")
    return change


def _moved_out(named):
    """The old schema file, unchanged, one folder up; the list reaches it through `named`. Only its place is wrong."""
    def change(rows, folder):
        inside, outside = folder / rows[0]["schema"], folder.parent / f"{folder.name}-outside.json"
        inside.rename(outside)
        if named == "a link":
            inside.symlink_to(outside)
        else:
            rows[0]["schema"] = str(outside) if named == "an absolute path" else f"../{outside.name}"
    return change


BROKEN = {
    **{f"{x} leads out of the folder": _moved_out(x) for x in ("a relative path", "an absolute path", "a link")},
    "an older schema file was edited": _edit("blueprint-versions/blueprint-0.1.0.schema.json", '"title"', '"title" '),
    "the current file has another version": _edit("blueprint.schema.json", '"version": "0.16.0"', '"version": "0.17.0"'),
    "the current file accepts another version": _edit("blueprint.schema.json", '"const": "0.16.0"', '"const": "0.1.0"'),
    "the order is wrong": lambda rows, _: rows.reverse(),
    "a version is listed twice": lambda rows, _: rows.insert(0, dict(rows[0])),
    "an older row has no sha256": lambda rows, _: rows[0].pop("sha256"),
    "a schema file is missing": lambda rows, folder: (folder / rows[0]["schema"]).unlink(),
    "the list is empty": lambda rows, _: rows.clear(),
}


def test_the_copied_registry_loads_unchanged(tmp_path):
    assert list(versions.load_versions(str(_registry(tmp_path, lambda rows, _: None)))) == ["0.1.0", "0.16.0"]


@pytest.mark.parametrize("name", BROKEN)
def test_a_registry_that_does_not_agree_with_its_files_reads_nothing(name, tmp_path, monkeypatch):
    path = _registry(tmp_path, BROKEN[name])
    with pytest.raises(Exception):
        versions.load_versions(str(path))
    monkeypatch.setattr(versions, "VERSIONS_PATH", path)
    assert [i.code for i in validate(_load(SAMPLES[0])).errors] == ["BP-INTERNAL-001"]


# The one place that opens the file itself: the compiler asks which module settings the contract has; it reads no document.
_OPENS_THE_FILE = {"services/blueprint/compiler/rigid.py"}


def test_no_other_service_code_opens_a_blueprint_schema_file():
    """A reader that opens the current file checks an older document against the wrong contract."""
    hits = set()
    for path in (REPO / "services").rglob("*.py"):
        rel = path.relative_to(REPO).as_posix()
        if "/tests/" in rel or "/.venv/" in rel:
            continue
        code = re.sub(r'""".*?"""|#[^\n]*', "", path.read_text(encoding="utf-8", errors="ignore"), flags=re.S)
        if "blueprint.schema.json" in code or "blueprint-versions" in code:
            hits.add(rel)
    assert hits == _OPENS_THE_FILE | {"services/blueprint/validator/versions.py"}
