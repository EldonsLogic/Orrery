"""ERP-029 external head anchor for the reconciliation journal (design note section 7 item 6).

The anchor keeps the latest `(sequence, mac)` of `action_outcome_reconciliation` outside the
journal's database, so a truncated, extended, wiped, rewritten or restored-from-snapshot
journal is refused even by a fresh reconciler. The host injects the store the same way it
injects the journal key. No production store ships here: the real one binds to the platform
audit store checkpoint (SEC-008, Q-481), which is built and wired separately. Detection works
only once a real store is wired; the in-memory fake in the tests proves the check, not a store.

One anchor per journal database. The chain spans every tenant on that database, so every
reconciler on it must share the same store; under ADR-0041 (one database per tenant) that is
one tenant.

Two-phase write (fix round 1, PR #791). The anchor is one record, `AnchorState(committed,
pending)`, changed only by compare-and-set on the whole record:
- a run that appends sets `pending` to its new head as the last step before its journal COMMIT,
  while it holds the database write lock: `(c, None) -> (c, new)`;
- after a successful COMMIT it promotes: `(c, new) -> (new, None)`;
- the next run, under the database write lock, resolves a `pending` it finds: journal head equal
  to `pending` rolls forward `(c, p) -> (p, None)` (COMMIT happened, promote was lost); journal
  head equal to `committed` clears it `(c, p) -> (c, None)` (COMMIT never happened); anything
  else is `journal_tampered`.
So a failed or timed-out COMMIT, a crash between the two writes, or a store that saved but whose
reply was lost no longer blocks the journal. Only a journal that matches neither head does.

Residual, stated plainly: while `pending` is set (normally only between a run's anchor write and
its promote; longer when the promote fails), a journal cut back to `committed` is accepted as a
failed COMMIT, so that one run's entries can be dropped without detection.

Not covered: the anchor guards `action_outcome_reconciliation` only. ERP-023's admissions and
claims (`action_policy_audit` and its claim tables) sit in the same database with no anchor, and
row MACs would not detect a rollback either. Restoring an older database whose journal head still
equals the anchor is accepted, and admissions made after the snapshot are lost and can be admitted
again (design note section 7 item 6, open items).

Store requirements for the SEC-008 binding (the fake in the tests meets them):
- Bounded calls. Each call returns or raises within `MAX_STORE_CALL_SECONDS`, shorter than the
  database's 5-second busy wait (`action_outcome_reconciler.DB_BUSY_TIMEOUT_SECONDS`): the calls run
  while the database write lock is held, so a hung store would stall every admission on it. (The
  reconciler's COMMIT retries share that one 5-second wait, so they do not lengthen the lock.)
- Current reads: no stale replica or cache.
- One atomic compare-and-set on the whole record.
- Write credentials separate from the journal database's, so a database writer cannot move it.
- `read_anchor` returns `AnchorState(None, None)` only when nothing was ever anchored; an outage
  raises, it never reads as empty.
- A write that was stored but whose reply was lost (a timeout, a dropped connection) is safe: the
  run refuses as `anchor_unavailable`, and the next run resolves the `pending` by the rule above.

TODO(ERP-029, no plan row yet): the audited, manual re-anchor step for a journal that matches
neither head after real tampering, and for anchoring a journal written before this check existed.
Nothing here resets an anchor.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass

MAX_STORE_CALL_SECONDS = 2.0  # Must stay below the reconciler's database busy wait.


@dataclass(frozen=True)
class JournalHead:
    """The newest journal entry: its sequence and its MAC (lower-case hex SHA-256 HMAC)."""

    sequence: int
    mac: str


@dataclass(frozen=True)
class AnchorState:
    """The anchored head the journal must equal, and a head a run is committing (or None)."""

    committed: JournalHead | None
    pending: JournalHead | None = None


def valid_head(value: object) -> bool:
    return (type(value) is JournalHead and type(value.sequence) is int and value.sequence > 0
            and type(value.mac) is str and len(value.mac) == 64
            and all(c in "0123456789abcdef" for c in value.mac))


def valid_state(value: object) -> bool:
    """Well formed: each head valid or None, and a pending head only ahead of the committed one."""
    if type(value) is not AnchorState:
        return False
    committed, pending = value.committed, value.pending
    if committed is not None and not valid_head(committed):
        return False
    if pending is None:
        return True
    return valid_head(pending) and (committed is None or pending.sequence > committed.sequence)


class JournalHeadAnchor(ABC):
    """Port for the external anchor store. See the module docstring for what an implementation must meet."""

    @abstractmethod
    def read_anchor(self) -> AnchorState:
        """Return the current record; `AnchorState(None, None)` only when never written. Raise when unavailable."""

    @abstractmethod
    def compare_and_set(self, expected: AnchorState, new: AnchorState) -> bool:
        """Store `new` only if the record still equals `expected`, atomically.

        Return True when stored, False when the record held something else. Raise when unavailable.
        """
