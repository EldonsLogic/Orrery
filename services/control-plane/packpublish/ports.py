"""Ports of the pack publishing workflow. Real implementations (the reviewed trusted_signers.json, WebAuthn
verification, the SEC-008 AuditStore, the versioned pack store and the tenant registry) come later; `fakes.py`
holds in-memory stand-ins for tests."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional, Protocol

if TYPE_CHECKING:
    from .workflow import Draft


class TrustedSigners(Protocol):
    def accountant_name(self, market: str, signer_id: str) -> Optional[str]:
        """Name when the signer is on the market's accountant roster (Q-653), else None."""

    def founder_login(self, signer_id: str) -> Optional[str]:
        """GitHub login when the signer is a founder, else None."""


class SignerVerifier(Protocol):
    def verify(self, signer_id: str, statement_digest: str, signature: Optional[dict], key_env: str) -> bool:
        """True only when `signature` is the signer's own assertion over the statement digest. In production a
        missing signature is False (Q-652)."""


class AuditStore(Protocol):
    def write(self, audit_id: str, entry: dict) -> None:
        """Append one record. Raise on any failure: the caller then refuses the change (Q-656). A second write of the same
        audit id is a retry of the same entry when only `at` differs: it adds no second record. With any other difference:
        raise, and keep the first record. An entry `country_pack.sign_off` alone does not prove that its signer counts:
        `PackStore.draft_binding` says who does."""


class PackStore(Protocol):
    def latest_index(self, country: str) -> Optional[bytes]: ...
    def get_request(self, request_id: str) -> Optional[tuple]:
        """(fingerprint, result) of an earlier request id, or None."""
    def draft_binding(self, statement_digest: str) -> Optional[dict]:
        """What the first sign-off of this draft fixed, and whose sign-off counts: {"binding": {contentDigest, reviewRef,
        evidenceRefs}, "signers": [signer id, ...]}. None only when nothing is fixed. Raise when that is not certain. The
        workflow also keeps the references of the whole version here, under a digest of country, pack and version: the
        binding is then {reviewRef, evidenceRefs} and has no signers."""
    def bind_draft(self, statement_digest: str, binding: dict) -> dict:
        """Atomic, one transaction per statement digest. No binding yet: store this one, without a signer. Any binding
        there: change nothing. Always return what is stored now, as `draft_binding` does. A binding is written once: it
        is never changed, replaced or deleted, also not after a withdrawal."""
    def count_signer(self, statement_digest: str, binding: dict, signer_id: str) -> Optional[dict]:
        """Atomic, in the same transaction scope. Add the signer once when the stored binding is this one, else change
        nothing. Return what is stored now. The workflow calls it only after the audit entry `country_pack.sign_off` of
        this signer is written: a signer in the store without that entry must not exist. It counts the person once per
        draft, not each sign-off."""
    def get_record(self, publish_id: str) -> Optional[dict]:
        """The stored publish record, or None. Read only. Whoever sees a publish id in the index finds its record. The
        desk's list asks once per published draft; the real store (CMP-054) may want to answer many at once."""
    def commit_publish(self, country: str, expected_seq: int, record: dict, index_bytes: bytes,
                       request_id: str, fingerprint: str, result: dict) -> None:
        """Atomic: raise if the stored index is not at `expected_seq`; else store record and index and the request."""
    def commit_change(self, country: str, expected_seq: int, change_record: dict, index_bytes: bytes,
                      request_id: str, fingerprint: str, result: dict) -> None:
        """Atomic: raise if the stored index is not at `expected_seq`; else store the change record, the index
        and the request."""


@dataclass(frozen=True)
class Signed:
    """One stored sign-off. Only `record` goes into the publish record; the other two decide whether it still counts."""
    record: dict  # exactly what `PackPublisher.sign_off` returned
    shown: str  # digest of everything the signer was shown (`stepup.shown_digest`)
    session_version: int  # the signer's; ending that person's sessions moves it


@dataclass(frozen=True)
class DraftRow:
    draft_id: str
    seq: int  # 1 for a new draft, plus 1 on every write
    draft: Draft
    notes: tuple  # ((evidence id, the line a person reads), ...) sorted by id
    sign_offs: tuple  # of Signed


class DraftConflict(Exception):
    """A `DraftStore` compare-and-set lost: nothing was written. Any other exception from `put` means the outcome is
    unknown."""


class DraftStore(Protocol):
    """Drafts waiting for their sign-offs (ADR-0150). A published draft stays; its row is not written again. The desk
    asks the index before it saves, but a publish can commit in between: the real store (CMP-054) refuses a `put` over a
    row whose version and content the index holds, in the same transaction, with `DraftConflict`. The same for a new
    draft whose version and content another row already has: the desk looks first, but two saves can cross."""

    def get(self, draft_id: str) -> Optional[DraftRow]: ...
    def all(self) -> list: ...
    def put(self, expected_seq: int, row: DraftRow) -> None:
        """Atomic compare-and-set on the whole row: write only when the stored `seq` (0 for none) is `expected_seq`,
        else raise `DraftConflict`."""


class StepUp(Protocol):
    method: str  # what the record's `mfa.method` says: totp or webauthn

    def spend(self, claims, ticket: str, binding: tuple) -> dict:
        """Spend the single-use `ticket` for exactly this session and `binding` (action, target, digest) and return
        {assertionRef, method, authTime} for the record. Raise when it does not pay for that."""
