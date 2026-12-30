"""PLT-028 slice 2b-6c: TX5, `apply_ack` (gateway-audit-spool.md 2.3: sections 3, 4.1, 4.2, 6.1, 6.3 and 7.1 DP5).

PLT-032 calls it after the store has confirmed the rows through `through_seq`. It deletes them whatever their receipt,
moves the anchor `(pruned_through, pruned_chain)` and lowers `usage`, in one transaction under `stream_guard`. Open
rows are never touched (4.2). Nothing calls it yet.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import sqlite3
from typing import Any

from . import rows as spool_rows
from .constants import READ_BATCH_RECORDS, RECEIPT_COMMITTED, RECEIPT_STATUSES, RECORD_UNITS
from .errors import RecordRefused, SpoolNotServing
from .recovery import _Fail


@dataclass(frozen=True)
class AckReceipt:
    """One receipt of an acknowledgement (6.3): the row and what the store did with it. Provisional (D1): SEC-008 owns
    the shape."""

    seq: int
    status: str


def _count(value: Any) -> bool:
    """A whole number that SQLite INTEGER holds (Eldon's item 9, review L2: 2**70 ended in a raw `OverflowError`)."""
    return type(value) is int and 0 <= value < 2**63


class Pruning:
    """Mixed into `SpoolFile`."""

    def apply_ack(self, stream: str, through_seq: int, wm_seq: int, receipt_version: int,
                  receipts: Any) -> int:
        """TX5 (6.3): delete the rows `(pruned_through, through_seq]`; returns how many. Refused with nothing written
        unless: `through_seq <= wm_seq`; `receipt_version >= prune_receipt_version`; every `seq` in the range exists;
        every `write_through` row in it, and every `security` row that carries `status` (a write's own outcome, Q-910
        (a); never a TX12 record), has exactly one receipt. Another row needs a receipt only if it is `rejected`
        or in `conflict`; without one it counts as `committed`. Receipts at or below `pruned_through` are ignored, so a
        replay after a lost reply writes nothing and returns 0. `rejected` and `conflict` rows are deleted like the
        others, add to `receipt_rejected_total` and page once per call. The page goes out inside the transaction,
        before COMMIT (Eldon's change 3 on #920): a kill after COMMIT can then not delete such a row before its page is
        handed to the pager (whether the pager delivers it is the pager's part), and a page for a call that rolls back
        comes again when the call is repeated, which is harmless.

        Refused also (6.3, Eldon's changes 1 and 2 on #920): a `wm_seq` above the last row of this file (4.7: a store
        ahead of the file is a mismatch), and more than `READ_BATCH_RECORDS` rows in one call; the caller prunes a
        longer range in steps, each with only the receipts at or below its own `through_seq`.

        Also refused, on the refusing side where 6.3 says nothing (the result lists each as a question): unless
        `may_forward` holds (4.4: nothing is acknowledged or pruned before steps 5 and 7, nor after a mismatch);
        `stream` naming another file; `wm_seq` below `pruned_through` (4.7: impossible by the prune rule); a receipt
        above `through_seq`, of an unknown status, or two for one row; `receipts` not a list or tuple of `AckReceipt`.
        A row missing inside the range, below the head, is damage: the file fails closed, as a read does (6.4).

        It takes `stream_guard` itself (6.1), so never call it with that held.
        """
        if stream != self.stream:
            raise RecordRefused(f"apply_ack for {stream!r} on the {self.stream} file")
        if not all(_count(v) for v in (through_seq, wm_seq, receipt_version)):
            raise RecordRefused("through_seq, wm_seq and receipt_version must be integers from 0 to 2**63 - 1")
        if through_seq > wm_seq:
            raise RecordRefused("through_seq is above the store's watermark")
        if not isinstance(receipts, (list, tuple)) or not all(
                isinstance(r, AckReceipt) and type(r.seq) is int and r.seq >= 1 and r.status in RECEIPT_STATUSES
                for r in receipts):
            raise RecordRefused("receipts must be a list of AckReceipt, each with a seq of 1 or more and a known "
                                "status")
        given = tuple(receipts)
        result: list[int] = []

        def tx5(conn: sqlite3.Connection) -> int:
            if not self.may_forward:  # under the writer lock: a flag changes only under it and the mutex (5.2)
                raise SpoolNotServing(f"{self.stream}: nothing may be acknowledged or pruned now")
            pruned, receipt_floor, head = conn.execute(
                "SELECT pruned_through, prune_receipt_version, head_seq FROM checkpoint WHERE one = 1").fetchone()
            if receipt_version < receipt_floor:
                raise RecordRefused("receipt_version is below the version of the last prune")
            if wm_seq < pruned:
                raise RecordRefused("the store's watermark is below what this file has pruned")
            if wm_seq > head:  # read in this transaction, under the writer lock: no row can be appended in between
                raise RecordRefused("the store's watermark is above the last row of this file")
            live = [r for r in given if r.seq > pruned]
            if any(r.seq > through_seq for r in live):
                raise RecordRefused("a receipt names a row above through_seq")
            by_seq = {r.seq: r.status for r in live}
            if len(by_seq) != len(live):
                raise RecordRefused("two receipts name one row")
            if through_seq <= pruned:
                return 0  # a replay after a lost reply (R3-3, local half)
            if through_seq - pruned > READ_BATCH_RECORDS:  # one call stays small: the -wal grows with each row deleted
                raise RecordRefused(f"more than {READ_BATCH_RECORDS} rows in one call; prune in steps")
            if through_seq > head:  # defensive: through_seq <= wm_seq <= head is already checked
                raise RecordRefused("through_seq names a row that does not exist")
            rows = conn.execute(f"SELECT seq, tenant_id, audit_class, chain, {spool_rows.CLOSES_WRITE_SQL} "
                                "FROM records WHERE seq > ? AND seq <= ? ORDER BY seq",
                                (*spool_rows.CLOSES_WRITE_ARGS, pruned, through_seq)).fetchall()
            if [row[0] for row in rows] != list(range(pruned + 1, through_seq + 1)):
                raise _Fail("seq_not_contiguous_with_checkpoint")  # as in step 4
            unreceipted = [seq for seq, _, audit_class, _, closes in rows  # Q-910 (a): a closing `security` row too
                           if (audit_class == "write_through" or closes) and seq not in by_seq]
            if unreceipted:
                raise RecordRefused(f"{len(unreceipted)} rows of a write (write_through, or a write's security "
                                    f"outcome) have no receipt, the first {unreceipted[0]}")
            result.extend(sorted(seq for seq, status in by_seq.items() if status != RECEIPT_COMMITTED))
            freed = Counter((tenant_id, "write_through" if closes else audit_class)  # the class its unit is in
                            for _, tenant_id, audit_class, _, closes in rows)
            conn.execute("DELETE FROM records WHERE seq > ? AND seq <= ?", (pruned, through_seq))
            conn.execute("UPDATE checkpoint SET pruned_through = ?, pruned_chain = ?, prune_receipt_version = ? "
                         "WHERE one = 1", (through_seq, rows[-1][3], receipt_version))
            for (tenant_id, audit_class), n in freed.items():
                self._usage_add(conn, tenant_id, audit_class, -n * RECORD_UNITS)

            def settle() -> None:  # 5.2 step 1: a lowering is applied after COMMIT
                for (tenant_id, audit_class), n in freed.items():
                    self._ledger.add_units(tenant_id, audit_class, -n * RECORD_UNITS)
                self.receipt_rejected_total += len(result)

            self._ledger.on_commit(settle)
            if result:  # before COMMIT (change 3); seq numbers only: never a body, a tenant or an audit id
                # `_page` never raises an Exception, so a failing pager cannot roll the deletion back; the pager must
                # only queue the page (README 18), because it runs under the writer lock.
                self._page("receipt_rejected", f"{self.stream}: {len(result)} rejected or in conflict, seq "
                           f"{result[0]}" + (f" to {result[-1]}" if len(result) > 1 else ""))
            return len(rows)

        with self.stream_guard:
            return self._transaction("tx5", tx5)
