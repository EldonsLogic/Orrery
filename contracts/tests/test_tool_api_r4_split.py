"""OPR-021 (ADR-0128, Q-104): Tool API 0.5.0 states that each R4 transition is its own tool.

Run: python3 -m pytest contracts/tests -q
"""
import re
from pathlib import Path

C = Path(__file__).resolve().parent.parent
DOC = (C / "tool-api.md").read_text(encoding="utf-8")
README = (C / "README.md").read_text(encoding="utf-8")


def test_version_and_readme():
    assert re.search(r"^Version: 0\.10\.0$", DOC, re.M)
    assert "| 3 | Tool API | [tool-api.md](tool-api.md) | 0.10.0 |" in README


def test_generation_rule_names_the_split_tool_and_its_check():
    rule = next(line for line in DOC.splitlines() if line.startswith("3. For each workflow transition"))
    assert "`<entity>.transition_<id>`" in rule and "ADR-0128" in rule and "`TAPI-TRANS-003`" in rule
    assert (C.parent / "docs/decisions/ADR-0128-one-tool-per-r4-transition.md").is_file()
