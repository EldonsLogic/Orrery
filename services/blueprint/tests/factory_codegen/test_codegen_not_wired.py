"""`factory.codegen` is a second AI path with a weaker gate than `factory.drafting`. Nothing may load it yet."""
import ast
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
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


def test_nothing_loads_codegen():
    assert loaders(ROOT) == [], "add the checks listed under Limits in services/blueprint/factory/README.md first"


def test_the_check_sees_each_way_to_load_it(tmp_path):
    ways = ("from factory import codegen", "import factory.codegen.generate as g", "from factory.codegen import generate",
            "if 1:\n    from .codegen.generate import run", "from . import runner, codegen", "import_module('factory.codegen')",
            "from factory import (\n    drafting,\n    codegen,\n)",
            "import_module('.codegen', 'factory')", "import_module('services.blueprint.factory.codegen')",
            "import_module('codegen.generate')", "__import__('factory', fromlist=['codegen'])",
            "spec_from_file_location('g', 'services/blueprint/factory/codegen/generate.py')",
            "getattr(factory, 'codegen')", "import factory\nfactory.codegen.generate.run()",
            "resolve_name('factory:codegen')", "p = 'factory\\\\codegen\\\\generate.py'")
    for i, line in enumerate(ways):
        (tmp_path / f"w{i}.py").write_text(line + "\n", encoding="utf-8")
    for skipped in (".claude", "node_modules", "web/node_modules", "apps/.venv"):
        (tmp_path / skipped).mkdir(parents=True)
        (tmp_path / skipped / "x.py").write_text(ways[0], encoding="utf-8")
    (tmp_path / "talk.py").write_text('"""Unlike factory.codegen, this drafts."""\n# from factory import codegen\n', encoding="utf-8")
    assert loaders(tmp_path) == sorted(f"w{i}.py" for i in range(len(ways)))
