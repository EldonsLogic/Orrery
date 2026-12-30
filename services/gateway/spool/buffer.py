"""PLT-028 slice 2b-2: path R, the in-memory buffer, TX9 and the in-flight cap of reads (gateway-audit-spool.md 2.3,
sections 3, 4.1, 5.1, 5.2 and 5.4).

The buffer of a failed `tenant` file goes to the late file (TX10, `late.py`, slice 2b-8). The sign-in window of 4.6
is `signin.py` (slice 6); path R below applies it.
README.md lists every condition.
"""
from __future__ import annotations

from itertools import islice
import sqlite3
import threading
import time
from typing import Any, Mapping

from . import rows
from .admission import ordinary_refusal
from .signin import SIGNIN_SERVED_OVER, SIGNIN_UNRECORDED
from .constants import (
    BODY_MAX_BYTES, CLOSE_FLUSH_FLOOR_KEY, FLUSH_BATCH_RECORDS, FLUSH_FLOOR_KEY, FLUSH_INTERVAL_SECONDS,
    FLUSH_RETRY_MAX_SECONDS, FLUSH_RETRY_MIN_SECONDS, FLUSH_TENANT_RECORDS, IDENTITY_FIELDS, KEY_ID_MAX_BYTES,
    MALFORMED_PLACEHOLDER, RECORD_UNITS, RECOVERY_SEQ_BOUND, ROUTE_FIELDS, SHUTDOWN_FLUSH_FLOOR_SECONDS,
    SHUTDOWN_FLUSH_SECONDS, STATE_KEY_MISSING, STATE_SERVING, TOO_LARGE_PAGE_SECONDS,
)
from .errors import (AdmissionRefused, BodyTooLarge, RecordRefused, SpoolError, SpoolFull, SpoolNotServing,
                     short_error)
from .ledger import Buffered

_monotonic, _sleep = time.monotonic, time.sleep


class BufferWrites:
    """Mixed into `SpoolFile`."""

    # ------------------------------------------------------------------ path R
    def buffer_record(self, audit_id: str, tenant_id: str, fields: Mapping[str, Any],
                      outcome: Mapping[str, Any]) -> bool:
        """Path R (5.1): buffer one `ordinary` record: a read outcome on an `ordinary` route, or a denial or validation
        failure on any route. The response does not wait for the flush, and a crash loses the record (D4).

        True: buffered. False: over a limit, or the file cannot append or is stopping; the record exists only as a
        count. A `tenant` caller then serves the request; a `preauth` caller answers 429 `rate_limited`. A sign-in goes
        through `record_signin` instead (4.6). Raises `SpoolNotServing` when the `tenant` file failed: the instance is
        not ready and refuses everything (4.8). Raises `RecordRefused` for fields that are not acceptable, an `audit_id`
        in use, or a security refusal, which only TX12 may record (3, A11). A body over 4,096 bytes is never raised
        (Q-914 (b)), and pages `ordinary_record_too_large` at most once a minute. Its route texts, the longest first,
        then (P) identity texts, kept only if it then fits (`rows.fit_texts`), become the #825 M2 placeholder until it
        fits (#1178 L1, N1): such a record then meets the limits as any other; written, it returns True and is counted
        `body_too_large`; over a limit it is counted under that limit only. What no placeholder can fix (`role_ids`, a
        huge number) is counted `body_too_large` before the limits. Over a limit or unfitted, it returns False, so a
        `tenant` caller serves the request and a `preauth` caller answers 429 as for any refusal of path R (4.1; (P)). A
        sign-in too large gets exactly the answer a normal sign-in gets at that moment (#1178 A): refused when that one
        is, else served, counted and paged (Q-914 (b)). All are judged after the state, the id and the stopping check,
        so a failed `tenant` file still raises `SpoolNotServing` and an id in use still raises `RecordRefused`.

        Every failure after the id checks is counted, raised or not. A security refusal is counted as path S, so it
        never reaches a tenant's aggregate (5.2 step 5).
        """
        return self._path_r(audit_id, tenant_id, fields, outcome, signin=False)

    def _path_r(self, audit_id: str, tenant_id: str, fields: Mapping[str, Any], outcome: Mapping[str, Any], *,
                signin: bool) -> bool:
        """`buffer_record`, and `record_signin` with `signin`: inside the window a sign-in that the limits refuse is
        served and counted once as `preauth_unrecorded`, and its id is used (4.6)."""
        self._check_ids(audit_id, tenant_id)
        ledger, too_large, fitted = self._ledger, False, False
        try:
            if not self._held_by_read(audit_id, tenant_id):  # a denial after `begin_read` keeps the request's id
                self._check_issued(audit_id)  # Q-925 (a); counted below like every other failure after the id checks
            record = rows.ordinary_fields(fields, outcome, verified=self.stream == "tenant")
            # Encoded now with the widest `seq` and key id: one record TX9 cannot write would hold back all the others.
            spool_fields = self._spool_fields(
                RECOVERY_SEQ_BOUND, "k" * KEY_ID_MAX_BYTES, "outcome", audit_id, tenant_id, "ordinary")
            # #1178 L1: only a body too large is fitted; text that is not UTF-8 is refused below as before
            fitted = rows.fit_texts(record, lambda r: self._encode(dict(r, **spool_fields)), (BodyTooLarge,),
                                    (ROUTE_FIELDS, IDENTITY_FIELDS))
        except BodyTooLarge:  # Q-914 (b): no placeholder fits; served and counted below, after the state and id checks
            too_large = True
        except Exception as exc:  # a write failure (1), but never a silent one
            path = "S" if rows.names_security_refusal(outcome) else "R"
            with ledger.mutex:
                ledger.refused[(tenant_id, path, "record_refused")] += 1
            raise
        paged = False  # Q-914 (b): set once the state, the id and the stopping check have passed
        with ledger.mutex:
            window = self._signin_now()  # every `preauth` path R call moves the window (4.6); False in `tenant`
            state = self.state
            if state == STATE_SERVING:
                held = ledger.reads.get(audit_id) == tenant_id  # `begin_read`'s, never a TX3's own place (H2)
                if not (held or audit_id in ledger.issued) or audit_id in ledger.buffer_ids \
                        or ledger.in_flight.get(audit_id, ("", ""))[1] == "W":
                    ledger.refused[(tenant_id, "R", "record_refused")] += 1
                    raise RecordRefused(f"audit_id {audit_id!r} is already in use")
                if self._stopping:  # set under this mutex before the last flush, so nothing is enqueued after it
                    reason = "stopping"
                elif too_large and not signin:  # before the limits, so every such record pages
                    reason, paged = "body_too_large", True
                else:  # #1178 A: a sign-in too large meets the limits as a normal one; it pages either way
                    reason, paged = ordinary_refusal(self.stream, tenant_id, self._guard, ledger), fitted or too_large
            else:
                reason = "key_missing" if state == STATE_KEY_MISSING else "not_serving"
            if reason is None and too_large:  # a sign-in only: served, counted and paged, never written (Q-914 (b))
                ledger.issued.discard(audit_id)
                ledger.refused[(tenant_id, "R", "body_too_large")] += 1
                served = True
            elif reason is None:
                if held:  # fix round 1, M2: the denial ends the read, so path R refuses the id from now on
                    ledger.end_read(audit_id, tenant_id)
                else:
                    ledger.issued.discard(audit_id)  # Q-925 (a): used once it is buffered ((P), Q-938)
                ledger.enqueue(Buffered(audit_id, tenant_id, spool_fields["ts"], record))
                if self._flush_due():
                    ledger.mutex.notify_all()
                if fitted:  # Q-914 (b): counted and paged; the record is written with the placeholder
                    ledger.refused[(tenant_id, "R", "body_too_large")] += 1
                served = True
            elif signin and window and reason in SIGNIN_SERVED_OVER:
                ledger.issued.discard(audit_id)
                ledger.refused[(tenant_id, "R", SIGNIN_UNRECORDED)] += 1
                paged = fitted or too_large  # #1178 A: served, so paged also under `key_missing` (Q-914 (b))
                served = True
            else:  # #1178 A: a sign-in too large gets the 429 a normal one gets at this moment
                ledger.refused[(tenant_id, "R", reason)] += 1
                served = None
        if paged:
            self._page_too_large()
        if served is not None:
            return served
        if reason == "not_serving" and self.stream == "tenant":
            raise SpoolNotServing(f"tenant spool is {state}")
        return False

    def _page_too_large(self) -> None:
        """Q-914 (b): a person is paged, at most once per file per minute (P), with no text of the request; every such
        record is counted (`body_too_large`, or the limit that refused a fitted one). The alert rule that wakes a
        person is the wiring's (README condition 14)."""
        now = _monotonic()
        with self._ledger.mutex:
            if self._too_large_paged_at is not None and now - self._too_large_paged_at < TOO_LARGE_PAGE_SECONDS:
                return
            self._too_large_paged_at = now
        self._page("ordinary_record_too_large",
                   f"{self.stream}: an ordinary record came out over {BODY_MAX_BYTES:,} bytes: it was written with its "
                   f"longest texts as {MALFORMED_PLACEHOLDER}, or only counted")

    def _flush_due(self) -> bool:
        """With the buffer mutex held: what ends the flusher's wait (4.1). 256 waiting records, or in `tenant` 153 of
        one tenant, who can never reach 256 alone (#1178 L3; Q-913 (a))."""
        ledger = self._ledger
        return len(ledger.buffer) >= FLUSH_BATCH_RECORDS or (
            self.stream == "tenant" and max(ledger.buffered.values(), default=0) >= FLUSH_TENANT_RECORDS)

    def _held_by_read(self, audit_id: str, tenant_id: str) -> bool:
        """A read that `begin_read` holds for this id and tenant (5.4); a fast check only, before any lock is taken."""
        with self._ledger.mutex:
            return self._ledger.reads.get(audit_id) == tenant_id

    def buffered_units(self) -> dict[str, int]:
        """6.6: buffered records per tenant."""
        with self._ledger.mutex:
            return dict(self._ledger.buffered)

    # ------------------------------------------------------------------ TX9
    def flush_batch(self) -> int:
        """TX9: commit at most 256 buffered records in arrival order; returns how many left the buffer.

        The batch is copied under the buffer mutex, which is free again during the inserts and the `COMMIT`, and leaves
        the buffer only after `COMMIT`; on any failure it stays where it was (5.4 L2). The 5.3 guard applies as a full
        disk does (7.2), with TX9's own floor of about 59 MiB while the file serves (Q-915, the partner's "A" of
        2026-12-30 to "ordinary entries stop earlier"; the floor, its sum and the close rule are ours, (P)). It holds
        back only the write of records already accepted (path R stopped accepting at 64 MiB); they wait in memory,
        where a crash loses them, so that the security reserve and the bands still fit above 16 MiB after both
        buffers. Once `close()` has tried its first counts (`_close_flush`), both files flush down to 16 MiB
        (`CLOSE_FLUSH_FLOOR_KEY`, README condition 15). `guard_refusal` and its
        pages keep following path R's 64 MiB (README condition 10), so path R never refuses on the guard unsignalled
        while TX9 still flushes. With nothing to flush, only the guard's reading is refreshed: path R never measures.
        """
        ledger = self._ledger
        duplicates: list[str] = []

        def tx9(conn: sqlite3.Connection) -> int:
            with ledger.mutex:
                batch = list(islice(ledger.buffer, FLUSH_BATCH_RECORDS))
            self._commit_carries = len(batch)  # #1114 F4: `_stop_writer` marks it if the file stops during COMMIT
            self.guard_refusal = self._guard.refusal(conn, "R")  # the signal follows path R (condition 10)
            floor = CLOSE_FLUSH_FLOOR_KEY if self._close_flush else FLUSH_FLOOR_KEY  # Q-915: only after the counts
            reason = self._guard.refusal(conn, floor)  # the same reading: measured at most once a second
            if reason is not None and batch:
                raise SpoolFull(f"tx9: {reason}")
            written = []
            for record in batch:
                try:
                    self._audit_id_unused(conn, record.audit_id)
                except RecordRefused:  # would break the unique index and hold back every later record
                    duplicates.append(record.audit_id)
                    continue
                self._append(conn, "outcome", record.audit_id, record.tenant_id, "ordinary", record.fields,
                             ts=record.ts)
                written.append(record.tenant_id)

            def settle() -> None:
                ledger.dequeue(len(batch))
                for tenant_id in written:
                    ledger.add_units(tenant_id, "ordinary", RECORD_UNITS)
                self.audit_drop_count += len(duplicates)

            ledger.on_commit(settle)
            return len(batch)

        before = self.guard_refusal
        try:
            flushed = self._transaction("tx9", tx9)
        finally:
            if self.guard_refusal != before:  # condition 10: no other path refuses on the guard while R does not
                self._page("guard_refusing" if self.guard_refusal else "guard_recovered",
                           f"{self.stream}: {self.guard_refusal or before}")
        for audit_id in duplicates:
            self._page("buffered_record_dropped", f"{self.stream}: audit_id {audit_id!r} is already in this file")
        return flushed

    def start_flusher(self) -> None:
        """Start the thread that flushes every 200 ms, or at once with 256 records waiting, or 153 of one `tenant`
        tenant (4.1, #1178 L3). Only `close()`
        stops it: in a file that has stopped it still retries the markers that cannot be written (6.5).

        It first takes the guard's reading. Until this or a W, T, G, K or S transaction takes one, path R counts every
        record (`guard_unreadable`); after that it buffers, and without this thread the records wait for
        `close()` or a direct `flush_batch()`.
        """
        if self._flusher is not None:
            raise RuntimeError("the flusher is already running")
        try:
            self.flush_batch()
        except SpoolError:  # the thread retries
            pass
        self._flusher = threading.Thread(target=self._run_flusher, name=f"spool-flush-{self.stream}", daemon=True)
        self._flusher.start()

    def _run_flusher(self) -> None:
        delay, failing = FLUSH_INTERVAL_SECONDS, False
        left = delay  # until TX9's next attempt; `delay` stays its interval or backoff
        while True:
            wait = min(left, self._marker_wait())  # a marker is retried 5 s after the last
            outcome = self._outcome_wait()  # slice 2b-7: a kept outcome (4.2) on its own schedule
            early = outcome < wait
            if not self._flusher_wait(outcome if early else wait, failing):
                return
            self._retry_markers()
            self._alert_undecided()
            self._alert_unconfirmed()
            self._signin_tick(tell=True)  # 4.6: the window moves also with no sign-in; changes page
            try:
                self.retry_outcomes()
            except Exception as exc:  # noqa: BLE001 - what is kept stays kept
                self._page("outcome_retry_failing", f"{self.stream}: {short_error(exc)}")
            if self._stopping:  # #1114 F1: `close()` has begun; its drain flushes, retries and writes the counts
                return
            if early and not (not failing and self._due_now()):
                left = max(0.0, left - outcome)  # TX9 keeps its own schedule and backoff
                continue
            try:
                self.flush_batch()
            except SpoolNotServing:  # final for this file; `_stop_writer` dealt with the buffer. A later `fail_closed`
                delay, failing = self._marker_wait(), True  # or `stop_write_through` may still need the retry
                if not self._stopping:  # #1114 N1: else `close()` runs TX10 itself, once
                    self._retry_late()  # slice 2b-8: TX10 for what a stopped `tenant` file holds; then every 5 s
            except Exception as exc:  # noqa: BLE001 - the batch is still buffered: retry, never drop (4.1)
                if not failing:
                    self._page("buffer_flush_failing", f"{self.stream}: {short_error(exc)}")
                delay = _next_delay(delay) if failing else FLUSH_RETRY_MIN_SECONDS
                failing = True
            else:
                delay, failing = FLUSH_INTERVAL_SECONDS, False
            left = delay
            if self._stopping:  # #1114 F1, as above
                return
            # Also after a failed flush: a crash loses unwritten counts. TX4 (G) goes on down to 16 MiB, below TX9's
            # floor of about 59 MiB (5.3, Q-915), and a flush can fail for other reasons a small TX4 does not meet.
            try:
                self._write_due_aggregates()
            except SpoolNotServing:  # the next flush finds it
                pass
            except Exception as exc:  # noqa: BLE001 - the counts stay; tried again after 60 s
                self._page("aggregates_failing", f"{self.stream}: {short_error(exc)}")

    def _due_now(self) -> bool:
        with self._ledger.mutex:
            return self._flush_due()

    def _flusher_wait(self, delay: float, failing: bool) -> bool:
        """False: stop. A full batch, or 153 records of one `tenant` tenant, ends the wait early, except during the
        backoff."""
        ledger = self._ledger
        with ledger.mutex:
            ledger.mutex.wait_for(lambda: self._stopping or (not failing and self._flush_due()), delay)
            return not self._stopping

    def _stop_flusher_and_drain(self) -> None:
        """Graceful shutdown (4.1, 7.2): stop the thread, write the refusal counts, flush and retry the kept outcomes
        (4.2), then write the counts left. Q-915 (P): the counts go first, while the room above `M_lo` that TX9's floor
        kept for them is still free; only then does TX9 go down to 16 MiB (`CLOSE_FLUSH_FLOOR_KEY`), in both files; the
        second TX4 round writes only what came up during the flush or was refused the first time (`refused - written`),
        so no count is written twice. The 30 s start when `close()` sets `_stopping` (#1114 F1): the flusher's operation
        then running (a TX2, TX9, TX4 or TX10, or the marker retry) counts towards them, and its round starts nothing
        more (N1: no further TX2, TX9 or TX4, no TX10 after a flush; a running TX2 that stops the file still makes its
        own TX10 attempt). After that operation the drain keeps at least 25 s (`SHUTDOWN_FLUSH_FLOOR_SECONDS`), so one
        slow operation alone cannot use up its time, and the same 25 s hold after the first counts (which have no
        deadline). Outcomes its own slow attempts do not reach are still paged lost. No flush or retry starts after the
        deadline; one started before is not cut short. So this part ends by 30 s plus one attempt after a join and the
        first counts of up to 5 s, else by the join and the first counts plus 25 s plus one attempt. Then one TX4 per
        tenant with counts left (no deadline), TX10 and the checkpoint of `close()`: `close()` as a whole has no fixed
        bound."""
        with self._ledger.mutex:
            self._stopping = True
            self._ledger.mutex.notify_all()
        deadline, delay = _monotonic() + SHUTDOWN_FLUSH_SECONDS, FLUSH_RETRY_MIN_SECONDS
        if self._flusher is not None:
            self._flusher.join()
        self._last_counts = True  # the flusher has stopped: from here the counts are written in full
        if self.state == STATE_SERVING:  # Q-915: the counts first, while the room above `M_lo` is there
            try:
                self.write_aggregates()  # one TX4 per tenant with counts, each tried once
            except Exception:  # noqa: BLE001 - the flush still runs, and the counts are tried again after it
                pass
        self._close_flush = True  # only now may TX9 go down to 16 MiB (`CLOSE_FLUSH_FLOOR_KEY`)
        deadline = max(deadline, _monotonic() + SHUTDOWN_FLUSH_FLOOR_SECONDS)  # #1114 N1, Q-915: the flush keeps 25 s
        while (self._ledger.buffer or self.kept_outcomes()) and self.state == STATE_SERVING \
                and _monotonic() < deadline:
            done = True
            if self._ledger.buffer:  # the loop's own check is the deadline for TX9: one batch, one attempt
                try:
                    self.flush_batch()
                except Exception:  # noqa: BLE001 - what is left is paged and counted by `close()`
                    done = False
            try:
                done = self.retry_outcomes(due_only=False, deadline=deadline) and done
            except Exception:  # noqa: BLE001 - what is left is paged by `close()`
                done = False
            if not done:
                _sleep(min(delay, max(0.0, deadline - _monotonic())))
                delay = _next_delay(delay)
        try:  # only what came up during the flush, or was refused above: `refused - written`, never twice
            self.write_aggregates()  # one TX4 per tenant with counts left, each tried once
        except Exception:  # noqa: BLE001 - `close()` goes on, and pages the counts that are left
            pass

    def _settle_buffer_of_stopped_file(self) -> tuple[str, str] | None:
        """4.1, with the buffer mutex held, as the file stops: `preauth` folds its buffer into the counters; `tenant`
        keeps it in memory for TX10, which runs outside every transaction (`late.py`). Returns the page to send."""
        ledger, count = self._ledger, len(self._ledger.buffer)
        if not count:
            return None
        if self.stream == "tenant":
            return "buffered_records_held", f"tenant: {count} records in memory only"
        for tenant_id, units in ledger.buffered.items():
            ledger.refused[(tenant_id, "R", "preauth_unrecorded")] += units
        ledger.dequeue(count)
        return "preauth_unrecorded", f"preauth: {count} buffered records kept as counts"

    # ------------------------------------------------------------------ 5.4
    def begin_read(self, audit_id: str, tenant_id: str) -> None:
        """5.4: count a `write_through` read (TX3) from request start. A ninth request in flight is refused here with
        503 `audit_unavailable`. `write_read_outcome` frees the place, written or not, and so do a denial buffered by
        path R and `record_security_refusal` (fix round 1, H1 and M2; each ends the read once); a request that ends any
        other way (a client gone, a refusal not recorded through those, path R returning False or raising for it) must
        call `end_read`.
        """
        if self.stream != "tenant":
            raise RecordRefused("preauth has no write_through rows")
        self._check_ids(audit_id, tenant_id)
        self._check_issued(audit_id)  # Q-925 (a): used once it holds a place ((P), Q-938)
        with self._ledger.mutex:
            self._ledger.check_issued(audit_id)  # again: another call may have used it meanwhile
            if self.state != STATE_SERVING:
                raise SpoolNotServing(f"tenant spool is {self.state}")
            reason = "write_through_stopped" if self._ledger.stop_reasons else \
                self._ledger.claim(audit_id, tenant_id, "T")
            if reason is None:
                self._ledger.issued.discard(audit_id)
                self._ledger.reads[audit_id] = tenant_id
            else:
                self._ledger.refused[(tenant_id, "T", reason)] += 1
                raise AdmissionRefused("T", reason)

    def end_read(self, audit_id: str, tenant_id: str) -> None:
        """End the read that `begin_read` holds for this id and tenant and free its place; nothing happens if it holds
        none. A write's place, and the place of a TX3 in its transaction, are never freed here."""
        with self._ledger.mutex:
            self._ledger.end_read(audit_id, tenant_id)


def _next_delay(delay: float) -> float:
    return min(delay * 2, FLUSH_RETRY_MAX_SECONDS)
