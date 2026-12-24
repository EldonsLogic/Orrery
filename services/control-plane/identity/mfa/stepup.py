"""Single-use, action-bound step-up (SEC-026, ADR-0047 F2, Q-155, Q-443, Q-483).

A fresh second-factor check mints a grant bound to the caller's realm, subject,
tenant and session id and to one action, one target id and the SHA-256 digest
of the payload being approved. The caller hands the opaque ticket to the
approval path, which redeems it once: the store removes the grant in the same
atomic step that returns it, so a second redeem, a redeem for another action,
target, payload or session, and a redeem after `step_up_grant_ttl` all fail with
the same IDN-065, and a mismatched redeem burns the grant. A dead session is
refused before the ticket is looked at, with the usual session codes, and a
ticket that is not 64 lowercase hex characters is IDN-065 before the store is asked. Only the ticket's
SHA-256 is stored; the ticket itself is shown once to the caller."""

import hashlib
import string
from dataclasses import dataclass
from typing import Optional

MAX_BINDING = 256
_HEX = frozenset(string.hexdigits.lower())


@dataclass(frozen=True)
class StepUpGrant:
    realm: str
    subject_id: str
    tenant_id: Optional[str]
    session_id: str
    action: str
    target: str
    digest: str
    expires_at: int


def _text_ok(v) -> bool:
    return (isinstance(v, str) and 0 < len(v) <= MAX_BINDING and v == v.strip()
            and v.isprintable())


def binding_ok(action, target, digest) -> bool:
    """Action and target are exact ids; the digest is lowercase hex SHA-256."""
    return (_text_ok(action) and _text_ok(target) and isinstance(digest, str)
            and len(digest) == 64 and set(digest) <= _HEX)


def ticket_ok(ticket) -> bool:
    """The only shape `step_up_for` mints: 64 lowercase hex characters (32 random bytes)."""
    return type(ticket) is str and len(ticket) == 64 and set(ticket) <= _HEX


def ticket_hash(ticket: str) -> str:
    return hashlib.sha256(ticket.encode("utf-8")).hexdigest()


def ticket_ref(ticket) -> Optional[str]:
    """How the logs name a ticket: the first 16 hex characters of the SHA-256 that is stored
    for it. None for anything not shaped like a ticket, so a secret typed into the wrong field
    is never hashed into a log."""
    return ticket_hash(ticket)[:16] if ticket_ok(ticket) else None
