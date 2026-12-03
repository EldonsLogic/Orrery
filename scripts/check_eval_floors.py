#!/usr/bin/env python3
"""QA-021 (Q-463): a lowered eval floor or a new known gap needs a reason and the other founder named as reviewer.

    python3 scripts/check_eval_floors.py [--base REF]      (default origin/$GITHUB_BASE_REF, else origin/main)

Compares evals/gate/thresholds.json, evals/gate/baseline.json and evals/sets/agent_behaviour/thresholds.json at REF with
the working tree. Any loosening (see evals/gate/floors.py) fails unless evals/gate/baseline-history.json gained an entry
with `reason` and a `reviewer` other than its `author`. The review itself is the other founder's PR review (Tier 2 at
least); this check only makes the loosening explicit. Exit 0 ok, 1 loosened without a record, 2 cannot compare."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evals.gate import floors  # noqa: E402

TH, BL, HI = "evals/gate/thresholds.json", "evals/gate/baseline.json", "evals/gate/baseline-history.json"
AB = "evals/sets/agent_behaviour/thresholds.json"


def at_ref(ref, path):
    p = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT, capture_output=True, text=True)
    if p.returncode != 0:
        if "exists on disk, but not in" in p.stderr or "does not exist" in p.stderr:
            return None
        raise RuntimeError(p.stderr.strip() or f"git show {ref}:{path} failed")
    return json.loads(p.stdout)


def now(path):
    with open(ROOT / path, encoding="utf-8") as f:
        return json.load(f)


def evaluate(ref):
    o_th, o_bl, o_hi, o_ab = (at_ref(ref, p) for p in (TH, BL, HI, AB))
    n_th, n_bl, n_hi, n_ab = (now(p) for p in (TH, BL, HI, AB))
    loose = []
    if o_th is not None:
        loose += floors.threshold_loosenings(o_th, n_th, o_ab, n_ab if o_ab is not None else None)
    loose += floors.baseline_loosenings(o_bl, n_bl, n_th)
    return loose, floors.history_problems(o_hi or [], n_hi, loose)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--base")
    a = ap.parse_args(argv)
    ref = a.base or (f"origin/{os.environ['GITHUB_BASE_REF']}" if os.environ.get("GITHUB_BASE_REF") else "origin/main")
    try:
        loose, problems = evaluate(ref)
    except (RuntimeError, OSError, ValueError) as e:
        print(f"ERROR cannot compare with {ref}: {e}", file=sys.stderr)
        return 2
    for l in loose:
        print(f"loosened: {l}")
    for p in problems:
        print(f"FAIL {p}", file=sys.stderr)
    if not loose:
        print(f"eval floors: nothing loosened against {ref}")
    elif not problems:
        print("eval floors: loosened, with a recorded reason and reviewer")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
