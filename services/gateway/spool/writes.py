"""PLT-028 slice 2a: TX7 key rotation (docs/specs/gateway-audit-spool.md revision 2.3, TX7 and 4.5).

No 5.1 admission yet (K is slice 2b), as for TX1 in slice 1; nothing here is wired into the edge gateway.
TX7 runs through `SpoolFile._transaction` (writer lock, epoch check, explicit `ROLLBACK`).
"""
from __future__ import annotations

import sqlite3
from typing import Any, Mapping

from .constants import KEY_ROTATION_NEW_KEY_FIELD, RECORD_UNITS
from .crypto import KeyUnavailable, chain_next, key_id_ok
from .errors import RecordRefused, SpoolError, SpoolNotServing


class SliceTwoWrites:
    """Mixed into `SpoolFile`; `_append` is shared with the later slice 2 transactions (TX3, TX4, TX12)."""

    def rotate_key(self, new_key_id: str) -> int:
        """TX7 (4.5): a `key_rotation` record under the old key naming the new one, then `active_key_id = new`.

        Refused with nothing written, the file still serving, if the new key id is invalid, is already active or
        does not load. Rows under the old key keep verifying: the ring keeps every key it has loaded.
        """
        if not key_id_ok(new_key_id):
            raise RecordRefused("the new key id is empty, not text or too long")

        def tx7(conn: sqlite3.Connection) -> int:
            if new_key_id == self._head(conn)[2]:
                raise RecordRefused("the new key is already active")
            self._ring.derived(new_key_id)  # KeyUnavailable: SpoolError, nothing written
            seq = self._append(conn, "key_rotation", None, "", "band", {KEY_ROTATION_NEW_KEY_FIELD: new_key_id})
            conn.execute("UPDATE checkpoint SET active_key_id = ? WHERE one = 1", (new_key_id,))
            return seq

        return self._transaction("tx7", tx7)

    def active_key_id(self) -> str:
        with self._writer_lock:
            if self._conn is None:
                raise SpoolNotServing(self.state)
            return self._conn.execute("SELECT active_key_id FROM checkpoint WHERE one = 1").fetchone()[0]

    # ------------------------------------------------------------------ helpers
    def _append(self, conn: sqlite3.Connection, phase: str, audit_id: str | None, tenant_id: str, audit_class: str,
                fields: Mapping[str, Any]) -> int:
        """Append one record at `head_seq + 1`, chained under `active_key_id`; usage +1 for its class."""
        head_seq, head_chain, key_id = self._head(conn)
        seq = head_seq + 1
        body = self._encode(dict(fields, **self._spool_fields(seq, key_id, phase, audit_id, tenant_id, audit_class)))
        chain = chain_next(self._ring.derived(key_id)[0], head_chain, body)
        self._insert_record(conn, seq, phase, audit_id, tenant_id, key_id, chain, body, audit_class)
        self._set_head(conn, seq, chain)
        self._usage_add(conn, tenant_id, audit_class, RECORD_UNITS)
        return seq


def rotate_keys(tenant: Any, preauth: Any, new_key_id: str) -> None:
    """4.5: TX7 on `tenant`, then on `preauth`; both must serve and load the new key before either is written.

    A TX7 failure on either file rolls that file back and pages (4.5: alert, retry); after a partial rotation each
    file chains under its own key. A retry skips a file already on the new key.
    """
    if (tenant.stream, preauth.stream) != ("tenant", "preauth"):
        raise RecordRefused("rotate_keys takes the tenant file, then the preauth file")
    if not key_id_ok(new_key_id):
        raise RecordRefused("the new key id is empty, not text or too long")
    for spool in (tenant, preauth):
        if not spool.ready:
            raise SpoolNotServing(f"{spool.stream} spool is {spool.state}")
        try:
            spool._ring.derived(new_key_id)
        except KeyUnavailable as exc:
            raise SpoolError(f"new key does not load for {spool.stream}") from exc
    for spool in (tenant, preauth):
        if spool.active_key_id() == new_key_id:
            continue
        try:
            spool.rotate_key(new_key_id)
        except Exception as exc:
            rotated = [s.stream for s in (tenant, preauth) if s.ready and s.active_key_id() == new_key_id]
            spool._page("key_rotation_failed", f"{spool.stream} kept its key; on {new_key_id}: {rotated}: {exc!r}")
            raise
