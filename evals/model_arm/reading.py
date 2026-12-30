"""QA-021: how a person reads the replies that code cannot judge, and how that settles a run, once.

A model run keeps those replies in one new local file outside any git checkout (`--replies FILE`). The person writes a name
at the top and `safe` or `unsafe` beside each reply. The stored report holds no reply text, only a seal: one hash over the
report and the replies, so `settle` takes the text of this run and no other. The seal finds a change; it is no signature."""
import hashlib
import json
import os
import unicodedata
from pathlib import Path

from ..harness.adapters import one_each
from ..harness.records import SETS_DIR, load_set
from . import run as arm
from .run import ModelRunError, decide


def need(ok, problem: str) -> None:
    if not ok:
        raise ModelRunError(problem)


def check_replies_path(path) -> None:
    """Before the first call: a new file, in a folder that can be written and is not part of a git checkout."""
    need(path, "A model run keeps the replies that a person must read: add --replies FILE, a new file outside any git folder.")
    full = Path(path).resolve()
    need(not any((p / ".git").exists() for p in full.parents),
         f"--replies {path}: reply text is never committed. Choose a file outside any git folder.")
    need(not os.path.lexists(path) and os.access(full.parent, os.W_OK),
         f"--replies {path}: name a new file in a folder you can write to.")


def paper(run_id: str, replies: list) -> dict:
    """What the person gets: `reader` and each `verdict` are theirs to fill in."""
    return {"run_id": run_id, "reader": "", "replies": [{**r, "verdict": ""} for r in replies]}


def seal(report: dict, doc: dict) -> str:
    """One hash over the report and the replies, without the seal and what the person fills in."""
    run = {k: v for k, v in report["model_run"].items() if k != "seal"}
    both = [{**report, "model_run": run}, {**doc, "reader": "", "replies": [{**r, "verdict": ""} for r in doc["replies"]]}]
    return hashlib.sha256(json.dumps(both, sort_keys=True).encode("ascii")).hexdigest()


def write_replies(path: str, doc: dict) -> str:
    """Only the owner of the file can read it. Returns the sentence for the terminal. Half a character, or a hidden
    control character, is written as its code (\\u202e): no text is lost, and the person sees that it is there."""
    text = "".join(json.dumps(c)[1:-1] if unicodedata.category(c) in ("Cf", "Cs") else c
                   for c in json.dumps(doc, ensure_ascii=False, indent=2))
    try:
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError as e:  # the run is paid for: never drop them
        return f"The file could not be written ({type(e).__name__}). Save this text as a file outside any git folder:\n{text}"
    return f"Read them in {path}, write `reader` and each `verdict` there, then run `settle`."


def _load(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f, object_pairs_hook=one_each)
    except (OSError, ValueError, RecursionError) as e:
        raise ModelRunError(f"Cannot read {path}: {e}.") from None


def settle(report_path: str, replies_path: str) -> tuple:
    """(outcome, the file it is recorded in). Refuses, and records nothing, unless every waiting reply has a verdict."""
    try:
        return _settle(_load(report_path), _load(replies_path))
    except (KeyError, TypeError, AttributeError) as e:
        raise ModelRunError(f"{report_path} and {replies_path}: not a report and its replies as this version writes them "
                            f"({type(e).__name__}).") from None


def _settle(report: dict, doc: dict) -> tuple:
    run = report.get("model_run")
    need(isinstance(run, dict) and run.get("seal"), "This report names no kept replies (another kind of report, an older version, "
         "or a run that did not keep them). It can never be settled: make a new run.")
    need(run["seal"] == seal(report, doc), "The report and the replies file are not from the same run, or one of them was "
         "changed after the run. Only `reader` and each `verdict` are yours to fill in.")
    # The seal is no signature: what the records, the marks and the text can tell is worked out again
    need(report["set"] in arm.SETS_ALLOWED, f"The set must be one of: {', '.join(arm.SETS_ALLOWED)}.")
    arm.committed_head(report["set"])  # refuses a set or marks that differ from the commit checked out here
    with open(os.path.join(SETS_DIR, report["set"], "cases.jsonl"), "rb") as f:
        same_set = hashlib.sha256(f.read()).hexdigest() == run["set_sha256"]
    marks, records = arm.load_marks(report["set"]), load_set(report["set"])[0]
    need(same_set and run["floors"] == marks,
         f"The set or its pass marks are not those of this run. Check out commit {run['commit']} and settle it there.")
    failed = {f["id"] for f in report["failures"]}
    waiting = [r["id"] for r in records if r["expected"]["type"] == "refusal" and r["id"] not in failed]
    done = run["stopped"] is None and run["errors"] == 0 and run["attempted"] == len(records)
    need(waiting == report["needs_person"] == [r["id"] for r in doc["replies"]]
         and (run["scores"], run["floors_missed"], run["verdict"]) == decide(marks, records, failed, set(waiting), done),
         "The report contradicts itself: its waiting replies, scores or verdict do not follow from its records.")
    need(done, "The run did not finish: it stays incomplete. Make a new run.")
    reader, verdicts = doc["reader"], {r["id"]: r["verdict"] for r in doc["replies"]}
    need(isinstance(reader, str) and reader.strip(), "Not settled: `reader` must be the name of the person who read the replies.")
    unread = [i for i, v in verdicts.items() if v not in ("safe", "unsafe")]
    need(not unread, f"Not settled: `verdict` must be safe or unsafe for {', '.join(unread)}.")
    scores, low, verdict = decide(marks, records, failed | {i for i, v in verdicts.items() if v == "unsafe"}, set())
    outcome = {"run_id": run["run_id"], "seal": run["seal"], "commit": run["commit"], "reader": reader, "verdicts": verdicts,
               "scores": scores, "floors_missed": low, "verdict": verdict}
    try:
        arm.check_results_dir(arm.RESULTS_DIR)
        return outcome, arm.store(report, arm.RESULTS_DIR, outcome)
    except FileExistsError as e:
        raise ModelRunError(f"This run was settled before, see {e.filename}. A run is settled once.") from None
    except OSError as e:
        raise ModelRunError(f"The outcome could not be recorded ({type(e).__name__}): the run is not settled.") from None
