"""The practice company of the online judge demo (WEB-062, ADR-0141 item 7): made by code from the plan the judge approved, on
the in-memory stand-in (practice/). No AI, no other service. online.py asks for it, seals it for one space and stores it there."""
from __future__ import annotations

import hashlib
import json
import threading
from contextlib import contextmanager
from pathlib import Path

from ..datasets import plan_month
from ..datasets.plan_month import sample_month
from . import practice
from .practice import PracticeError, practise

WAITING = 3  # builds that may wait behind the one that runs: about two seconds, and never more than 4 of the 16 threads
MOST = 60_000  # characters of one stored answer; the largest plans of the interview need under 30,000


def _version() -> str:
    """Of the code that makes the answer, so an answer of older code is made again."""
    files = [*sorted(Path(practice.__file__).parent.glob("*.*")), Path(plan_month.__file__)]
    return hashlib.sha256(b"\0".join(f.read_bytes() for f in files if f.suffix in (".py", ".json"))).hexdigest()


CODE = _version()


class Full(Exception):
    """The line of waiting builds is full."""


class Line:
    """One build at a time: Python runs one calculation at a time, so side by side they would all end later."""

    def __init__(self):
        self._places, self._turn = threading.BoundedSemaphore(1 + WAITING), threading.Lock()

    @contextmanager
    def place(self):
        if not self._places.acquire(blocking=False):
            raise Full()
        try:
            yield self._turn
        finally:
            self._places.release()


def make(plan: dict, digest: str) -> tuple:
    """(the answer as text, "" or the code of a refusal). `plan` is the service's own copy and `digest` the one its owner
    approved; the month is made here too. A refusal is an answer: the same plan would be refused again."""
    try:
        made = practise(plan, sample_month(plan))
        if made["planDigest"] != digest:
            raise RuntimeError("the practice company of another plan")
        text = json.dumps(made, ensure_ascii=True, allow_nan=False)
        if len(text) > MOST:
            raise PracticeError("PRACTICE-PLAN", "size")
        return text, ""
    except PracticeError as exc:
        refused = exc
    except ValueError:  # the sample month's own refusals, in words for a developer
        refused = PracticeError("PRACTICE-MONTH")
    return json.dumps(refused.body(), ensure_ascii=True), refused.code
