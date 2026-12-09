#!/usr/bin/env python3
"""QA-025: read the first-pass result `tier1` and `tier1_sha` for a PR's head (ADR-0076 item 22).

Prints `tier1=ok|no`, `tier1_sha=<sha|unknown>` and the reasons, then exits 0 only for ok.
`tier1=ok` only when ALL of these hold; anything else, an API error included, is `tier1=no`:
  1. The PR is open, its file list is read in full and no path (or previous path of a rename)
     starts with `.github` in any case: a PR that edits a workflow can make that workflow write
     any tier1 value, so its result is void and the PR is Tier 3.
  2. The PR's base is the repo's default branch, so the workflow and the reviewer script that ran
     came from that branch, not from a stacked branch.
  3. The NEWEST run of .github/workflows/screen-pr-review.yml (event pull_request) on the PR head
     is completed with conclusion success, and has exactly one successful `screen-pr-first-pass` job
     on that head. The newest run decides, never the newest green one.
     That run is bound to this PR by data GitHub records, never by text the workflow writes (on a
     non-default base the workflow file is PR-controlled and can print anything): the run's head
     branch and repo equal the PR's, no other PR (any state) has that head branch, the run was
     created after the PR's last base change in the events list, and (independent of that list)
     a PR updated after the run reads no until SETTLE_SECONDS have passed since that update.
     A PR retargeted to main reads no until a new push.
  4. That job has exactly one notice annotation titled `QA-025 result` reading
     `tier1=ok tier1_sha=<head> pr=<this PR> base=<default branch>` (written by the workflow from the
     review step's outputs and the pull_request event; a secondary check only).
  5. The PR head did not move while this ran.
A green check alone never makes a PR Tier 1. This reader is read-only (gh api GETs only); it does
not decide a tier by itself for PRs outside the screen allow-list, which stay Tier 2 regardless.

Run it ONLY from the default branch, never from a PR checkout (a PR can edit this file and print
anything). The file cannot check that about itself; a caller that gates a merge must run main's
copy, for example:  git show origin/main:scripts/read_tier1.py > "$TMP/r.py" && python3 -I "$TMP/r.py" --pr N
and must merge with `--match-head-commit <tier1_sha>`.
Usage: python3 scripts/read_tier1.py --pr <number> [--repo owner/name]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import unicodedata
from datetime import datetime, timezone
from urllib.parse import quote

WORKFLOW = ".github/workflows/screen-pr-review.yml"
JOB = "screen-pr-first-pass"
TITLE = "QA-025 result"
RESULT = re.compile(r"tier1=(ok|no) tier1_sha=([0-9a-f]{40}) pr=([0-9]+) base=([A-Za-z0-9._/-]+)")
SHA = re.compile(r"[0-9a-f]{40}")
SAFE_REF = re.compile(r"[A-Za-z0-9._/-]+")
SAFE_LOGIN = re.compile(r"[A-Za-z0-9-]+")
PER_PAGE = 100
MAX_PAGES = 30  # GitHub lists at most 3000 PR files; a longer list cannot be read in full
SETTLE_SECONDS = 300  # a PR change newer than the run must be this old before ok (S1)


def gh_api(path):
    out = subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github+json", path],
                         capture_output=True, check=True, timeout=60).stdout
    return json.loads(out)


def clean(value):
    """One line, no control characters, no workflow commands."""
    s = "".join(c for c in str(value) if unicodedata.category(c) not in ("Cf", "Cc"))
    return re.sub(r"\s+", " ", s).replace("::", ": :").strip()[:200]


def when(stamp):
    """Parse a GitHub ISO time; anything else raises (and so reads no)."""
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def pages(api, path):
    sep = "&" if "?" in path else "?"
    items = []
    for n in range(1, MAX_PAGES + 1):
        batch = api(f"{path}{sep}per_page={PER_PAGE}&page={n}")
        if not isinstance(batch, list):
            raise ValueError("list endpoint did not return a list")
        items += batch
        if len(batch) < PER_PAGE:
            return items
    raise ValueError("list too long to read in full")


def touches_github(files):
    hits = []
    for f in files:
        for key in ("filename", "previous_filename"):
            p = f.get(key)
            if p is None and key == "previous_filename":
                continue
            # Leading dots and slashes stripped, any case: errs towards void, never towards ok.
            if not isinstance(p, str) or p.lower().lstrip("./").startswith("github"):
                hits.append(p)
    return hits


def newest_run(api, repo, head):
    data = api(f"repos/{repo}/actions/workflows/screen-pr-review.yml/runs"
               f"?event=pull_request&head_sha={head}&per_page={PER_PAGE}")
    runs = data["workflow_runs"]
    if data["total_count"] != len(runs):
        raise ValueError("more first-pass runs than one page; cannot pick the newest safely")
    runs = [x for x in runs if x.get("path") == WORKFLOW and x.get("event") == "pull_request"
            and x.get("head_sha") == head]
    return max(runs, key=lambda x: (x["created_at"], x["id"])) if runs else None


def read(api, repo, number, now=None):
    """Return (tier1, sha, reasons). tier1 is "ok" only when reasons is empty.

    Raises on missing or malformed API data (a deleted head fork, an event without a time): any
    caller must treat an exception as tier1=no, as main() does.
    """
    now = now or datetime.now(timezone.utc)
    reasons = []
    pr = api(f"repos/{repo}/pulls/{number}")
    head = pr["head"]["sha"]
    if not isinstance(head, str) or not SHA.fullmatch(head):
        return "no", "unknown", ["PR head is not a full commit SHA"]
    if pr.get("state") != "open":
        reasons.append(f"PR is {clean(pr.get('state'))}, not open")
    default = api(f"repos/{repo}")["default_branch"]

    files = pages(api, f"repos/{repo}/pulls/{number}/files")
    if len(files) != pr["changed_files"]:
        reasons.append(f"file list incomplete ({len(files)} of {pr['changed_files']}); result void")
    hits = touches_github(files)
    if hits:
        reasons.append(f"PR touches a .github-like path ({clean(hits[0])}): result void, PR is Tier 3")
    if pr["base"]["ref"] != default:
        reasons.append(f"base is {clean(pr['base']['ref'])}, not {default}: result void (non-{default} code ran)")

    run = newest_run(api, repo, head)
    if run is None:
        reasons.append("no first-pass run on the PR head")
        return "no", head, reasons
    ref, head_repo = pr["head"]["ref"], pr["head"]["repo"]
    login = head_repo["owner"]["login"]
    if not isinstance(ref, str) or not SAFE_REF.fullmatch(ref) or not SAFE_LOGIN.fullmatch(str(login)):
        reasons.append("head branch name or owner has characters outside [A-Za-z0-9._/-]; result void")
        return "no", head, reasons
    if run.get("head_branch") != ref or (run.get("head_repository") or {}).get("full_name") != head_repo["full_name"]:
        reasons.append("newest first-pass run is not for this PR's head branch")
    siblings = pages(api, f"repos/{repo}/pulls?state=all&head={quote(login, safe='')}:{quote(ref, safe='')}")
    if [p.get("number") for p in siblings] != [number]:
        reasons.append("another PR shares this head branch; result void")
    # Use the run's created_at, never run_started_at or updated_at: a re-run keeps created_at (and
    # the original event and workflow) while the other two move, so a re-run never hides a base change.
    created = when(run["created_at"])
    # Any base-change event (manual retarget or automatic after a branch delete) counts.
    changes = [when(e["created_at"]) for e in pages(api, f"repos/{repo}/issues/{number}/events")
               if "base" in str(e.get("event"))]
    if changes and not created > max(changes):
        reasons.append("PR base changed after the newest first-pass run; push again to rerun")
    # Independent of the events list (which may lag): any PR change after the run must settle.
    updated = when(pr["updated_at"])
    if updated >= created and (now - updated).total_seconds() < SETTLE_SECONDS:
        reasons.append(f"PR changed after the run less than {SETTLE_SECONDS}s ago; read again after the settle period")
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        reasons.append(f"newest first-pass run {run['id']} is {clean(run.get('status'))}/"
                       f"{clean(run.get('conclusion'))}, not completed/success")
        return "no", head, reasons
    data = api(f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page={PER_PAGE}")
    if data["total_count"] != len(data["jobs"]):
        raise ValueError("more jobs than one page; cannot read the run in full")
    jobs = [j for j in data["jobs"] if j.get("name") == JOB]
    if len(jobs) != 1:
        reasons.append(f"expected one {JOB} job in run {run['id']}, found {len(jobs)}")
        return "no", head, reasons
    job = jobs[0]
    if job.get("head_sha") != head or job.get("status") != "completed" or job.get("conclusion") != "success":
        reasons.append(f"{JOB} job is not a completed success on the PR head")

    notes = [a for a in pages(api, f"repos/{repo}/check-runs/{job['id']}/annotations") if a.get("title") == TITLE]
    if len(notes) != 1:
        reasons.append(f"expected one '{TITLE}' annotation, found {len(notes)}")
    else:
        m = RESULT.fullmatch(notes[0].get("message") or "")
        if notes[0].get("annotation_level") != "notice" or not m:
            reasons.append(f"'{TITLE}' annotation is malformed")
        else:
            tier1, sha, pr_no, base = m.groups()
            if sha != head:
                reasons.append("tier1_sha is not the PR head")
            if pr_no != str(number):
                reasons.append(f"result is for PR {pr_no}, not {number}")
            if base != default:
                reasons.append(f"result was made against base {clean(base)}, not {default}: void")
            if tier1 != "ok":
                reasons.append("first pass reported tier1=no (see the job summary)")

    if api(f"repos/{repo}/pulls/{number}")["head"]["sha"] != head:
        reasons.append("PR head moved while reading; read again")
    return ("ok" if not reasons else "no"), head, reasons


def main(argv=None, api=gh_api, now=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pr", type=int, required=True)
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    a = ap.parse_args(argv)
    try:
        repo = a.repo or json.loads(subprocess.run(
            ["gh", "repo", "view", "--json", "nameWithOwner"], capture_output=True, check=True,
            timeout=60).stdout)["nameWithOwner"]
        tier1, sha, reasons = read(api, repo, a.pr, now=now)
    except Exception as e:  # fail closed; do not echo details
        tier1, sha, reasons = "no", "unknown", [f"reader failed ({type(e).__name__}); treat as tier1=no"]
    print(f"tier1={tier1}\ntier1_sha={sha}")
    for x in reasons:
        print(f"- {clean(x)}")
    return 0 if tier1 == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
