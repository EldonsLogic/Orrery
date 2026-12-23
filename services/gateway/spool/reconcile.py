"""PLT-028 slices 2b-5 and 2b-6a: recovery step 7 and TX11 (gateway-audit-spool.md 2.3: 3, 4.4, 4.8, 5.1 X, 6.8).

Step 7 asks the store which write-through intents it still holds open, and looks for the outcome of each in this file.
One without an outcome is missing: `intents_missing` stops write-through until an operator's `reconcile` record (TX11)
or a later run accounts for it. Either result ends `waiting_store`; no answer leaves it as it is.
"""
from __future__ import annotations

from dataclasses import dataclass
import sqlite3
import threading
from typing import Any, Iterable, Mapping, Sequence
import urllib.parse

from . import rows
from .constants import (
    BODY_MAX_BYTES, KEY_ID_MAX_BYTES, MALFORMED_PLACEHOLDER, MISSING_AT_RECONCILE, MISSING_PAGE_ID_CHARS,
    MISSING_PAGE_IDS, READ_OUTCOME_FIELD, RECOVERY_SEQ_BOUND, STATE_SERVING, STATE_STARTING, STORE_RETRY_SECONDS,
)
from .errors import BodyTooLarge, RecordRefused, SpoolError, SpoolNotServing, SpoolStartRefused, is_corrupt
from .recovery import _Fail, strict_text
from .store import INTENTS_MISSING, MISMATCH, StoreOpenIntent

Intent = tuple[str, str]  # (audit_id, tenant_id): an outcome of another tenant never accounts for an intent


@dataclass(frozen=True)
class PlatformOperator:
    """Who calls `reconcile_missing` (4.8, A10), as the gateway verified it; never a claim of the request."""

    operator_id: str
    spool_admin: bool
    step_up: bool


class MalformedList(Exception):
    """The store's list cannot be used: as no answer, so step 7 stays open and is asked again. The text is the check
    that failed, never the store's own."""


# In a canonical body these bytes are the field itself: inside a string value each quote has a backslash before it.
_READ_OUTCOME = f'"{READ_OUTCOME_FIELD}":true'.encode()


def missing_intents(listed: Iterable[Intent], local: Iterable[Intent], above_h0: Iterable[Intent],
                    closed: Iterable[Intent]) -> dict[str, str]:
    """4.4 step 7: `Q` is what the store holds open and every local intent at or below `h0`. An intent above `h0` was
    admitted after start and may be in flight, so it is not required, also when the store lists it."""
    return dict(sorted((set(listed) - set(above_h0) | set(local)) - set(closed)))


def read_local(conn: sqlite3.Connection, h0: int) -> tuple[set[Intent], set[Intent], set[Intent]]:
    """The last three arguments of `missing_intents`, in one read transaction. The outcome of a read (TX3) closes no
    write: under an id that was used twice it would hide a write which the store holds open."""
    conn.execute("BEGIN")
    try:
        intents = conn.execute("SELECT audit_id, tenant_id, seq FROM records WHERE phase = 'intent' "
                               "UNION ALL SELECT audit_id, tenant_id, seq FROM open_intents").fetchall()
        closed = conn.execute("SELECT audit_id, tenant_id FROM records WHERE phase IN ('outcome', 'reconcile') "
                              "AND audit_class = 'write_through' AND instr(body, ?) = 0", (_READ_OUTCOME,)).fetchall()
    finally:
        conn.execute("ROLLBACK")
    return ({(a, t) for a, t, seq in intents if seq <= h0}, {(a, t) for a, t, seq in intents if seq > h0}, set(closed))


class Reconcile:
    """Mixed into `SpoolFile`."""

    def missing_intents(self) -> dict[str, str]:
        """6.6: what the last run of step 7 found missing, `audit_id: tenant_id`. In memory only."""
        with self._ledger.mutex:
            return dict(self._missing)

    # ------------------------------------------------------------------ when
    def _start_deferred(self) -> None:
        """4.4: the steps that the store did not answer at start, in a thread of their own."""
        if self.state == STATE_SERVING and self._store is not None and not self._reconciled \
                and MISMATCH not in self._ledger.stop_reasons:
            self._deferred_running = True
            threading.Thread(target=self._run_deferred, name=f"spool-store-{self.stream}", daemon=True).start()

    def _run_deferred(self) -> None:
        failed = self._compared  # then step 7 has just had its attempt, at start
        if not self._compared:
            self._run_step5()
        if self._compared:
            self._run_step7(failed)

    def _want_step7(self) -> None:
        """Run it again, after TX11. Never in the operator's thread: the store may hang."""
        with self._ledger.mutex:
            self._step7_wanted += 1
            if self._undecided_since is None:
                self._open_question()
            if self._deferred_running:
                return
            self._deferred_running = True
        threading.Thread(target=self._run_step7, args=(False,), name=f"spool-store-{self.stream}", daemon=True).start()

    def _run_step7(self, failed: bool) -> None:
        while not failed or self._step7_wait(STORE_RETRY_SECONDS):
            wanted = self._step7_wanted
            failed = not self._step7(STATE_SERVING)
            with self._ledger.mutex:
                if not failed and wanted == self._step7_wanted:  # else TX11 committed after this run read the file
                    self._deferred_running, self._undecided_since = False, None
                    return

    def _step7_wait(self, seconds: float) -> bool:
        with self._ledger.mutex:
            return not self._ledger.mutex.wait_for(self._nothing_to_decide, seconds)

    # ------------------------------------------------------------------ what
    def _step7(self, allow: str) -> bool:
        """One run under `stream_guard`, which pauses the forwarder and TX5. The writer lock is not held across the
        store call or the read. False: not decided, so nothing changed and it must run again."""
        with self.stream_guard:
            if not self._step7_allowed(allow):
                return True
            try:
                listed = self._ask_open_intents(allow)
            except BaseException as exc:  # noqa: BLE001 - whatever the adapter raises, the store did not answer
                self._store_failure = type(exc).__name__
                if isinstance(exc, MalformedList) and str(exc) not in self._undecided_sent:
                    self._undecided_sent.add(str(exc))  # at once: unlike an outage it may never end by itself
                    self._page("reconcile_list_unusable", f"{self.stream}: {exc}")
                return False
            if listed is None:
                return False
            try:
                self._settle_step7(missing_intents(listed, *self._read_step7()), allow)
                return True
            except SpoolNotServing:  # closed, failed or stopped meanwhile: the next start runs it
                return True
            except Exception as exc:  # noqa: BLE001 - as in step 5: at start a local-volume failure, later tried again
                self._store_failure = type(exc).__name__
                if allow != STATE_STARTING and not is_corrupt(exc) and not isinstance(exc, _Fail):
                    return False
                with self._writer_lock:
                    if self.state == allow:
                        self._start_failed("step7", exc)
                return True

    def _step7_allowed(self, allow: str) -> bool:
        return self.state == allow and self._conn is not None and self._compared \
            and MISMATCH not in self._ledger.stop_reasons

    def _ask_open_intents(self, allow: str) -> set[Intent] | None:
        """None: no answer in time. `preauth` never has intents (2), and the list is of the whole instance, so it is not
        asked: every entry would belong to `tenant`."""
        if self.stream != "tenant":
            return set()

        def ask() -> Any:
            return self._store.list_open_intents(self.instance_id, "write_through")

        answers = self._ask_at_start(ask) if allow == STATE_STARTING else [ask()]
        return self._checked_list(answers[0]) if answers else None

    def _checked_list(self, answer: Any) -> set[Intent]:
        if not isinstance(answer, (list, tuple)):
            raise MalformedList("not_a_list")
        tenants: dict[str, str] = {}
        for item in answer:
            if not isinstance(item, StoreOpenIntent):
                raise MalformedList("entry_type")
            if item.instance_id != self.instance_id or item.audit_class != "write_through":
                raise MalformedList("entry_of_another_instance_or_class")
            try:
                self._check_audit_id(item.audit_id)
                rows.check_tenant_id(item.tenant_id, allow_empty=False)
                self._reconcile_body(item.audit_id, item.tenant_id, "x")
            except BodyTooLarge:  # no intent of this spool has such an id, and TX11 could never account for it
                raise MalformedList("audit_id_too_long") from None
            except RecordRefused:
                raise MalformedList("audit_id_or_tenant_id") from None
            if tenants.setdefault(item.audit_id, item.tenant_id) != item.tenant_id:
                raise MalformedList("audit_id_under_two_tenants")
        return set(tenants.items())

    def _read_step7(self) -> tuple[set[Intent], set[Intent], set[Intent]]:
        """On a read connection of its own (1, 4.4), so no write waits for it. It is read-only, so closing it
        never checkpoints: the file may have failed meanwhile, and must then stay as it is (7.4)."""
        conn = sqlite3.connect("file:" + urllib.parse.quote(self.path) + "?mode=ro", uri=True, isolation_level=None)
        try:
            conn.text_factory = strict_text
            self._set_pragmas(conn)
            return read_local(conn, self._h0)
        finally:
            conn.close()

    def _settle_step7(self, missing: Mapping[str, str], allow: str) -> None:
        ended = None
        with self._writer_lock:
            if not self._step7_allowed(allow):
                raise SpoolNotServing(f"{self.stream} spool is {self.state}")
            with self._ledger.mutex:
                self._missing = dict(missing)
            if missing:
                self._call_hook("step7.before_marker")
                self._hold_stop(INTENTS_MISSING)
                self._call_hook("step7.after_marker")
            elif INTENTS_MISSING in self._ledger.stop_reasons:
                ended = self._release_stop(INTENTS_MISSING)
            with self._ledger.mutex:  # last: `may_forward` must never see the result before the stop
                self._reconciled = True
        if ended is not None:
            self._page(*ended)
        if missing:
            self._page("write_through_stopped",
                       f"{self.stream}: {INTENTS_MISSING}: {len(missing)}: {_page_ids(list(missing))}")

    # ------------------------------------------------------------------ TX11
    def reconcile_missing(self, audit_ids: Any, *, operator: PlatformOperator, reference: str) -> list[int]:
        """TX11 (4.8, A10): a platform operator accounts for intents on the missing list. Returns the `seq` of each
        `reconcile` record; step 7 then runs again in its own thread, and `stop_reasons()` shows whether it passed.

        Refused without a verified operator who has the spool-admin permission and a step-up sign-in. Every call,
        refused or not, goes to the platform security stream with its operator (6.8); if it cannot, it is refused.
        One transaction for the whole call (3): all its records are written, or none.

        The platform hears only of ids on the missing list, with the number of all others, and of an operator id and a
        reference of at most 4,096 encoded bytes each: the rest is the caller's own text, of any size, and perhaps of
        nobody verified. An operator id over that bound is refused, so no accepted call is told as `-malformed-`.
        """
        missing = self.missing_intents()
        given = audit_ids if isinstance(audit_ids, (list, tuple)) else ()
        known = tuple(dict.fromkeys(a for a in given if isinstance(a, str) and a in missing))
        operator_id = getattr(operator, "operator_id", None)
        told = {"operator": operator_id if rows.string_within(operator_id, BODY_MAX_BYTES) else MALFORMED_PLACEHOLDER,
                "audit_ids": known, "reference": (
                    reference if rows.string_within(reference, BODY_MAX_BYTES) else MALFORMED_PLACEHOLDER)}
        refusal = self._reconcile_refusal(audit_ids, operator, reference, missing)
        if refusal is not None:
            others = len(given) - len(known)
            self._tell_platform(told, "refused", f"{refusal}" + (f"; {others} other ids" if others else ""))
            raise refusal
        ids = tuple(audit_ids)
        if not self._tell_platform(told, "accepted", ""):
            raise SpoolError("the platform security stream did not take the call, so nothing is written")
        try:
            written = self._transaction("tx11", lambda conn: self._tx11(conn, ids, reference))
        except BaseException as exc:  # no count: after an I/O error on COMMIT it is not known (F7)
            self._tell_platform(told, "failed", type(exc).__name__)
            raise
        self._want_step7()
        self._tell_platform(told, "done", f"{len(written)} written")
        return written

    def _reconcile_refusal(self, audit_ids: Any, operator: Any, reference: Any,
                           missing: Mapping[str, str]) -> SpoolError | None:
        why = self._why_not_reconcile(audit_ids, operator, reference, missing)
        if why is not None:
            return RecordRefused(why)
        try:
            for audit_id in audit_ids:
                self._reconcile_body(audit_id, missing[audit_id], reference)
        except (BodyTooLarge, RecordRefused) as exc:
            return type(exc)("the operator's reference does not fit in the record")
        return None

    def _reconcile_body(self, audit_id: str, tenant_id: str, reference: str) -> None:
        """Raises unless the record of TX11 fits, with the widest `seq` and key id (1: refused, never cut)."""
        self._encode({"reason": MISSING_AT_RECONCILE, "operator_reference": reference, **self._spool_fields(
            RECOVERY_SEQ_BOUND, "k" * KEY_ID_MAX_BYTES, "reconcile", audit_id, tenant_id)})

    @staticmethod
    def _why_not_reconcile(audit_ids: Any, operator: Any, reference: Any, missing: Mapping[str, str]) -> str | None:
        if not isinstance(operator, PlatformOperator) or not isinstance(operator.operator_id, str) \
                or not operator.operator_id or not rows.string_within(operator.operator_id, BODY_MAX_BYTES):
            return "no verified platform operator"
        if operator.spool_admin is not True:
            return "the operator does not have the spool-admin permission"
        if operator.step_up is not True:
            return "the operator has no step-up sign-in"
        if not isinstance(reference, str) or not reference:
            return "the operator's reference is required"
        if not isinstance(audit_ids, (list, tuple)) or not audit_ids \
                or not all(isinstance(a, str) for a in audit_ids) or len(set(audit_ids)) != len(audit_ids):
            return "audit_ids must be a list of different ids"
        if any(a not in missing for a in audit_ids):
            return "not every audit_id is on the missing list"
        return None

    def _tx11(self, conn: sqlite3.Connection, audit_ids: Sequence[str], reference: str) -> list[int]:
        written = []
        for audit_id in audit_ids:
            tenant_id = self._missing.get(audit_id)  # changes only under the writer lock, held here
            if tenant_id is None:
                raise RecordRefused(f"audit_id {audit_id!r} is not on the missing list")
            self._audit_id_unused(conn, audit_id)
            self._admit(conn, "X", tenant_id, audit_id)
            written.append(self._append(conn, "reconcile", audit_id, tenant_id, "write_through",
                                        {"reason": MISSING_AT_RECONCILE, "operator_reference": reference}))
        self._ledger.on_commit(lambda: self._ledger.reconciled.update(audit_ids))
        return written

    def _audit_id_unused(self, conn: sqlite3.Connection, audit_id: str) -> None:
        """`rows.audit_id_unused`, and no `reconcile` record: no index covers those, so their ids are kept in memory. An
        intent or outcome under such an id would fail step 4 at the next start, or count twice."""
        if audit_id in self._ledger.reconciled:
            raise RecordRefused(f"audit_id {audit_id!r} is already in this file")
        rows.audit_id_unused(conn, audit_id)

    def _tell_platform(self, told: Mapping[str, Any], result: str, detail: str) -> bool:
        """6.8. False: the platform security stream did not take it; that pages and is never raised."""
        try:
            if self._platform_stream is None:
                raise SpoolStartRefused("no platform stream")
            self._platform_stream("reconcile_missing", dict(
                told, result=result, detail=detail, instance_id=self.instance_id, stream=self.stream,
                ts=self._clock()))
            return True
        except Exception as exc:  # noqa: BLE001 - whatever the sink raises
            self._page("platform_event_lost", f"{self.stream}: reconcile_missing {result}: {type(exc).__name__}")
            return False


def _page_ids(ids: Sequence[str]) -> str:
    """Quoted, because it is the store's text, and bounded: a page that the pager refuses would be the one for the stop.
    `missing_intents()` has the whole list."""
    shown = [repr(a[:MISSING_PAGE_ID_CHARS]) + ("..." if len(a) > MISSING_PAGE_ID_CHARS else "")
             for a in ids[:MISSING_PAGE_IDS]]
    return ", ".join(shown) + (f" and {len(ids) - len(shown)} more" if len(ids) > len(shown) else "")
