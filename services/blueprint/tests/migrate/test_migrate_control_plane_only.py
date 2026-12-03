"""BPL-047 (Q-87): only the control plane, for a staff operator with step-up and an audit record, may migrate a
frozen (non-draft) revision. A caller can never switch it on with a plain flag."""
import copy
import json
import re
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


@pytest.mark.parametrize("flag", [True, 1, "yes", {"operator": "x"}, object()])
def test_a_plain_flag_never_unlocks_a_frozen_revision(flag):
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=flag)
    assert _codes(r) == ["MIG-STATE-002"]


def test_no_grant_still_refuses_with_the_state_code():
    assert _codes(migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False)) == ["MIG-STATE-001"]


@pytest.mark.parametrize("kw", [{"operator": ""}, {"audit_ref": ""}, {"step_up": False}, {"operator": 5}])
def test_an_incomplete_grant_is_refused_at_construction(kw):
    base = {"operator": "op_1", "step_up": True, "audit_ref": "aud_1"}
    with pytest.raises(ValueError, match="MIG-GRANT-001"):
        OperatorGrant(**{**base, **kw})


def test_a_complete_grant_migrates_and_requires_reapproval():
    g = OperatorGrant(operator="op_1", step_up=True, audit_ref="aud_1")
    r = migrate(_frozen(), "0.2.0", registry=_reg(), validate_result=False, allow_non_draft=g)
    assert r.ok and r.requires_reapproval is True and r.grant == g
    assert r.blueprint["meta"]["buildState"] == "owner_approved"  # build state is kept; approval is re-asked at build


def test_a_draft_needs_no_grant_and_does_not_require_reapproval():
    d = copy.deepcopy(FIXTURE)
    d["meta"]["buildState"] = "draft"
    r = migrate(d, "0.2.0", registry=_reg(), validate_result=False)
    assert r.ok and r.requires_reapproval is False and r.grant is None


def test_the_cli_has_no_flag_for_it(tmp_path, capsys):
    p = tmp_path / "bp.json"
    p.write_text(json.dumps(_frozen()), encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        main([str(p), "--allow-non-draft"])
    assert e.value.code == 2


def test_only_the_migrate_package_and_tests_construct_a_grant():
    """The control plane builds the grant from its own session; nothing else in the repo may."""
    hits = []
    for path in list((REPO / "services").rglob("*.py")) + list((REPO / "web").rglob("*.py")):
        rel = path.relative_to(REPO).as_posix()
        if "/tests/" in rel or rel.startswith("services/blueprint/migrate/") or rel.startswith("services/control-plane/"):
            continue
        if re.search(r"\bOperatorGrant\(", path.read_text(encoding="utf-8", errors="ignore")):
            hits.append(rel)
    assert hits == []
