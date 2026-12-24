"""What the step-up ticket of a restricted flag act is bound to (SEC-026, ADR-0047 F2).

Each function returns the `(action, target, digest)` that a client passes to
`MfaService.step_up_for(claims, code, action, target, digest)`. `FlagAdmin` computes the
same three from the call and its own store, never from the client, and redeems the ticket
for exactly those. The digest is the lowercase hex SHA-256 over the UTF-8 bytes of one
compact JSON array (separators `,` and `:`, raw UTF-8, an absent id is `null`, `value` is a
JSON boolean or integer, `epoch` and `expires_at` are integers):

- propose: `["flags.propose/v1", kind, flag_key, tenant_id, user_id, value, reason, epoch]`
- approve: `["flags.approve/v1", proposal_id, kind, flag_key, tenant_id, user_id, value,
  reason, proposer, expires_at]`
- one-person kill release (a standard flag): `["flags.kill.release/v1", flag_key, reason, epoch]`

`epoch` is the kill epoch the person was shown: any kill engaged or released after that
makes the ticket worthless, so a release meant for one incident cannot end the next.
Fixed examples are pinned in `tests/featureflags/test_flags_sec026_stepup.py`."""

import hashlib
import json
from typing import Optional

from identity.mfa.stepup import ticket_hash, ticket_ok

PROPOSE_ACTION = "flags.propose"
APPROVE_ACTION = "flags.approve"
RELEASE_ACTION = "flags.kill.release"


def _binding(action, target, *shown) -> tuple:
    raw = json.dumps([f"{action}/v1", *shown], ensure_ascii=False, separators=(",", ":"))
    return action, target, hashlib.sha256(raw.encode("utf-8")).hexdigest()


def propose_binding(kind, reason, epoch, *, key=None, tenant_id=None, user_id=None, value=True) -> tuple:
    """Target: `flag:<key>`, else `tenant:<id>` (tenant kill) or `platform`."""
    target = f"flag:{key}" if key else f"tenant:{tenant_id}" if tenant_id else "platform"
    return _binding(PROPOSE_ACTION, target, kind, key, tenant_id, user_id, value, reason, epoch)


def approve_binding(p) -> tuple:
    """Target: the proposal id. `p` is the stored `Proposal`, as shown to the approver."""
    return _binding(APPROVE_ACTION, p.proposal_id, p.proposal_id, p.kind, p.flag_key, p.tenant_id,
                    p.user_id, p.value, p.reason, p.proposer, p.expires_at)


def release_binding(key, reason, epoch) -> tuple:
    return _binding(RELEASE_ACTION, f"flag:{key}", key, reason, epoch)


def ticket_ref(ticket) -> Optional[str]:
    """How the logs name a ticket: the first 16 hex characters of the SHA-256 that identity
    stores for it. None for anything not shaped like a ticket, so a secret typed into the
    wrong field is never hashed into a log."""
    return ticket_hash(ticket)[:16] if ticket_ok(ticket) else None
