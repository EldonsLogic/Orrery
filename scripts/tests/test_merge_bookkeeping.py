"""GOV-100: row-wise merge helper and its CI check, on fixture repos built in tmp."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_merge_bookkeeping as cmb  # noqa: E402
import merge_bookkeeping as mb  # noqa: E402

PLAN = "docs/PLAN.md"
A, B = "| GOV-001 | a | todo |", "| GOV-002 | b | todo |"
B_DONE, B_DOING = "| GOV-002 | b | done |", "| GOV-002 | b | doing |"
C, D = "| GOV-003 | c | todo |", "| GOV-004 | d | todo |"


def doc(rows, footer="Footer."):
    return "# Plan\n\n| ID | Item | Status |\n|---|---|---|\n" + "".join(r + "\n" for r in rows) + f"\n{footer}\n"


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def write(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text)


def commit(msg):
    git("add", "-A")
    assert git("commit", "-q", "-m", msg).returncode == 0


@pytest.fixture(autouse=True)
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "fixture")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "fixture@example.invalid")
    monkeypatch.chdir(tmp_path)
    git("init", "-q", "-b", "main")
    write(PLAN, doc([A, B]))
    write("README.md", "readme\n")
    commit("base")
    git("checkout", "-q", "-b", "feature")


def merge_main(feature_doc, main_doc):
    """Commit each side's PLAN.md, then merge main into feature; True if it conflicted."""
    write(PLAN, feature_doc)
    commit("feature")
    git("checkout", "-q", "main")
    write(PLAN, main_doc)
    commit("main")
    git("checkout", "-q", "feature")
    return git("merge", "-q", "--no-edit", "main").returncode != 0


def check(capsys):
    capsys.readouterr()  # drop the helper's output
    code = cmb.main(["--base", "main", "--head", "HEAD"])
    return code, capsys.readouterr().out


@pytest.mark.parametrize("feature_rows, main_rows, expected", [
    ([A, B, C], [A, B, D], [A, B, C, D]),  # both sides add different rows
    ([A, B_DONE], [A, B, C], [A, B_DONE, C]),  # one side flips a status, the other adds
])
def test_helper_resolves_and_check_passes(feature_rows, main_rows, expected, capsys):
    assert merge_main(doc(feature_rows), doc(main_rows))
    assert mb.main() == 0
    assert git("commit", "-q", "--no-edit").returncode == 0
    assert Path(PLAN).read_text() == doc(expected)
    code, out = check(capsys)
    assert code == 0 and out.startswith("PASS "), out


@pytest.mark.parametrize("feature_doc, main_doc, message", [
    (doc([A, B_DOING]), doc([A, B_DONE]), "GOV-002 changed differently on both sides"),
    (doc([A, B], "Footer one."), doc([A, B], "Footer two."), "conflict outside table rows"),
    (doc([A, B, C]), doc([A, B, "| GOV-003 | other | todo |"]), "GOV-003 changed differently"),
])
def test_helper_stops_and_changes_nothing(feature_doc, main_doc, message, capsys):
    assert merge_main(feature_doc, main_doc)
    before, status = Path(PLAN).read_bytes(), git("status", "--porcelain").stdout
    assert mb.main() == 1
    assert message in capsys.readouterr().err
    assert Path(PLAN).read_bytes() == before and git("status", "--porcelain").stdout == status


@pytest.mark.parametrize("hand_edit", [
    lambda: write("README.md", "edited during the merge\n"),
    lambda: write(PLAN, Path(PLAN).read_text().replace("| GOV-001 | a |", "| GOV-001 | a2 |")),
])
def test_check_fails_on_hand_edit_inside_merge(hand_edit, capsys):
    assert merge_main(doc([A, B, C]), doc([A, B, D]))
    assert mb.main() == 0
    hand_edit()
    git("add", "-A")
    assert git("commit", "-q", "--no-edit").returncode == 0
    code, out = check(capsys)
    assert code == 1 and out.startswith("FAIL ") and "hand edit" in out, out


def test_check_fails_on_hand_resolved_non_row_conflict(capsys):
    assert merge_main(doc([A, B], "Footer one."), doc([A, B], "Footer two."))
    write(PLAN, doc([A, B], "Footer one and two."))
    commit("Merge main by hand")
    code, out = check(capsys)
    assert code == 1 and "FAIL " in out and "outside table rows" in out, out


def test_check_passes_clean_merge_and_skips_other_merges(capsys):
    git("checkout", "-q", "-b", "side", "main")
    write("side.txt", "side\n")
    commit("side")
    git("checkout", "-q", "feature")
    assert not merge_main(doc([A, B, C]), doc([A, B]).replace("Footer.", "Footer, edited."))
    assert git("merge", "-q", "--no-edit", "side").returncode == 0
    code, out = check(capsys)
    assert code == 0 and "PASS " in out and "SKIP " in out, out


SCRIPTS = Path(__file__).resolve().parents[1]
INDEX, QUESTIONS = "docs/decisions/INDEX.md", "docs/open-questions.md"


def adr(n, status="Proposed"):
    return f"| [ADR-{n:04d} Title {n}](ADR-{n:04d}-title.md) | {status} |"


def q(n, status="open"):
    return f"| Q-{n} | question {n} | {status} |"


def merge_main_at(path, base_rows, feature_rows, main_rows):
    """Like merge_main for any bookkeeping file, starting from base_rows on main."""
    git("checkout", "-q", "main")
    write(path, doc(base_rows))
    if git("status", "--porcelain").stdout:
        commit("base rows")
    git("checkout", "-q", "-B", "feature", "main")
    write(path, doc(feature_rows))
    commit("feature")
    git("checkout", "-q", "main")
    write(path, doc(main_rows))
    commit("main")
    git("checkout", "-q", "feature")
    return git("merge", "-q", "--no-edit", "main").returncode != 0


@pytest.mark.parametrize("path, row", [(INDEX, adr), (QUESTIONS, q)])
def test_index_and_open_question_rows(path, row, capsys):
    base, feature = [row(1), row(2)], [row(1), row(2), row(3)]
    main = [row(1), row(2, "Accepted" if path == INDEX else "closed"), row(4)]
    assert merge_main_at(path, base, feature, main)
    assert mb.main() == 0
    assert git("commit", "-q", "--no-edit").returncode == 0
    assert Path(path).read_text() == doc([row(1), main[1], row(3), row(4)])
    code, out = check(capsys)
    assert code == 0 and "PASS " in out, out


def test_row_deleted_on_one_side_unchanged_on_other_stays_deleted(capsys):
    # The branch drops GOV-002 and adds GOV-003; main leaves GOV-002 alone and adds GOV-004.
    assert merge_main_at(PLAN, [A, B], [A, C], [A, B, D])
    assert mb.main() == 0
    assert git("commit", "-q", "--no-edit").returncode == 0
    assert Path(PLAN).read_text() == doc([A, C, D])
    code, out = check(capsys)
    assert code == 0 and "PASS " in out, out


def test_reorder_keeps_branch_order_and_main_change(capsys):
    # The branch reorders and adds GOV-003; main flips GOV-002 to done.
    assert merge_main_at(PLAN, [A, B], [B, A, C], [A, B_DONE])
    assert mb.main() == 0
    assert git("commit", "-q", "--no-edit").returncode == 0
    assert Path(PLAN).read_text() == doc([B_DONE, A, C])
    code, out = check(capsys)
    assert code == 0 and "PASS " in out, out


def test_tampered_checker_in_pr_does_not_change_mains_verdict():
    """CI runs main's checker by path against the PR's commits (GOV-100 finding 1).

    The PR replaces the checker and helper with `exit 0` stubs and hand-edits a merge;
    main's copy, run as a separate process from outside the PR tree, still fails it."""
    stub = "import sys\nsys.exit(0)\n"
    write("scripts/check_merge_bookkeeping.py", stub)
    write("scripts/merge_bookkeeping.py", stub)
    write("merge_bookkeeping.py", stub)
    commit("PR switches the check off")
    assert merge_main(doc([A, B, C]), doc([A, B, D]))
    assert mb.main() == 0
    write("README.md", "hand edit inside the merge\n")
    git("add", "-A")
    assert git("commit", "-q", "--no-edit").returncode == 0
    r = subprocess.run([sys.executable, str(SCRIPTS / "check_merge_bookkeeping.py"),
                        "--base", "main", "--head", "HEAD"], capture_output=True, text=True)
    assert r.returncode == 1 and "FAIL " in r.stdout and "hand edit" in r.stdout, r.stdout + r.stderr
    tampered = subprocess.run([sys.executable, "scripts/check_merge_bookkeeping.py"])
    assert tampered.returncode == 0  # the PR's own copy would have passed it


@pytest.mark.parametrize("hand_edit, verdict", [(False, "PASS "), (True, "FAIL ")])
def test_merge_with_main_as_first_parent_is_checked(hand_edit, verdict, capsys):
    """Round-2 finding: a merge made from main's side (first parent on main, second the
    branch) used to print SKIP whatever its tree held; now it is checked like any other."""
    write(PLAN, doc([A, B, C]))
    commit("feature")
    git("checkout", "-q", "main")
    write(PLAN, doc([A, B, D]))
    commit("main")
    git("checkout", "-q", "--detach", "main")
    assert git("merge", "-q", "--no-edit", "feature").returncode != 0
    assert mb.main() == 0
    if hand_edit:
        write("README.md", "hand edit inside the merge\n")
        git("add", "-A")
    assert git("commit", "-q", "--no-edit").returncode == 0
    git("checkout", "-q", "-B", "feature")
    parents = git("rev-list", "--parents", "-n", "1", "HEAD").stdout.split()[1:]
    assert parents[0] == git("rev-parse", "main").stdout.strip()
    code, out = check(capsys)
    assert code == (1 if hand_edit else 0) and out.startswith(verdict) and "SKIP" not in out, out


def test_octopus_merge_fails(capsys):
    write("feature.txt", "feature\n")
    commit("feature")
    git("checkout", "-q", "-b", "other", "main")
    write("other.txt", "other\n")
    commit("other")
    git("checkout", "-q", "main")
    write("main.txt", "main\n")
    commit("main")
    git("checkout", "-q", "feature")
    assert git("merge", "-q", "--no-edit", "main", "other").returncode == 0
    code, out = check(capsys)
    assert code == 1 and "FAIL " in out and "3 parents" in out, out


def test_merge_with_two_merge_bases_fails(capsys):
    # Criss-cross: each side merges the other's first commit, then main is merged again.
    write("f.txt", "f\n")
    commit("f1")
    git("checkout", "-q", "main")
    write("m.txt", "m\n")
    commit("m1")
    git("checkout", "-q", "feature")
    assert git("merge", "-q", "--no-edit", "main").returncode == 0
    git("checkout", "-q", "main")
    assert git("merge", "-q", "--no-edit", "feature~1").returncode == 0
    write("m2.txt", "m2\n")
    commit("m2")
    git("checkout", "-q", "feature")
    assert git("merge", "-q", "--no-edit", "main").returncode == 0
    code, out = check(capsys)
    assert code == 1 and "2 merge bases" in out, out
