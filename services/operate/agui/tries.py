"""How often a person has asked about an item nobody could decide, over all their streams (OPR-027, ADR-0097 item 4).

A stream counts its own polls. This counts for the person, so that a client that reconnects goes on from there and does
not start again. It counts questions that were really put and found no answer, one per item and poll interval: three open
screens use up the tries no faster than one.

The questions of colleagues count for nobody else. So everybody has a full round of own questions before an item is given
up, and waits no longer than that round, whatever a colleague gets or does not get.

The count is over as soon as the item is decided for the person, shown or not, and when it was not added to for `keep`
seconds. So a fault that is over costs nobody a later try.

The count never decides about an item. A stream passes one over only when its own question came back without an answer.
Bounded: the newest items of a person, and the people who asked last. What falls out is counted from the start again."""
from __future__ import annotations

import threading
from collections import OrderedDict


class Tries:
    def __init__(self, items: int = 16, people: int = 1024, keep: float = 120.0):
        """`keep`: twice the longest pause of our web client before it connects again (`MAX_RESUME_MS`)."""
        self._items, self._most, self._keep = items, people, keep
        self._people: OrderedDict = OrderedDict()  # (company, person) -> {sequence: (tries, when the last was counted)}
        self._lock = threading.Lock()

    def add(self, who: tuple, seq: int, mine: int | None, asked: bool, now: float, every: float) -> int:
        """The tries for this item, with this one. `mine`: the count of the stream so far, None when it meets the item
        for the first time. `asked`: False when the question was never put. `every`: seconds between two polls."""
        with self._lock:
            count, at = self._people.get(who, {}).get(seq, (0, None))
            if at is not None and now - at > self._keep:
                count, at = 0, None
            if asked and (at is None or now - at >= every):
                count += 1
                self._store(who, seq, count, now)
            return count if mine is None else max(mine + asked, count)

    def answered(self, who: tuple, seq: int) -> None:
        with self._lock:
            items = self._people.get(who, {})
            if items.pop(seq, None) and not items:
                del self._people[who]

    def _store(self, who: tuple, seq: int, count: int, now: float) -> None:
        items = self._people.setdefault(who, OrderedDict())
        self._people.move_to_end(who)
        items[seq] = (count, now)
        items.move_to_end(seq)
        if len(items) > self._items:
            items.popitem(last=False)
        if len(self._people) > self._most:
            self._people.popitem(last=False)
