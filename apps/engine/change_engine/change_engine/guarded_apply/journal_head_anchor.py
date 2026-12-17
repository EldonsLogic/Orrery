"""ERP-029 external head anchor for the reconciliation journal (design note section 7 item 6).

The anchor keeps the latest `(sequence, mac)` of `action_outcome_reconciliation` outside the
journal's database, so a truncated, extended, wiped, rewritten or restored-from-snapshot
journal is refused even by a fresh reconciler. The host injects the store the same way it
injects the journal key. No production store ships here: the real one binds to the platform
audit store checkpoint (SEC-008, Q-481), which is built and wired separately.

One anchor per journal database. The chain spans every tenant on that database, so every
reconciler on it must share the same store; under ADR-0041 (one database per tenant) that is
one tenant.

Write order: the reconciler advances the anchor as the last step before its journal COMMIT,
while it holds the database write lock. An error before that step leaves both unchanged. A
crash or failed COMMIT after it leaves the anchor ahead of the journal, and every later run
refuses with `journal_tampered` until a person re-anchors.

TODO(ERP-029, no plan row yet): the audited, manual re-anchor step for a blocked journal (and
for anchoring a journal written before this check existed). Nothing here resets an anchor.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class JournalHead:
    """The newest journal entry: its sequence and its MAC (lower-case hex SHA-256 HMAC)."""

    sequence: int
    mac: str


def valid_head(value: object) -> bool:
    return (type(value) is JournalHead and type(value.sequence) is int and value.sequence > 0
            and type(value.mac) is str and len(value.mac) == 64
            and all(c in "0123456789abcdef" for c in value.mac))


class JournalHeadAnchor(ABC):
    """Port for the external anchor store. Implementations must be durable and outside the journal's database."""

    @abstractmethod
    def read_head(self) -> JournalHead | None:
        """Return the anchored head, or None when nothing was ever anchored. Raise when unavailable."""

    @abstractmethod
    def advance_head(self, expected: JournalHead | None, new: JournalHead) -> bool:
        """Compare-and-set: store `new` only if the anchor still equals `expected`.

        Return True when stored, False when the anchor held something else. Raise when unavailable.
        """
