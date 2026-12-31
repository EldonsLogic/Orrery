"""OPR-028 (ADR-0111): Tool API 0.4.1 states the draft-discard rule the generator applies.

A draft discard that can post is R3; R1 only with registry `draft_discard_evidence`. Run: python3 -m pytest contracts/tests -q
"""
import re
from pathlib import Path

C = Path(__file__).resolve().parent.parent
DOC = (C / "tool-api.md").read_text(encoding="utf-8")
README = (C / "README.md").read_text(encoding="utf-8")


def _para(head):
    m = re.search(rf"^\*\*{head}\.\*\*(.*)$", DOC, re.M)
    assert m, head
    return m.group(1)


def test_version_bumped_and_listed():
    assert re.search(r"^Version: 0\.10\.1$", DOC, re.M)  # 0.4.1 added this rule; 0.5.0 is ADR-0128, 0.6.0 ADR-0132, 0.8.0 and 0.9.0 ADR-0168, 0.10.0 and 0.10.1 ADR-0153
    assert "| 3 | Tool API | [tool-api.md](tool-api.md) | 0.10.1 |" in README


def test_transitions_paragraph_states_r3_default_and_evidence():
    t = _para("Transitions")
    assert "(`cancel_draft`, R1)" not in t
    assert "`draft_discard_evidence`" in t and "R3" in t and "ADR-0111" in t


def test_registry_paragraph_names_the_one_lowering_input_and_its_refusal():
    r = _para("Registry")
    assert "`draft_discard_evidence`" in r and "`posts_nothing`" in r and "`basis`" in r
    assert "TAPI-REGISTRY-001" in r and "TAPI-REGISTRY-002" in r
