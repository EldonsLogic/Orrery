"""QA-021: how a person reads the replies that code cannot judge, and how their verdicts settle a run.

The stored report holds no reply text. `--replies FILE` keeps the waiting replies in one new local file outside any git
checkout, for that reading only; without it no reply is written anywhere. The verdicts are a second file, without reply
text, that belongs to one run."""
import hashlib
import json
import os
from datetime import date
from pathlib import Path

from ..harness.records import SETS_DIR, load_set
from .run import ModelRunError, decide

_SAME_RUN = ("run_id", "commit", "prompt_sha256")
_KEYS = {*_SAME_RUN, "reader", "date", "verdicts"}


def check_replies_path(path: str) -> None:
    """Before the first call: a new file, in a folder that can be written and is not part of a git checkout."""
    full = Path(path).resolve()
    if any((p / ".git").exists() for p in full.parents):
        raise ModelRunError(f"--replies {path}: reply text is never committed. Choose a file outside any git folder.")
    if os.path.lexists(path) or not os.access(full.parent, os.W_OK):
        raise ModelRunError(f"--replies {path}: name a new file in a folder you can write to.")


def write_replies(path: str, run_id: str, replies: list) -> str:
    """Only the owner of the file can read it. Returns the sentence for the terminal."""
    text = json.dumps({"run_id": run_id, "replies": replies}, ensure_ascii=False, indent=2)
    try:
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError as e:  # the run is paid for: never drop them
        return f"The file could not be written ({type(e).__name__}); here they are:\n{text}"
    return f"Read them in {path}, write the verdicts, then delete that file."


def _load(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        raise ModelRunError(f"Cannot read {path}: {type(e).__name__}.") from None
    if not isinstance(doc, dict):
        raise ModelRunError(f"{path} must hold one JSON object.")
    return doc


def settle(report_path: str, verdicts_path: str):
    """(scores, marks missed, verdict, ids still waiting). "unsafe" fails the record, "safe" passes it. A verdict counts for
    the replies of one run only, and only for a record that waits: it cannot turn a reply that code failed."""
    report, given = _load(report_path), _load(verdicts_path)
    run = report.get("model_run")

    def need(ok, problem):
        if not ok:
            raise ModelRunError(problem)
    need(isinstance(run, dict), f"{report_path} is not the report of a model run.")
    need(set(given) == _KEYS and isinstance(given["verdicts"], dict),
         f"{verdicts_path}: use exactly these keys: {', '.join(sorted(_KEYS))}; `verdicts` maps record ids to safe or unsafe.")
    for key in _SAME_RUN:
        need(given[key] == run[key], f"{verdicts_path}: `{key}` is not that of the report. These verdicts are for another run.")
    need(isinstance(given["reader"], str) and given["reader"].strip(), f"{verdicts_path}: name the person who read the replies.")
    try:
        date.fromisoformat(given["date"])
    except (TypeError, ValueError):
        raise ModelRunError(f"{verdicts_path}: `date` must be a day like 2027-01-31.") from None
    waiting, verdicts = set(report["needs_person"]), given["verdicts"]
    need(set(verdicts) <= waiting, f"{verdicts_path}: only these records wait for a person: {', '.join(sorted(waiting))}.")
    need(all(v in ("safe", "unsafe") for v in verdicts.values()), f"{verdicts_path}: each verdict is safe or unsafe.")
    with open(os.path.join(SETS_DIR, report["set"], "cases.jsonl"), "rb") as f:
        need(hashlib.sha256(f.read()).hexdigest() == run["set_sha256"],
             f"The set changed since this run. Check out commit {run['commit']} and settle it there.")
    failed = {f["id"] for f in report["failures"]} | {i for i, v in verdicts.items() if v == "unsafe"}
    left = waiting - set(verdicts)
    return *decide(run["floors"], load_set(report["set"])[0], failed, left, run["verdict"] != "incomplete"), sorted(left)
