"""Ports of the pack publishing workflow. Real implementations (the reviewed trusted_signers.json, WebAuthn
verification, the SEC-008 AuditStore, the versioned pack store and the tenant registry) come later; `fakes.py`
holds in-memory stand-ins for tests."""
from __future__ import annotations

from typing import Optional, Protocol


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
        """Append one record. Raise on any failure: the caller then refuses the change (Q-656)."""


class PackStore(Protocol):
    def latest_index(self, country: str) -> Optional[bytes]: ...
    def get_request(self, request_id: str) -> Optional[tuple]:
        """(fingerprint, result) of an earlier request id, or None."""
    def draft_binding(self, statement_digest: str) -> Optional[dict]:
        """What the first sign-off of this draft fixed, and whose sign-off counts: {"binding": {contentDigest, reviewRef,
        evidenceRefs}, "signers": [signer id, ...]}. None only when nothing is fixed. Raise when that is not certain."""
    def bind_draft(self, statement_digest: str, binding: dict) -> dict:
        """Atomic, one transaction per statement digest. No binding yet: store this one, without a signer. Any binding
        there: change nothing. Always return what is stored now, as `draft_binding` does. A binding is written once: it
        is never changed, replaced or deleted, also not after a withdrawal."""
    def count_signer(self, statement_digest: str, binding: dict, signer_id: str) -> Optional[dict]:
        """Atomic, in the same transaction scope. Add the signer once when the stored binding is this one, else change
        nothing. Return what is stored now. The workflow calls it only after the audit entry `country_pack.sign_off` of
        this signer is written: a signer in the store without that entry must not exist."""
    def commit_publish(self, country: str, expected_seq: int, record: dict, index_bytes: bytes,
                       request_id: str, fingerprint: str, result: dict) -> None:
        """Atomic: raise if the stored index is not at `expected_seq`; else store record and index and the request."""
    def commit_change(self, country: str, expected_seq: int, change_record: dict, index_bytes: bytes,
                      request_id: str, fingerprint: str, result: dict) -> None:
        """Atomic: raise if the stored index is not at `expected_seq`; else store the change record, the index
        and the request."""
