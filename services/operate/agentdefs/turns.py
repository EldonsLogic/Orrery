"""Whose turn it is for a reminder (OPR-016, ADR-0130 item 9).

A company can have more unpaid invoices than one run may read or write for. This is what one agent remembers from run to
run: how far it has read the list, and the unpaid invoices it has met there. Every run reads on from that place, and at
the end of the list starts again. The turn goes to an invoice that never had a draft, the oldest first, then to the one
whose draft is the longest ago. One the agent could not write for goes behind, so it holds up nobody. Ids and dates
only, in memory."""
from __future__ import annotations

from datetime import date

_NEVER = date.min


class Turns:
    def __init__(self):
        self._known: dict = {}                # unpaid and overdue, as last read -> due date
        self._tried: dict = {}                # no draft could be written -> when that was
        self._since = self._until = self._cursor = None           # the place in the list
        self._to_the_end = False              # the list has been read from the top to its end at least once
        self.whole = False                    # the last run did that alone

    def query(self, until: date) -> dict:
        """The next part of the list. The place is given up here and set again by `page`: when the tool no longer takes
        it, the next run starts from the top."""
        self._asked, cursor = self._since, self._cursor
        self._until = self._until if cursor else until.isoformat()    # a cursor belongs to the question it came from
        self._since = self._cursor = None
        self.whole = self._asked is None and cursor is None           # and `page` says whether that was all of it
        query = {"filter": [{"field": "due_date", "op": "lte", "value": self._until},
                            {"field": "outstanding_amount", "op": "gt", "value": "0"}],
                 "order_by": {"field": "due_date", "direction": "asc"}}
        if self._asked:
            query["filter"].append({"field": "due_date", "op": "gte", "value": self._asked})
        return query | ({"cursor": cursor} if cursor else {})

    def page(self, due: list, more: str | None) -> None:
        """What that part held: (due date, invoice, ...) of each unpaid one, oldest first, and the tool's own place."""
        self._known |= {invoice: day for day, invoice, *_ in due}
        if more is None:
            self._to_the_end = True
            return
        self.whole = False
        if due and due[-1][0] > due[0][0]:                        # go on from the last date: nothing can slip between
            self._since = due[-1][0].isoformat()
        else:                                                     # a whole page of one date: only the tool knows where
            self._since, self._cursor = self._asked, more

    def order(self, today: date, last_drafted: dict, cooldown_days: int) -> list:
        """The invoices a draft may be written for today, in the order of their turn. No second draft before the list
        was read to its end: further on may be one that has none."""
        def may(i):
            return i not in last_drafted or self._to_the_end and (today - last_drafted[i]).days >= cooldown_days

        def turn(i):
            return max(last_drafted.get(i, _NEVER), self._tried.get(i, _NEVER)), self._known[i], i
        return sorted(filter(may, self._known), key=turn)

    def tried(self, invoice: str, today: date) -> None:
        self._tried[invoice] = today

    def forget(self, invoice: str) -> None:
        """Paid, changed or gone: when it is unpaid after all, the list brings it back."""
        self._known.pop(invoice, None)
        self._tried.pop(invoice, None)
