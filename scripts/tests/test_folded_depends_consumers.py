"""plan_review, build_status and check_plan_independence resolve a folded dependency through its host row."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build_status  # noqa: E402
import check_plan_independence  # noqa: E402
import plan_lib  # noqa: E402
import plan_review  # noqa: E402

HEAD = "| ID | Item | Part | Gate | Depends | Owner | Status |\n|---|---|---|---|---|---|---|\n"


def plan(tmp_path, body):
    p = tmp_path / "PLAN.md"
    p.write_text(HEAD + body, encoding="utf-8")
    return plan_lib.parse_plan(p)


def test_plan_review_uses_the_host_row_for_readiness_and_gates(tmp_path):
    rows, errors = plan(tmp_path, "| A-001 | x | P | G2 | - | eldon | done |\n"
                        "| A-003 | y | P | G1 | A-002 | eldon | todo |\n\n## Folded rows\n\n- A-002: folded into A-001\n")
    assert errors == []
    out = plan_review.review(rows, set(), "G1")
    assert out["ready"] == {"eldon": ["A-003"]}
    rows[0]["Status"] = "todo"
    out = plan_review.review(rows, set(), "G1")
    assert out["gate_inversions"] == ["A-003 (G1) depends on A-001 (G2)"]


def test_plan_review_flags_an_unresolved_dependency_instead_of_crashing(tmp_path):
    rows, _ = plan(tmp_path, "| A-003 | y | P | G1 | A-002 | eldon | todo |\n\n## Folded rows\n\n- A-002: folded into #9\n")
    out = plan_review.review(rows, set(), "G1")
    assert out["ready"] == {}
    assert out["gate_inversions"] == ["A-003 (G1) depends on A-002, which is not a plan row"]


def test_independence_checks_a_folded_dependency_against_its_host_row(tmp_path):
    rows, errors = plan(tmp_path, "| A-001 | x | P | G1 | - | partner | todo |\n"
                        "| A-003 | y | P | G1 | A-002 | eldon | todo |\n\n## Folded rows\n\n- A-002: folded into A-001\n")
    assert errors == []
    errs = check_plan_independence.check(rows)
    assert len(errs) == 1 and "depends on A-001 (partner, G1)" in errs[0]


def test_independence_fails_closed_on_an_unresolved_dependency(tmp_path):
    rows, errors = plan(tmp_path, "| A-003 | y | P | G1 | A-002 | eldon | todo |\n\n## Folded rows\n\n- A-002: folded into #9\n")
    assert errors
    assert any("not a plan row" in e for e in check_plan_independence.check(rows))


def test_build_status_shows_a_row_ready_through_a_folded_dependency(tmp_path, monkeypatch):
    p = tmp_path / "PLAN.md"
    p.write_text(HEAD + "| A-001 | x | P | G1 | - | eldon | done |\n| A-003 | y | P | G1 | A-002 | eldon | todo |\n\n"
                 "## Folded rows\n\n- A-002: folded into A-001\n", encoding="utf-8")
    monkeypatch.setattr(build_status, "parse_plan", lambda: plan_lib.parse_plan(p))
    text = build_status.render()
    ready = text.split("## Ready to start")[1].split("## Queue")[0]
    assert "A-003" in ready
    assert "## Plan errors\n\n- none" in text
