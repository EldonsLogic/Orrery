"""Suppression list: effective state and lift validation (DSC-026, contract section 7).

Entries are append-only: a lift is a new entry with ``state: lifted`` that supersedes an active one.
An active entry stops suppressing only while a lift of it passes every rule below, checked again on
each read, so a lift that reached the store without ``record_lift`` is not honoured (fail closed).
A complaint or unsubscribe is cleared only by the contact's own new opt-in (Eldon, 2026-12-10).
"""

from datetime import datetime, timezone

LIFT_BASIS = {"hard_bounce": "address_reverified", "soft_bounce_repeated": "address_reverified",
              "complaint": "contact_opt_in", "unsubscribe": "contact_opt_in", "manual": "tenant_user"}
REQUIRED_LIFT = ("kind", "suppressionId", "providerSync", "liftedBy")
SAME_AS_SUPERSEDED = ("reason", "scope", "addressHash", "addressHashKeyId", "contactRef")


class LiftRefused(Exception):
    pass


def when(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _consent_ok(store, tenant, active, lift):
    """The contact's own opt-in, captured after the suppression, with no later revoke (contract 7)."""
    contact_ref = active.get("contactRef")
    if not contact_ref or lift.get("liftedBy") != contact_ref:
        return False
    contact = store.get("contacts", (tenant, contact_ref))
    rows = [c for c in store.rows("consents") if c.get("tenantId") == tenant and c.get("contactRef") == contact_ref]
    grant = next((c for c in rows if c.get("id") == lift.get("liftConsentRef")), None)
    if contact is None or grant is None:
        return False
    if (grant.get("status"), grant.get("channel"), grant.get("purpose"), grant.get("country"),
            grant.get("capturedBy")) != ("granted", "email", "marketing", contact.get("country"), "contact"):
        return False
    if when(grant["capturedAt"]) <= when(active["createdAt"]):
        return False
    granted_at = when(grant["recordedAt"])
    return not any(c.get("status") == "revoked" and (c.get("channel"), c.get("purpose"), c.get("country"))
                   == ("email", "marketing", grant["country"]) and when(c["recordedAt"]) >= granted_at
                   for c in rows)


def lift_valid(store, tenant, active, lift):
    """Whether ``lift`` validly lifts ``active``. Any missing or odd field is False (fail closed)."""
    try:
        if (lift.get("tenantId") != tenant or active.get("tenantId") != tenant or lift.get("state") != "lifted"
                or active.get("state") != "active" or lift.get("supersedes") != active.get("suppressionId")):
            return False
        if any(lift.get(k) != active.get(k) for k in SAME_AS_SUPERSEDED):
            return False
        if lift.get("kind") != "suppression_entry" or not all(isinstance(lift.get(k), str) for k in REQUIRED_LIFT):
            return False  # the same fields record_lift requires, also for a row that skipped it (review L6)
        basis = LIFT_BASIS.get(active["reason"])
        if basis is None or lift.get("liftBasis") != basis:
            return False
        lifter = lift.get("liftedBy") or ""
        if basis == "contact_opt_in":
            return lifter.startswith("ct_") and _consent_ok(store, tenant, active, lift)
        user = store.get("users", (tenant, lifter))
        return lifter.startswith("usr_") and user is not None and user.get("human") is True \
            and "liftConsentRef" not in lift
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def active_matches(store, tenant, hashes, purpose):
    """Active entries for any (keyId, hash) in ``hashes`` covering ``purpose`` and not validly lifted."""
    rows = [e for e in store.rows("suppressions") if e.get("tenantId") == tenant]
    lifts = [e for e in rows if e.get("state") == "lifted"]
    return [e for e in rows
            if e.get("state") == "active" and (e.get("addressHashKeyId"), e.get("addressHash")) in hashes
            and e.get("scope") in ("all", purpose)
            and not any(lift_valid(store, tenant, e, lift) for lift in lifts if lift.get("supersedes") == e.get("suppressionId"))]


def record_lift(store, tenant, lift, actor, now):
    """Append ``lift`` if it validly lifts the active entry it supersedes; otherwise raise LiftRefused.

    ``actor`` is the verified caller (tenant user or contact) from the session, never the payload: the
    lift must name it as ``liftedBy`` (review M4). ``createdAt`` is stamped here from ``now`` (review L6).
    """
    try:
        if lift.get("liftedBy") != actor or not isinstance(actor, str):
            raise LiftRefused("lifter is not the caller")
        if lift.get("kind") != "suppression_entry" or not all(isinstance(lift.get(k), str) for k in REQUIRED_LIFT):
            raise LiftRefused("missing field")
        if any(e.get("tenantId") == tenant and e.get("suppressionId") == lift["suppressionId"]
               for e in store.rows("suppressions")):
            raise LiftRefused("suppressionId already used")
        lift = dict(lift, createdAt=now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        active = next((e for e in store.rows("suppressions") if e.get("tenantId") == tenant
                       and e.get("suppressionId") == lift.get("supersedes") and e.get("state") == "active"), None)
        if active is None or not lift_valid(store, tenant, active, lift):
            raise LiftRefused("lift refused")
        allowed = ("kind", "tenantId", "suppressionId", "addressHash", "addressHashKeyId", "contactRef", "reason",
                   "scope", "state", "createdAt", "supersedes", "liftBasis", "liftConsentRef", "liftedBy",
                   "providerSync")
        if set(lift) - set(allowed):
            raise LiftRefused("unknown keys")
        store.append("suppressions", dict(lift))
    except LiftRefused:
        raise
    except Exception:
        raise LiftRefused("lift refused") from None
