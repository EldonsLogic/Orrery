import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import check_component_reviewers as c  # noqa: E402


def manifest(level="reviewed", reviewed_by=("eldonslogic",), owner="sayegh9"):
    cert = {"level": level}
    if reviewed_by is not None:
        cert["reviewedBy"] = list(reviewed_by)
    return {"id": "x/y", "owner": {"github": owner}, "certification": cert}


def test_clean_manifest_passes():
    assert c.check_manifest(manifest(), "m") == []
    assert c.check_manifest(manifest("certified", ["EldonsLogic", "other"]), "m") == []


def test_owner_listed_as_reviewer_fails():
    out = c.check_manifest(manifest(reviewed_by=["sayegh9"]), "m")
    assert len(out) == 1 and "owner.github" in out[0]


def test_owner_match_ignores_case_at_sign_and_whitespace():
    for variant in ["SayEgh9", "@sayegh9", " @SAYEGH9 ", "@ sayegh9\n"]:
        assert c.check_manifest(manifest(reviewed_by=["eldonslogic", variant]), "m"), variant
    assert c.check_manifest(manifest(owner="@SayEgh9", reviewed_by=["sayegh9"]), "m")


def test_empty_reviewer_list_at_reviewed_level_fails():
    for level in ["reviewed", "certified", "regulated"]:
        assert c.check_manifest(manifest(level, []), "m"), level
        assert c.check_manifest(manifest(level, None), "m"), level
        assert c.check_manifest(manifest(level, ["", " @ "]), "m"), level


def test_unreviewed_component_passes():
    for level in ["draft", "tested"]:
        assert c.check_manifest(manifest(level, []), "m") == []
        assert c.check_manifest(manifest(level, None), "m") == []


def test_malformed_manifest_fails_closed():
    bad = [
        [],
        {},
        {"certification": "reviewed", "owner": {"github": "a"}},
        {"certification": {"level": "bogus"}, "owner": {"github": "a"}},
        {"certification": {"level": "reviewed", "reviewedBy": "bob"}, "owner": {"github": "a"}},
        {"certification": {"level": "reviewed", "reviewedBy": [1]}, "owner": {"github": "a"}},
        {"certification": {"level": "reviewed", "reviewedBy": ["bob"]}},
        {"certification": {"level": "reviewed", "reviewedBy": ["bob"]}, "owner": {"github": ""}},
    ]
    for data in bad:
        assert c.check_manifest(data, "m"), data


def test_run_reports_one_line_per_problem_and_exit_code(tmp_path, capsys):
    root = tmp_path
    (root / c.FIXTURES_DIR).mkdir(parents=True)
    (root / c.LIBRARY_DIR).mkdir(parents=True)
    for name, data in {
        "a/ok": manifest(),
        "b/same": manifest(reviewed_by=["SAYEGH9"]),
        "c/empty": manifest("regulated", []),
    }.items():
        d = root / "components" / name
        d.mkdir(parents=True)
        (d / "manifest.json").write_text(json.dumps(data))
    bad = root / "components" / "d" / "broken"
    bad.mkdir(parents=True)
    (bad / "manifest.json").write_text("{not json")
    assert c.run(root) == 1
    lines = capsys.readouterr().out.strip().splitlines()
    problems = [ln for ln in lines if ln.startswith("components/")]
    assert len(problems) == 3
    assert not any("a/ok" in ln for ln in problems)


def test_run_passes_on_clean_tree(tmp_path):
    (tmp_path / c.FIXTURES_DIR).mkdir(parents=True)
    (tmp_path / c.LIBRARY_DIR).mkdir(parents=True)
    d = tmp_path / "components" / "a"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps(manifest("tested", [])))
    assert c.run(tmp_path) == 0


def test_real_repo_manifests_pass():
    assert c.run(Path(__file__).resolve().parent.parent.parent) == 0


def test_logins_outside_the_github_charset_fail_closed():
    # Gemini review of e7995c6, High: zero-width and lookalike logins slipped past the owner check.
    for bad in ["sayegh9​", "ѕayegh9", "say egh9", "sayegh9 x", "a" * 40, "say_egh9"]:
        out = c.check_manifest(manifest(reviewed_by=["eldonslogic", bad]), "m")
        assert out and any("not a valid GitHub login" in p for p in out), bad
    out = c.check_manifest(manifest(owner="sayegh9​", reviewed_by=["eldonslogic"]), "m")
    assert out and "not a valid GitHub login" in out[0]


def test_non_string_level_fails_closed_without_crashing():
    for level in [["reviewed"], {"x": 1}, 3, None]:
        data = manifest()
        data["certification"]["level"] = level
        assert c.check_manifest(data, "m"), level


def test_eldon_review_bypass_cases_fail_closed():
    # Eldon's review of e7995c6: BOM, a zero-width space mid-login, a Cyrillic lookalike and "/".
    for bad in ["﻿sayegh9", "say​egh9", "sаyegh9", "sayegh9/"]:
        out = c.check_manifest(manifest(reviewed_by=["eldonslogic", bad]), "m")
        assert out and any("not a valid GitHub login" in p for p in out), repr(bad)


def test_owner_among_several_reviewers_fails():
    out = c.check_manifest(manifest(reviewed_by=["eldonslogic", "other", "SAYEGH9"]), "m")
    assert len(out) == 1 and "owner.github" in out[0]


def test_missing_components_folder_fails_closed(tmp_path, capsys):
    assert c.run(tmp_path) == 1
    assert "components" in capsys.readouterr().out


def _tree_with_fixture(root, fixture):
    d = root / "components" / "a"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps(manifest("tested", [])))
    f = root / c.FIXTURES_DIR
    f.mkdir(parents=True)
    (f / "core.x.json").write_text(json.dumps(fixture))
    (root / c.LIBRARY_DIR).mkdir(parents=True)


def test_registry_fixture_clean_passes(tmp_path, capsys):
    _tree_with_fixture(tmp_path, manifest(reviewed_by=["example-reviewer"], owner="example-owner"))
    assert c.run(tmp_path) == 0
    assert "1 registry fixture(s)" in capsys.readouterr().out


def test_registry_fixture_owner_as_reviewer_fails(tmp_path, capsys):
    _tree_with_fixture(tmp_path, manifest(reviewed_by=["Example-Owner"], owner="example-owner"))
    assert c.run(tmp_path) == 1
    lines = capsys.readouterr().out.strip().splitlines()
    problems = [ln for ln in lines if ln.startswith(c.FIXTURES_DIR + "/core.x.json: ")]
    assert len(problems) == 1 and "owner.github" in problems[0]


def test_real_repo_scans_registry_fixtures(capsys):
    root = Path(__file__).resolve().parent.parent.parent
    assert sorted((root / c.FIXTURES_DIR).glob("*.json"))
    assert c.run(root) == 0
    assert " 0 registry fixture(s)" not in capsys.readouterr().out


def test_missing_fixtures_folder_fails_closed(tmp_path, capsys):
    d = tmp_path / "components" / "a"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps(manifest("tested", [])))
    assert c.run(tmp_path) == 1
    assert c.FIXTURES_DIR in capsys.readouterr().out


def test_registry_fixture_with_nan_fails_closed(tmp_path, capsys):
    fixture = manifest(reviewed_by=["example-reviewer"], owner="example-owner")
    fixture["score"] = float("nan")  # json.dumps writes the non-standard token NaN
    _tree_with_fixture(tmp_path, fixture)
    assert c.run(tmp_path) == 1
    assert "core.x.json: cannot read manifest (ValueError)" in capsys.readouterr().out


# PR #631 review item 9 (BPL-073): the report library under services/blueprint/library/ is scanned too.
def test_library_manifest_owner_as_reviewer_fails(tmp_path, capsys):
    _tree_with_fixture(tmp_path, manifest("tested", []))
    lib = tmp_path / c.LIBRARY_DIR / "reports"
    lib.mkdir()
    (lib / "reports.x.json").write_text(json.dumps(manifest(reviewed_by=["Example-Owner"], owner="example-owner")))
    assert c.run(tmp_path) == 1
    lines = capsys.readouterr().out.strip().splitlines()
    problems = [ln for ln in lines if ln.startswith(c.LIBRARY_DIR + "/reports/reports.x.json: ")]
    assert len(problems) == 1 and "owner.github" in problems[0]


def test_library_manifest_unreadable_fails_closed(tmp_path, capsys):
    _tree_with_fixture(tmp_path, manifest("tested", []))
    lib = tmp_path / c.LIBRARY_DIR / "reports"
    lib.mkdir()
    (lib / "reports.x.json").write_text("{not json")
    assert c.run(tmp_path) == 1
    assert "reports.x.json: cannot read manifest" in capsys.readouterr().out


def test_real_repo_scans_the_report_library(capsys):
    root = Path(__file__).resolve().parent.parent.parent
    assert len(sorted((root / c.LIBRARY_DIR).glob("**/*.json"))) >= 6
    assert c.run(root) == 0
    assert " 0 library manifest(s)" not in capsys.readouterr().out


def test_missing_library_folder_fails_closed(tmp_path, capsys):
    # PR #631 partner review L1: a missing library folder fails closed, like the other two folders.
    _tree_with_fixture(tmp_path, manifest("tested", []))
    (tmp_path / c.LIBRARY_DIR).rmdir()
    assert c.run(tmp_path) == 1
    assert c.LIBRARY_DIR in capsys.readouterr().out
