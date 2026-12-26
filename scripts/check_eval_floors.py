#!/usr/bin/env python3
"""QA-021 (Q-463): a lowered eval floor or a new known gap needs a reason and the other founder named as reviewer.

    python3 scripts/check_eval_floors.py [--base REF]      (default origin/$GITHUB_BASE_REF, else origin/main)

Compares evals/gate/thresholds.json (with each `from_suite_file` folded in, as the gate does), evals/gate/baseline.json and
evals/sets/arabic_core/thresholds.json at REF with the working tree. Any loosening (see evals/gate/floors.py) fails unless
evals/gate/baseline-history.json gained an entry with `reason`, an `author` and the other founder as `reviewer`. The
history is checked as append-only on every run, loosened or not. The review itself is the other founder's PR review (Tier 2 at
least); this check only makes the loosening explicit. Exit 0 ok, 1 loosened without a record, 2 cannot compare."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evals.gate import core, floors  # noqa: E402

TH, BL, HI = "evals/gate/thresholds.json", "evals/gate/baseline.json", "evals/gate/baseline-history.json"
AR = "evals/sets/arabic_core/thresholds.json"
LANES = "scripts/lanes.json"
TM, SY = "evals/sets/injection/tool_map.json", "evals/sets/agent_behaviour/synthetic_tools.json"
TL = "evals/sets/agent_behaviour/tools.json"


def _no_constants(name):
    raise ValueError(f"{name} is not a finite number")


def parse(text):
    """json.loads that refuses NaN, Infinity and -Infinity (Q-463: they pass every floor comparison)."""
    return json.loads(text, parse_constant=_no_constants)


def at_ref(ref, path, root=ROOT):
    p = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=root, capture_output=True, text=True)
    if p.returncode != 0:
        if "exists on disk, but not in" in p.stderr or "does not exist" in p.stderr:
            return None
        raise RuntimeError(p.stderr.strip() or f"git show {ref}:{path} failed")
    return parse(p.stdout)


def now(path, root=ROOT):
    """Parsed working-tree file, or None when it does not exist."""
    base = Path(root).resolve()
    dest = (base / path).resolve()
    if Path(path).is_absolute() or (dest != base and base not in dest.parents):
        raise ValueError(f"{path!r} resolves outside the repo; refused")
    if not dest.exists():
        return None
    return parse(dest.read_text(encoding="utf-8"))


def folded(read, th):
    """Thresholds with every `from_suite_file` folded in by the gate's own loader (core.load_thresholds), so the floors in
    those files are compared like any other. `read(path)` gives a parsed file or None; a missing referenced file folds as empty."""
    if th is None:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        for block in th.get("suites", {}).values():
            src = block.get("from_suite_file")
            if src:
                base = Path(tmp).resolve()
                dest = (base / src).resolve()
                if Path(src).is_absolute() or base not in dest.parents:
                    raise ValueError(f"from_suite_file {src!r} resolves outside the temp folder; refused")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(json.dumps(read(src) or {}), encoding="utf-8")
        top = Path(tmp, "thresholds.json")
        top.write_text(json.dumps(th), encoding="utf-8")
        return core.load_thresholds(str(top), tmp)


def evaluate(ref, root=ROOT):
    o_th, o_bl, o_hi, o_ar = (at_ref(ref, p, root) for p in (TH, BL, HI, AR))
    n_th, n_bl, n_hi, n_ar, n_lanes = (now(p, root) for p in (TH, BL, HI, AR, LANES))
    n_folded = folded(lambda p: now(p, root), n_th)
    bad = floors.numeric_problems(n_folded, "thresholds") + floors.numeric_problems(n_bl, "baseline")
    bad += floors.mark_problems(n_ar, "arabic_core")
    if bad:
        raise ValueError("; ".join(bad))
    loose = []
    if o_th is not None:
        loose += floors.threshold_loosenings(folded(lambda p: at_ref(ref, p, root), o_th), n_folded)
    loose += floors.baseline_loosenings(o_bl, n_bl, n_folded)
    loose += floors.pass_rate_loosenings(o_ar, n_ar, "arabic_core")
    loose += floors.catalog_loosenings(at_ref(ref, TM, root), now(TM, root), at_ref(ref, SY, root), now(SY, root),
                                    old_tools=at_ref(ref, TL, root), new_tools=now(TL, root))
    return loose, floors.history_problems(o_hi or [], n_hi, loose, (n_lanes or {}).get("founders", {}))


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
