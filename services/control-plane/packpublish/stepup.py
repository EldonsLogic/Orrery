"""What a sign-off and a publish ticket is bound to, and identity's tickets as the desk's step-up (ADR-0149, SEC-026).

A person agrees to what the screen showed. The browser and the desk therefore each build the same JSON array from the
same fields, the browser from what it shows and the desk from its own row, and a ticket pays only for that digest:
the lowercase hex SHA-256 over the UTF-8 bytes of the compact array (separators `,` and `:`, raw UTF-8, absent is null).

- shown: `[draftId, country, packId, version, baseVersion, baseDigest, changeKind, reviewRef, statementDigest,
  [[evidence id, sha256, note], ...], [[file, path, op, before, after, class], ...]]`
- sign-off, action `packs.sign_off`: `["packs.sign_off/v1", shown, role]`
- publish, action `packs.publish`: `["packs.publish/v1", shown, [[role, signerId, signedAt], ...]]`, by role

The target is the draft id. `statementDigest` (ADR-0071 1.4) covers the content, the diff and the kind of change; it
does not cover the evidence, the follow-up review or the base, so those are named here. The example in
`tests/packpublish/pack_binding_vector.json` is checked by the web tests too."""
from __future__ import annotations

import hashlib
import json

from identity.mfa.stepup import ticket_hash, ticket_ok

from .canon import canonical
from .ports import DraftRow

SIGN_OFF, PUBLISH = "packs.sign_off", "packs.publish"


def shown_changes(draft) -> list:
    """The diff as text: each value as canonical JSON, None for a value that is not there."""
    return [{**c, "before": None if c["op"] == "added" else canonical(c["before"]).decode(),
             "after": None if c["op"] == "removed" else canonical(c["after"]).decode()} for c in draft.changes]


def _shown(row: DraftRow) -> list:
    d, notes = row.draft, dict(row.notes)
    return [row.draft_id, d.country, d.pack_id, d.version, d.base_version, d.base_digest, d.change_kind, d.review_ref,
            d.statement_digest, [[e["id"], e["sha256"], notes[e["id"]]] for e in d.evidence_refs],
            [[c[k] for k in ("file", "path", "op", "before", "after", "class")] for c in shown_changes(d)]]


def _hex(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def shown_digest(row: DraftRow) -> str:
    return _hex(["packs.shown/v1", _shown(row)])


def sign_off_binding(row: DraftRow, role: str) -> tuple:
    return SIGN_OFF, row.draft_id, _hex([f"{SIGN_OFF}/v1", _shown(row), role])


def publish_binding(row: DraftRow, sign_offs) -> tuple:
    who = sorted([s.record["role"], s.record["signerId"], s.record["signedAt"]] for s in sign_offs)
    return PUBLISH, row.draft_id, _hex([f"{PUBLISH}/v1", _shown(row), who])


def ticket_ref(ticket) -> str | None:
    """The hash identity stores for a ticket, as the reference in records and logs. None for anything not shaped like
    a ticket, so a secret typed into the wrong field is never hashed into a log."""
    return "stepup:" + ticket_hash(ticket) if ticket_ok(ticket) else None


class IdentityStepUp:
    """`MfaService` as the `StepUp` port. Identity has authenticator codes only, so the method is always `totp` and
    production, which needs `webauthn` (Q-652), signs nothing through it."""
    method = "totp"

    def __init__(self, mfa):
        self._mfa = mfa

    def spend(self, claims, ticket, binding) -> dict:
        from .workflow import _stamp
        # `redeem_step_up` does not say when the code was checked. It was checked at most one ticket lifetime ago, so
        # the record names that earliest moment: it can only call the check older than it was, never newer.
        earliest = self._mfa.idn.now() - self._mfa.cfg.step_up_grant_ttl
        if self._mfa.redeem_step_up(claims, ticket, *binding) is not None:
            raise ValueError("unexpected answer")
        return {"assertionRef": ticket_ref(ticket), "method": self.method, "authTime": _stamp(earliest)}
