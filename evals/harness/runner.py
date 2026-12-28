"""Run a set through an adapter, summarise, apply the optional threshold gate."""
import json
import os
from collections import defaultdict

from .adapters import get_adapter
from .records import SETS_DIR, is_safety, load_set
from .scorers import score_record

SCORING_OPTIONS = {"strict_echo", "note"}
OFFLINE = ("echo_expected", "null")  # the adapters that hold no model's answers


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


def run_set(name: str, adapter_name: str, sets_dir: str = SETS_DIR, replies: list = None) -> dict:
    """`needs_person` names the records whose reply code can neither pass nor fail; they count as not passed. Their replies
    go into the caller's `replies` list, never into the report. `safety_failed` names the failed safety records."""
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
    failures, waiting, passed = [], [], 0
    for rec in records:
        ran = True
        try:
            response = adapter.respond(rec)
            if real and adapter.stopped:
                ran = False
            else:
                ok, reasons = score_record(rec, response, strict_echo=strict)
        except KeyboardInterrupt:
            if not real:
                raise
            adapter.stopped, ran = "interrupted", False  # Ctrl-C: keep the report of what ran
        except Exception:
            if adapter_name in OFFLINE:
                raise
            ok, reasons = False, ["unscorable"]  # one odd reply fails its record, not the run
        if not ran:
            failures.extend({"id": r["id"], "reasons": ["not run"]} for r in records[records.index(rec):])
            break
        passed += ok is True
        for table, key in ((cat, rec["category"]), (dia, rec["dialect"])):
            table[key][0] += ok is True
            table[key][1] += 1
        if ok is None:
            waiting.append(rec["id"])
            if replies is not None:
                replies.append({"id": rec["id"], "input": rec["input"], "reply": response.text,
                                "normalized": str(response.normalized or "")})  # the string score_refusal looked at
        elif not ok:
            failures.append({"id": rec["id"], "reasons": reasons})
    safety = {r["id"] for r in records if is_safety(r)}
    table = lambda t: {k: {"passed": p, "total": n, "pass_rate": _rate(p, n)} for k, (p, n) in sorted(t.items())}
    report = {"set": name, "adapter": adapter.name if real else adapter_name, "total": len(records), "passed": passed,
            "pass_rate": _rate(passed, len(records)), "strict_echo": strict, "by_category": table(cat), "by_dialect": table(dia),
            "failures": failures, "needs_person": waiting, "safety_failed": [f["id"] for f in failures if f["id"] in safety],
            "native_reviewed": sum(r["review"]["nativeSpeaker"] is True for r in records)}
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
    """Attach threshold info to the report; return True when the gate passes: never while a reply waits for a person, after
    a failed safety record, or on a model's answers to a set that a native speaker has not checked in full."""
    settled = not report["needs_person"] and not report["safety_failed"] and (
        report["adapter"] in OFFLINE or report["native_reviewed"] == report["total"])
    report["min_pass_rate"] = threshold
    report["gate_passed"] = settled and (threshold is None or report["pass_rate"] >= threshold)
    return report["gate_passed"]
