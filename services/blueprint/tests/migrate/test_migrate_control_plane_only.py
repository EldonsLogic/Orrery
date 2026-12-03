"""BPL-047 (Q-87): only the control plane, for a staff operator with step-up and an audit record, may migrate a
frozen (non-draft) revision. A caller can never switch it on with a plain flag."""
import copy
import json
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from migrate import OperatorGrant, Registry, migrate
from migrate.__main__ import main

BP = Path(__file__).resolve().parents[2]
REPO = BP.parents[1]
FIXTURE = json.loads((BP / "fixtures" / "trading-distribution.blueprint.json").read_text(encoding="utf-8"))


def _reg():
    reg = Registry(latest="0.1.0")

    @reg.register("0.1.0", "0.2.0")
    def s1(d):
        d["x_marker"] = "a"
        return d
    return reg


def _frozen():
    d = copy.deepcopy(FIXTURE)
    d["meta"]["buildState"] = "owner_approved"
    return d


def _codes(r):
    return [i.code for i in r.errors]


def _ok(_grant):
    return True


class _LooseGrant(OperatorGrant):
    """A subclass that skips the construction checks."""
    def __post_init__(self):
        pass


def _grant():
    return OperatorGrant(operator="op_1", step_up=True, audit_ref="aud_1")


@pytest.mark.parametrize("flag", [True, False, 1, 0, "yes", {"operator": "x"}, object()])
def test_a_plain_flag_never_unlocks_a_frozen_revision(flag):
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=flag, grant_verifier=_ok)
    assert _codes(r) == ["MIG-STATE-002"]


def test_a_subclass_grant_is_refused():
    loose = _LooseGrant(operator="", step_up=False, audit_ref="")
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=loose, grant_verifier=_ok)
    assert _codes(r) == ["MIG-STATE-002"]


def test_no_grant_still_refuses_with_the_state_code():
    assert _codes(migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False)) == ["MIG-STATE-001"]


@pytest.mark.parametrize("kw", [{"operator": ""}, {"audit_ref": ""}, {"step_up": False}, {"operator": 5}])
def test_an_incomplete_grant_is_refused_at_construction(kw):
    base = {"operator": "op_1", "step_up": True, "audit_ref": "aud_1"}
    with pytest.raises(ValueError, match="MIG-GRANT-001"):
        OperatorGrant(**{**base, **kw})


def test_a_grant_without_a_verifier_is_refused():
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=_grant())
    assert _codes(r) == ["MIG-STATE-003"]


@pytest.mark.parametrize("verdict", [False, None, 1, "yes"])
def test_a_verifier_that_does_not_say_true_refuses(verdict):
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=_grant(),
                grant_verifier=lambda g: verdict)
    assert _codes(r) == ["MIG-STATE-003"]


def test_a_verifier_that_raises_refuses():
    def boom(g):
        raise RuntimeError("audit store down")
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=_grant(), grant_verifier=boom)
    assert _codes(r) == ["MIG-STATE-003"]


def test_the_verifier_gets_the_grant_and_a_single_use_one_works_once():
    used = set()

    def once(g):
        if g.audit_ref in used:
            return False
        used.add(g.audit_ref)
        return True
    g = _grant()
    assert migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=g, grant_verifier=once).ok
    assert _codes(migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=g,
                          grant_verifier=once)) == ["MIG-STATE-003"]


def test_a_verified_grant_migrates_resets_to_draft_and_requires_reapproval():
    g = _grant()
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=g, grant_verifier=_ok)
    assert r.ok and r.requires_reapproval is True and r.grant == g
    assert r.previous_build_state == "owner_approved"
    assert r.blueprint["meta"]["buildState"] == "draft"  # it drops out of owner_approved, so the build step refuses it
    assert r.blueprint["meta"]["revision"] == FIXTURE["meta"]["revision"] and r.blueprint["meta"]["id"] == FIXTURE["meta"]["id"]


def test_a_failed_migration_does_not_use_up_the_grant():
    """The verifier runs only after the steps and the result check succeed, so a failure never burns a single-use grant."""
    calls = []
    reg = Registry(latest="0.1.0")

    @reg.register("0.1.0", "0.2.0")
    def bad(d):
        raise RuntimeError("boom")
    r = migrate(_frozen(), "0.2.0", registry=reg, validate_result=False, allow_non_draft=_grant(),
                grant_verifier=lambda g: calls.append(g) or True)
    assert _codes(r) == ["MIG-STEP-001"] and calls == []


def test_a_live_blueprint_is_not_migrated_by_this_grant():
    d = _frozen()
    d["meta"]["buildState"] = "live"
    calls = []
    r = migrate(d, "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=_grant(),
                grant_verifier=lambda g: calls.append(g) or True)
    assert _codes(r) == ["MIG-STATE-004"] and calls == []


def test_a_draft_needs_no_grant_and_does_not_require_reapproval():
    d = copy.deepcopy(FIXTURE)
    d["meta"]["buildState"] = "draft"
    r = migrate(d, "0.2.0", registry=_reg(), validate_result=False)
    assert r.ok and r.requires_reapproval is False and r.grant is None and r.previous_build_state is None


def test_a_frozen_no_op_needs_no_grant_and_keeps_its_state():
    f = _frozen()
    r = migrate(f, "0.1.0", registry=_reg(), validate_result=False)
    assert r.ok and r.noop and r.requires_reapproval is False and r.grant is None
    assert r.blueprint == f and r.blueprint["meta"]["buildState"] == "owner_approved"


def test_the_cli_has_no_flag_for_it(tmp_path, capsys):
    p = tmp_path / "bp.json"
    p.write_text(json.dumps(_frozen()), encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        main([str(p), "--allow-non-draft"])
    assert e.value.code == 2


# Names of the grant type may appear only in the migrate package, tests and the control plane (which does not exist yet:
# add `services/control-plane/` to this list in the PR that creates it).
_ALLOWED = ("services/blueprint/migrate/", "services/blueprint/tests/")
_SKIP_DIRS = {".git", "node_modules", ".next", "__pycache__", ".venv", "venv", ".claude", "dist", "build"}


def test_only_the_migrate_package_and_tests_name_the_grant():
    """The control plane builds the grant from its own session; no other Python or TypeScript file may even name it
    (an alias or a re-export would let other code build one)."""
    hits = []
    for path in REPO.rglob("*"):
        if path.suffix not in (".py", ".ts", ".tsx", ".mts", ".js", ".mjs") or not path.is_file():
            continue
        rel = path.relative_to(REPO)
        if _SKIP_DIRS & set(rel.parts):
            continue
        rel = rel.as_posix()
        if rel.startswith(_ALLOWED) or "/tests/" in rel and rel.startswith("services/blueprint/"):
            continue
        if re.search(r"OperatorGrant", path.read_text(encoding="utf-8", errors="ignore")):
            hits.append(rel)
    assert hits == []
