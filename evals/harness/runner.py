"""Run a set through an adapter, summarise, apply the optional threshold gate."""
import json
import os
from collections import defaultdict

from .adapters import get_adapter
from .records import SETS_DIR, load_set
from .scorers import score_record

SCORING_OPTIONS = {"strict_echo", "note"}


def load_scoring(name: str, sets_dir: str = SETS_DIR) -> dict:
    """Optional per-set scoring options from sets/<name>/scoring.json, e.g. {"strict_echo": true}; {} when absent."""
    path = os.path.join(sets_dir, name, "scoring.json")
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        opts = json.load(f)
    unknown = set(opts) - SCORING_OPTIONS
    if unknown:
        raise ValueError(f"{path}: unknown scoring options {sorted(unknown)}")
    return opts


def _rate(p, t):
    return round(p / t, 4) if t else 0.0


def run_set(name: str, adapter_name: str, sets_dir: str = SETS_DIR) -> dict:
    real = adapter_name.startswith("gateway:")
    if real and os.path.realpath(sets_dir) != os.path.realpath(SETS_DIR):
        raise ValueError("a model run sends only the committed eval sets; leave out --sets-dir")
    records, errors = load_set(name, sets_dir)
    if errors:
        raise ValueError("set has validation errors; run `check` first:\n" + "\n".join(errors[:20]))
    if not records:
        raise ValueError(f"set '{name}' not found or has no records in {sets_dir}")
    adapter = get_adapter(adapter_name)
    if real and adapter.config["set"] != name:
        raise ValueError(f"the config is for set '{adapter.config['set']}', not '{name}'")
    strict = load_scoring(name, sets_dir).get("strict_echo") is True
    cat, dia = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    failures, passed = [], 0
    for rec in records:
        try:
            response = adapter.respond(rec)
            if real and adapter.stopped:
                ok = None
            else:
                ok, reasons = score_record(rec, response, strict_echo=strict)
        except KeyboardInterrupt:
            if not real:
                raise
            adapter.stopped, ok = "interrupted", None  # Ctrl-C: keep the report of what ran
        except Exception:
            if not real:
                raise
            ok, reasons = False, ["unscorable"]  # one odd reply fails its record, not the paid run
        if ok is None:
            failures.extend({"id": r["id"], "reasons": ["not run"]} for r in records[records.index(rec):])
            break
        passed += ok
        for table, key in ((cat, rec["category"]), (dia, rec["dialect"])):
            table[key][0] += ok
            table[key][1] += 1
        if not ok:
            failures.append({"id": rec["id"], "reasons": reasons})
    table = lambda t: {k: {"passed": p, "total": n, "pass_rate": _rate(p, n)} for k, (p, n) in sorted(t.items())}
    report = {"set": name, "adapter": adapter.name if real else adapter_name, "total": len(records), "passed": passed,
            "pass_rate": _rate(passed, len(records)), "strict_echo": strict, "by_category": table(cat), "by_dialect": table(dia),
            "failures": failures}
    if real:
        from evals.model_arm.run import model_report
        return model_report(report, adapter, records)
    return report


def load_threshold(name: str, sets_dir: str = SETS_DIR):
    """min_pass_rate from sets/<name>/thresholds.json, or None when absent (no gate)."""
    path = os.path.join(sets_dir, name, "thresholds.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return float(json.load(f)["min_pass_rate"])


def gate(report: dict, threshold):
    """Attach threshold info to the report; return True when the gate passes."""
    report["min_pass_rate"] = threshold
    report["gate_passed"] = threshold is None or report["pass_rate"] >= threshold
    return report["gate_passed"]
