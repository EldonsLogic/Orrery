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
     created at least SETTLE_SECONDS after the PR's last base change in the events list (runs are
     created seconds after their event), and (independent of that list) a PR updated after the run
     reads no until SETTLE_SECONDS have passed since that update, by GitHub's clock (the `Date`
     header), never the local one. A PR retargeted to main reads no until a new push.
     The run is not stale: it was created after the workflow and scripts/screen_pr_review.py last
     landed on main (merged_at of the PRs that landed their newest commits).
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
REVIEW_SCRIPT = "scripts/screen_pr_review.py"
GATE_FILES = (WORKFLOW, REVIEW_SCRIPT)  # a run older than their last landing on main is stale (M2)
GATE_HISTORY = 10  # newest commits per gate file whose landing time is checked


def parse_date_header(raw):
    """GitHub's `Date` response header from `gh api -i` output, as an aware datetime (M3)."""
    head = raw.split("\r\n\r\n", 1)[0].split("\n\n", 1)[0]
    for line in head.splitlines():
        name, _, value = line.partition(":")
        if name.strip().lower() == "date":
            return datetime.strptime(value.strip(), "%a, %d %b %Y %H:%M:%S GMT").replace(tzinfo=timezone.utc)
    raise ValueError("no Date header")


def github_now():
    """Now, by GitHub's clock (never the local clock, which a caller could set ahead)."""
    raw = subprocess.run(["gh", "api", "-i", "rate_limit"], capture_output=True, check=True, timeout=60).stdout
    return parse_date_header(raw.decode("utf-8", errors="replace"))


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
    if now is None:
        raise ValueError("now must come from GitHub's clock (github_now); the local clock is not used")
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
    if (not isinstance(ref, str) or not SAFE_REF.fullmatch(ref)
            or not isinstance(login, str) or not SAFE_LOGIN.fullmatch(login)):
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
    # Any base-change event (manual retarget or automatic after a branch delete) counts. An entry
    # without a string name cannot be classified, so it voids (L1).
    events = pages(api, f"repos/{repo}/issues/{number}/events")
    if any(not isinstance(e.get("event"), str) for e in events):
        raise ValueError("an issue event has no name")
    changes = [when(e["created_at"]) for e in events if "base" in e["event"]]
    # Runs are created a few seconds after their event, so a retarget just before created_at may
    # still have run the old base's workflow: the base change must precede the run by the settle
    # period (M1).
    if changes and (created - max(changes)).total_seconds() < SETTLE_SECONDS:
        reasons.append(f"PR base changed less than {SETTLE_SECONDS}s before, or after, the newest first-pass run; "
                       "push again to rerun")
    landed = gate_changed_at(api, repo, default)
    if created <= landed:
        reasons.append("result is stale: the workflow or review script changed on main after the run; push again")
    # Independent of the events list (which may lag): any PR change after the run must settle.
    updated = when(pr["updated_at"])
    if updated >= created and (now - updated).total_seconds() < SETTLE_SECONDS:
        reasons.append(f"PR changed after the run less than {SETTLE_SECONDS}s ago; read again after the settle period")
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        reasons.append(f"newest first-pass run {run['id']} is {clean(run.get('status'))}/"
                       f"{clean(run.get('conclusion'))}, not completed/success")
        return "no", head, reasons
    data = api(f"repos/{repo}/actions/runs/{int_id(run.get('id'))}/jobs?per_page={PER_PAGE}")
    if data["total_count"] != len(data["jobs"]):
        raise ValueError("more jobs than one page; cannot read the run in full")
    jobs = [j for j in data["jobs"] if j.get("name") == JOB]
    if len(jobs) != 1:
        reasons.append(f"expected one {JOB} job in run {run['id']}, found {len(jobs)}")
        return "no", head, reasons
    job = jobs[0]
    if job.get("head_sha") != head or job.get("status") != "completed" or job.get("conclusion") != "success":
        reasons.append(f"{JOB} job is not a completed success on the PR head")

    notes = [a for a in pages(api, f"repos/{repo}/check-runs/{int_id(job.get('id'))}/annotations")
             if a.get("title") == TITLE]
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

    again = api(f"repos/{repo}/pulls/{number}")
    if again["head"]["sha"] != head:
        reasons.append("PR head moved while reading; read again")
    if (again["base"]["ref"], again.get("state"), again.get("updated_at")) != (
            pr["base"]["ref"], pr.get("state"), pr.get("updated_at")):
        reasons.append("PR base, state or update time changed while reading; read again")  # L2
    return ("ok" if not reasons else "no"), head, reasons


def int_id(value):
    """A GitHub numeric id, checked before it goes into a path (L4)."""
    if type(value) is not int:
        raise ValueError("id is not an integer")
    return value


def gate_changed_at(api, repo, default):
    """When the workflow or the review script last changed on main: the latest merged_at of the
    default-branch PRs that landed the newest GATE_HISTORY commits on each path (M2). A commit
    authored early can land late, so landing time is used, never commit dates. A gate file with no
    history, or a commit not landed by a merged PR into the default branch, raises (void)."""
    latest = None
    for path in GATE_FILES:
        commits = api(f"repos/{repo}/commits?sha={quote(default, safe='')}&path={quote(path, safe='')}"
                      f"&per_page={GATE_HISTORY}")
        if not isinstance(commits, list) or not commits:
            raise ValueError("gate file has no history on the default branch")
        for c in commits:
            sha = c.get("sha")
            if not isinstance(sha, str) or not re.fullmatch(r"\w+", sha):
                raise ValueError("bad commit sha")
            merged = [when(p["merged_at"]) for p in api(f"repos/{repo}/commits/{sha}/pulls")
                      if p.get("merged_at") and (p.get("base") or {}).get("ref") == default]
            if not merged:
                raise ValueError("gate file commit did not land through a merged PR")
            t = min(merged)
            latest = t if latest is None or t > latest else latest
    return latest


def main(argv=None, api=gh_api, now=None, server_now=github_now):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pr", type=int, required=True)
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    a = ap.parse_args(argv)
    try:
        repo = a.repo or json.loads(subprocess.run(
            ["gh", "repo", "view", "--json", "nameWithOwner"], capture_output=True, check=True,
            timeout=60).stdout)["nameWithOwner"]
        tier1, sha, reasons = read(api, repo, a.pr, now=now or server_now())
    except Exception as e:  # fail closed; do not echo details
        tier1, sha, reasons = "no", "unknown", [f"reader failed ({type(e).__name__}); treat as tier1=no"]
    print(f"tier1={tier1}\ntier1_sha={sha}")
    for x in reasons:
        print(f"- {clean(x)}")
    return 0 if tier1 == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
