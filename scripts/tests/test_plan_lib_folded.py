"""Folded rows (RULES 53): valid for Depends, never counted as plan rows."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import plan_lib  # noqa: E402

HEAD = "| ID | Item | Part | Gate | Depends | Owner | Status |\n|---|---|---|---|---|---|---|\n"


def write(tmp_path, body):
    p = tmp_path / "PLAN.md"
    p.write_text(body, encoding="utf-8")
    return p


def test_folded_ids_read_only_from_the_folded_section(tmp_path):
    p = write(tmp_path, HEAD + "| A-001 | x | P | G1 | - | eldon | todo |\n\n## Folded rows\n\n"
              "- A-002: folded into A-001\n- not a row\n\n## Other\n\n- A-003: folded into A-001\n")
    assert plan_lib.folded_ids(p) == {"A-002"}


def test_folded_ids_are_not_rows_and_resolve_depends(tmp_path):
    p = write(tmp_path, HEAD + "| A-001 | x | P | G1 | A-002 | eldon | todo |\n\n## Folded rows\n\n"
              "- A-002: folded into #12\n")
    rows, errors = plan_lib.parse_plan(p)
    assert [r["ID"] for r in rows] == ["A-001"]
    assert errors == []


def test_unknown_depends_still_fails(tmp_path):
    p = write(tmp_path, HEAD + "| A-001 | x | P | G1 | A-009 | eldon | todo |\n")
    _, errors = plan_lib.parse_plan(p)
    assert any("unknown ID 'A-009'" in e for e in errors)


def test_an_id_cannot_be_both_a_row_and_folded(tmp_path):
    p = write(tmp_path, HEAD + "| A-001 | x | P | G1 | - | eldon | todo |\n\n## Folded rows\n\n"
              "- A-001: folded into #12\n")
    _, errors = plan_lib.parse_plan(p)
    assert any("both a plan row and a folded row" in e for e in errors)
