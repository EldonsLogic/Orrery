"""Folded rows in the task trail: known for logs, but product code needs an ID that resolves to a plan row."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import check_pr_trail  # noqa: E402

STATUS = {"A-001": "todo", "A-005": "doing"}
HOSTS = {"A-002": "A-005", "A-003": "#12", "A-004": "#99"}


def test_folded_ids_are_known_and_resolve_to_their_host_row():
    unknown, resolved = check_pr_trail.resolve_ids(["A-001", "A-002"], STATUS, HOSTS)
    assert unknown == []
    assert resolved == {"A-001": "todo", "A-002": "doing"}


def test_ids_that_are_neither_rows_nor_folded_are_unknown():
    unknown, _ = check_pr_trail.resolve_ids(["A-001", "B-001"], STATUS, HOSTS)
    assert unknown == ["B-001"]


def test_an_id_folded_into_another_pr_resolves_to_no_row():
    unknown, resolved = check_pr_trail.resolve_ids(["A-004"], STATUS, HOSTS, pr=12)
    assert unknown == [] and resolved == {}


def test_an_id_folded_into_this_pr_counts_as_in_progress():
    _, resolved = check_pr_trail.resolve_ids(["A-003"], STATUS, HOSTS, pr=12)
    assert resolved == {"A-003": "doing"}
    _, resolved = check_pr_trail.resolve_ids(["A-003"], STATUS, HOSTS)
    assert resolved == {}


def test_pr_number_from_flag_or_ci_ref(monkeypatch):
    monkeypatch.setenv("GITHUB_REF", "refs/pull/590/merge")
    assert check_pr_trail.pr_number(None, ask_gh=False) == 590
    assert check_pr_trail.pr_number("7", ask_gh=False) == 7
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    assert check_pr_trail.pr_number(None, ask_gh=False) is None
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert check_pr_trail.pr_number(None) is None  # never asks gh in CI


def _run(tmp_path, monkeypatch, plan_ids, product=True, pr=None):
    """Run main() against a throwaway repo with one log naming plan_ids and, optionally, a product file."""
    import subprocess

    def sh(*a):
        subprocess.run(a, cwd=tmp_path, check=True, capture_output=True)

    (tmp_path / "docs" / "log").mkdir(parents=True)
    (tmp_path / "docs" / "PLAN.md").write_text(
        "| ID | Item | Part | Gate | Depends | Owner | Status |\n|---|---|---|---|---|---|---|\n"
        "| A-001 | x | P | G1 | - | eldon | doing |\n\n## Folded rows\n\n"
        "- A-002: folded into #12\n- A-003: folded into A-001\n", encoding="utf-8")
    sh("git", "init", "-q")
    sh("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "add", ".")
    sh("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "A-001: base")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True).stdout.strip()
    (tmp_path / "docs" / "log" / "s.md").write_text(f"Plan IDs: {plan_ids}\n", encoding="utf-8")
    if product:
        (tmp_path / "services").mkdir()
        (tmp_path / "services" / "x.py").write_text("x = 1\n", encoding="utf-8")
    sh("git", "add", ".")
    sh("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "AB-001: work")
    monkeypatch.setattr(check_pr_trail, "ROOT", tmp_path)
    import plan_lib
    monkeypatch.setattr(plan_lib, "ROOT", tmp_path)
    monkeypatch.delenv("GITHUB_REF", raising=False)
    argv = ["check_pr_trail.py", "--base", base] + (["--pr", str(pr)] if pr else [])
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(check_pr_trail, "pr_number", lambda arg, ask_gh=True: int(arg) if arg else None)
    return check_pr_trail.main()


def test_product_code_with_only_a_folded_id_hosted_elsewhere_fails(tmp_path, monkeypatch, capsys):
    assert _run(tmp_path, monkeypatch, "A-002") == 1
    assert "no listed ID is a plan row" in capsys.readouterr().out


def test_product_code_passes_through_a_host_row(tmp_path, monkeypatch):
    assert _run(tmp_path, monkeypatch, "A-003") == 0


def test_product_code_passes_when_the_folded_id_is_hosted_by_this_pr(tmp_path, monkeypatch):
    assert _run(tmp_path, monkeypatch, "A-002", pr=12) == 0
