"""The real migration chain and the checks around every step (BPL-047, ADR-0144 Proposed; Q-88, Q-89, Q-141)."""
import copy
import json
import random
from pathlib import Path

import pytest

from migrate import CURRENT_SCHEMA_VERSION, REGISTRY, OperatorGrant, Registry, migrate
from migrate.__main__ import main
from migrate.core import PRE_LIVE_FROZEN, parse_version
from validator import Report, validate, versions
from validator.schema_step import run_schema

REPO = Path(__file__).resolve().parents[4]
C = REPO / "contracts"
SAMPLES = [C / "examples" / "blueprint-trading-minimal.json", C / "examples" / "blueprint-modules-minimal.json",
           REPO / "services" / "blueprint" / "fixtures" / "trading-distribution.blueprint.json"]
OLD = '"schemaVersion": "0.1.0"'


def _load(path=SAMPLES[2]):
    return json.loads(path.read_text(encoding="utf-8"))


def _smallest():
    """The smallest valid document under the old label: it has no optional field, so a default a step fills in shows."""
    doc = _load(C / "examples" / "blueprint-current-version-minimal.json")
    doc["meta"]["schemaVersion"] = "0.1.0"
    return doc


def _codes(r):
    return [i.code for i in r.errors]


def _refused(r, code, doc, before):
    """Refused as a whole: one code, no document, no step reported, the original as it was."""
    assert set(_codes(r)) == {code} and r.blueprint is None and r.steps == [] and doc == before
    return r


# ---- the chain and the registry agree --------------------------------------------------------------------------
def test_the_chain_reaches_the_current_version_from_every_known_one():
    """Fails when the schema moves without a step (Q-88)."""
    assert REGISTRY.latest == CURRENT_SCHEMA_VERSION == versions.current_version()
    assert REGISTRY.known() == set(versions.known_versions())
    for start in versions.known_versions():
        chain = REGISTRY.path(start, CURRENT_SCHEMA_VERSION)
        assert isinstance(chain, list) and [b for _, b, _ in chain][-1:] == ([CURRENT_SCHEMA_VERSION] if chain else [])
        assert all(parse_version(a) < parse_version(b) for a, b, _ in chain)


@pytest.mark.parametrize("path", SAMPLES, ids=lambda p: p.stem)
def test_an_old_sample_moves_to_the_current_version_and_only_its_label_changes(path):
    text = path.read_text(encoding="utf-8")
    assert text.count(OLD) == 1
    r = migrate(json.loads(text))
    assert r.ok and r.blueprint == json.loads(text.replace(OLD, f'"schemaVersion": "{CURRENT_SCHEMA_VERSION}"'))
    (step,) = r.steps
    assert step.changes == ({"path": "/meta/schemaVersion", "op": "replace", "before": "0.1.0", "after": "0.16.0"},)
    again = migrate(r.blueprint)
    assert again.noop and again.blueprint == r.blueprint
    assert path.read_text(encoding="utf-8") == text


def test_the_smallest_old_document_gains_no_field():
    doc = _smallest()
    r = migrate(doc)
    assert r.ok and [c["path"] for c in r.steps[0].changes] == ["/meta/schemaVersion"]
    assert r.blueprint == {**doc, "meta": {**doc["meta"], "schemaVersion": CURRENT_SCHEMA_VERSION}}


# ---- a step is checked before and after ------------------------------------------------------------------------
def _reg(fn=lambda d: d):
    reg = Registry(known=versions.known_versions())
    reg.register("0.1.0", "0.16.0")(fn)
    return reg


def test_a_document_that_breaks_its_own_schema_is_refused_before_any_step():
    ran, doc = [], _load()
    doc["meta"]["revision"] = 0
    before = copy.deepcopy(doc)
    r = _refused(migrate(doc, registry=_reg(lambda d: ran.append(1) or d)), "MIG-VALID-001", doc, before)
    assert ran == [] and r.errors[0].path == "/meta/revision" and "0.1.0" in r.errors[0].message


@pytest.mark.parametrize("spoil", [lambda d: d.pop("company"), lambda d: d.update(x_invented=1),
                                   lambda d: d["entities"][0].update(id="Not An Id")])
def test_a_step_whose_result_breaks_the_next_schema_is_refused(spoil):
    def bad(d):
        spoil(d)
        return d
    doc = _load()
    r = _refused(migrate(doc, registry=_reg(bad)), "MIG-VALID-001", doc, _load())
    assert all("0.1.0->0.16.0" in i.message for i in r.errors)


def _unknown_entity(d):
    """Fits the schema and breaks a rule (BP-REF-001)."""
    d["roles"][0]["permissions"][0]["entity"] = "no_such_entity"
    rep = Report()
    run_schema(d, versions.schema_of(d), rep)
    assert rep.ok


def test_a_result_that_fits_the_schema_but_not_the_rules_is_refused():
    """The last document also passes the whole validator, not the schema alone."""
    def bad(d):
        _unknown_entity(d)
        return d
    doc = _load()
    _refused(migrate(doc, registry=_reg(bad)), "MIG-VALID-001", doc, _load())


@pytest.mark.parametrize("spoil", [lambda d: d.pop("company"), _unknown_entity])
@pytest.mark.parametrize("state", ["draft", "owner_approved"])
def test_a_document_already_at_the_version_passes_the_whole_validator_or_is_refused(spoil, state, tmp_path, capsys):
    """Nothing to migrate is no reason to say ok: the first document breaks the schema, the second only a rule."""
    doc = migrate(_load()).blueprint
    doc["meta"]["buildState"] = state
    assert migrate(doc).noop
    spoil(doc)
    _refused(migrate(doc), "MIG-VALID-001", doc, copy.deepcopy(doc))
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert main([str(path)]) == 1 and json.loads(capsys.readouterr().out)["ok"] is False


def test_a_middle_step_is_checked_too(monkeypatch):
    """Three versions: the second document is wrong and the third step would repair it. It must not get there."""
    middle = copy.deepcopy(versions.schema_of(_load()))
    middle["$defs"]["meta"]["properties"]["schemaVersion"] = {"const": "0.2.0"}
    old, new = versions.load_versions().values()
    monkeypatch.setattr(versions, "load_versions", lambda path=None: {"0.1.0": old, "0.2.0": middle, "0.16.0": new})
    reg, ran = Registry(known=("0.1.0",)), []

    @reg.register("0.1.0", "0.2.0")
    def one(d):
        d["x_wrong"] = True
        return d

    @reg.register("0.2.0", "0.16.0")
    def two(d):
        ran.append(1)
        d.pop("x_wrong", None)
        return d
    doc = _load()
    r = _refused(migrate(doc, registry=reg), "MIG-VALID-001", doc, _load())
    assert ran == [] and "0.1.0->0.2.0" in r.errors[0].message


def test_a_step_to_a_version_without_a_schema_is_refused():
    """No schema, no check, so no migration: a target the registry does not know is never waved through."""
    reg = Registry(latest="0.1.0")
    reg.register("0.1.0", "0.2.0")(lambda d: d)
    doc = _load()
    _refused(migrate(doc, "0.2.0", registry=reg), "MIG-VALID-001", doc, _load())


def test_a_middle_version_without_a_schema_is_refused_before_the_next_step():
    reg, ran = Registry(known=("0.1.0",)), []
    reg.register("0.1.0", "0.2.0")(lambda d: d)
    reg.register("0.2.0", "0.16.0")(lambda d: ran.append(1) or d)
    doc = _load()
    r = _refused(migrate(doc, registry=reg), "MIG-VALID-001", doc, _load())
    assert ran == [] and r.errors[0].path == "/meta/schemaVersion" and "0.1.0->0.2.0" in r.errors[0].message


def test_a_missing_step_refuses_and_says_where_the_chain_stops():
    doc = _load()
    r = _refused(migrate(doc, registry=Registry(known=versions.known_versions())), "MIG-PATH-001", doc, _load())
    assert r.errors[0].message == "no registered path from 0.1.0 to 0.16.0 (stops at 0.1.0)"


def test_a_loop_is_refused():
    reg = Registry(known=versions.known_versions())
    reg._steps = {"0.1.0": ("0.2.0", lambda d: d), "0.2.0": ("0.1.0", lambda d: d)}  # register() refuses this already
    doc = _load()
    r = _refused(migrate(doc, registry=reg), "MIG-PATH-001", doc, _load())
    assert "cycle" in r.errors[0].message


def test_a_step_that_changes_the_original_then_fails_leaves_it_untouched():
    def half(d):
        d["entities"].clear()
        d["meta"]["locales"].append("xx")
        raise RuntimeError("half way")
    doc = _load()
    _refused(migrate(doc, registry=_reg(half)), "MIG-STEP-001", doc, _load())


@pytest.mark.parametrize("case", json.loads((C / "examples" / "invalid" / "blueprint-schema-version-cases.json")
                                            .read_text(encoding="utf-8"))["cases"], ids=lambda c: c["name"])
def test_migration_refuses_the_versions_the_validator_refuses_with_the_same_words(case):
    doc = _load()
    if "remove" in case:
        del doc["meta"]["schemaVersion"]
    else:
        doc["meta"]["schemaVersion"] = case["set"]["/meta/schemaVersion"]
    code = {"missing": "MIG-INPUT-001", "malformed": "MIG-VER-001", "unknown": "MIG-VER-002", "newer": "MIG-VER-003"}
    r = _refused(migrate(doc), code[case["kind"]], doc, copy.deepcopy(doc))
    assert (r.errors[0].path, r.errors[0].message) == ("/meta/schemaVersion", validate(doc).errors[0].message)


# ---- frozen revisions on the real chain ------------------------------------------------------------------------
def _frozen(state):
    doc = _load()
    doc["meta"]["buildState"] = state
    return doc


def _grant(doc, target=CURRENT_SCHEMA_VERSION):
    return OperatorGrant("op_1", True, "aud_1", doc["meta"]["id"], doc["meta"]["revision"], target)


@pytest.mark.parametrize("state", sorted(PRE_LIVE_FROZEN))
def test_a_frozen_old_revision_needs_the_grant_and_a_new_approval(state):
    from compiler._deps import blueprint_hash
    doc = _frozen(state)
    assert _codes(migrate(doc)) == ["MIG-STATE-001"]
    assert _codes(migrate(doc, allow_non_draft=_grant(doc))) == ["MIG-STATE-003"]
    r = migrate(doc, allow_non_draft=_grant(doc), grant_verifier=lambda g: True)
    assert r.ok and r.requires_reapproval and r.previous_build_state == state
    assert r.blueprint["meta"]["buildState"] == "draft" and r.blueprint["meta"]["revision"] == doc["meta"]["revision"]
    assert blueprint_hash(r.blueprint) != blueprint_hash(doc) and doc == _frozen(state)


def test_a_live_revision_is_not_migrated_and_stays_readable():
    doc = _frozen("live")
    r = migrate(doc, allow_non_draft=_grant(doc), grant_verifier=lambda g: True)
    assert _codes(r) == ["MIG-STATE-004"] and validate(doc).errors == validate(_load()).errors


def test_a_failed_check_does_not_use_up_the_grant():
    doc, calls = _frozen("owner_approved"), []
    r = migrate(doc, registry=_reg(lambda d: d.pop("company") and d), allow_non_draft=_grant(doc),
                grant_verifier=lambda g: calls.append(1) or True)
    assert set(_codes(r)) == {"MIG-VALID-001"} and calls == []


# ---- random documents: nothing lost, nothing invented ----------------------------------------------------------
_TEXT = ("مستودع الرياض", "a\u200db", "Ünïcode ✓", "0.1.0", "schemaVersion", " ", "x" * 60)


def _nodes(value, out):
    for key, child in (value.items() if isinstance(value, dict) else enumerate(value)):
        out.append((value, key))
        if isinstance(child, (dict, list)):
            _nodes(child, out)
    return out


def _random_document(rnd):
    """A sample or the smallest document with one to six random edits anywhere: some stay valid, some do not."""
    doc = rnd.choice((_smallest, *(lambda p=p: _load(p) for p in SAMPLES)))()
    for _ in range(rnd.randint(1, 6)):
        parent, key = rnd.choice(_nodes(doc, []))
        if parent is doc["meta"] and key in ("schemaVersion", "buildState") or parent is doc and key == "meta":
            continue
        edit = rnd.choice(("text", "drop", "copy", "add", "number", "label"))
        if edit == "drop":
            del parent[key]
        elif edit == "copy" and isinstance(parent, list):
            parent.append(copy.deepcopy(parent[key]))
        elif edit == "add" and isinstance(parent, dict):
            parent[rnd.choice(("x_extra", "description", "helpText"))] = rnd.choice(_TEXT)
        elif edit == "number" and type(parent[key]) in (int, float):
            parent[key] += rnd.randint(1, 3)
        elif edit == "label" and isinstance(parent[key], str) and key in ("ar", "en"):
            parent[key] = rnd.choice(_TEXT[:4])
        elif edit == "text" and isinstance(parent[key], str):
            parent[key] = rnd.choice(_TEXT)
    return doc


def test_random_documents_lose_and_gain_nothing():
    """Over 150 random documents: a valid one keeps every field, value and order and changes its label only, twice
    gives the same result, and one the validator refuses is refused whole."""
    rnd, moved, refused = random.Random(47), 0, 0
    for _ in range(150):
        doc = _random_document(rnd)
        text = json.dumps(doc, ensure_ascii=False)
        r = migrate(doc)
        assert json.dumps(doc, ensure_ascii=False) == text  # the original, byte for byte
        assert r.ok == validate(doc).ok
        if not r.ok:
            assert r.blueprint is None and set(_codes(r)) == {"MIG-VALID-001"}
            refused += 1
            continue
        assert r.blueprint["meta"].pop("schemaVersion") == "0.16.0"
        r.blueprint["meta"]["schemaVersion"] = "0.16.0"
        back = copy.deepcopy(r.blueprint)
        back["meta"] = {k: "0.1.0" if k == "schemaVersion" else back["meta"][k] for k in doc["meta"]}
        assert json.dumps(back, ensure_ascii=False) == text
        assert migrate(r.blueprint).blueprint == r.blueprint and migrate(doc) == migrate(doc)
        moved += 1
    assert moved > 25 and refused > 25  # both sides were really exercised
