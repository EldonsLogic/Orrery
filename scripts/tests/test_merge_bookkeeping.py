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
