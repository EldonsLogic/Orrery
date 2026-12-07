"""BPL-075: gap and rigid kinds have one definition, `gap_analysis/kinds.py`, used by gap analysis, quote, owner approval
and the component request pipeline. A module that writes its own list (even an identical one) fails here, so adding a
kind to the contract changes all four paths at once."""
import ast
from pathlib import Path

import pytest

import importlib

from gap_analysis import kinds

analyse = importlib.import_module("gap_analysis.analyse")   # also puts services/blueprint on sys.path

ROOT = Path(kinds.__file__).resolve().parents[3]
USERS = (
    "services/discovery/gap_analysis/analyse.py",
    "services/discovery/quote/generate.py",
    "services/discovery/owner_approval/sections.py",
    "services/blueprint/component_request/pipeline.py",
)
LITERALS = (ast.Set, ast.Tuple, ast.List, ast.Dict)


def _strings(node):
    """The string elements of a set, tuple or list literal (dict keys such as a `compliance` section name do not count)."""
    return {n.value for n in node.elts if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def _kind_names(target):
    return [t.id for t in ast.walk(target) if isinstance(t, ast.Name) and (t.id.endswith("KINDS") or t.id == "KIND_ORDER")]


@pytest.mark.parametrize("path", USERS)
def test_no_module_defines_its_own_kind_list(path):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        # no literal anywhere names a statutory kind: a private rigid list could drift from the contract
        if isinstance(node, (ast.Set, ast.Tuple, ast.List)):
            assert not _strings(node) & kinds.RIGID_KINDS, f"{path}:{node.lineno} lists rigid kinds itself"
        # no comparison against a single statutory kind (the old `kind == "compliance"` hint)
        if isinstance(node, ast.Compare):
            consts = {c.value for c in [node.left, *node.comparators] if isinstance(c, ast.Constant) and isinstance(c.value, str)}
            assert not consts & kinds.RIGID_KINDS, f"{path}:{node.lineno} compares with a rigid kind itself"
        # KINDS, RIGID_KINDS, GAP_KINDS and KIND_ORDER are never built from literals here (LIBRARY_KINDS, a filter, may be)
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = [n for t in targets for n in _kind_names(t) if n != "LIBRARY_KINDS"]
            if names and node.value is not None:
                assert not any(isinstance(v, LITERALS) for v in ast.walk(node.value)) or isinstance(node.value, ast.DictComp), \
                    f"{path}:{node.lineno} defines {names} from a literal"


def test_every_path_uses_the_contract_sets():
    from component_request import pipeline
    from owner_approval import sections
    from quote import generate

    assert sections.GAP_KINDS is kinds.KINDS and sections.RIGID_KINDS is kinds.RIGID_KINDS
    assert generate.RIGID_KINDS is kinds.RIGID_KINDS and generate.KINDS == frozenset(kinds.KINDS)
    assert pipeline.KINDS == frozenset(kinds.KINDS) and pipeline.RIGID_KINDS == kinds.RIGID_KINDS
    assert list(analyse.KIND_ORDER) == list(kinds.KINDS)


def test_contract_shape():
    assert kinds.RIGID_KINDS == {"compliance", "vat", "payroll", "wps"}   # a change here is Tier 3 (ADR + security review)
    assert kinds.RIGID_KINDS <= set(kinds.KINDS) and len(set(kinds.KINDS)) == len(kinds.KINDS)


@pytest.mark.parametrize("module", ["quote.generate", "owner_approval.sections", "gap_analysis.kinds"])
def test_kinds_import_does_not_pull_in_blueprint(module):
    """Quote and owner approval reach the kinds without the blueprint registry or its dependencies (review finding)."""
    import subprocess
    import sys

    code = ("import sys; sys.path.insert(0, %r); import %s; "
            "assert not any(p.endswith('/services/blueprint') for p in sys.path), sys.path; "
            "assert 'registry' not in sys.modules and 'gap_analysis.analyse' not in sys.modules" % (str(ROOT / "services/discovery"), module))
    r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
