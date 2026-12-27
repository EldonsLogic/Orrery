"""BPL-017: `storesPersonalData` is only taken away from true in the pull request that moves a component to `reviewed` with a
named reviewer (ADR-0065 item 5). Real git repositories in a temp folder; the script is run as CI runs it."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_component_reviewers.py"
sys.path.insert(0, str(SCRIPT.parent))
import check_component_reviewers as c  # noqa: E402

PATH = "components/field/visits/manifest.json"


def manifest(says=True, level="draft", reviewer=None, factory=True, cid="field.visits", version="0.1.0"):
    m = {"id": cid, "version": version, "owner": {"github": "eldonslogic"}, "certification": {"level": level},
         "origin": {"source": "component_factory" if factory else "library"}}
    if reviewer:
        m["certification"]["reviewedBy"] = [reviewer]
    if says is not None:
        m["dataHandling"] = {"storesPersonalData": says} if says != "no word" else {"sendsDataToModels": False}
    return m


REVIEWED = dict(says=False, level="reviewed", reviewer="sayegh9")


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        return subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.test", *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    def tree(files):
        """The tree is these manifests and nothing else, committed. -> the commit"""
        for p in tmp_path.rglob("*.json"):
            p.unlink()
        for folder in ("components", c.FIXTURES_DIR, c.LIBRARY_DIR):
            (tmp_path / folder).mkdir(parents=True, exist_ok=True)
        for rel, m in files.items():
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / rel).write_text(m if isinstance(m, str) else json.dumps(m), encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "--allow-empty", "-m", "x")
        return git("rev-parse", "HEAD")

    def check(before, after, base=None):
        sha = tree(before)
        tree(after)
        return c.run(tmp_path, base or sha)
    git("init", "-q")
    check.tree, check.root = tree, tmp_path
    return check


@pytest.mark.parametrize("level", ["reviewed", "certified"])
def test_the_pull_request_that_reviews_the_component_may_say_no_personal_data(repo, level):
    assert repo({PATH: manifest()}, {PATH: manifest(**dict(REVIEWED, level=level))}) == 0


@pytest.mark.parametrize("before,after", [
    (dict(), dict(says=False)),                                                     # still a draft
    (dict(), dict(says=False, level="tested")),
    (dict(), dict(says=None)),                                                      # not said is not true
    (dict(), dict(says=False, factory=False)),                                      # the origin removed on the way
    (dict(level="reviewed", reviewer="sayegh9"), REVIEWED),                         # reviewed before, flag changed later
    (dict(level="reviewed", reviewer="sayegh9"), dict(REVIEWED, version="0.2.0")),  # and with a new version number
    (dict(factory=False, level="tested"), dict(says=False, factory=False, level="tested")),   # a component people wrote
    (dict(factory=False, says=None), dict(says=False, factory=False)),
    (dict(factory=False, says="no word"), dict(says=False, factory=False)),
])
def test_any_other_pull_request_may_not(repo, capsys, before, after):
    assert repo({PATH: manifest(**before)}, {PATH: manifest(**after)}) == 1
    out = capsys.readouterr().out
    assert PATH in out and "storesPersonalData" in out and "'reviewed'" in out and out.count("ADR-0065") == 1


@pytest.mark.parametrize("reviewer", [None, "eldonslogic", "@EldonsLogic", "not a login"])
def test_the_move_needs_a_named_reviewer_who_is_not_the_owner(repo, reviewer):
    assert repo({PATH: manifest()}, {PATH: manifest(**dict(REVIEWED, reviewer=reviewer))}) == 1


def test_a_component_that_moves_to_another_folder_keeps_its_history(repo):
    other = "components/field/visit_log/manifest.json"
    seen = manifest(level="reviewed", reviewer="sayegh9")
    assert repo({PATH: seen}, {other: manifest(**REVIEWED)}) == 1
    assert repo({PATH: manifest()}, {other: manifest(**REVIEWED)}) == 0


def test_a_new_version_beside_the_old_one(repo):
    new = "components/field/visits/0.2.0/manifest.json"
    old = {PATH: manifest(level="reviewed", reviewer="sayegh9")}
    assert repo(old, old | {new: manifest(says=False, level="tested", version="0.2.0", factory=False)}) == 1
    assert repo(old, old | {new: manifest(**dict(REVIEWED, version="0.2.0"))}) == 0


def test_a_new_ai_draft_enters_with_true_and_a_component_people_wrote_may_say_false(repo):
    assert repo({}, {PATH: manifest()}) == 0
    assert repo({}, {PATH: manifest(says=False)}) == 1
    assert repo({}, {PATH: manifest(says=False, factory=False, level="tested")}) == 0


def test_two_versions_that_differ_do_not_stop_a_later_pull_request(repo):
    new = "components/field/visits/0.2.0/manifest.json"
    two = {PATH: manifest(says=False, factory=False, level="tested"), new: manifest(factory=False, level="tested", version="0.2.0")}
    assert repo({PATH: two[PATH]}, two) == 0
    assert repo(two, two) == 0
    assert repo(two, two | {new: manifest(says=False, factory=False, level="tested", version="0.2.0")}) == 1
    # nor may the newer version take the older one's file and its word
    assert repo(two, {PATH: manifest(says=False, factory=False, level="tested", version="0.2.0")}) == 1


@pytest.mark.parametrize("origin", [None, {}, "library", {"source": None}, {"source": "somebody"}])
def test_a_new_component_that_does_not_say_where_it_comes_from_counts_as_an_ai_draft(repo, capsys, origin):
    def bare(**kw):
        m = manifest(**kw)
        del m["origin"]
        return m if origin is None else m | {"origin": origin}
    for level in ("draft", "tested"):
        assert repo({}, {PATH: bare(says=False, level=level)}) == 1
        out = capsys.readouterr().out
        assert PATH in out and "origin.source" in out and "storesPersonalData" in out
    assert repo({}, {PATH: bare()}) == 0                                            # it says true
    assert repo({}, {PATH: bare(**REVIEWED)}) == 0                                  # a named reviewer read it
    old = {PATH: bare(says=False, level="tested")}                                  # what is there already stays as it is
    assert repo(old, old | {"components/a/manifest.json": manifest(cid="a.b")}) == 0
    assert c.run(repo.root) == 0                                                    # nobody can tell what is new without a base


def test_what_does_not_change_and_what_becomes_true_pass(repo):
    same = {PATH: manifest(**REVIEWED), "components/a/manifest.json": manifest(says=False, factory=False, cid="a.b")}
    assert repo(same, same) == 0
    assert repo(same, {PATH: manifest(level="reviewed", reviewer="sayegh9")}) == 0


def test_the_library_is_checked_and_test_records_are_not(repo):
    lib, fixture = f"{c.LIBRARY_DIR}/reports/r.json", f"{c.FIXTURES_DIR}/r.json"
    was, now = manifest(factory=False, level="tested"), manifest(says=False, factory=False, level="tested")
    assert repo({lib: was}, {lib: now}) == 1
    assert repo({fixture: was}, {fixture: now}) == 0
    assert repo({}, {fixture: manifest(says=False)}) == 0


def test_an_ai_draft_is_checked_without_a_commit_to_compare_with(repo):
    repo.tree({PATH: manifest(says=False)})
    assert c.run(repo.root) == 1


@pytest.mark.parametrize("before,base", [({PATH: manifest()}, "0" * 40), ({PATH: manifest()}, ""), ({PATH: manifest()}, "--all"),
                                         ({PATH: "{"}, None), ({PATH: "[]"}, None)])
def test_a_base_that_cannot_be_read_fails(repo, capsys, before, base):
    sha = repo.tree(before)
    repo.tree({PATH: manifest()})
    assert c.run(repo.root, sha if base is None else base) == 1
    assert "FAILED: cannot read" in capsys.readouterr().out


@pytest.mark.parametrize("value", [1, "true", [], {}, None])
def test_only_the_word_true_counts_as_true(repo, capsys, value):
    odd = manifest()
    odd["dataHandling"]["storesPersonalData"] = value
    assert repo({}, {PATH: odd}) == 1
    assert repo({PATH: manifest()}, {PATH: odd | {"origin": "none"}}) == 1
    assert PATH in capsys.readouterr().out


@pytest.mark.parametrize("change", [{"certification": {"level": ["draft"]}}, {"certification": "draft"}, {"dataHandling": []}])
def test_a_manifest_of_the_wrong_shape_is_named_and_does_not_stop_the_check(repo, capsys, change):
    other = "components/z/manifest.json"
    assert repo({PATH: manifest()}, {PATH: manifest() | change, other: manifest(says=False, cid="z.z")}) == 1
    out = capsys.readouterr().out
    assert PATH in out and other in out


def test_ci_compares_with_the_base_of_the_pull_request():
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    job = text.split("\n  repo-hygiene:\n")[1].split("\n  pr-log-gate:\n")[0]
    assert 'run: python3 scripts/check_component_reviewers.py --base "$BASE_SHA"' in job
    assert "BASE_SHA: ${{ github.event.pull_request.base.sha }}" in job and "fetch-depth: 0" in job


def test_the_command_takes_the_base_and_passes_on_this_repository():
    done = subprocess.run([sys.executable, str(SCRIPT), "--base", "HEAD"], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
