"""Consent ledger (contract section 6; validator rules 4, 5, 12 to 19, 30, 31, 37).

Records are append-only and keyed by (tenant, contactRef, channel, country, purpose). Order is ``recordedAt``, set
here by platform code when a record is appended; ``capturedAt`` is evidence and never orders records. ``capturedBy``
is checked against the authenticated capture path the caller came through, never taken on trust.
"""
from datetime import timedelta

from .contract import (CHANNELS, COUNTRIES, FUTURE_MARKETING_CHANNELS, FUTURE_SKEW_SECONDS, PURPOSES, Refused, instant,
                       iso, require_schema, sha)

KEY = ("tenantId", "contactRef", "channel", "country", "purpose")
CONTACT_REVOKE = {"contact_keyword", "contact_request", "provider_block"}
KEYWORD_METHODS = ("chat_keyword", "sms_keyword")


def key_of(r):
    return tuple(r[k] for k in KEY)


def head_of(records):
    return max(records, key=lambda r: instant(r["recordedAt"])) if records else None


def standing_revoke(records):
    """The latest contact or provider revoke not yet lifted by the contact's own opt-in (rule 15)."""
    standing = None
    for r in sorted(records, key=lambda r: instant(r["recordedAt"])):
        if r["state"] == "revoked" and r["revokedBy"] in CONTACT_REVOKE:
            standing = r
        elif (r["state"] == "granted" and standing is not None and r["capturedBy"] == "contact"
              and (r.get("afterRevocation") or {}).get("consentId") == standing["consentId"]):
            standing = None
    return standing


def stop_time(revoke, first_receipts):
    """A STOP's compare time: its providerSentAt, or for an undated SMS STOP the first receipt of its source message,
    kept as long as the consent records (rules 16, 30, 37)."""
    if revoke["providerSentAt"] is not None:
        return instant(revoke["providerSentAt"])
    receipt = first_receipts(revoke["tenantId"], revoke["sourceMessageId"])
    if receipt is None:
        raise Refused("undated_stop_without_evidence")
    return instant(receipt)


def chain_refusal(history, new, first_receipts=lambda _t, _m: None):
    """Why ``new`` cannot be appended after ``history`` (all records of the tenant), or None (rules 13 to 16)."""
    same = [r for r in history if key_of(r) == key_of(new)]
    if not same:
        return None if new["supersedes"] is None else "supersedes a record that does not exist"
    head = head_of(same)
    if new["supersedes"] != head["consentId"]:
        return "supersedes is not the latest record"
    if instant(new["recordedAt"]) <= instant(head["recordedAt"]):
        return "recordedAt not after the latest record"
    if new["state"] == "revoked":
        if head["state"] == "revoked" and new["revokedBy"] == "tenant_user":
            return "a tenant revoke cannot supersede a revoke"
        if (new["revokedBy"] == "contact_keyword" and head["state"] == "granted" and head["capturedBy"] == "contact"
                and stop_time(new, first_receipts) < min(instant(head.get("providerSentAt") or head["recordedAt"]),
                                                         instant(head["recordedAt"]))):
            return "stop older than the grant"
        return None
    standing = standing_revoke(same)
    target = standing or (head if head["state"] == "revoked" else None)
    if target is not None:
        copied = {"consentId": target["consentId"], "revokedBy": target["revokedBy"], "revokedAt": target["revokedAt"]}
        if new.get("afterRevocation") != copied:
            return "afterRevocation is not the standing revoke" if standing else "afterRevocation is not the superseded revoke"
        if instant(new["capturedAt"]) <= instant(target["revokedAt"]):
            return "capturedAt not after the revoke"
        if new["evidenceHash"] == target["evidenceHash"]:
            return "evidence reused"
    elif new.get("afterRevocation") is not None:
        return "afterRevocation without a revoke"
    return None


def keyword_binding_refusal(grant, inbound, conv, matched):
    """A keyword grant is bound to its signed, dated opt-in message (rules 18, 19)."""
    if grant["state"] != "granted" or grant["method"] not in KEYWORD_METHODS:
        return None
    if inbound is None or inbound["messageId"] != grant.get("sourceMessageId"):
        return "no source message"
    if inbound["tenantId"] != grant["tenantId"] or inbound["channel"] != grant["channel"]:
        return "source message of another tenant or channel"
    if conv is None or conv["conversationId"] != inbound["conversationId"] or conv["contactRef"] != grant["contactRef"]:
        return "source message of another contact"
    if inbound["content"]["type"] != "text":
        return "source message is not a text message"   # a button reply never grants (0.2.0, ADR-0123)
    if "opt_in_keyword" not in inbound["content"]["flags"]:
        return "source message is not an opt-in keyword"
    if not inbound["webhook"]["signatureVerified"]:
        return "source message is not signed"
    if inbound["providerSentAt"] is None:
        return "source message is undated"
    if grant["providerSentAt"] != inbound["providerSentAt"] or grant["capturedAt"] != inbound["providerSentAt"]:
        return "grant time is not the signed event time"
    if matched is None or (grant["purpose"], grant["textVersion"]) != (matched[0], matched[1]):
        return "grant purpose or textVersion is not the matched keyword's"
    after = grant.get("afterRevocation")
    if after and instant(inbound["providerSentAt"]) <= instant(after["revokedAt"]):
        return "opt-in is not after the standing revoke"
    return None


def stop_keys(channel):
    """Keys one STOP or provider opt-out revokes (rule 17, Q-725): every purpose on its own channel and marketing on
    every other channel, current and future, in all four countries."""
    own = {(channel, c, p) for c in COUNTRIES for p in PURPOSES}
    others = [c for c in CHANNELS + FUTURE_MARKETING_CHANNELS if c != channel]
    return own | {(o, c, "marketing") for o in others for c in COUNTRIES}


class ConsentLedger:
    """Append-only consent records of every tenant, with the platform clock."""

    def __init__(self, clock, first_receipts, keyword_source=lambda _t, _m: None, emit=lambda *_a: None):
        """``keyword_source(tenant, messageId)`` returns the stored (inbound, conversation, matched keyword) or None;
        ``emit(event, tenant, data)`` receives the section 10 consent events (refs and hashes only)."""
        self.records = []
        self.audit = []
        self._clock = clock
        self._first_receipts = first_receipts
        self._keyword_source = keyword_source
        self._emit = emit

    def of_key(self, key):
        return [r for r in self.records if key_of(r) == key]

    def _record_time(self, key):
        now = self._clock()
        head = head_of(self.of_key(key))
        if head is not None and now <= instant(head["recordedAt"]):
            now = instant(head["recordedAt"]) + timedelta(microseconds=1)
        return iso(now)

    def append(self, record, capture_path, tenant, source=None):
        """Append ``record`` through ``capture_path`` (``tenant_user``, ``contact_keyword`` or ``provider``) for the
        authenticated ``tenant``.

        ``recordedAt`` is set here. A tenant-user path can only write ``capturedBy: tenant_user`` (rule 4); contact
        and provider records are written only by the webhook path below. The record's tenant must be the caller's,
        its consentId new, and a keyword grant bound to its stored opt-in message (review M3). Refusals are not
        appended."""
        if not isinstance(record, dict) or record.get("tenantId") != tenant:
            raise Refused("MSG-014")
        if any(r["tenantId"] == tenant and r["consentId"] == record.get("consentId") for r in self.records):
            raise Refused("duplicate_consent_id")
        if capture_path == "tenant_user" and record.get("capturedBy") != "tenant_user":
            raise Refused("captured_by_not_from_path")
        if capture_path == "contact_keyword" and record.get("capturedBy") != "contact":
            raise Refused("captured_by_not_from_path")
        if capture_path == "provider" and record.get("capturedBy") != "provider":
            raise Refused("captured_by_not_from_path")
        if capture_path not in ("tenant_user", "contact_keyword", "provider"):
            raise Refused("captured_by_not_from_path")
        rec = dict(record, recordedAt=self._record_time(key_of(record)))
        require_schema(rec)
        if rec["state"] == "granted" and rec["method"] in KEYWORD_METHODS:
            if capture_path != "contact_keyword":
                raise Refused("captured_by_not_from_path")
            found = self._keyword_source(tenant, rec.get("sourceMessageId"))
            inbound, conv, matched = found if found else (None, None, None)
            if keyword_binding_refusal(rec, inbound, conv, matched) is not None:
                raise Refused("keyword_binding")
            if self._lift_refusal(rec) is not None:
                raise Refused("keyword_binding")
        if rec["state"] == "revoked" and rec.get("providerSentAt", "absent") is None:
            # rule 30: a null time only on a revoke whose source is an undated SMS message, or (0.2.0) an opt-out
            # of any channel whose provider time was missing, malformed or implausible
            undated = source is not None and source.get("messageId") == rec.get("sourceMessageId") and (
                source["providerSentAt"] is None) and (
                source["channel"] == "sms" or "providerTimeRejected" in source)
            if not undated:
                raise Refused("null_time_from_dated_source")
        why = chain_refusal(self.records, rec, self._first_receipts)
        if why == "stop older than the grant":
            self.audit.append({"event": "consent.stale_revoke", "consentId": rec["consentId"]})
            self._emit("consent.stale_revoke", tenant, {"consentId": rec["consentId"], "contactRef": rec["contactRef"]})
            return None
        if why is not None:
            raise Refused("consent_chain")
        self.records.append(rec)
        self._emit("consent.revoked" if rec["state"] == "revoked" else "consent.recorded", tenant,
                   {k: rec.get(k) for k in ("consentId", "contactRef", "channel", "country", "purpose", "capturedBy",
                                            "method", "supersedes", "evidenceHash", "sourceMessageId")})
        return rec

    def _lift_refusal(self, grant):
        """Stricter than rule 18 (review Lc of 739ab1a9): a keyword opt-in lifts a contact STOP only when sent after
        the compare time of every contact STOP on its key since the contact's last grant, not only after the standing
        revoke's revokedAt on our clock. So a provider clock ahead of ours (within the 300 s skew) cannot order an
        earlier opt-in after a later STOP, even when an earlier STOP or another revoke arrived last. Each dated STOP
        time is capped at its revokedAt plus the skew, so a time far ahead never locks the contact out. An undated STOP
        (no provider time, or one that was missing, malformed or implausible) is bounded by its revokedAt (our clock,
        at or after its first receipt), so a purged source message cannot lock the contact out either."""
        if not grant.get("afterRevocation"):
            return None
        same = sorted(self.of_key(key_of(grant)), key=lambda r: instant(r["recordedAt"]))
        last = max((i for i, r in enumerate(same) if r["state"] == "granted" and r["capturedBy"] == "contact"),
                   default=-1)
        stops = [r for r in same[last + 1:] if r["state"] == "revoked" and r["revokedBy"] == "contact_keyword"]
        if not stops:
            return None
        bound = max(instant(r["revokedAt"]) if r["providerSentAt"] is None    # undated: our clock, no lookup
                    else min(instant(r["providerSentAt"]),
                             instant(r["revokedAt"]) + timedelta(seconds=FUTURE_SKEW_SECONDS)) for r in stops)
        if instant(grant["providerSentAt"]) <= bound:
            return "opt-in is not after the stop"
        return None

    def revoke_from_stop(self, tenant, contact, channel, source, now_text):
        """A contact STOP keyword: one revoke per key it covers, each a first record or superseding that key's latest
        (rule 17). ``source`` is the verified inbound message; its providerSentAt is copied (null only from an undated
        SMS message, rule 30). A stale revoke is audited and skipped (rule 16)."""
        out, failed = [], None
        for ch, country, purpose in sorted(stop_keys(channel)):
            if ch == "email":
                continue  # recorded by the DSC-025 email connector, which follows the same rule
            key = (tenant, contact, ch, country, purpose)
            head = head_of(self.of_key(key))
            # keyed on the provider event (dedupKey), so a retried STOP with a new messageId is recorded once per key
            consent_id = "cns_" + sha("|".join(key) + "|" + source["webhook"]["dedupKey"])[7:31]
            if any(r["consentId"] == consent_id for r in self.of_key(key)):
                continue  # this STOP is already recorded on this key
            rec = {"kind": "consent_record", "tenantId": tenant, "consentId": consent_id,
                   "contactRef": contact, "channel": ch, "country": country, "purpose": purpose, "state": "revoked",
                   "capturedAt": now_text, "recordedAt": now_text, "capturedBy": "contact",
                   "method": "sms_keyword" if channel == "sms" else "chat_keyword", "textVersion": "stop-1",
                   "language": "ar", "evidenceHash": source["content"]["contentHash"],
                   "supersedes": head["consentId"] if head else None, "revokedAt": now_text,
                   "revokedBy": "contact_keyword", "sourceMessageId": source["messageId"],
                   "providerSentAt": source["providerSentAt"]}
            try:
                appended = self.append(rec, "contact_keyword", tenant, source)
            except Refused as r:
                failed = failed or r   # every other key is still revoked before the STOP fails for a retry
                continue
            if appended:
                out.append(appended)
        if failed is not None:
            raise failed
        return out
