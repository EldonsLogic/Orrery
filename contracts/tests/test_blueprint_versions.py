"""Contract tests for blueprint-versions.json: the list of every version `meta.schemaVersion` can have (BPL-047,
ADR-0144 Proposed; Q-88, Q-89, Q-141). Run: python3 -m pytest contracts/tests -q (needs jsonschema)."""
import hashlib
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

C = Path(__file__).resolve().parent.parent
LIST = json.loads((C / "blueprint-versions.json").read_text(encoding="utf-8"))
ROWS = LIST["versions"]
CURRENT = json.loads((C / "blueprint.schema.json").read_text(encoding="utf-8"))
CASES = json.loads((C / "examples" / "invalid" / "blueprint-schema-version-cases.json").read_text(encoding="utf-8"))
SAMPLES = sorted((C / "examples").glob("blueprint-*.json"))
# The current version and the hash of its shape (_shape_hash).
CURRENT_SHAPE = ("0.16.0", "218bf049bd42fbed5e598cbe7f82a37dcd1bb0dc712d194b941ded57c8c43b2f")


def _schema(row):
    return json.loads((C / row["schema"]).read_text(encoding="utf-8"))


def _const(schema):
    return schema["$defs"]["meta"]["properties"]["schemaVersion"]


def test_one_version_number_everywhere():
    """Q-88: the schema file's version, its `$id`, `meta.schemaVersion`, the last row of the list, the README row and
    blueprint-modules.md agree. A schema bump that forgets one of them fails here."""
    v = CURRENT["version"]
    assert _const(CURRENT) == {"const": v}
    assert CURRENT["$id"] == f"urn:platform:contract:blueprint:{v}"
    assert ROWS[-1] == {"schemaVersion": v, "schema": "blueprint.schema.json"}
    rows = [x for x in (C / "README.md").read_text(encoding="utf-8").splitlines() if x.startswith("| 1 |")]
    assert len(rows) == 1 and rows[0].rstrip().endswith(f"| {v} |")
    modules = (C / "blueprint-modules.md").read_text(encoding="utf-8")
    assert f"\nVersion: {v}\n" in modules and f"\n- {v} (" in modules


def test_versions_are_listed_once_oldest_first():
    versions = [tuple(int(x) for x in r["schemaVersion"].split(".")) for r in ROWS]
    assert versions == sorted(set(versions)) and versions[0] == (0, 1, 0)


@pytest.mark.parametrize("row", ROWS, ids=lambda r: r["schemaVersion"])
def test_a_schema_file_accepts_only_its_own_version(row):
    schema = _schema(row)
    Draft202012Validator.check_schema(schema)
    assert _const(schema) == {"const": row["schemaVersion"]}


@pytest.mark.parametrize("row", ROWS[:-1], ids=lambda r: r["schemaVersion"])
def test_an_older_schema_file_is_frozen(row):
    assert hashlib.sha256((C / row["schema"]).read_bytes()).hexdigest() == row["sha256"]


def test_every_frozen_schema_file_is_listed():
    assert {f"blueprint-versions/{f.name}" for f in (C / "blueprint-versions").iterdir()} == {r["schema"] for r in ROWS[:-1]}


def _shape(node):
    """The schema without its version numbers and wording. A property that happens to be called `title` is no wording."""
    if isinstance(node, dict):
        return {k: _shape(v) for k, v in node.items()
                if not (k in ("$id", "version", "title", "description") and isinstance(v, str))}
    return [_shape(v) for v in node] if isinstance(node, list) else node


def _shape_hash(schema):
    shape = _shape(schema)
    shape["$defs"]["meta"]["properties"]["schemaVersion"] = None
    return hashlib.sha256(json.dumps(shape, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def test_the_current_shape_moves_only_with_a_new_version():
    """Red here means that the fields, limits or validator rules of the current schema changed. Give the schema a new
    version, freeze the old file, add its row and a migration step (docs/architecture/blueprint-versioning.md), then
    set the new pair here. A changed description alone is not seen."""
    assert (CURRENT["version"], _shape_hash(CURRENT)) == CURRENT_SHAPE


@pytest.mark.parametrize("change, seen", [
    (lambda s: s["$defs"]["meta"]["properties"]["revision"].update(minimum=2), True),
    (lambda s: s["$defs"]["meta"]["properties"].update(title={"type": "string"}), True),
    (lambda s: s["required"].pop(), True),
    (lambda s: s["x-validator-rules"].append("a new rule"), True),
    (lambda s: s["$defs"]["meta"]["properties"]["revision"].update(description="other words"), False)],
    ids=["limit", "field-called-title", "required", "rule", "wording"])
def test_the_shape_hash_sees_a_change_of_shape_and_no_change_of_wording(change, seen):
    schema = _schema(ROWS[-1])
    change(schema)
    assert (_shape_hash(schema) != _shape_hash(CURRENT)) is seen


def test_0_16_0_changes_only_the_version_label():
    """Why the step from 0.1.0 to 0.16.0 changes no content. The two files are read by version, so this stays true
    when a later version becomes current. Wording may differ: the current file may still get other words."""
    old, new = (_schema(next(r for r in ROWS if r["schemaVersion"] == v)) for v in ("0.1.0", "0.16.0"))
    assert old["version"] == "0.15.0" and new["version"] == "0.16.0"
    for s in (old, new):
        s["$id"] = s["version"] = None
        s["$defs"]["meta"]["properties"]["schemaVersion"] = None
    assert _shape(old) == _shape(new)


@pytest.mark.parametrize("path", SAMPLES, ids=lambda p: p.stem)
def test_every_sample_is_valid_under_the_version_it_names(path):
    doc = json.loads(path.read_text(encoding="utf-8"))
    (row,) = [r for r in ROWS if r["schemaVersion"] == doc["meta"]["schemaVersion"]]
    assert [e.message for e in Draft202012Validator(_schema(row)).iter_errors(doc)] == []


def test_there_is_a_sample_of_every_version():
    seen = {json.loads(p.read_text(encoding="utf-8"))["meta"]["schemaVersion"] for p in SAMPLES}
    assert seen == {r["schemaVersion"] for r in ROWS}


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: c["name"])
def test_a_bad_version_is_accepted_by_no_schema(case):
    doc = json.loads((C / "examples" / CASES["base"]).read_text(encoding="utf-8"))
    del doc["meta"]["schemaVersion"]
    if "remove" not in case:
        doc["meta"]["schemaVersion"] = case["set"]["/meta/schemaVersion"]
    for row in ROWS:
        assert not Draft202012Validator(_schema(row)).is_valid(doc), row["schemaVersion"]
