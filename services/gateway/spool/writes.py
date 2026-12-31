"""PLT-028 slice 2a: TX3, TX4, TX7 and TX12 (docs/specs/gateway-audit-spool.md revision 2.3, section 3 and 4.5).

Admission T, G, K and S (5.1, 5.3) runs first in TX3, TX4, TX7 and TX12. Nothing here
is wired into the edge gateway (README.md lists the conditions). Each transaction runs
through `SpoolFile._transaction` (writer lock, epoch check, explicit `ROLLBACK`).
"""
from __future__ import annotations

import sqlite3
from typing import Any, Callable, Mapping

from . import rows
from .constants import (
    AGGREGATE_COUNTS_FIELD, AGGREGATE_WINDOW_FIELDS, KEY_ROTATION_NEW_KEY_FIELD, READ_OUTCOME_FIELD, RECORD_UNITS,
    SECURITY_REFUSALS, STATE_SERVING, UNKNOWN_AFTER_RESTART,
)
from .crypto import KeyUnavailable, chain_next, key_id_ok
from .errors import RecordRefused, SpoolError, SpoolNotServing, short_error


class SliceTwoWrites:
    """Mixed into `SpoolFile`."""

    def write_read_outcome(self, audit_id: str, tenant_id: str, fields: Mapping[str, Any],
                           outcome: Mapping[str, Any]) -> int:
        """TX3: a read on a `write_through` route bound to a read-only upstream client (3, N6). Returns its `seq`.

        The caller takes the 5.4 place with `begin_read` at request start. Without it the place is taken only here, so
        the cap then bounds the commits but not the handlers.
        """
        if self.stream != "tenant":
            raise RecordRefused("preauth has no write_through rows")
        self._check_ids(audit_id, tenant_id)
        if not self._held_by_read(audit_id, tenant_id):  # a fast refusal only: tx3 decides under the writer lock
            self._check_issued(audit_id)
        begun: bool | None = None  # None: tx3 has not decided

        def tx3(conn: sqlite3.Connection) -> int:
            nonlocal begun
            begun = self._take_read_or_spend(audit_id, tenant_id)  # after any rollback's undo (fix round 1, H2)
            self._admit(conn, "T", tenant_id, audit_id)
            self._audit_id_unused(conn, audit_id)
            self._ledger.on_commit(lambda: self._ledger.free_place(audit_id, tenant_id))  # its place, held or own
            return self._append(conn, "outcome", audit_id, tenant_id, "write_through", record)

        try:
            record = dict(rows.intent_fields(fields), **rows.outcome_fields(outcome), **{READ_OUTCOME_FIELD: True})
            if record.get("reason") == UNKNOWN_AFTER_RESTART:
                raise RecordRefused("unknown_after_restart is written by recovery only")
            return self._transaction("tx3", tx3)
        finally:  # written or 503 with no data: the read is over, so its 5.4 place is free
            if begun is not False:  # never a place that another request's read holds under this id
                self.end_read(audit_id, tenant_id)

    def write_aggregate(self, tenant_id: str, window_start: str, window_end: str, counts: Mapping[str, Any]) -> int:
        """TX4: one `aggregate` record (class `band`) for a tenant, or the platform with `tenant_id = ''`."""
        rows.check_tenant_id(tenant_id, allow_empty=True)  # #825 item 16: a tenant, or '' for the platform
        if not all(isinstance(w, str) and w for w in (window_start, window_end)):
            raise RecordRefused("the window start and end are required")
        return self._write_aggregate(tenant_id, window_start, window_end, counts, {}, lambda: None)

    def _write_aggregate(self, tenant_id: str, window_start: str, window_end: str, counts: Mapping[str, Any],
                         extra: Mapping[str, Any], settle: Callable[[], None]) -> int:
        record = dict(zip(AGGREGATE_WINDOW_FIELDS, (window_start, window_end)), **extra)
        record[AGGREGATE_COUNTS_FIELD] = rows.aggregate_counts(counts, tenant_id)

        def tx4(conn: sqlite3.Connection) -> int:
            self._admit(conn, "G", tenant_id)
            self._ledger.on_commit(settle)
            return self._append(conn, "aggregate", None, tenant_id, "band", record)

        return self._transaction("tx4", tx4)

    def write_security_refusal(self, audit_id: str, tenant_id: str, code: str, fields: Mapping[str, Any], *,
                               peer: str | None = None) -> int:
        """TX12: commit one `security` record before the refusal is sent (3, N5, A11). Returns its `seq`.

        `tenant`: the verified tenant. `preauth`: the host tenant if provisioned, else '' (section 2). The other tenant
        a token, payload or target names goes in `named_tenant_id`, in the body only.

        Admission S (5.1): both buckets and `R_s` before the writer lock, then `R_s` and the 5.3 guard under it. The
        source is the verified `(tenant_id, token_id)`, or in `preauth` the `peer` address. The gateway calls
        `record_security_refusal`, which sends the request's own refusal whatever is raised here. `counted` on the
        error says whether it is already in `refusal_counts()`. A token is not given back if the write then fails.

        An id that already has an intent is refused: a refusal found after TX1 goes to `record_outcome` with its code,
        which writes a `security` outcome (Q-910 (a), #825 L3).
        The id of a read that `begin_read` holds for this tenant is taken over, as path R does (fix round 1, H1; (P),
        Q-938): the commit ends that read and frees its place, and TX3 then refuses the id. `record_security_refusal`
        ends the read also when nothing is written.
        """
        if not isinstance(code, str) or code not in SECURITY_REFUSALS:
            raise RecordRefused(f"{code!r} is not in SECURITY_REFUSALS")
        self._check_ids(audit_id, tenant_id)
        if not self._held_by_read(audit_id, tenant_id):  # a fast refusal only: tx12 decides under the writer lock
            self._check_issued(audit_id)
        record = rows.security_fields(fields, verified=self.stream == "tenant")
        record["error_code"] = code

        self._fit_security_record(record, audit_id, tenant_id)
        source, committed = self._security_source(tenant_id, record, peer), []
        self._reserve_security(tenant_id, source)

        def tx12(conn: sqlite3.Connection) -> int:
            if self._take_read_or_spend(audit_id, tenant_id):  # fix round 1, H1: the refusal ends the held read
                self._ledger.on_commit(lambda: self._ledger.free_place(audit_id, tenant_id))
            self._admit(conn, "S", tenant_id, audit_id, source)
            self._ledger.on_commit(lambda: committed.append(True))
            self._audit_id_unused(conn, audit_id)
            return self._append(conn, "outcome", audit_id, tenant_id, "security", record)

        try:
            return self._transaction("tx12", tx12)
        except BaseException:
            if not committed:
                self._release_security(tenant_id)
            raise

    def rotate_key(self, new_key_id: str) -> int:
        """TX7 (4.5): a `key_rotation` record under the old key naming the new one, then `active_key_id = new`.

        Refused with nothing written, the file still serving, if the new key id is invalid, is already active, was
        used before in this file (4.5 "a new key_id"; #814 item 4), does not load, or is over admission K (retry, 4.5).
        The new key is loaded fresh from the provider, not the ring cache, before the writer lock is taken, so a slow
        secret store never holds up writes (#814 L6). Rows under the old key keep verifying: the ring
        drops only a key with no committed row.
        """
        if not key_id_ok(new_key_id):
            raise RecordRefused("the new key id is empty, not text or too long")
        try:
            pair = self._ring.fresh(new_key_id)
        except KeyUnavailable as exc:
            raise SpoolError(f"new key does not load: {exc}") from exc

        installed = False

        def tx7(conn: sqlite3.Connection) -> int:
            nonlocal installed
            self._admit(conn, "K", "")
            if new_key_id == self._head(conn)[2]:
                raise RecordRefused("the new key is already active")
            if self._key_used(conn, new_key_id):
                raise RecordRefused("the new key was used before in this file")
            self._ring.install(new_key_id, pair)  # safe: no row of this file is under new_key_id
            installed = True
            seq = self._append(conn, "key_rotation", None, "", "band", {KEY_ROTATION_NEW_KEY_FIELD: new_key_id})
            conn.execute("INSERT INTO used_keys (key_id) VALUES (?)", (new_key_id,))  # Q-925 (a)
            conn.execute("UPDATE checkpoint SET active_key_id = ? WHERE one = 1", (new_key_id,))
            self._ledger.on_commit(lambda: (setattr(self, "_source_key", pair[1]),
                                            setattr(self, "_active_key_id", new_key_id)))
            return seq

        try:
            return self._transaction("tx7", tx7)
        except BaseException:
            if installed:
                self._drop_uncommitted_key(new_key_id)
            raise

    def key_id_used(self, key_id: str) -> bool:
        """True if `key_id` is the active key, or was ever active in this file (`used_keys`, Q-925 (a))."""
        with self._writer_lock:
            if self._conn is None:
                raise SpoolNotServing(self.state)
            return self._head(self._conn)[2] == key_id or self._key_used(self._conn, key_id)

    @staticmethod
    def _key_used(conn: sqlite3.Connection, key_id: str) -> bool:
        """Q-925, option (a): `used_keys` holds every key id that was ever active in this file and is never pruned, so a
        key id stays refused after TX5 has deleted its last row, also after a restart. The rows are searched too: step 4
        refuses a file whose rows name a key that `used_keys` lacks, so they only back the table up."""
        return conn.execute(
            "SELECT 1 FROM used_keys WHERE key_id = ? UNION ALL SELECT 1 FROM records WHERE key_id = ? "
            "UNION ALL SELECT 1 FROM open_intents WHERE key_id = ? LIMIT 1", (key_id, key_id, key_id),
        ).fetchone() is not None

    def active_key_id(self) -> str:
        with self._writer_lock:
            if self._conn is None:
                raise SpoolNotServing(self.state)
            return self._conn.execute("SELECT active_key_id FROM checkpoint WHERE one = 1").fetchone()[0]

    # ------------------------------------------------------------------ helpers
    def _drop_uncommitted_key(self, key_id: str) -> None:
        """#814 Info I2: a TX7 that did not commit leaves no pair cached for its new key. A file on `key_id` (the
        error came after COMMIT) keeps it; a file not serving is never read again. Never raises over the TX7 error."""
        with self._writer_lock:
            try:
                if self.state == STATE_SERVING and self._conn is not None and self._conn.execute(
                        "SELECT active_key_id FROM checkpoint WHERE one = 1").fetchone()[0] != key_id \
                        and not self._key_used(self._conn, key_id):  # #825 L1: another rotation may have used it
                    self._ring.discard(key_id)
            except Exception:  # noqa: BLE001 - the TX7 error is the one raised
                pass

    @staticmethod
    def _check_audit_id(audit_id: Any) -> None:
        if not isinstance(audit_id, str) or not audit_id or not _utf8(audit_id):  # #825 L4: no raw SQL bind error
            raise RecordRefused("audit_id is required")

    def _check_ids(self, audit_id: Any, tenant_id: Any) -> None:
        self._check_audit_id(audit_id)
        # #825 item 20: a verified tenant id (preauth: the provisioned host tenant or ''); also guards TX1.
        rows.check_tenant_id(tenant_id, allow_empty=self.stream == "preauth")

    def _append(self, conn: sqlite3.Connection, phase: str, audit_id: str | None, tenant_id: str, audit_class: str,
                fields: Mapping[str, Any], *, ts: str | None = None) -> int:
        """Append one record at `head_seq + 1`, chained under `active_key_id`; usage +1 for its class."""
        head_seq, head_chain, key_id = self._head(conn)
        seq = head_seq + 1
        record = dict(fields, **self._spool_fields(seq, key_id, phase, audit_id, tenant_id, audit_class))
        if ts is not None:
            record["ts"] = ts  # a buffered record keeps the time of its request
        body = self._encode(record)
        chain = chain_next(self._ring.derived(key_id)[0], head_chain, body)
        self._insert_record(conn, seq, phase, audit_id, tenant_id, key_id, chain, body, audit_class)
        self._set_head(conn, seq, chain)
        self._usage_add(conn, tenant_id, audit_class, RECORD_UNITS)
        return seq


def _utf8(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:  # a lone surrogate
        return False
    return True


def rotate_keys(tenant: Any, preauth: Any, new_key_id: str) -> None:
    """4.5: TX7 on `tenant`, then on `preauth`; both must serve, load the new key fresh and never have used it before
    either is written. There is a single caller and no lock across the two files (#814 L6).

    A TX7 failure before COMMIT rolls that file back and it keeps its key; an I/O error on COMMIT or a ROLLBACK that
    does not take fails the file closed with its key state unknown. Either way the failing file pages
    `key_rotation_failed` (4.5: alert, retry) and the error is raised. After a partial rotation each file chains
    under its own key; a retry skips a file already on the new key.
    """
    if (tenant.stream, preauth.stream) != ("tenant", "preauth"):
        raise RecordRefused("rotate_keys takes the tenant file, then the preauth file")
    if not key_id_ok(new_key_id):
        raise RecordRefused("the new key id is empty, not text or too long")
    for spool in (tenant, preauth):
        if spool.state != STATE_SERVING:  # not `ready`: a missing key is ready, an unwritten stop marker is not
            raise SpoolNotServing(f"{spool.stream} spool is {spool.state}")
        try:
            spool._ring.fresh(new_key_id)
        except KeyUnavailable as exc:
            raise SpoolError(f"new key does not load for {spool.stream}") from exc
        if spool.active_key_id() != new_key_id and spool.key_id_used(new_key_id):
            raise RecordRefused(f"the new key was used before in the {spool.stream} file")
    for spool in (tenant, preauth):
        try:
            if spool.active_key_id() == new_key_id:
                continue
            spool.rotate_key(new_key_id)
        except Exception as exc:
            rotated = [s.stream for s in (tenant, preauth) if _on_key(s, new_key_id)]
            if spool.state != STATE_SERVING:
                state = "key state unknown"
            elif _on_key(spool, new_key_id):
                state = f"is on {new_key_id}"
            else:
                state = "kept its key"
            spool._page("key_rotation_failed",
                        f"{spool.stream} {state}; on {new_key_id}: {rotated}: {short_error(exc)}")
            raise


def _on_key(spool: Any, key_id: str) -> bool:
    """Never raises: a file whose key cannot be read counts as not on `key_id` (#814 item 6)."""
    try:
        return spool.state == STATE_SERVING and spool.active_key_id() == key_id
    except Exception:  # noqa: BLE001 - only builds the page text
        return False
