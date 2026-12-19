"""PLT-028 slice 2b-4: recovery step 5, the comparison with the audit store at start (gateway-audit-spool.md 2.3,
sections 1 (first key of a fresh file), 4.4, 4.7 and 4.8).

Not built: step 7 (reconcile), so `waiting_store` never ends with a pass and no forwarder may start.
"""
from __future__ import annotations

import sqlite3
import threading
import time
from typing import Any, Iterable, Protocol

from .compare import LocalSnapshot, StoreCheckpoint, compare_snapshot
from .constants import (
    CHAIN_BYTES, STATE_SERVING, STATE_STARTING, STORE_ALERT_SECONDS, STORE_PAGE_SECONDS, STORE_RETRY_SECONDS,
    STORE_START_TIMEOUT_SECONDS,
)
from .errors import SpoolNotServing
from .recovery import SEQ_LIMIT

MISMATCH = "store_mismatch"
_monotonic = time.monotonic


class AuditStore(Protocol):
    """The part of the port (6.7; SEC-008 owns it, D1) that step 5 needs."""

    def checkpoint(self, instance_id: str, stream: str) -> StoreCheckpoint | None:
        """The checkpoint of this instance and stream, naming both; None only if the store answered that it has none.
        Anything raised means no answer. The start call is given up after 2 s but not cancelled, so it may still be
        pending when the deferred thread calls: the adapter must be thread-safe and must bound both calls. The deferred
        thread waits for as long as its call takes, and asks again only when it has returned."""


def read_snapshot(conn: sqlite3.Connection, seqs: Iterable[int] | None = None) -> LocalSnapshot:
    """6.2, inside the caller's transaction: the chain of every retained row, or only of these two `seqs`."""
    pt, pc, hs, hc, prv = conn.execute(
        "SELECT pruned_through, pruned_chain, head_seq, head_chain, prune_receipt_version "
        "FROM checkpoint WHERE one = 1").fetchone()
    if seqs is None:
        rows = conn.execute("SELECT seq, chain FROM records WHERE seq > ? AND seq <= ?", (pt, hs))
    else:
        rows = conn.execute("SELECT seq, chain FROM records WHERE seq IN (?, ?)", tuple(seqs))
    return LocalSnapshot(pt, pc, hs, hc, dict(rows), prv)


class StoreComparison:
    """Mixed into `SpoolFile`. No answer leaves the question open (A2); any answer decides it, and one that is not a
    sound checkpoint of this instance and stream is a mismatch."""

    @property
    def waiting_store(self) -> bool:
        """4.4: steps 5 and 7 are not both done, so nothing may be forwarded, acknowledged or pruned. Only step 7 ends
        it, which is not built. False after a mismatch and outside `serving`: False never permits forwarding."""
        return self.state == STATE_SERVING and MISMATCH not in self._ledger.stop_reasons

    @property
    def store_compared(self) -> bool:
        """Step 5 passed in this run and no mismatch was found since. Not a permission to forward: step 7 gives that."""
        return self._compared and MISMATCH not in self._ledger.stop_reasons

    # ------------------------------------------------------------------ when
    def _step5(self) -> None:
        """At start, before step 6 appends anything: one attempt of 2 s. An answer that comes later is not used."""
        self._undecided_since = _monotonic()
        if self._store is None or MISMATCH in self._ledger.stop_reasons:  # 4.8: after a mismatch, skipped for good
            return
        done, answers = threading.Event(), []

        def ask() -> None:
            try:
                answers.append(self._store.checkpoint(self.instance_id, self.stream))
            except BaseException as exc:  # noqa: BLE001 - whatever the adapter raises, the store did not answer
                self._store_failure = type(exc).__name__
            done.set()

        with self.stream_guard:
            threading.Thread(target=ask, name=f"spool-store-start-{self.stream}", daemon=True).start()
            if not _wait(done, STORE_START_TIMEOUT_SECONDS) or not answers:
                return
            try:
                self._compare(answers[0], STATE_STARTING)
            except Exception as exc:  # noqa: BLE001 - never escapes start(), as in step 4
                if self.state == STATE_STARTING:
                    self._start_failed("step5", exc)

    def _start_deferred_step5(self) -> None:
        if self.state == STATE_SERVING and self._store is not None and not self._compared \
                and MISMATCH not in self._ledger.stop_reasons:
            threading.Thread(target=self._run_step5, name=f"spool-store-{self.stream}", daemon=True).start()

    def _run_step5(self) -> None:
        """A thread of its own: a store that hangs must not hold up the flusher."""
        while self._store_wait(STORE_RETRY_SECONDS):
            with self.stream_guard:
                try:
                    answer = self._store.checkpoint(self.instance_id, self.stream)
                except BaseException as exc:  # noqa: BLE001 - no answer: ask again
                    self._store_failure = type(exc).__name__
                    continue
                try:
                    self._compare(answer, STATE_SERVING)
                    return
                except SpoolNotServing:  # closed or failed meanwhile: the next start compares
                    return
                except Exception as exc:  # noqa: BLE001 - the file could not be read: still undecided, so try again
                    self._store_failure = type(exc).__name__

    def _store_wait(self, seconds: float) -> bool:
        """False: nothing left to decide here."""
        def over() -> bool:
            return self._stopping or self.state != STATE_SERVING or MISMATCH in self._ledger.stop_reasons

        with self._ledger.mutex:
            return not self._ledger.mutex.wait_for(over, seconds)

    def _alert_undecided(self) -> None:
        """4.4 step 5: alert after 60 s, page after 300 s, each once. Called by the flusher thread, which a hanging
        store does not hold up. Without a store the question stays open too."""
        if self._compared or not self.waiting_store:
            return
        waited = _monotonic() - self._undecided_since
        for after, event in ((STORE_ALERT_SECONDS, "store_undecided_alert"), (STORE_PAGE_SECONDS, "store_undecided")):
            if waited >= after and event not in self._undecided_sent:
                self._undecided_sent.add(event)
                self._page(event, f"{self.stream}: {'no store' if self._store is None else self._store_failure}")

    # ------------------------------------------------------------------ what
    def _compare(self, answer: Any, allow: str) -> None:
        """The read, the decision and, on a mismatch, the stop and its marker are one step under the writer lock: no
        write is admitted between them, and `close()` waits for them."""
        why: str | None = None

        def step5(conn: sqlite3.Connection) -> None:
            nonlocal why
            why = self._mismatch(conn, answer)
            if why is None:
                self._ledger.on_commit(lambda: setattr(self, "_compared", True))
                return
            self._call_hook("step5.before_marker")
            self._hold_stop(MISMATCH)

        try:
            self._transaction("step5", step5, allow=allow)
        finally:
            if why is not None:
                self._page("write_through_stopped", f"{self.stream}: {MISMATCH}: {why}")

    def _mismatch(self, conn: sqlite3.Connection, answer: Any) -> str | None:
        if answer is not None:
            if not _sound(answer):
                return "store_answer_malformed"
            if (answer.instance_id, answer.stream) != (self.instance_id, self.stream):
                return "store_answer_for_another_instance_or_stream"
            if self._created:  # section 1 (F9): this instance_id was used before, whatever the checkpoint says
                return "fresh_file_but_the_store_has_a_checkpoint"
        seqs = (0, 0) if answer is None else (answer.wm_seq, answer.head_seq)
        ok, reason = compare_snapshot(read_snapshot(conn, seqs), answer)
        return None if ok else reason


def _sound(answer: Any) -> bool:
    """Types and ranges only; `compare_snapshot` judges the values."""
    return (isinstance(answer, StoreCheckpoint)
            and all(type(seq) is int and 0 <= seq < SEQ_LIMIT for seq in (answer.wm_seq, answer.head_seq))
            and all(isinstance(chain, bytes) and len(chain) == CHAIN_BYTES
                    for chain in (answer.wm_chain, answer.head_chain)))


def _wait(done: threading.Event, seconds: float) -> bool:
    return done.wait(seconds)
