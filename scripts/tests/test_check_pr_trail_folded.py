"""A session log naming a folded row stays valid (RULES 53)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import check_pr_trail  # noqa: E402


def test_folded_ids_are_known_to_the_trail_check():
    assert check_pr_trail.unknown_ids(["A-001", "A-002"], {"A-001": "todo"}, {"A-002"}) == []


def test_ids_that_are_neither_rows_nor_folded_are_unknown():
    assert check_pr_trail.unknown_ids(["A-001", "B-001"], {"A-001": "todo"}, {"A-002"}) == ["B-001"]
