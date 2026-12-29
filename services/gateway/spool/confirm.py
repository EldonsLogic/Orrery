"""PLT-028 slice 2b-7: `report_confirmed` and the 30 s alert (gateway-audit-spool.md 2.3, sections 5.2 step 2 and 6.5).

PLT-032 reports each confirmed checkpoint with `report_confirmed(stream, monotonic_time)`. Confirmation is in memory
only: a new run counts nothing as confirmed until PLT-032 reports, so the 30 s count starts with the run. No confirmed
report for 30 s raises `spool_unconfirmed`, and 300 s pages `spool_unconfirmed_page` (P); each once per stretch. A
report keeps every event whose threshold its own age still passes (fix round 1, M1), so an old or repeated report
neither re-raises an alert nor pages `spool_confirmed`; that page goes out only when the last raised event clears.
It refuses nothing (A4). The sign-in window of 4.6 (`signin.py`, slice 6) also reads it: it only lets a sign-in be
served, never refuses one.
"""
from __future__ import annotations

import time

from .constants import STATE_SERVING, UNCONFIRMED_ALERT_SECONDS, UNCONFIRMED_PAGE_SECONDS
from .errors import RecordRefused, SpoolNotServing

_monotonic = time.monotonic
# One rule for the report and the flusher (fix round 1, M1): an event holds while `now - confirmed >= threshold`.
THRESHOLDS = ((UNCONFIRMED_ALERT_SECONDS, "spool_unconfirmed"), (UNCONFIRMED_PAGE_SECONDS, "spool_unconfirmed_page"))


class Confirmation:
    """Mixed into `SpoolFile`. `_confirmed_at` changes under the writer lock and the buffer mutex (6.5)."""

    def _init_confirmation(self) -> None:
        self._run_began = _monotonic()
        self._confirmed_at: float | None = None
        self._unconfirmed_sent: set[str] = set()

    def report_confirmed(self, stream: str, monotonic_time: float) -> None:
        """6.5, for PLT-032: the store confirmed a report at `monotonic_time` (this process's `time.monotonic()`).

        Refused with nothing changed (stricter readings, slice 2b-7, listed as questions): another file's stream; a
        time that is not a finite number; a time before this run began, before the last confirmed one, or later than
        now (each would hide the alert); and a file that may not forward (`may_forward`: not serving, steps 5 and 7 not
        passed, a stop marker unwritten or a 4.8 reason other than `intents_missing`), since nothing it holds can have
        been confirmed. An equal time is a replay and changes nothing. A raised event stays raised while this report's
        age still passes its threshold; `spool_confirmed` pages only when the last one clears.
        """
        if stream != self.stream:
            raise RecordRefused(f"report_confirmed for stream {stream!r} on the {self.stream} file")
        if isinstance(monotonic_time, bool) or not isinstance(monotonic_time, (int, float)):
            raise RecordRefused("monotonic_time must be a number")  # NaN and infinity fail the range check below
        with self._writer_lock:
            if not self.may_forward:  # flags change only under the writer lock, held here
                raise SpoolNotServing(f"{self.stream} spool may not forward, so nothing is confirmed")
            with self._ledger.mutex:
                now = _monotonic()
                floor = self._run_began if self._confirmed_at is None else self._confirmed_at
                if not floor <= monotonic_time <= now:
                    raise RecordRefused("monotonic_time is before this run or the last report, or later than now")
                self._confirmed_at = float(monotonic_time)
                age = now - self._confirmed_at
                raised = bool(self._unconfirmed_sent)
                self._unconfirmed_sent = {event for after, event in THRESHOLDS
                                          if event in self._unconfirmed_sent and age >= after}
                cleared = raised and not self._unconfirmed_sent
        if cleared:
            self._page("spool_confirmed", f"{self.stream}: a report is confirmed again")

    def _alert_unconfirmed(self) -> None:
        """5.2 step 2: called by the flusher thread. Only while the file serves; refuses nothing."""
        due = []
        with self._ledger.mutex:
            if self.state != STATE_SERVING:
                return
            since = self._run_began if self._confirmed_at is None else self._confirmed_at
            waited = _monotonic() - since
            for after, event in THRESHOLDS:
                if waited >= after and event not in self._unconfirmed_sent:
                    self._unconfirmed_sent.add(event)
                    due.append(event)
        for event in due:
            self._page(event, f"{self.stream}: no confirmed report for {int(waited)} s")
