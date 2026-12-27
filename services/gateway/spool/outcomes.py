"""PLT-028 slice 2b-7: the in-memory retry of a failed TX2 (gateway-audit-spool.md 2.3, sections 3, 4.2, 5.4 and 7.2).

`record_outcome` is the wiring's TX2. A write's outcome is kept in memory from the start of its first attempt until a
TX2 commits it. While the file serves, a failed attempt (busy, full, a read or write error that is not F4) is retried,
0.1 s to 5 s, by the flusher thread and by the graceful stop; the open row and its reservation stay, and so does the
request's place in flight (5.4). Once the file has stopped (F4: `failed_closed`, also `corrupt` or `fenced`), what is
kept is held for the late file and written there by TX10 (slice 2b-8, `late.py`; never for `fenced`). Every attempt
re-checks, under the writer lock, that its outcome is still kept, so one outcome is never written twice and never closes
another request's row. An outcome whose COMMIT took although the call raised is settled at once, or found in the file by
TX10 before it writes (2b-7 open Low L6), so it is not written twice into a file at its path; only one whose COMMIT
was unresolved, or took in a file that then left its path, may be in both, with the same result (TX10 says so).
"""
from __future__ import annotations

import itertools
import sqlite3
import time
from typing import Any, Mapping, NamedTuple

from . import rows
from .constants import (
    OUTCOME_RETRY_MAX_SECONDS, OUTCOME_RETRY_MIN_SECONDS, STATE_SERVING, UNKNOWN_AFTER_RESTART,
)
from .errors import BodyTooLarge, RecordRefused, SpoolNotServing, short_error

_monotonic = time.monotonic
_ARRIVALS = itertools.count(1)


class Kept(NamedTuple):
    tenant_id: str
    fields: Mapping[str, Any]
    ts: str  # when the first attempt began; every attempt writes it
    order: int = 0  # arrival order: a failed attempt moves the outcome to the back of `_kept`, TX10 writes by this


class _Gone(Exception):
    """Inside TX2: the outcome is no longer kept (another attempt committed it)."""


class OutcomeRetry:
    """Mixed into `SpoolFile`. `_kept` (arrival order), `_kept_failed` (the kept outcomes whose attempt failed at least
    once: only they are retried on the schedule; a first attempt in progress is not due) and the schedule change only
    under the buffer mutex."""

    def record_outcome(self, audit_id: str, outcome: Mapping[str, Any]) -> int | None:
        """4.2: TX2 for a write past its handler. The caller returns the real result to the client whatever this
        returns or raises.

        Returns the outcome's `seq` once committed by this call. None: it is kept in memory and paged (retried while
        the file serves, held for the late file once it has stopped), or it was committed in a file that then left the
        path (`outcome_in_stopped_file`), or another attempt took it before this call's first attempt ran (the stop
        drain's TX2, which takes every kept outcome, or TX10): then nothing is paged here, since it is written (slice
        2b-9, Low 4 of the read of #1108, probed: the docstring was wrong, the behaviour stays). Raises `RecordRefused`,
        with nothing kept, for fields TX2 refuses, and for a second outcome while the first is still kept (the first
        stays). An id that is not a write
        in flight in this run is not kept: TX2 runs as before, and an absent row fails the file closed (F4).

        One call per write (fix round 1, M2): after a `seq`, after None, and after any exception but a refusal of the
        fields (also a `BaseException`, re-raised with the outcome kept), the id is final and must never be sent again;
        a second TX2 for it finds no row and fails the whole file closed (F4). The only second call allowed is one with
        corrected fields after the first call's fields were refused (`outcome_refused`); "already kept" is also a
        `RecordRefused` and does not allow one. Closed ids are not remembered (a question for the spec owner).
        """
        self._check_audit_id(audit_id)
        try:
            fields = self._tx2_fields(outcome)
        except RecordRefused as exc:  # L1: nothing kept; the row and its place stay until a corrected call
            self._page("outcome_refused", f"{self.stream}: {audit_id}: {short_error(exc)}")
            raise
        ledger = self._ledger
        with ledger.mutex:
            if audit_id in self._kept:
                raise RecordRefused(f"an outcome for audit_id {audit_id!r} is already kept")
            place = ledger.in_flight.get(audit_id)
            if place is not None and place[1] == "W":
                self._kept[audit_id] = Kept(place[0], fields, self._clock(), next(_ARRIVALS))
                kept = True
            else:
                kept = False
        if not kept:
            return self.write_outcome(audit_id, outcome)
        try:
            return self._attempt(audit_id)
        except BaseException as exc:  # kept, retried or held; L2: an interrupt is scheduled too, then re-raised
            result = self._after_failure(audit_id, exc, first=True)
            if not isinstance(exc, Exception):
                raise
            return result

    def kept_outcomes(self) -> int:
        """Outcomes in memory: retrying while the file serves, held for the late file once it has stopped."""
        with self._ledger.mutex:
            return len(self._kept)

    def retry_outcomes(self, *, due_only: bool = True, deadline: float | None = None) -> bool:
        """One round over the kept outcomes, oldest first, one TX2 each, each taking the writer lock on its own; the
        lock is free between attempts, but one attempt can hold it for up to SQLite's 5 s `busy_timeout`, as TX9 does
        (L4). The first failure moves its outcome to the back and ends the round. True: none
        is left to retry now (all written, none due, or the file has stopped).

        `deadline` (the graceful stop, 7.2; slice 2b-9, Low 1 of the read of #1108): looked at before each attempt, so
        no attempt starts after it; what is left is paged and counted by `close()` as at any other stop. An attempt
        started before it is not cut short (SQLite cannot be): the drain may run past its deadline by one attempt.
        Without a deadline (the flusher's round), the round ends at the first attempt after `close()` begins (#1114 F1):
        from then on only the drain retries."""
        ledger = self._ledger
        with ledger.mutex:
            if self.state != STATE_SERVING or not self._kept or \
                    (due_only and (not self._kept_failed or _monotonic() < self._kept_due)):
                return True
            order = [a for a in self._kept if not due_only or a in self._kept_failed]  # the drain takes every one
        for audit_id in order:
            if (self._stopping if deadline is None else _monotonic() >= deadline):
                return False
            try:
                self._attempt(audit_id)
            except Exception as exc:  # noqa: BLE001
                self._after_failure(audit_id, exc, first=False)
                return False
        with ledger.mutex:
            self._kept_delay = OUTCOME_RETRY_MIN_SECONDS
        return True

    # ------------------------------------------------------------------ internals
    def _tx2_fields(self, outcome: Mapping[str, Any]) -> dict[str, Any]:
        fields = rows.outcome_fields(outcome)
        if fields.get("reason") == UNKNOWN_AFTER_RESTART:
            raise RecordRefused("unknown_after_restart is written by recovery only")
        return fields

    def _attempt(self, audit_id: str) -> int | None:
        """One TX2 for a kept outcome: its `seq`, or None if it is no longer kept. Raises what failed."""
        try:
            return self._transaction("tx2", lambda conn: self._close_kept(conn, audit_id))
        except _Gone:
            return None
        except SpoolNotServing as exc:
            if not getattr(exc, "after_commit", False):
                raise
            # Committed in the file opened at start, which then left the path (gone, cut or replaced): the writer has
            # stopped, and that file is no longer the one at the path. Slice 2b-8 (Low 2 of the read of #1108): the
            # outcome stays held for the late file, as section 3 keeps a TX9 batch so committed; the same result may
            # then be in both, never two results. A replaced file is `fenced`, which TX10 never writes. `_stop_writer`
            # marked it as maybe in that file (slice 2b-9 N1; #1114 F4: with the state, before any other thread's TX10).
            self._page("outcome_in_stopped_file", f"{self.stream}: {audit_id}: held for the late file")
            self.write_late()
            return None

    def _close_kept(self, conn: sqlite3.Connection, audit_id: str) -> int:
        ledger = self._ledger
        with ledger.mutex:
            kept = self._kept.get(audit_id)
        if kept is None:
            raise _Gone(audit_id)
        self._commit_carries = audit_id  # #1114 F4 and F6: `_stop_writer` marks it if the file stops during COMMIT
        seq = self._close_open_row(conn, audit_id, lambda intent: kept.fields, recovery=False, ts=kept.ts)
        ledger.on_commit(lambda: self._forget(audit_id))  # settled under the mutex, before the lock is freed
        return seq

    def _after_failure(self, audit_id: str, exc: BaseException, *, first: bool) -> None:
        ledger = self._ledger
        with ledger.mutex:  # a COMMIT that may have taken: `_stop_writer` marked it (`_kept_unknown`, #1114 F4)
            if isinstance(exc, (RecordRefused, BodyTooLarge)):  # never retried; the open row stays for TX6
                dropped = audit_id in self._kept
                self._forget(audit_id)
                serving = kept = False
            else:
                dropped, kept = False, audit_id in self._kept
                serving = self.state == STATE_SERVING
                if kept and serving:
                    self._kept[audit_id] = self._kept.pop(audit_id)  # to the back: one outcome never holds up the rest
                    waiting = bool(self._kept_failed - {audit_id})
                    self._kept_failed.add(audit_id)
                    # The flusher sees it at its next wake (at most 5 s: TX9's longest backoff or the marker wait).
                    if not first:  # a round failed: every outcome waits the doubled delay
                        self._kept_delay = min(self._kept_delay * 2, OUTCOME_RETRY_MAX_SECONDS)
                        self._kept_due = _monotonic() + self._kept_delay
                    elif waiting:  # a new failure never postpones the outcomes already waiting
                        self._kept_due = min(self._kept_due, _monotonic() + self._kept_delay)
                    else:
                        self._kept_delay = OUTCOME_RETRY_MIN_SECONDS
                        self._kept_due = _monotonic() + self._kept_delay
        if dropped:
            self._page("outcome_refused", f"{self.stream}: {audit_id}: {short_error(exc)}")
            raise exc
        if kept and first:  # once per outcome; the retries page nothing more
            self._page("outcome_retrying" if serving else "outcome_held",
                       f"{self.stream}: {audit_id}: {short_error(exc)}")
        if kept and not serving and isinstance(exc, Exception):  # 4.2 F4: TX10, outside every transaction and lock
            self.write_late()
        return None

    def _forget(self, audit_id: str) -> None:
        """With the buffer mutex held."""
        self._kept.pop(audit_id, None)
        self._kept_failed.discard(audit_id)
        self._kept_unknown.discard(audit_id)

    def _outcome_wait(self) -> float:
        """Seconds until the next retry is due; infinite with nothing to retry (a first attempt in progress is not)."""
        with self._ledger.mutex:
            if self.state != STATE_SERVING or not self._kept_failed:
                return float("inf")
            return max(0.0, self._kept_due - _monotonic())
