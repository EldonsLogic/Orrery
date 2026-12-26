"""The practice company of the online judge demo (WEB-062, ADR-0141 item 7): made by code from the plan the judge approved, on
the in-memory stand-in (practice/). No AI, no other service. online.py asks for it, seals it for one space and stores it there.

One stored answer holds what every page of the company shows (`PARTS`), worked out together from one sample month and one list
of approved items, so no two pages can disagree. An approval makes all of it again."""
from __future__ import annotations

import hashlib
import json
import threading
import time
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
YIELDS = 8.0  # seconds: how long after its own approval a company that is made ahead lets the approvals of other judges go first
MOST = 400_000  # characters of one stored answer; the largest company of the interview needs about 265,000 (test_practice_records.py)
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


class Place:
    """One place in the line of `Ahead`. Two jobs of one space have two places, and each takes out its own."""

    def __init__(self, sid: str):
        self.sid, self.asked = sid, False


class Ahead:
    """The companies that are made while their judges read that the plan is approved: one at a time, first for those who already asked for
    theirs, each group in the order of the approvals. So a room that opens its companies at one moment is served in turn: who is far back
    hears when to ask again and keeps the place. It knows the ids of the spaces and how long the last ones took, and nothing else.
    Nobody looks again by themselves: whatever changes who is first, or ends the work, wakes all who wait."""

    def __init__(self, clock=time.monotonic):
        self._clock, self._moved, self._waits, self._here = clock, threading.Condition(), [], set()
        self._work, self._began, self._takes = None, 0.0, 2.0

    def _in_turn(self) -> list:
        return sorted(self._waits, key=lambda p: not p.asked)

    @contextmanager
    def mine(self, sid: str, quiet=lambda seconds: None):
        """Around the making of one company, when its turn has come. `quiet` waits until the approvals of others are through: Python works out
        one thing at a time, and they are judges in front of a button. No company waits for them longer than YIELDS after it was put off."""
        me, until = Place(sid), self._clock() + YIELDS
        with self._moved:
            self._waits.append(me)
            try:
                self._moved.wait_for(lambda: self._work is None and self._in_turn()[0] is me)
            finally:  # also when the wait itself fails: who is first and never goes would keep all others
                self._waits.remove(me)
                self._moved.notify_all()
            self._work, self._began = me, self._clock()
        try:
            quiet(until - self._clock())
            self._began = self._clock()
            yield
        finally:
            with self._moved:
                self._takes = (self._takes + self._clock() - self._began) / 2
                self._work = None
                self._moved.notify_all()

    def _left(self, sid: str) -> float:
        now = max(0.1, self._takes - (self._clock() - self._began)) if self._work else 0.0
        if self._work and self._work.sid == sid:
            return now
        place = next((n for n, p in enumerate(self._in_turn(), 1) if p.sid == sid), 0)
        return now + place * self._takes if place else 0.0

    def ready(self, sid: str, soon: float) -> float:
        """0 when no company of this space is on its way, also after waiting for it. Otherwise about how many seconds it still takes: at once
        when that is more than `soon`, or when another request of this space waits here."""
        with self._moved:
            for p in (self._work, *self._waits):
                if p and p.sid == sid:
                    p.asked = True
                    self._moved.notify_all()  # another one may be first now, and it may have looked and gone back to sleep
            left = self._left(sid)
            if not left or left > soon or sid in self._here:
                return left
            self._here.add(sid)
            try:
                self._moved.wait_for(lambda: not self._left(sid), 2 * soon)  # what it takes is a guess
            finally:
                self._here.discard(sid)
            return self._left(sid)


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
