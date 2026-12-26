"""How often a company has asked about an item nobody could decide, over all its streams (OPR-027, ADR-0097 item 4).

A stream counts its own polls. This keeps the highest count per company and item, so that a client that reconnects
goes on from there and does not start again. Streams that ask in the same poll interval do not add up: ten open screens
use up the tries no faster than one.

The count never decides about an item. A stream passes one over only when its own question came back without an answer.
Bounded: the newest items of a company, and the companies used last. What falls out is counted from the start again."""
from __future__ import annotations

import threading
from collections import OrderedDict


class Tries:
    def __init__(self, items: int = 16, companies: int = 256):
        self._items, self._most = items, companies
        self._companies: OrderedDict = OrderedDict()  # company -> {sequence: (tries, when the last one was counted)}
        self._lock = threading.Lock()

    def add(self, company: str, seq: int, mine: int | None, asked: bool, now: float, every: float) -> int:
        """The tries for this item, with this one. `mine`: the count of the stream so far, None when it meets the item
        for the first time. `asked`: False when the question was never put. `every`: seconds between two polls."""
        with self._lock:
            items = self._companies.setdefault(company, OrderedDict())
            self._companies.move_to_end(company)
            count, at = items.get(seq, (0, None))
            if mine is None:
                tries = count + (asked and (at is None or now - at >= every))
            else:
                tries = max(mine + asked, count)
            if tries > count:
                items[seq] = (tries, now)
                items.move_to_end(seq)
            while len(items) > self._items:
                items.popitem(last=False)
            while len(self._companies) > self._most:
                self._companies.popitem(last=False)
            return tries
