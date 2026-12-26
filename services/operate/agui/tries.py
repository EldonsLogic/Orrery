"""How often a company has asked about an item nobody could decide, over all its streams (OPR-027, ADR-0097 item 4).

A stream counts its own polls. This counts for the company, so that a client that reconnects goes on from there and does
not start again. It counts questions that were really put and found no answer, one per item and poll interval: ten open
screens use up the tries no faster than one.

A second count of the same kind (`UpdatesConfig._own_tries`) is kept for each person, over the own connections only, and
ends when the item is decided for that person. So nobody waits longer than one round of tries, also when a colleague
gets an answer in between and the client reconnects all the time.

The count is over as soon as anybody of the company gets an answer about the item, yes or no, and when nobody added to
it for `keep` seconds. So a fault that is over costs nobody a later try. A colleague whose own question still fails goes
on with the own count; for the company that person's next question is the first again.

The count never decides about an item. A stream passes one over only when its own question came back without an answer.
Bounded: the newest items of a company, and the companies used last. What falls out is counted from the start again."""
from __future__ import annotations

import threading
from collections import OrderedDict


class Tries:
    def __init__(self, items: int = 16, companies: int = 256, keep: float = 120.0):
        """`keep`: twice the longest pause of our web client before it connects again (`MAX_RESUME_MS`)."""
        self._items, self._most, self._keep = items, companies, keep
        self._companies: OrderedDict = OrderedDict()  # company -> {sequence: (tries, when the last one was counted)}
        self._lock = threading.Lock()

    def add(self, company: str, seq: int, mine: int | None, asked: bool, now: float, every: float) -> int:
        """The tries for this item, with this one. `mine`: the count of the stream so far, None when it meets the item
        for the first time. `asked`: False when the question was never put. `every`: seconds between two polls."""
        with self._lock:
            count, at = self._companies.get(company, {}).get(seq, (0, None))
            if at is not None and now - at > self._keep:
                count, at = 0, None
            if asked and (at is None or now - at >= every):
                count += 1
                self._store(company, seq, count, now)
            return count if mine is None else max(mine + asked, count)

    def answered(self, company: str, seq: int) -> None:
        with self._lock:
            items = self._companies.get(company, {})
            if items.pop(seq, None) and not items:
                del self._companies[company]

    def _store(self, company: str, seq: int, count: int, now: float) -> None:
        items = self._companies.setdefault(company, OrderedDict())
        self._companies.move_to_end(company)
        items[seq] = (count, now)
        items.move_to_end(seq)
        if len(items) > self._items:
            items.popitem(last=False)
        if len(self._companies) > self._most:
            self._companies.popitem(last=False)
