#!/usr/bin/env python3
"""Phase and gate exit check (docs/RULES.md rule 48, docs/GATES.md).

A phase or gate closes only after an exit run is recorded. This script:
  1. runs the automated repo checks and the test suites that exist (all required, none skipped);
  2. reads docs/specs/phase-exit-criteria.json for the phase or gate: plan rows that must be `done`
     (for a gate, every plan row in that gate) and the evidence items;
     A plan row whose Item says `Market release: <SA|AE|EG|QA>[, ...]` is a market-release row (ADR-0076,
     GOV-088): it does not block a gate when every market it names is excluded from the sold scope in writing
     (`excluded_markets` in the criteria file: key SA, AE, EG or QA, citing an ADR in docs/decisions whose Status is
     Accepted and whose header line `Excluded markets: <codes>` lists that market; any other entry is ignored and
     reported). Skipped rows are printed. A gate row may not depend on such a row. A phase with `"market": "SA"` is that market's release: every row tagged with it must be done.
  3. finds a session log whose header (first lines) says `Phase exit: <name>`, records every evidence
     item as `- <evidence-id>: PASS <note or link>`, and has `Reviewed by: <name> (<model>)` where the
     reviewer is the other founder or used a different model than the log's author.
Exit 0 only if every part passes. The log is a record, not proof: the other founder's review of it is the
real control. Never edit the criteria or the log to make a failing run pass.

Usage:
  python3 scripts/phase_exit_check.py --list
  python3 scripts/phase_exit_check.py --phase 1A
  python3 scripts/phase_exit_check.py --phase G0
  python3 scripts/phase_exit_check.py --phase 1A --skip-run   # dry run; never closes a phase (exit 2)
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plan_lib import ROOT, parse_plan, log_files

CRITERIA = ROOT / "docs" / "specs" / "phase-exit-criteria.json"
DECISIONS = ROOT / "docs" / "decisions"
MARKETS = ("SA", "AE", "EG", "QA")
FOUNDERS = ("eldon", "partner")
CHECKS = [
    ("docs gate", ["scripts/check_docs.py"]),
    ("repo hygiene", ["scripts/check_repo_hygiene.py"]),
    ("secret scan", ["scripts/scan_secrets.py"]),
    ("plan independence", ["scripts/check_plan_independence.py"]),
]
SUITES = [("services/blueprint/tests", "blueprint tests"), ("evals/tests", "eval tests"),
          ("services/discovery/tests", "discovery tests"), ("scripts/tests", "script tests")]
HEADER_LINES = 14
MARKET_TAG = re.compile(r"Market release:\s*((?:SA|AE|EG|QA)\b(?:\s*,\s*(?:SA|AE|EG|QA)\b)*)\.?\s*$")
ADR_REF = re.compile(r"\bADR-\d{4}\b")


def load_criteria(path=CRITERIA):
    if not path.exists():
        return None, f"missing {path.as_posix()}"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        return None, f"invalid JSON in criteria file: {e}"
    return data.get("phases", {}), None


def _raw_excluded_markets(path):
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("excluded_markets", {})
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError):
        return {}


def _exclusion_problem(key, value, decisions):
    """Why an excluded_markets entry is not valid, or None if it is."""
    if key not in MARKETS:
        return f"excluded market {key} is not one of {', '.join(MARKETS)}; its rows are not skipped"
    m = ADR_REF.search(value) if isinstance(value, str) else None
    if not m:
        return f"excluded market {key} has no ADR reference; its rows are not skipped"
    files = sorted(Path(decisions).glob(f"{m.group(0)}-*.md"))
    if not files:
        return f"excluded market {key} cites {m.group(0)}, which has no file in docs/decisions; its rows are not skipped"
    if not all(_adr_accepted(f, key) for f in files):
        return f"excluded market {key} cites {m.group(0)}, which is not one Status: Accepted header line with an Approved by line and an Excluded markets header line that lists this market, or its header contains an HTML comment; its rows are not skipped"
    return None


EXCLUSION_LINE = re.compile(r"(?i:Excluded markets?):[ \t]*((?:SA|AE|EG|QA)(?:[ \t]*,[ \t]*(?:SA|AE|EG|QA))*)[ \t]*$")


def _adr_accepted(path, market=None):
    """True only if the ADR file has exactly one `Status:` line, that line is in the header (before the first
    `## ` heading), and it says exactly `Accepted` (any case, no other punctuation or words). The header also needs
    an `Approved by:` line. When `market` is given, the header must also hold exactly one structured exclusion line,
    `Excluded markets: <codes>` (comma-separated SA, AE, EG or QA, nothing else), that lists that market: the
    decision itself must record the exclusion, so an Accepted ADR that only mentions the market does not count
    (Sam's #512 finding 1). A second status or exclusion line, either one only in the body, qualified text,
    an unreadable or undecodable file all count as not accepted. A header that contains `<!--` counts as not accepted."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    lines = [l.rstrip("\r") for l in text.split("\n")]
    end = next((i for i, l in enumerate(lines) if l.startswith("## ")), len(lines))
    if any("<!--" in l for l in lines[:end]):
        return False
    status = [i for i, l in enumerate(lines) if re.match(r"Status:", l, re.IGNORECASE)]
    if len(status) != 1 or status[0] >= end:
        return False
    if lines[status[0]].split(":", 1)[1].strip().lower() != "accepted":
        return False
    if not any(re.match(r"Approved by:[ \t]*\S", l, re.IGNORECASE) for l in lines[:end]):
        return False
    if market:
        excl = [i for i, l in enumerate(lines) if re.match(r"Excluded markets?:", l, re.IGNORECASE)]
        if len(excl) != 1 or excl[0] >= end:
            return False
        m = EXCLUSION_LINE.match(lines[excl[0]])
        if not m or market not in {c.strip() for c in m.group(1).split(",")}:
            return False
    return True


def load_excluded_markets(path=CRITERIA, decisions=DECISIONS):
    """Markets excluded from the sold scope in writing: {code: ADR reference}.
    An entry is kept only if its key is SA, AE, EG or QA and it cites an ADR in docs/decisions whose Status is exactly Accepted and whose header has one `Excluded markets:` line listing that key;
    any other entry is ignored (its rows keep blocking) and reported by excluded_market_problems."""
    raw = _raw_excluded_markets(path)
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if _exclusion_problem(k, v, decisions) is None}


def excluded_market_problems(path=CRITERIA, decisions=DECISIONS):
    raw = _raw_excluded_markets(path)
    if not isinstance(raw, dict):
        return ["excluded_markets must be an object of market code to ADR reference"] if raw else []
    return [x for x in (_exclusion_problem(k, v, decisions) for k, v in raw.items()) if x]


def release_markets(row):
    """Markets a row is a release criterion for, from its `Market release:` tag; empty if untagged."""
    m = MARKET_TAG.search(row.get("Item", ""))
    return {c.strip() for c in m.group(1).split(",")} if m else set()


def _skipped(row, excluded):
    mk = release_markets(row)
    return bool(mk) and mk <= set(excluded)


def skipped_release_rows(rows, gate, excluded):
    """IDs of the gate's market-release rows that the exit check skips because every market they name is excluded."""
    return [r["ID"] for r in rows if gate and r["Gate"] == gate and _skipped(r, excluded)]


def _skipped_ancestors(row, by, skipped):
    """Market-release rows `row` depends on, directly or through other rows (each reported once, in order found)."""
    found, seen, stack = [], {row["ID"]}, [row]
    while stack:
        for d in (x.strip() for x in stack.pop().get("Depends", "").split(",")):
            if d in by and d not in seen:
                seen.add(d)
                if skipped(by[d]):
                    found.append(d)
                else:
                    stack.append(by[d])
    return found


def plan_rows_problems(rows, wanted, gate=None, excluded=(), market=None):
    by = {r["ID"]: r for r in rows}
    out = []
    if market:
        wanted = list(wanted) + [r["ID"] for r in rows if market in release_markets(r) and r["ID"] not in wanted]
    for pid in wanted:
        r = by.get(pid)
        if not r:
            out.append(f"plan row {pid} does not exist")
        elif r["Status"] != "done":
            out.append(f"plan row {pid} is {r['Status']}, must be done")
    if gate:
        def skipped(r):
            return _skipped(r, excluded)
        for r in rows:
            if r["Gate"] != gate or skipped(r):
                continue
            if r["Status"] != "done":
                out.append(f"plan row {r['ID']} (gate {gate}) is {r['Status']}, must be done")
            for d in _skipped_ancestors(r, by, skipped):
                out.append(f"plan row {r['ID']} (gate {gate}) depends on market-release row {d}; re-point it")
    return out


def find_exit_log(phase, logs):
    """Return the newest log whose header lines say `Phase exit: <phase>`."""
    pat = re.compile(rf"^Phase exit:\s*{re.escape(phase)}\s*$", re.I)
    for f in logs:  # newest first
        head = f.read_text(encoding="utf-8").splitlines()[:HEADER_LINES]
        if any(pat.match(line) for line in head):
            return f
    return None


def evidence_problems(text, evidence_ids):
    out = []
    if not evidence_ids:
        out.append("the criteria define no evidence items for this phase")
    for eid in evidence_ids:
        lines = re.findall(rf"^- {re.escape(eid)}:\s*(.*)$", text, re.M)
        if not lines:
            out.append(f"evidence {eid} is not recorded in the exit log")
            continue
        if any(not re.match(r"PASS\b", l) for l in lines):
            out.append(f"evidence {eid} has a line that is not PASS (a FAIL or a malformed entry)")
            continue
        if any(len(l[4:].strip(" -:.")) < 3 for l in lines):
            out.append(f"evidence {eid} needs a note or link after PASS")
    m = re.search(r"^Reviewed by:\s*(.+?)\s*\((.+)\)\s*$", text, re.M)
    if not m:
        out.append("missing line 'Reviewed by: <name> (<model>)'")
        return out
    reviewer, rmodel = m.group(1).strip().lower(), m.group(2).strip().lower()
    author = (re.search(r"^Author:\s*(\S+)", text, re.M) or [None, ""])[1].lower()
    amodel = (re.search(r"^Tool and model:\s*(.+)$", text, re.M) or [None, ""])[1].lower()
    other_founder = reviewer in FOUNDERS and reviewer != author
    other_model = bool(rmodel) and rmodel not in amodel and amodel not in rmodel
    if not (other_founder or other_model):
        out.append("the reviewer must be the other founder or use a different model than the log's author")
    return out


def run(cmd):
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def run_checks():
    problems = []
    for label, cmd in CHECKS:
        if not (ROOT / cmd[0]).exists():
            print(f"FAIL  {label} (script {cmd[0]} is missing)")
            problems.append(f"{label}: script {cmd[0]} is missing")
            continue
        rc, o = run([sys.executable, *cmd])
        print(("PASS  " if rc == 0 else "FAIL  ") + label)
        if rc != 0:
            problems.append(f"{label} failed: {o.splitlines()[-1] if o else ''}")
    rc, base = run(["git", "merge-base", "origin/main", "HEAD"])
    if rc == 0 and base:
        rc, o = run([sys.executable, "scripts/check_lanes.py", "--base", base, "--head", "HEAD"])
        print(("PASS  " if rc == 0 else "FAIL  ") + "lane guard")
        if rc != 0:
            problems.append(f"lane guard failed: {o.splitlines()[-1] if o else ''}")
    else:
        print("FAIL  lane guard (cannot find origin/main; run git fetch)")
        problems.append("lane guard: cannot compute the merge base with origin/main")
    for path, label in SUITES:
        if not (ROOT / path).is_dir():
            continue  # a suite that does not exist yet is not part of the repo yet
        rc, o = run([sys.executable, "-m", "pytest", path, "-q"])
        if "No module named pytest" in o:
            print(f"FAIL  {label} (pytest not installed)")
            problems.append(f"{label}: install pytest and the suite's requirements")
            continue
        print(("PASS  " if rc == 0 else "FAIL  ") + label)
        if rc != 0:
            problems.append(f"{label} failed")
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--phase")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--skip-run", action="store_true", help="dry run: skip checks and tests; never closes a phase")
    a = ap.parse_args()
    phases, err = load_criteria(CRITERIA)
    if err:
        print("FAIL  " + err)
        return 1
    if a.list or not a.phase:
        for k, v in phases.items():
            print(f"{k}: {v.get('title', '')}")
        return 0
    spec = phases.get(a.phase)
    if not spec:
        print(f"FAIL  unknown phase or gate '{a.phase}' (see --list)")
        return 1
    problems = [] if a.skip_run else run_checks()
    rows, perrs = parse_plan()
    problems += perrs
    problems += excluded_market_problems(CRITERIA, DECISIONS)
    excluded = load_excluded_markets(CRITERIA, DECISIONS)
    problems += plan_rows_problems(rows, spec.get("plan_rows", []), spec.get("gate"), excluded, spec.get("market"))
    skipped = skipped_release_rows(rows, spec.get("gate"), excluded)
    if skipped:
        print("skipped market-release rows (market excluded): " + ", ".join(skipped))
    ids = [e["id"] for e in spec.get("evidence", [])]
    log = find_exit_log(a.phase, log_files())
    if not log:
        problems.append(f"no session log with 'Phase exit: {a.phase}' in its header")
    else:
        problems += evidence_problems(log.read_text(encoding="utf-8"), ids)
        print(f"exit log: docs/log/{log.name}")
    if problems:
        print(f"\n{a.phase} NOT CLOSED. Fix:")
        for p in problems:
            print("  - " + str(p))
        print("\nEvidence required:")
        for e in spec.get("evidence", []):
            print(f"  - {e['id']}: {e['text']}")
        return 1
    if a.skip_run:
        print(f"\n{a.phase}: criteria and log look complete, but this was a dry run (--skip-run). Run without it to close.")
        return 2
    print(f"\n{a.phase} CLOSED. Tell the founders; the other founder reviews the exit log.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
