"""BPL-075: gap and rigid kinds have one definition, `contracts/gap-analysis-kinds.json` (ADR-0101), read by
`services/discovery/gap_kinds.py` (gap analysis, quote, owner approval) and by the component request pipeline. A module
that writes its own kind list (even an identical one) fails here, so a kind added to the contract changes all four paths."""
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

import gap_kinds

ROOT = Path(gap_kinds.__file__).resolve().parents[2]
CONTRACT = ROOT / "contracts" / "gap-analysis-kinds.json"
# the four consumers: they may not name a statutory kind in any literal at all
USERS = (
    "services/discovery/gap_analysis/analyse.py",
    "services/discovery/quote/generate.py",
    "services/discovery/owner_approval/sections.py",
    "services/blueprint/component_request/pipeline.py",
)
# the wider guard covers all production code that could consume the kinds, new modules included
SCANNED = ("services/discovery", "services/blueprint/component_request")
READERS = {"services/discovery/gap_kinds.py"}   # reads the contract; holds no kind literal either, but is the one source
RIGID = gap_kinds.RIGID_KINDS
LITERALS = (ast.Set, ast.Tuple, ast.List)


def _production_files():
    files = []
    for top in SCANNED:
        for p in sorted((ROOT / top).rglob("*.py")):
            rel = p.relative_to(ROOT).as_posix()
            if "tests" not in p.relative_to(ROOT).parts and rel not in READERS:
                files.append(rel)
    return files


def _docstrings(tree):
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body \
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
            out.add(id(n.body[0].value))
    return out


def _mentions_kind(node):
    for x in ast.walk(node):
        if isinstance(x, ast.Name) and "kind" in x.id.lower() or isinstance(x, ast.Attribute) and "kind" in x.attr.lower():
            return True
        if isinstance(x, ast.Constant) and isinstance(x.value, str) and "kind" in x.value.lower():
            return True
    return False


def _words(text):
    """Tokenise both ways: whole `a-z_` runs (a future kind may hold `_`) and `a-z` runs (`_` as a separator)."""
    return set(re.findall(r"[a-z_]+", text)) | set(re.findall(r"[a-z]+", text))


def private_kind_lists(source, strict=False):
    """Places in `source` that define a kind list of their own. `strict` (the four consumers): any literal naming a
    statutory kind. Otherwise (field names such as `vat` or a `compliance` section are common): a literal or a non-doc
    string naming two or more statutory kinds, a `*KINDS` or `KIND_ORDER` built from a literal with a statutory kind,
    or a comparison of something called `kind` with a statutory kind."""
    tree = ast.parse(source)
    docs = _docstrings(tree)
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, LITERALS) or isinstance(node, ast.Dict):
            elts = node.keys if isinstance(node, ast.Dict) else node.elts
            found = {e.value for e in elts if isinstance(e, ast.Constant) and isinstance(e.value, str)} & RIGID
            if found and (strict and not isinstance(node, ast.Dict) or len(found) >= 2):
                hits.append((node.lineno, "literal"))
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs \
                and len(_words(node.value) & RIGID) >= 2:
            hits.append((node.lineno, "string"))   # "vat payroll wps".split(), "vat_payroll_wps".split("_") and the like
        if isinstance(node, ast.Compare):
            # an operand that is a string, or a set, tuple or list of strings (not a string inside a call such as .get)
            sides = [node.left, *node.comparators]
            consts = {c.value for side in sides for c in ([side] + list(side.elts if isinstance(side, LITERALS) else []))
                      if isinstance(c, ast.Constant) and isinstance(c.value, str)}
            if consts & RIGID and (strict or _mentions_kind(node)):
                hits.append((node.lineno, "compare"))
        if isinstance(node, ast.match_case) and any(isinstance(c, ast.Constant) and c.value in RIGID
                                                    for c in ast.walk(node.pattern)):
            hits.append((node.pattern.lineno, "case"))   # match kind: case "vat":
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = [t.id for tg in targets for t in ast.walk(tg)
                     if isinstance(t, ast.Name) and (t.id.endswith("KINDS") or t.id == "KIND_ORDER")]
            values = {v.value for v in ast.walk(node.value) if isinstance(v, ast.Constant) and isinstance(v.value, str)}
            if names and values & RIGID:
                hits.append((node.lineno, "assign"))
    return hits


@pytest.mark.parametrize("path", _production_files())
def test_no_module_defines_its_own_kind_list(path):
    hits = private_kind_lists((ROOT / path).read_text(encoding="utf-8"), strict=path in USERS)
    assert not hits, f"{path}: defines its own gap kinds at {hits}; read contracts/gap-analysis-kinds.json"


def test_the_scan_reaches_every_consumer_and_new_code():
    files = set(_production_files())
    assert set(USERS) <= files
    assert len(files) > len(USERS) + 20   # the whole discovery service and the request pipeline, not a fixed list


@pytest.mark.parametrize("source", [
    'RIGID_KINDS = frozenset({"compliance", "vat", "payroll", "wps"})',
    'STATUTORY = "vat payroll wps".split()',
    'STATUTORY = "vat_payroll_wps".split("_")',
    'X = ("vat", "payroll")',
    'ORDER = {"compliance": 0, "vat": 1}',
    'hint = "rigid" if r["kind"] == "compliance" else "configurable"',
    'if kind in ("wps",): pass',
    'MY_KINDS = ["vat"]',
    'match kind:\n    case "vat":\n        pass',
])
def test_the_guard_catches_a_private_list(source):
    assert private_kind_lists(source)


@pytest.mark.parametrize("source", [
    'SECTION_ORDER = ("company", "compliance", "locations")',   # a Blueprint section, not a kind list
    'if "vat" in amounts: pass',                                # an invoice field
    'def f():\n    """compliance, vat, payroll and wps are rigid."""',
    'LIBRARY_KINDS = {"entity", "workflow", "report"}',
    # a Blueprint pointer: written whole, "/compliance/vat" holds two statutory words and the string rule refuses it,
    # so analyse.py joins a prefix to one word (the rule stays strict: "/vat/payroll/wps".split("/") is a list)
    '_COMPLIANCE = "/compliance"\nadd_na("vat", "vat.unmapped", f"{_COMPLIANCE}/vat")',
])
def test_the_guard_allows_other_uses_of_the_words(source):
    assert not private_kind_lists(source)


def test_every_path_uses_the_contract_sets():
    from component_request import pipeline
    from owner_approval import sections
    from quote import generate
    import gap_analysis.analyse  # noqa: F401

    analyse_module = sys.modules["gap_analysis.analyse"]
    assert sections.GAP_KINDS is gap_kinds.KINDS and sections.RIGID_KINDS is gap_kinds.RIGID_KINDS
    assert generate.RIGID_KINDS is gap_kinds.RIGID_KINDS and generate.KINDS == frozenset(gap_kinds.KINDS)
    assert analyse_module.RIGID_KINDS is gap_kinds.RIGID_KINDS and list(analyse_module.KIND_ORDER) == list(gap_kinds.KINDS)
    assert pipeline.KINDS == frozenset(gap_kinds.KINDS) and pipeline.RIGID_KINDS == gap_kinds.RIGID_KINDS


def test_contract_shape():
    doc = json.loads(CONTRACT.read_text(encoding="utf-8"))
    assert gap_kinds.KINDS == tuple(doc["kinds"]) and gap_kinds.RIGID_KINDS == frozenset(doc["rigid"])
    assert gap_kinds.RIGID_KINDS == {"compliance", "vat", "payroll", "wps"}   # a change here is Tier 3 (ADR + security review)
    # the whole report order: the one gap analysis ships since DSC-020 (integration before vat)
    assert gap_kinds.KINDS == ("compliance", "component", "entity", "workflow", "report",
                               "integration", "vat", "payroll", "wps", "platform")


BAD = [
    ("{", "unreadable"),
    ('{"kinds": ["a"]}', "unreadable"),
    ('{"kinds": [], "rigid": []}', "non-empty"),
    ('{"kinds": ["a", "a"], "rigid": ["a"]}', "repeats"),
    ('{"kinds": ["a"], "rigid": ["a", "a"]}', "repeats"),
    ('{"kinds": ["a"], "rigid": ["b"]}', "subset"),
    ('{"kinds": ["a", 1], "rigid": ["a"]}', "non-empty"),
    ('{"kinds": "ab", "rigid": ["a"]}', "non-empty"),
    ('[]', "unreadable"),
    ('{"kinds": ["vat", "a"], "rigid": ["vat"], "rigid": ["a"]}', "unreadable"),   # a repeated key must not win
    ('{"kinds": ["vat ", "VAT"], "rigid": ["VAT"]}', "a-z_"),
    ('{"kinds": [""], "rigid": [""]}', "a-z_"),
]


@pytest.mark.parametrize("text,why", BAD)
def test_both_readers_refuse_a_bad_contract(tmp_path, text, why):
    from component_request import pipeline

    f = tmp_path / "kinds.json"
    f.write_text(text, encoding="utf-8")
    for read in (gap_kinds.read, pipeline._load_gap_kinds):
        with pytest.raises(ImportError, match=why):
            read(f)


def test_both_readers_refuse_a_missing_contract(tmp_path):
    from component_request import pipeline

    for read in (gap_kinds.read, pipeline._load_gap_kinds):
        with pytest.raises(ImportError, match="unreadable"):
            read(tmp_path / "missing.json")


def _run(code):
    path = [str(ROOT / "services/discovery"), str(ROOT / "services/blueprint")]
    r = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path[:0] = {path!r}; {code}"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("module", ["quote.generate", "owner_approval.sections", "gap_kinds"])
def test_kinds_import_does_not_pull_in_gap_analysis(module):
    """Quote and owner approval reach the kinds without running the gap analysis package (and its registry import)."""
    _run(f"import {module}; assert 'gap_analysis' not in sys.modules and 'registry' not in sys.modules, sorted(sys.modules)")


@pytest.mark.parametrize("first", ["gap_analysis.analyse", "gap_analysis", "quote.generate", "owner_approval.sections"])
def test_package_analyse_is_the_function_in_any_import_order(first):
    """Review item 8: importing the submodule first must not leave `gap_analysis.analyse` bound to the module."""
    _run(f"import {first}; import gap_analysis; from gap_analysis import analyse; "
         "assert callable(analyse) and callable(gap_analysis.analyse), type(analyse); "
         "assert gap_analysis.analyse is analyse is sys.modules['gap_analysis.analyse'].analyse")


def test_pipeline_reads_data_only():
    """Review item 5: the pipeline reads the contract as data and executes no discovery file."""
    src = (ROOT / "services/blueprint/component_request/pipeline.py").read_text(encoding="utf-8")
    assert "importlib" not in src and "spec_from_file_location" not in src and "exec_module" not in src
    assert '"contracts" / "gap-analysis-kinds.json"' in src
