"""`factory.codegen` is reached through `Drafter.draft_tests` only, and that takes the same path as `Drafter.draft`: one
gate, one model call (ADR-0065). This file reads the source and needs pytest alone; it runs on every workflow run. What
the gate does is tested in `test_codegen_gate.py`."""
import ast
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
FACTORY = ROOT / "services/blueprint/factory"
ENTRY = "services/blueprint/factory/drafting.py"
OWN = ("services/blueprint/factory/codegen/", "services/blueprint/tests/factory_codegen/")


def loads(text):
    """`codegen` named by an import, an attribute, or a string without spaces (a module name or a path). A file that holds
    the word and cannot be parsed counts too. Not seen: a name joined from pieces, or inside a longer command string."""
    if "codegen" not in text:
        return False
    try:
        nodes = list(ast.walk(ast.parse(text)))
    except (SyntaxError, ValueError):
        return True
    named = [a.name for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names]
    named += [n.module or "" for n in nodes if isinstance(n, ast.ImportFrom)]
    named += [n.attr for n in nodes if isinstance(n, ast.Attribute)]
    named += [n.value for n in nodes
              if isinstance(n, ast.Constant) and isinstance(n.value, str) and not re.search(r"\s", n.value)]
    return any("codegen" in re.split(r"[./\\:]", x) for x in named)


def loaders(root):
    out = []
    for d, dirs, names in os.walk(root):
        dirs[:] = [x for x in dirs if not x.startswith(".") and x != "node_modules"]
        paths = [Path(d) / n for n in names if n.endswith(".py")]
        out += [r for p in paths if not (r := p.relative_to(root).as_posix()).startswith(OWN)
                and loads(p.read_text(encoding="utf-8", errors="replace"))]
    return sorted(out)


def test_only_the_gated_entry_loads_codegen():
    assert loaders(ROOT) == [ENTRY], "call factory.drafting.Drafter.draft_tests: codegen has no gate of its own"


def test_the_check_sees_each_way_to_load_it(tmp_path):
    ways = ("from factory import codegen", "import factory.codegen.parse as g", "from factory.codegen import vet",
            "if 1:\n    from .codegen.parse import run", "from . import runner, codegen", "import_module('factory.codegen')",
            "from factory import (\n    drafting,\n    codegen,\n)",
            "import_module('.codegen', 'factory')", "import_module('services.blueprint.factory.codegen')",
            "import_module('codegen.parse')", "__import__('factory', fromlist=['codegen'])",
            "spec_from_file_location('g', 'services/blueprint/factory/codegen/parse.py')",
            "getattr(factory, 'codegen')", "import factory\nfactory.codegen.parse.run()",
            "resolve_name('factory:codegen')", "p = 'factory\\\\codegen\\\\parse.py'",
            "from factory.drafting import codegen", "import factory.drafting as d\nd.codegen.vet({}, '')")
    for i, line in enumerate(ways):
        (tmp_path / f"w{i}.py").write_text(line + "\n", encoding="utf-8")
    for skipped in (".claude", "node_modules", "web/node_modules", "apps/.venv"):
        (tmp_path / skipped).mkdir(parents=True)
        (tmp_path / skipped / "x.py").write_text(ways[0], encoding="utf-8")
    (tmp_path / "talk.py").write_text('"""Unlike factory.codegen, this drafts."""\n# from factory import codegen\n', encoding="utf-8")
    assert loaders(tmp_path) == sorted(f"w{i}.py" for i in range(len(ways)))


def tree(path):
    return ast.parse(path.read_text(encoding="utf-8"))


def users(node, name):
    """The top-level statements and methods of `node` that read `name`."""
    out = []
    for top in node.body:
        for part in top.body if isinstance(top, ast.ClassDef) else [top]:
            if any(isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Load) for n in ast.walk(part)):
                out.append(getattr(part, "name", None) or part.targets[0].id)
    return out


def test_codegen_is_used_by_one_part_and_that_part_by_one_method():
    entry = tree(FACTORY / "drafting.py")
    assert users(entry, "codegen") == ["TESTS"] and users(entry, "TESTS") == ["draft_tests"]


def test_both_ways_to_draft_are_the_same_call_with_another_part():
    drafter = next(n for n in tree(FACTORY / "drafting.py").body if isinstance(n, ast.ClassDef) and n.name == "Drafter")
    methods = {n.name: n for n in drafter.body if isinstance(n, ast.FunctionDef)}
    assert [n for n in methods if not n.startswith("_")] == ["draft", "draft_tests"]
    for name, part in (("draft", "COMPONENT"), ("draft_tests", "TESTS")):
        doc, *body = methods[name].body
        assert [ast.unparse(x) for x in body] == [f"return self._run({part}, record_id, now, attempt)"]
        assert ast.unparse(methods[name].args) == "self, record_id: str, now: str, attempt: int=1"


def test_the_factory_asks_a_model_in_one_place():
    calls = [p.relative_to(FACTORY).as_posix() for p in sorted(FACTORY.rglob("*.py"))
             for n in ast.walk(tree(p)) if isinstance(n, ast.Attribute) and n.attr == "complete"]
    assert calls == ["drafting.py"]


def test_codegen_reads_no_store_and_writes_no_file():
    """Pure functions on a record the gate returned: no store, port, file, process or network of its own."""
    allowed = {"__future__", "copy", "json", "re", "unicodedata", "typing", "component_request", "component_request.draft",
               "component_request.text", "approval", "vet", "gate", "parse", "", "codes"}
    for p in sorted((FACTORY / "codegen").glob("*.py")):
        nodes = list(ast.walk(tree(p)))
        found = {n.module or "" for n in nodes if isinstance(n, ast.ImportFrom)}
        found |= {a.name for n in nodes if isinstance(n, ast.Import) for a in n.names}
        assert found <= allowed, (p.name, found - allowed)
        names = {n.id for n in nodes if isinstance(n, ast.Name)} | {a.name for n in nodes if isinstance(n, ast.ImportFrom)
                                                                    for a in n.names}
        assert not names & {"open", "exec", "eval", "compile", "__import__", "ComponentRequests", "approved_record"}, p.name
