"""QA-025: tests for the tier1 reader (scripts/read_tier1.py). Every gap must read tier1=no."""
import copy
import re
import sys
from datetime import datetime, timezone
from urllib.parse import quote, unquote
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import read_tier1 as r  # noqa: E402

REPO = "o/r"
HEAD = "a" * 40
OTHER = "b" * 40
BASE = "c" * 40
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def world():
    """A PR whose first pass ran on its head and reported ok: the only case that reads ok."""
    return {
        "pr": {"number": 7, "head": {"sha": HEAD, "ref": "web-031-crm", "repo": {"full_name": REPO, "owner": {"login": "o"}}},
               "base": {"ref": "main"}, "changed_files": 2, "state": "open",
               "updated_at": "2026-12-09T10:05:00Z"},
        "siblings": [{"number": 7}],
        "events": [{"event": "labeled", "created_at": "2026-12-09T11:00:00Z"},
                   {"event": "base_ref_changed", "created_at": "2026-12-09T09:00:00Z"}],
        "repo": {"default_branch": "main"},
        "files": [{"filename": "web/app/src/components/crm/A.tsx"}, {"filename": "web/app/messages/en.json"}],
        "runs": {"total_count": 1, "workflow_runs": [{
            "id": 11, "path": r.WORKFLOW, "event": "pull_request", "head_sha": HEAD, "head_branch": "web-031-crm",
            "head_repository": {"full_name": REPO},
            "created_at": "2026-12-09T10:00:00Z", "status": "completed", "conclusion": "success"}]},
        "jobs": {"total_count": 1, "jobs": [{"id": 21, "name": r.JOB, "head_sha": HEAD, "status": "completed",
                                              "conclusion": "success"}]},
        "annotations": [{"title": r.TITLE, "annotation_level": "notice",
                         "message": f"tier1=ok tier1_sha={HEAD} pr=7 base=main base_sha={BASE}"}],
        "head_after": None,  # PR head on the second read; None means unchanged
        "pr_after": {},  # other PR fields changed on the second read (L2)
        # P1: blob ids of the gate files at the run's base commit and on main.
        "blobs": {(r.WORKFLOW, "main"): "w1", (r.WORKFLOW, BASE): "w1",
                  (r.REVIEW_SCRIPT, "main"): "s1", (r.REVIEW_SCRIPT, BASE): "s1"},
    }


def api_for(w):
    calls = {"pr": 0}

    def api(path):
        base = path.split("?")[0]
        m = re.search(r"[?&]page=(\d+)", path)
        page = int(m.group(1)) if m else 1
        if base == f"repos/{REPO}/pulls/7":
            calls["pr"] += 1
            pr = copy.deepcopy(w["pr"])
            if calls["pr"] > 1 and w["head_after"]:
                pr["head"]["sha"] = w["head_after"]
            if calls["pr"] > 1:
                for k, v in w["pr_after"].items():
                    if k == "base":
                        pr["base"]["ref"] = v
                    else:
                        pr[k] = v
            return pr
        if base == f"repos/{REPO}":
            return w["repo"]
        if base == f"repos/{REPO}/pulls/7/files":
            return w["files"][(page - 1) * 100:page * 100]
        if base == f"repos/{REPO}/pulls":
            assert "state=all" in path and f"head=o:{quote(w['pr']['head']['ref'], safe='')}" in path
            return w["siblings"][(page - 1) * 100:page * 100]
        if base.startswith(f"repos/{REPO}/contents/"):
            p = unquote(base[len(f"repos/{REPO}/contents/"):])
            ref = unquote(re.search(r"[?&]ref=([^&]+)", path).group(1))
            if (p, ref) not in w["blobs"]:
                raise RuntimeError("404")
            return {"type": "file", "path": p, "sha": w["blobs"][(p, ref)]}
        if base == f"repos/{REPO}/issues/7/events":
            return w["events"][(page - 1) * 100:page * 100]
        if base == f"repos/{REPO}/actions/workflows/screen-pr-review.yml/runs":
            assert f"head_sha={HEAD}" in path and "event=pull_request" in path
            return w["runs"]
        if base == f"repos/{REPO}/actions/runs/11/jobs":
            return w["jobs"]
        if base == f"repos/{REPO}/check-runs/21/annotations":
            return w["annotations"][(page - 1) * 100:page * 100]
        raise AssertionError(f"unexpected call {path}")
    return api


def read(w, now=NOW):
    return r.read(api_for(w), REPO, 7, now=now)


def run_main(w, now=NOW):
    return r.main(["--pr", "7", "--repo", REPO], api=api_for(w), now=now)


def test_clean_case_reads_ok():
    tier1, sha, reasons = read(world())
    assert (tier1, sha, reasons) == ("ok", HEAD, [])


@pytest.mark.parametrize("path", [
    ".github/workflows/screen-pr-review.yml", ".GitHub/workflows/x.yml", ".github/CODEOWNERS", ".github",
])
def test_github_path_voids_result(path):
    w = world()
    w["files"].append({"filename": path})
    w["pr"]["changed_files"] = 3
    tier1, _, reasons = read(w)
    assert tier1 == "no" and any(".github" in x for x in reasons)


def test_rename_out_of_github_voids_result():
    w = world()
    w["files"][0]["previous_filename"] = ".github/workflows/ci.yml"
    tier1, _, reasons = read(w)
    assert tier1 == "no" and any(".github" in x for x in reasons)


def test_incomplete_file_list_voids_result():
    w = world()
    w["pr"]["changed_files"] = 5000
    assert read(w)[0] == "no"


def test_long_file_list_is_paginated():
    w = world()
    w["files"] = [{"filename": f"web/app/src/components/crm/F{i}.tsx"} for i in range(150)]
    w["files"].append({"filename": ".github/x.yml"})
    w["pr"]["changed_files"] = 151
    assert read(w)[0] == "no"


def test_base_not_default_branch_voids_result():
    w = world()
    w["pr"]["base"]["ref"] = "web-055-stack"
    assert read(w)[0] == "no"


def test_result_from_other_base_voids_result():
    """A PR retargeted to main after its run keeps a verdict made against another base."""
    w = world()
    w["annotations"][0]["message"] = f"tier1=ok tier1_sha={HEAD} pr=7 base=web-055-stack base_sha={BASE}"
    assert read(w)[0] == "no"


@pytest.mark.parametrize("event", ["base_ref_changed", "automatic_base_change_succeeded"])
def test_base_changed_after_run_voids_result(event):
    """Retarget to main after a run made on another base: the forged or stale result is void."""
    w = world()
    w["events"].append({"event": event, "created_at": "2026-12-09T10:30:00Z"})
    tier1, _, reasons = read(w)
    assert tier1 == "no" and any("base changed" in x for x in reasons)


def test_sibling_pr_on_same_head_voids_result():
    """Another PR on the same head ref (any state) could have made the newest run: void."""
    w = world()
    w["siblings"].append({"number": 9})
    assert read(w)[0] == "no"


@pytest.mark.parametrize("field,value", [("head_branch", "other"), ("head_repository", {"full_name": "fork/r"})])
def test_run_for_other_head_ref_voids_result(field, value):
    w = world()
    w["runs"]["workflow_runs"][0][field] = value
    assert read(w)[0] == "no"


def test_result_for_other_pr_voids_result():
    w = world()
    w["annotations"][0]["message"] = f"tier1=ok tier1_sha={HEAD} pr=8 base=main base_sha={BASE}"
    assert read(w)[0] == "no"


def test_no_run_reads_no():
    w = world()
    w["runs"] = {"total_count": 0, "workflow_runs": []}
    tier1, _, reasons = read(w)
    assert tier1 == "no" and reasons


def test_newest_run_decides_not_newest_success():
    w = world()
    newer = dict(w["runs"]["workflow_runs"][0], id=12, created_at="2026-12-09T11:00:00Z", conclusion="failure")
    w["runs"]["workflow_runs"].append(newer)
    w["runs"]["total_count"] = 2
    assert read(w)[0] == "no"


@pytest.mark.parametrize("field,value", [
    ("path", ".github/workflows/other.yml"), ("event", "pull_request_target"), ("head_sha", OTHER),
])
def test_runs_not_matching_are_ignored(field, value):
    w = world()
    w["runs"]["workflow_runs"][0][field] = value
    assert read(w)[0] == "no"


@pytest.mark.parametrize("status,conclusion", [("in_progress", None), ("completed", "failure"),
                                                ("completed", "cancelled"), ("completed", "skipped")])
def test_run_not_successful_reads_no(status, conclusion):
    w = world()
    w["runs"]["workflow_runs"][0].update(status=status, conclusion=conclusion)
    assert read(w)[0] == "no"


def test_unread_runs_void_result():
    w = world()
    w["runs"]["total_count"] = 500
    with pytest.raises(ValueError):
        read(w)
    assert r.main(["--pr", "7", "--repo", REPO], api=api_for(w)) == 1


@pytest.mark.parametrize("jobs", [
    [], [{"id": 21, "name": "other", "head_sha": HEAD, "status": "completed", "conclusion": "success"}],
    [{"id": 21, "name": r.JOB, "head_sha": OTHER, "status": "completed", "conclusion": "success"}],
    [{"id": 21, "name": r.JOB, "head_sha": HEAD, "status": "completed", "conclusion": "failure"}],
    [{"id": 21, "name": r.JOB, "head_sha": HEAD, "status": "completed", "conclusion": "success"},
     {"id": 22, "name": r.JOB, "head_sha": HEAD, "status": "completed", "conclusion": "success"}],
])
def test_job_must_be_one_successful_first_pass(jobs):
    w = world()
    w["jobs"] = {"total_count": len(jobs), "jobs": jobs}
    assert read(w)[0] == "no"


@pytest.mark.parametrize("annotations", [
    [],
    [{"title": "other", "annotation_level": "notice", "message": f"tier1=ok tier1_sha={HEAD} pr=7 base=main base_sha={BASE}"}],
    [{"title": r.TITLE, "annotation_level": "notice", "message": f"tier1=no tier1_sha={HEAD} pr=7 base=main base_sha={BASE}"}],
    [{"title": r.TITLE, "annotation_level": "notice", "message": f"tier1=ok tier1_sha={OTHER} pr=7 base=main base_sha={BASE}"}],
    [{"title": r.TITLE, "annotation_level": "notice", "message": "tier1=ok tier1_sha=unknown pr=7 base=main base_sha={BASE}"}],
    [{"title": r.TITLE, "annotation_level": "warning", "message": f"tier1=ok tier1_sha={HEAD} pr=7 base=main base_sha={BASE}"}],
    [{"title": r.TITLE, "annotation_level": "notice", "message": f"tier1=ok tier1_sha={HEAD} pr=7 base=main base_sha={BASE} extra"}],
    [{"title": r.TITLE, "annotation_level": "notice", "message": f"tier1=ok tier1_sha={HEAD} pr=7 base=main base_sha={BASE}"},
     {"title": r.TITLE, "annotation_level": "notice", "message": f"tier1=ok tier1_sha={HEAD} pr=7 base=main base_sha={BASE}"}],
])
def test_annotation_must_be_one_exact_ok_for_head(annotations):
    w = world()
    w["annotations"] = annotations
    assert read(w)[0] == "no"


def test_other_annotations_are_ignored():
    w = world()
    w["annotations"].insert(0, {"title": "", "annotation_level": "failure", "message": "x"})
    assert read(w)[0] == "ok"


def test_head_moved_during_read_voids_result():
    w = world()
    w["head_after"] = OTHER
    assert read(w)[0] == "no"


def test_api_error_reads_no(capsys):
    def boom(path):
        raise RuntimeError("network down")
    assert r.main(["--pr", "7", "--repo", REPO], api=boom) == 1
    out = capsys.readouterr().out
    assert "tier1=no" in out and "tier1_sha=unknown" in out


def test_main_prints_and_exits(capsys):
    assert run_main(world()) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == ["tier1=ok", f"tier1_sha={HEAD}"]
    w = world()
    w["pr"]["base"]["ref"] = "x"
    assert run_main(w) == 1
    assert capsys.readouterr().out.startswith("tier1=no\n")


def test_reasons_are_cleaned():
    assert "::" not in r.clean("::error::x\nnext")
    assert "\n" not in r.clean("a\nb")


def test_workflow_publishes_exact_annotation():
    wf = (Path(__file__).resolve().parents[2] / r.WORKFLOW).read_text(encoding="utf-8")
    assert "::notice title=QA-025 result::tier1=$t tier1_sha=$s pr=$n base=$b base_sha=$bs" in wf
    assert "if: always()" in wf
    # S5: whole-value matches in bash, never per-line grep.
    assert "grep -Eqx" not in wf and '[[ "$TIER1_SHA" =~ ^[0-9a-f]{40}$ ]]' in wf


# --- review of #646 (S1, S3, S4, S6, S7, S8, C1) ------------------------------------------
def test_same_second_base_change_voids_result():
    w = world()
    w["events"].append({"event": "base_ref_changed", "created_at": "2026-12-09T10:00:00Z"})
    assert read(w)[0] == "no"


def test_recent_pr_update_after_run_voids_result():
    """S1: independent of the events list, a PR changed after the run and within the settle
    period reads no (a retarget may not be in the events list yet)."""
    w = world()
    w["pr"]["updated_at"] = "2026-12-09T11:58:00Z"
    tier1, _, reasons = read(w)
    assert tier1 == "no" and any("settle" in x for x in reasons)
    assert read(w, now=datetime(2026, 12, 9, 12, 10, tzinfo=timezone.utc))[0] == "ok"


def test_pr_updated_well_before_run_is_not_held():
    """An update more than the settle period before the run does not hold (P6 changed the edge)."""
    w = world()
    w["pr"]["updated_at"] = "2026-12-09T09:55:00Z"
    assert read(w, now=datetime(2026, 12, 9, 10, 0, 30, tzinfo=timezone.utc))[0] == "ok"


@pytest.mark.parametrize("state", ["closed", None])
def test_pr_not_open_reads_no(state):
    w = world()
    w["pr"]["state"] = state
    assert read(w)[0] == "no"


def test_rerun_after_base_change_reads_no():
    """S4: a re-run keeps created_at while run_started_at moves; created_at decides."""
    w = world()
    w["runs"]["workflow_runs"][0].update(run_attempt=2, run_started_at="2026-12-09T11:00:00Z")
    w["events"].append({"event": "base_ref_changed", "created_at": "2026-12-09T10:30:00Z"})
    assert read(w)[0] == "no"


def test_rerun_without_base_change_reads_ok():
    w = world()
    w["runs"]["workflow_runs"][0].update(run_attempt=2, run_started_at="2026-12-09T11:00:00Z")
    assert read(w)[0] == "ok"


@pytest.mark.parametrize("ref", ["a&state=closed", "a#b", "a+b", "a%2Fb", "{branch}", "a b", "a:b", "a?x=1"])
def test_head_ref_outside_safe_set_reads_no(ref):
    """S3: an unusual head ref is never put into a query; the result is void."""
    w = world()
    w["pr"]["head"]["ref"] = ref
    w["runs"]["workflow_runs"][0]["head_branch"] = ref
    tier1, _, reasons = read(w)
    assert tier1 == "no" and any("head branch name" in x for x in reasons)


def test_second_jobs_page_voids_result():
    w = world()
    w["jobs"]["total_count"] = 101
    assert run_main(w) == 1


def test_deleted_head_fork_reads_no():
    w = world()
    w["pr"]["head"]["repo"] = None
    assert run_main(w) == 1


def test_event_without_time_reads_no():
    w = world()
    w["events"].append({"event": "base_ref_changed"})
    assert run_main(w) == 1


def test_top_level_github_like_path_voids_with_its_own_name():
    w = world()
    w["files"].append({"filename": "github-x/a.md"})
    w["pr"]["changed_files"] = 3
    tier1, _, reasons = read(w)
    assert tier1 == "no" and any("github-x/a.md" in x for x in reasons)


# --- partner review of #646 (M1 to M3, L1 to L5) -------------------------------------------
@pytest.mark.parametrize("gap,expected", [(3, "no"), (299, "no"), (300, "ok"), (3600, "ok")])
def test_base_change_must_precede_run_by_settle_period(gap, expected):
    """M1: a retarget a few seconds before the run's created_at may still have run the old base."""
    w = world()
    run_at = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc).timestamp()
    stamp = datetime.fromtimestamp(run_at - gap, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    w["events"] = [{"event": "base_ref_changed", "created_at": stamp}]
    assert read(w)[0] == expected


@pytest.mark.parametrize("ago,expected", [(299, "no"), (300, "ok")])
def test_settle_edge_after_pr_update(ago, expected):
    w = world()
    w["pr"]["updated_at"] = "2026-12-09T11:00:00Z"
    now = datetime.fromtimestamp(datetime(2026, 12, 9, 11, 0, tzinfo=timezone.utc).timestamp() + ago, timezone.utc)
    assert read(w, now=now)[0] == expected


@pytest.mark.parametrize("path", [r.REVIEW_SCRIPT, r.WORKFLOW])
def test_gate_file_changed_since_run_base_voids(path):
    """P1: the run's base commit must hold main's current review script and workflow."""
    w = world()
    w["blobs"][(path, "main")] = "newer"
    tier1, _, reasons = read(w)
    assert tier1 == "no" and any("stale" in x for x in reasons)


@pytest.mark.parametrize("path", [r.REVIEW_SCRIPT, r.WORKFLOW])
def test_gate_file_missing_at_run_base_reads_no(path):
    w = world()
    del w["blobs"][(path, BASE)]
    assert run_main(w) == 1


@pytest.mark.parametrize("msg", [
    f"tier1=ok tier1_sha={HEAD} pr=7 base=main",
    f"tier1=ok tier1_sha={HEAD} pr=7 base=main base_sha=unknown",
    f"tier1=ok tier1_sha={HEAD} pr=7 base=main base_sha={BASE[:39]}",
])
def test_result_without_base_commit_reads_no(msg):
    w = world()
    w["annotations"][0]["message"] = msg
    assert read(w)[0] == "no"


@pytest.mark.parametrize("ago,expected", [(60, "no"), (400, "ok")])
def test_update_just_before_run_is_held(ago, expected):
    """P6: a PR update a few seconds before the run also waits out the settle period."""
    w = world()
    w["pr"]["updated_at"] = "2026-12-09T09:59:57Z"
    now = datetime.fromtimestamp(datetime(2026, 12, 9, 9, 59, 57, tzinfo=timezone.utc).timestamp() + ago,
                                 timezone.utc)
    assert read(w, now=now)[0] == expected


def test_clock_comes_from_github_not_local(capsys):
    """M3: main() takes now from GitHub's Date header; a fast local clock cannot end the settle."""
    w = world()
    w["pr"]["updated_at"] = "2026-12-09T11:59:00Z"
    server = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
    assert r.main(["--pr", "7", "--repo", REPO], api=api_for(w), server_now=lambda: server) == 1
    assert "settle" in capsys.readouterr().out
    later = datetime(2026, 12, 9, 12, 10, tzinfo=timezone.utc)
    assert r.main(["--pr", "7", "--repo", REPO], api=api_for(w), server_now=lambda: later) == 0


def test_read_without_now_raises():
    with pytest.raises(ValueError):
        r.read(api_for(world()), REPO, 7)


def test_date_header_parsing():
    raw = "HTTP/2.0 200 OK\r\nContent-Type: application/json\r\ndate: Wed, 09 Dec 2026 12:00:05 GMT\r\n\r\n{}"
    assert r.parse_date_header(raw) == datetime(2026, 12, 9, 12, 0, 5, tzinfo=timezone.utc)
    for bad in ["HTTP/2.0 200 OK\r\n\r\n{}", "Date: yesterday\r\n\r\n"]:
        with pytest.raises(ValueError):
            r.parse_date_header(bad)


@pytest.mark.parametrize("entry", [{}, {"event": None, "created_at": "2026-12-09T09:00:00Z"}, {"event": 5}])
def test_event_without_name_voids(entry):
    """L1."""
    w = world()
    w["events"].append(entry)
    assert run_main(w) == 1


@pytest.mark.parametrize("field,value", [("base", "other"), ("state", "closed"),
                                         ("updated_at", "2026-12-09T10:06:00Z")])
def test_pr_changed_during_read_voids(field, value):
    """L2."""
    w = world()
    w["pr_after"] = {field: value}
    assert read(w)[0] == "no"


@pytest.mark.parametrize("login", [None, 5, ""])
def test_owner_login_must_be_string(login):
    """L3."""
    w = world()
    w["pr"]["head"]["repo"]["owner"]["login"] = login
    assert run_main(w) == 1


@pytest.mark.parametrize("where", ["run", "job"])
@pytest.mark.parametrize("bad", ["11", True, None, 1.5])
def test_ids_must_be_int(where, bad):
    """L4."""
    w = world()
    if where == "run":
        w["runs"]["workflow_runs"][0]["id"] = bad
    else:
        w["jobs"]["jobs"][0]["id"] = bad
    assert run_main(w) == 1


def test_slash_branch_reads_ok():
    """L5: a normal branch with a slash is allowed and URL-encoded in the sibling query."""
    w = world()
    w["pr"]["head"]["ref"] = "web/031-crm"
    w["runs"]["workflow_runs"][0]["head_branch"] = "web/031-crm"
    assert read(w)[0] == "ok"
