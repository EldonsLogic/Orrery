"""The practice company of the online judge demo (WEB-062, ADR-0141 item 7): made by code from the plan the judge approved, on
the in-memory stand-in (practice/). No AI, no other service. online.py asks for it, seals it for one space and stores it there.

One stored answer holds what every page of the company shows (`PARTS`), worked out together from one sample month and one list
of approved items, so no two pages can disagree. An approval makes all of it again."""
from __future__ import annotations

import hashlib
import json
import threading
from contextlib import contextmanager
from pathlib import Path

from .. import datasets
from ..datasets.plan_month import sample_month
from . import practice
from .practice import PracticeError, practise, release
from .practice.figures import figures
from .practice.records import company_records

import simulator  # noqa: E402  (practice put services/blueprint on the path)

PARTS = ("practice", "records", "figures")  # one page address each: /v1/demo/<part>
WAITING = 3  # what may wait behind the one at work, in the line of the builds and in the line of the lists: at most 8 of the 12 places of pace.py, so 4 are always left for the pages
MOST = 400_000  # characters of one stored answer; the largest plans of the interview need under 260,000
MOST_IDS = 200  # of one approval: more documents than a sample month may have (practice/month.py)


def _version() -> str:
    """Of the code and the sample data that make the answer, so an answer of older code is made again."""
    folders = (Path(practice.__file__).parent, Path(datasets.__file__).parent, Path(simulator.__file__).parent)
    files = [Path(__file__), *(f for folder in folders for f in sorted(folder.rglob("*")) if "tests" not in f.parts)]
    return hashlib.sha256(b"\0".join(f.read_bytes() for f in files if f.suffix in (".py", ".json", ".csv"))).hexdigest()


CODE = _version()


class Full(Exception):
    """The line of waiting builds is full."""


class NotWaiting(Exception):
    """An id that the space's own month does not hold for a person."""


class Line:
    """One build at a time: Python runs one calculation at a time, so side by side they would all end later."""

    def __init__(self):
        self._places, self.turn = threading.BoundedSemaphore(1 + WAITING), threading.Lock()

    @contextmanager
    def place(self):
        if not self._places.acquire(blocking=False):
            raise Full()
        try:
            yield self.turn
        finally:
            self._places.release()


def _company(plan: dict, month: dict, digest: str, approved, before) -> dict:
    """The practice page's part. The build does not depend on the approvals, so an approval keeps the one of `before`. When
    newer code makes the company again, an approval of an item that its month no longer holds is dropped."""
    made = before
    if made is None:
        made = practise(plan, month, approved_digest=digest)
        waiting = {h["id"] for h in made["held"]}
        approved = [i for i in approved if i in waiting]
    if approved:
        now = release(plan, month, list(approved), approved_digest=digest)
        made = {**made, "month": now["month"], "held": now["held"]}
    of = {d["id"]: d["against"] for kind in month["documents"].values() for d in kind if d.get("against")}  # an invoice's order, a payment's invoice
    return {**made, "held": [{**h, "against": of.get(h["id"])} for h in made["held"]],
            "vatRegistered": plan["compliance"]["vat"]["registered"] is True, "approved": list(approved)}


def make(plan: dict, digest: str, approved=(), before=None) -> tuple:
    """(the answer as text, "" or the code of a refusal). `plan` is the service's own copy and `digest` the one of the owner's
    approval, never worked out from this `plan`; the month is made here too. `approved` are the ids a person approved so far
    and `before` the practice part of the same plan, when there is one. A refusal is an answer: the same plan would be
    refused again."""
    try:
        month = sample_month(plan)
        first = _company(plan, month, digest, approved, before)
        ids = first["approved"]
        made = {"practice": first, "records": company_records(plan, month, ids, approved_digest=digest),
                "figures": figures(plan, month, ids, approved_digest=digest)}
        if any(made[part]["planDigest"] != digest for part in PARTS):
            raise RuntimeError("the practice company of another plan")
        text = json.dumps(made, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
        if len(text) > MOST:
            raise PracticeError("PRACTICE-SIZE")
        return text, ""
    except PracticeError as exc:
        refused = exc
    except ValueError:  # the sample month's own refusals, in words for a developer
        refused = PracticeError("PRACTICE-MONTH")
    return json.dumps(refused.body(), ensure_ascii=True), refused.code


def approved_with(made: dict, ids: list) -> list:
    """The approved ids of `made`, the stored company, with `ids` added. Each must wait now in it; one that was approved
    before, or that is named twice, changes nothing."""
    approved, waiting = made["practice"]["approved"], {h["id"] for h in made["practice"]["held"]}
    new = [i for i in dict.fromkeys(ids) if i not in approved]
    if not waiting.issuperset(new):
        raise NotWaiting()
    return [*approved, *new]
