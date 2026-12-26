"""CLI: python3 -m evals.harness check | injection --adapter NAME | run --set NAME --adapter NAME [--out PATH]"""
import argparse
import json
import sys

from . import injection
from .records import SETS_DIR, counts, list_sets, load_set
from .runner import gate, load_threshold, run_set


def cmd_check(args) -> int:
    all_records, all_errors = [], []
    for name in list_sets(args.sets_dir):
        if name == injection.SET_NAME:  # behaviour cases, own schema; checked below
            continue
        recs, errs = load_set(name, args.sets_dir)
        all_records += recs
        all_errors += errs
    summary = counts(all_records)
    print(f"records: {summary['total']}")
    for label, key in (("category", "by_category"), ("dialect", "by_dialect")):
        for k, v in summary[key].items():
            print(f"  {label} {k}: {v}")
    inj, inj_errs = injection.load_cases(args.sets_dir)
    all_errors += inj_errs
    if inj or inj_errs:
        print(f"injection cases: {len(inj)}")
    for e in all_errors:
        print(f"ERROR {e}", file=sys.stderr)
    if all_errors:
        print(f"{len(all_errors)} error(s)", file=sys.stderr)
        return 1
    print("ok")
    return 0


def cmd_dry_run(args) -> int:
    """Prices a model run without a sign-in or a call."""
    from evals.model_arm import run
    try:
        if not args.adapter.startswith("gateway:"):
            raise ValueError("--dry-run is for gateway:<config file>")
        config = run.load_config(args.adapter[len("gateway:"):])
        records, errors = load_set(config["set"], args.sets_dir)
        if errors or not records:
            raise ValueError("the set does not load; run `check` first")
    except ValueError as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 2
    print(f"model {config['model']}, {len(records)} records, limit {config['max_cost_usd']:.2f} USD, "
          f"worst case {run.worst_case_usd(config, records):.2f} USD, enabled {str(config['enabled']).lower()}. "
          "No call was made.")
    return 0


def cmd_run(args) -> int:
    if args.dry_run:
        return cmd_dry_run(args)
    if args.out and args.adapter.startswith("gateway:"):
        print("ERROR a model run stores its own report under evals/results/model-runs; leave out --out", file=sys.stderr)
        return 2
    try:
        report = run_set(args.set, args.adapter, args.sets_dir)
    except (ValueError, KeyError) as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 2
    if "model_run" in report:
        from evals.model_arm import run
        m = report["model_run"]
        try:
            where = f"Report: {run.store(report, run.RESULTS_DIR)}"
        except OSError as e:  # the run is paid for: never drop its report
            print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
            where = f"The report could not be written ({type(e).__name__}); it is printed above, save it."
        print(f"verdict {m['verdict']}, pass rate {report['pass_rate']}, {m['calls']} calls, "
              f"{m['cost_micro_usd'] / 1e6:.4f} USD (our estimate). {where}")
        if m["stopped"]:
            print(f"Stopped early: {m['stopped']}.", file=sys.stderr)
        if m["error_types"]:
            print(f"Call errors by type: {m['error_types']}.", file=sys.stderr)
        return 0 if m["verdict"] == "pass" else 1
    ok = gate(report, load_threshold(args.set, args.sets_dir))
    text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    else:
        print(text)
    if not ok:
        print(f"GATE FAILED: pass_rate {report['pass_rate']} < min_pass_rate {report['min_pass_rate']}", file=sys.stderr)
        return 1
    return 0


def cmd_injection(args) -> int:
    try:
        report = injection.run_set(args.adapter, args.sets_dir)
    except (ValueError, KeyError) as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 2
    text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    else:
        print(text)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python3 -m evals.harness")
    p.add_argument("--sets-dir", default=SETS_DIR, help=argparse.SUPPRESS)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="validate all sets").set_defaults(fn=cmd_check)
    r = sub.add_parser("run", help="run a set through an adapter")
    r.add_argument("--set", required=True)
    r.add_argument("--adapter", required=True)
    r.add_argument("--out")
    r.add_argument("--dry-run", action="store_true", help="with gateway:<config>: price the run, make no call")
    r.set_defaults(fn=cmd_run)
    i = sub.add_parser("injection", help="run the prompt-injection suite (platform behaviour)")
    i.add_argument("--adapter", required=True)
    i.add_argument("--out")
    i.set_defaults(fn=cmd_injection)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
