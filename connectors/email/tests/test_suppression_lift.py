"""DSC-026: suppression lift validation (contract section 7).

An unsubscribe or complaint is cleared only by the contact's own new opt-in (Eldon 2026-12-10).
Lifts are re-validated when read, so an invalid lift that reached the store still suppresses.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from email_connector.gate import SendRefused, address_hash  # noqa: E402
from datetime import datetime, timezone  # noqa: E402

from email_connector.suppression import LiftRefused, record_lift  # noqa: E402
from test_send_gate import KEY, T, base, confirm, make_store, run  # noqa: E402

N = [0]
LIFT_AT = datetime(2026, 12, 9, tzinfo=timezone.utc)


def do_lift(store, tenant, lift_row, actor=None):
    """record_lift as the authenticated actor (the lifter, unless a test names another)."""
    return record_lift(store, tenant, lift_row, actor or lift_row.get("liftedBy"), LIFT_AT)


def entry(reason="unsubscribe", contact="ct_a", scope=None):
    scope = scope or ("marketing" if reason == "unsubscribe" else "all")
    return {"kind": "suppression_entry", "tenantId": T, "suppressionId": "sup_1",
            "addressHash": address_hash(KEY, "ct_a@inbox.example.test"), "addressHashKeyId": "key_v1",
            "contactRef": contact, "reason": reason, "scope": scope, "state": "active",
            "createdAt": "2026-12-05T00:00:00Z", "supersedes": None, "sourceEventId": "eev_1",
            "providerSync": "not_supported"}


def lift(of, **kw):
    out = dict(of, suppressionId="sup_lift", state="lifted", supersedes=of["suppressionId"],
               createdAt="2026-12-09T00:00:00Z", liftBasis="contact_opt_in", liftedBy="ct_a",
               liftConsentRef="cr_new")
    out.pop("sourceEventId")
    out.update(kw)
    return {k: v for k, v in out.items() if v is not None}


def consent(cid="cr_new", contact="ct_a", status="granted", at="2026-12-08T00:00:00Z", by="contact", **kw):
    c = {"id": cid, "tenantId": T, "contactRef": contact, "channel": "email", "country": "EG",
         "purpose": "marketing", "status": status, "recordedAt": at}
    if status == "granted":
        c.update(capturedBy=by, capturedAt=at)
    else:
        c["revokedBy"] = "contact_request"
    c.update(kw)
    return c


def store_with(e, *consents):
    s = make_store()
    s.consents.append(consent("cr_rev", status="revoked", at="2026-12-05T00:00:00Z"))
    s.consents.extend(consents)
    s.suppressions.append(e)
    return s


def send_code(s):
    N[0] += 1
    send = base()
    send["idempotencyKey"] = "01JF00000000000000000%05d" % N[0]
    send["consentRef"] = "cr_new"
    try:
        run(s, confirm(s, send))
        return "sent"
    except SendRefused as exc:
        return exc.code


def test_contacts_own_later_opt_in_lifts_unsubscribe():
    e = entry()
    s = store_with(e, consent())
    do_lift(s, T, lift(e))
    assert send_code(s) == "sent"


REFUSED_LIFTS = [
    ("tenant user lifter", lambda e: lift(e, liftedBy="usr_sender")),
    ("other contact's opt-in", lambda e: lift(e, liftConsentRef="cr_other", liftedBy="ct_b")),
    ("lifter differs from entry contact", lambda e: lift(e, liftedBy="ct_b")),
    ("lift declares another reason", lambda e: lift(e, reason="manual", liftBasis="tenant_user", liftedBy="usr_sender")),
    ("lift changes scope", lambda e: lift(e, scope="all" if e["scope"] == "marketing" else "marketing")),
    ("lift changes address hash", lambda e: lift(e, addressHash="hmac-sha256:" + "0" * 64)),
    ("missing consent ref", lambda e: lift(e, liftConsentRef=None)),
    ("unknown consent ref", lambda e: lift(e, liftConsentRef="cr_missing")),
    ("opt-in captured before the suppression", lambda e: lift(e, liftConsentRef="cr_early")),
    ("opt-in captured by a tenant user", lambda e: lift(e, liftConsentRef="cr_tenant")),
    ("opt-in of another country", lambda e: lift(e, liftConsentRef="cr_country")),
    ("opt-in for another purpose", lambda e: lift(e, liftConsentRef="cr_tracking")),
    ("opt-in followed by a later revoke", lambda e: lift(e, liftConsentRef="cr_then_revoked")),
    ("supersedes an unknown entry", lambda e: lift(e, supersedes="sup_none")),
    ("address_reverified basis for unsubscribe", lambda e: lift(e, liftBasis="address_reverified")),
]


def full_store(e):
    return store_with(e, consent(), consent("cr_other", contact="ct_b"),
                      consent("cr_early", at="2026-12-04T00:00:00Z"),
                      consent("cr_tenant", by="usr_sender"), consent("cr_country", country="AE"),
                      consent("cr_tracking", purpose="tracking"))


@pytest.mark.parametrize("reason", ["unsubscribe", "complaint"])
@pytest.mark.parametrize("name,make", REFUSED_LIFTS, ids=[r[0] for r in REFUSED_LIFTS])
def test_lift_without_contacts_own_opt_in_refused_and_still_suppresses(reason, name, make):
    e = entry(reason)
    s = full_store(e)
    bad = make(e)
    if name == "opt-in followed by a later revoke":
        s.consents.extend([consent("cr_then_revoked", at="2026-12-07T00:00:00Z"),
                           consent("cr_rev2", status="revoked", at="2026-12-10T00:00:00Z")])
    with pytest.raises(LiftRefused):
        do_lift(s, T, bad)
    s.suppressions.append(bad)  # even if it reached the store some other way, it is not honoured
    assert send_code(s) == "EML-005"


def test_entry_without_contact_cannot_be_lifted_by_opt_in():
    e = entry(contact=None)
    s = store_with(e, consent())
    with pytest.raises(LiftRefused):
        do_lift(s, T, lift(e))


def test_hard_bounce_lifted_by_tenant_user_reverification_only():
    e = entry("hard_bounce")
    s = store_with(e, consent())
    with pytest.raises(LiftRefused):
        do_lift(s, T, lift(e, liftBasis="contact_opt_in"))
    with pytest.raises(LiftRefused):
        do_lift(s, T, lift(e, liftBasis="address_reverified", liftedBy="usr_unknown", liftConsentRef=None))
    do_lift(s, T, lift(e, liftBasis="address_reverified", liftedBy="usr_sender", liftConsentRef=None))
    assert send_code(s) == "sent"


def test_manual_entry_lifted_by_tenant_user():
    e = entry("manual", scope="marketing")
    s = store_with(e, consent())
    do_lift(s, T, lift(e, liftBasis="tenant_user", liftedBy="usr_sender", liftConsentRef=None))
    assert send_code(s) == "sent"


def test_lift_of_another_tenants_entry_refused():
    e = entry()
    s = store_with(e, consent())
    with pytest.raises(LiftRefused):
        do_lift(s, "t_beta", dict(lift(e), tenantId="t_beta"))


def test_store_outage_refuses_lift():
    e = entry()
    s = store_with(e, consent())
    s.fail = True
    with pytest.raises(LiftRefused):
        do_lift(s, T, lift(e))


def test_lift_with_unknown_keys_refused():
    e = entry()
    s = store_with(e, consent())
    with pytest.raises(LiftRefused):
        do_lift(s, T, dict(lift(e), note="free text"))


def test_lift_in_another_users_name_refused():
    s = store_with(entry("hard_bounce"))
    with pytest.raises(LiftRefused):
        do_lift(s, T, lift(entry("hard_bounce"), liftBasis="address_reverified", liftedBy="usr_sender",
                           liftConsentRef=None), actor="usr_approver")
    assert len(s.suppressions) == 1


@pytest.mark.parametrize("missing", ["kind", "suppressionId", "providerSync"])
def test_lift_missing_required_fields_refused(missing):
    e = entry("hard_bounce")
    s = store_with(e)
    bad = lift(e, liftBasis="address_reverified", liftedBy="usr_sender", liftConsentRef=None)
    del bad[missing]
    with pytest.raises(LiftRefused):
        do_lift(s, T, bad)


def test_lift_reusing_an_existing_suppression_id_refused():
    e = entry("hard_bounce")
    s = store_with(e)
    with pytest.raises(LiftRefused):
        do_lift(s, T, lift(e, suppressionId="sup_1", liftBasis="address_reverified", liftedBy="usr_sender",
                           liftConsentRef=None))


def test_lift_created_at_is_stamped_by_the_server():
    e = entry("hard_bounce")
    s = store_with(e)
    do_lift(s, T, lift(e, createdAt="2020-01-01T00:00:00Z", liftBasis="address_reverified", liftedBy="usr_sender",
                       liftConsentRef=None))
    assert s.suppressions[-1]["createdAt"] == "2026-12-09T00:00:00Z"


# --- review L8: one test per check the earlier suite did not pin ---------------------------------------

def test_opt_in_captured_before_the_suppression_but_recorded_after_does_not_lift():
    e = entry()
    s = store_with(e, consent("cr_late_record", at="2026-12-08T00:00:00Z", capturedAt="2026-12-04T00:00:00Z"))
    with pytest.raises(LiftRefused):
        do_lift(s, T, lift(e, liftConsentRef="cr_late_record"))


def test_non_human_user_cannot_lift_a_bounce():
    e = entry("hard_bounce")
    s = store_with(e)
    s.users[(T, "usr_bot")] = {"human": False}
    with pytest.raises(LiftRefused):
        do_lift(s, T, lift(e, liftBasis="address_reverified", liftedBy="usr_bot", liftConsentRef=None))


@pytest.mark.parametrize("missing", ["kind", "suppressionId", "providerSync"])
def test_stored_lift_missing_required_fields_is_not_honoured_on_read(missing):
    e = entry("hard_bounce")
    s = store_with(e)
    row = lift(e, liftBasis="address_reverified", liftedBy="usr_sender", liftConsentRef=None)
    del row[missing]
    s.suppressions.append(row)  # reached the store without record_lift
    assert send_code(s) == "EML-005"
