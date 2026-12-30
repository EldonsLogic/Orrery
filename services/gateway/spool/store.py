"""PLT-028 slice 2b-4: recovery step 5, the comparison with the audit store at start (gateway-audit-spool.md 2.3,
sections 1 (first key of a fresh file), 4.4, 4.7 and 4.8), and whether records may be forwarded. Step 7 is in
`reconcile.py`.
"""
from __future__ import annotations

import contextlib
from dataclasses import dataclass
import sqlite3
import threading
import time
from typing import Any, Callable, Iterable, Protocol, Sequence

from .compare import LocalSnapshot, StoreCheckpoint, compare_snapshot
from .constants import (
    CHAIN_BYTES, STATE_SERVING, STATE_STARTING, STOP_MARKER_INFIX, STORE_ALERT_SECONDS, STORE_PAGE_SECONDS,
    STORE_RETRY_SECONDS, STORE_START_TIMEOUT_SECONDS,
)
from .errors import MainFileUnseen, SpoolNotServing
from .recovery import SEQ_LIMIT

MISMATCH, INTENTS_MISSING = "store_mismatch", "intents_missing"
_monotonic = time.monotonic


@dataclass(frozen=True)
class StoreOpenIntent:
    """One entry of `list_open_intents`. Provisional (D1): SEC-008 owns the shape."""

    audit_id: str
    tenant_id: str
    instance_id: str
    audit_class: str


class AuditStore(Protocol):
    """The part of the port (6.7; SEC-008 owns it, D1) that steps 5 and 7 need."""

    def checkpoint(self, instance_id: str, stream: str) -> StoreCheckpoint | None:
        """The checkpoint of this instance and stream, in the shape of 6.7 (Q-917 (1)): a `StoreCheckpoint` naming both
        as text, its two sequence numbers `int` in `0 <= wm_seq <= head_seq < 2**63`, its two chains `bytes` of 32.
        None only if the store answered that it has none, which it must answer until the first report of this instance
        and stream reaches it (Q-917 (2)). Anything raised means no answer; so does an answer that cannot be read (Q-917
        (3) (b)), which also pages. One that can be read but holds impossible values is a mismatch, as on `main`
        (#1178 C), and so is one that names another instance or stream (open in Q-917). The start call is given up
        after 2 s but not cancelled, so it may still be pending when the deferred thread calls: the adapter must be
        thread-safe and must bound both calls. The deferred thread waits for as long as its call takes, and asks again
        only when it has returned."""

    def list_open_intents(self, instance_id: str, audit_class: str) -> Sequence[StoreOpenIntent]:
        """Every open intent of this class and instance, of all its tenants, as a list or tuple taken at one checkpoint
        version (Q-630): an incomplete list would hide a missing intent. Raises if the store did not answer. The rules
        for threads and time are those of `checkpoint`."""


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
    """Mixed into `SpoolFile`. No answer leaves the question open (A2), and so does one that cannot be read (Q-917 (3)
    (b)): it is asked again and pages. Any other answer decides it: one of another instance or stream, or one with
    impossible values, is a mismatch (#1178 C)."""

    @property
    def waiting_store(self) -> bool:
        """4.4: steps 5 and 7 are not both done, so nothing may be forwarded, acknowledged or pruned. False after a
        mismatch and outside `serving` too, so False never permits forwarding: ask `may_forward`."""
        return self.state == STATE_SERVING and not self._reconciled and MISMATCH not in self._ledger.stop_reasons

    @property
    def may_forward(self) -> bool:
        """The only permission to forward, acknowledge or prune: every condition below holds now. `intents_missing` does
        not take it away (4.4 step 7, 4.8); any other stop reason does, an unknown one too."""
        ledger = self._ledger
        with ledger.mutex:
            return (self.state == STATE_SERVING and self._conn is not None and not self._stopping
                    and self._compared  # step 5 passed in this run
                    and self._reconciled  # step 7 had an answer in this run, and its stop, if any, is set
                    and not ledger.unwritten_markers  # 4.8 (N8): the instance is not ready
                    and ledger.stop_reasons <= {INTENTS_MISSING})

    @property
    def store_compared(self) -> bool:
        """Step 5 passed in this run and no mismatch was found since. Not a permission to forward: see `may_forward`."""
        return self._compared and MISMATCH not in self._ledger.stop_reasons

    # ------------------------------------------------------------------ when
    def _step5(self) -> None:
        """At start, before step 6 appends anything: one attempt of 2 s. An answer that comes later is not used."""
        self._undecided_since = _monotonic()
        if self._store is None or MISMATCH in self._ledger.stop_reasons:  # 4.8: after a mismatch, skipped for good
            return
        with self.stream_guard:
            answers = self._ask_at_start(lambda: self._store.checkpoint(self.instance_id, self.stream))
            if not answers or self._unusable(answers[0]):
                return
            try:
                self._compare(answers[0], STATE_STARTING)
            except Exception as exc:  # noqa: BLE001 - never escapes start(), as in step 4
                if self.state == STATE_STARTING:
                    self._start_failed("step5", exc)

    def _ask_at_start(self, call: Callable[[], Any]) -> list[Any]:
        """The answer, or nothing if the store raised or took over 2 s. Only this thread records why, and only in time: a
        call that was given up may fail much later, when the alerts are about another question."""
        done, answers, failures = threading.Event(), [], []

        def ask() -> None:
            try:
                answers.append(call())
            except BaseException as exc:  # noqa: BLE001 - whatever the adapter raises, the store did not answer
                failures.append(type(exc).__name__)
            done.set()

        threading.Thread(target=ask, name=f"spool-store-start-{self.stream}", daemon=True).start()
        if not _wait(done, STORE_START_TIMEOUT_SECONDS):
            return []
        if failures:
            self._store_failure = failures[0]
        return answers

    def _run_step5(self) -> None:
        """A thread of its own: a store that hangs must not hold up the flusher."""
        while self._store_wait(STORE_RETRY_SECONDS):
            with self.stream_guard:
                try:
                    answer = self._store.checkpoint(self.instance_id, self.stream)
                except BaseException as exc:  # noqa: BLE001 - no answer: ask again
                    self._store_failure = type(exc).__name__
                    continue
                if self._unusable(answer):
                    continue
                try:
                    self._compare(answer, STATE_SERVING)
                    return
                except SpoolNotServing:  # closed or failed meanwhile: the next start compares
                    return
                except Exception as exc:  # noqa: BLE001 - the file could not be read: still undecided, so try again
                    self._store_failure = type(exc).__name__

    def _unusable(self, answer: Any) -> bool:
        """Q-917 (3) (b): an answer that cannot be read counts as no answer. It is asked again every 5 s, nothing is
        forwarded, acknowledged or pruned meanwhile (`may_forward` needs step 5 passed), the 60 s and 300 s pages name
        it, and `store_answer_unusable` pages at once, once per question. Not judged here: an answer that names
        another instance or stream as text stops the file as before, whatever else it holds (open in Q-917), and so
        does one that can be read but holds impossible values (#1178 C, `_shape_fault`)."""
        why = _shape_fault(answer, self.instance_id, self.stream)
        if why is None:
            return False
        with self._ledger.mutex:
            self._store_failure = why
            first = why not in self._undecided_sent
            self._undecided_sent.add(why)
        if first:  # at once: unlike an outage it may never end by itself
            self._page("store_answer_unusable", f"{self.stream}: {why}")
        return True

    def _store_wait(self, seconds: float) -> bool:
        """False: nothing left to decide here."""
        with self._ledger.mutex:
            return not self._ledger.mutex.wait_for(self._nothing_to_decide, seconds)

    def _nothing_to_decide(self) -> bool:
        return self._stopping or self.state != STATE_SERVING or MISMATCH in self._ledger.stop_reasons

    def _open_question(self) -> None:
        """With the mutex held: step 7 is wanted from now on, with alerts of its own."""
        self._undecided_since, self._store_failure = _monotonic(), "no answer"
        self._undecided_sent.clear()

    def _alert_undecided(self) -> None:
        """4.4 step 5: alert after 60 s, page after 300 s, each once. Called by the flusher thread, which a hanging
        store does not hold up. Without a store the question stays open too. Step 7 has its own two, under the same
        limits, counted from the pass of step 5; and again for each rerun after TX11, though `waiting_store` is over by
        then, because `intents_missing` holds until that rerun has an answer."""
        with self._ledger.mutex:
            since = self._undecided_since
            if since is None or self._nothing_to_decide():
                return
            step = "reconcile" if self._compared else "store"
        waited = _monotonic() - since
        for after, event in ((STORE_ALERT_SECONDS, f"{step}_undecided_alert"),
                             (STORE_PAGE_SECONDS, f"{step}_undecided")):
            if waited >= after and event not in self._undecided_sent:
                self._undecided_sent.add(event)
                self._page(event, f"{self.stream}: {'no store' if self._store is None else self._store_failure}")

    # ------------------------------------------------------------------ what
    def _compare(self, answer: Any, allow: str) -> None:
        """The read, the decision and, on a mismatch, the stop and its marker are one step under the writer lock: no
        write is admitted between them, and `close()` waits for them. #1063 (the partner's answer of 2026-12-26
        14:11Z): a file this start created with any store answer is a mismatch by the answer alone (section 1, F9), so
        its stop and marker come first, before any read of the file that can fail. `_fresh_kept` says that nothing of
        step 5's rule for a new file is left for a later start to know: no answer, or the stop marker written."""
        why: str | None = None
        early = self._answer_mismatch(answer) if self._created else None
        self._fresh_kept = answer is None

        def step5(conn: sqlite3.Connection) -> None:
            nonlocal why
            found = self._mismatch(conn, answer)
            if found is None:
                def settle() -> None:
                    self._compared = True
                    self._open_question()

                self._ledger.on_commit(settle)
                return
            if why is None:
                why = found
                self._call_hook("step5.before_marker")
                self._hold_stop(MISMATCH)

        try:
            if early is not None:
                with self._writer_lock:
                    if self.state != allow or self._conn is None:
                        raise SpoolNotServing(f"{self.stream} spool is {self.state}")
                    try:  # a swapped, gone or cut file keeps today's result, and gets no stop marker
                        self._check_main_file("step5")
                    except MainFileUnseen:  # paged; one more look, so a file found replaced gets no marker (#1063 F2);
                        with contextlib.suppress(MainFileUnseen):  # two that fail: the marker still comes first, and
                            self._check_main_file("step5")  # `_transaction` looks again
                    self._call_hook("step5.before_marker")
                    why = early
                    self._hold_stop(MISMATCH)
                    with self._ledger.mutex:
                        self._fresh_kept = STOP_MARKER_INFIX + MISMATCH not in self._ledger.unwritten_markers
            self._transaction("step5", step5, allow=allow)
        finally:
            if why is not None:
                self._page("write_through_stopped", f"{self.stream}: {MISMATCH}: {why}")

    def _answer_mismatch(self, answer: Any) -> str | None:
        """What the answer alone decides, before the file is read."""
        if answer is None:
            return None
        if _names_another(answer, self.instance_id, self.stream):
            return "store_answer_for_another_instance_or_stream"  # first: another gateway's, whatever else it holds
        if not _sound(answer):  # #1178 C: readable but out of range, as on `main` (`_unusable` kept the unreadable)
            return "store_answer_malformed"
        if self._created:  # section 1 (F9): this instance_id was used before, whatever the checkpoint says
            return "fresh_file_but_the_store_has_a_checkpoint"
        return None

    def _mismatch(self, conn: sqlite3.Connection, answer: Any) -> str | None:
        why = self._answer_mismatch(answer)
        if why is not None:
            return why
        seqs = (0, 0) if answer is None else (answer.wm_seq, answer.head_seq)
        ok, reason = compare_snapshot(read_snapshot(conn, seqs), answer)
        return None if ok else reason


def _sound(answer: Any) -> bool:
    """Types and ranges only; `compare_snapshot` judges the values."""
    return (isinstance(answer, StoreCheckpoint)
            and all(type(seq) is int and 0 <= seq < SEQ_LIMIT for seq in (answer.wm_seq, answer.head_seq))
            and all(isinstance(chain, bytes) and len(chain) == CHAIN_BYTES
                    for chain in (answer.wm_chain, answer.head_chain)))


def _shape_fault(answer: Any, instance_id: str, stream: str) -> str | None:
    """Q-917 (3) (b) covers an answer that cannot be read: not a `StoreCheckpoint`, or a field not of its 6.7 type
    (names text, sequence numbers `int`, chains `bytes`); then why. None for "none", for one with a name that is text
    and is not this instance or stream, whatever the rest holds (a mismatch, judged by `_compare`; #1178 L4), and for
    one that can be read: its values (a head below its watermark, a number out of range, a chain not of 32 bytes) are
    judged by `_compare`, which stops write-through on an impossible one as `main` did (#1178 C)."""
    if answer is None:
        return None
    if not isinstance(answer, StoreCheckpoint):
        return "store_answer_malformed"
    if _names_another(answer, instance_id, stream):
        return None
    if not all(isinstance(name, str) for name in (answer.instance_id, answer.stream)) \
            or not all(type(seq) is int for seq in (answer.wm_seq, answer.head_seq)) \
            or not all(isinstance(chain, bytes) for chain in (answer.wm_chain, answer.head_chain)):
        return "store_answer_malformed"
    return None


def _names_another(answer: Any, instance_id: str, stream: str) -> bool:
    """6.7, still open in Q-917: each name that is text is judged on its own, before the shape (#1178 L4)."""
    return isinstance(answer, StoreCheckpoint) and any(
        isinstance(name, str) and name != mine
        for name, mine in ((answer.instance_id, instance_id), (answer.stream, stream)))


def _wait(done: threading.Event, seconds: float) -> bool:
    return done.wait(seconds)
