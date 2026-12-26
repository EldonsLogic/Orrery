"""DSC-026: an event that waits for a lost address-hash key is settled by Seshna's own operator (README, repair)."""

import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from email_connector.gate import address_hash  # noqa: E402
from email_connector.memory_store import StoreUnavailable  # noqa: E402
from email_connector.settle import SettleRefused, settle_waiting_event  # noqa: E402
from test_send_gate import OTHER, ROTATED, T, make_store  # noqa: E402
from test_webhooks import A_ADDR, NOW, active, audit_codes, lost_claim_key, lost_event, receive, stopped  # noqa: E402

SES, OPERATOR = "sns_signature_v2", "op_synthetic"


def waiting(etype="complained", **kw):
    """(store, key of the waiting event): ct_a was mailed under a key that is gone, then this event came."""
    s = lost_claim_key(SES)
    s.platform_operators[OPERATOR] = {"human": True}
    s.contacts[(T, "ct_a")].update(kw)
    assert receive(s, lost_event(SES, etype)) == 503
    [key] = s.events_waiting_for_key
    s.audit.clear()
    return s, key


def settle(store, key, contact_ref="ct_a", operator=OPERATOR, now=NOW):
    return settle_waiting_event(store, key, operator, contact_ref, now)


@pytest.mark.parametrize("etype,reason", [("complained", "complaint"), ("bounced", "hard_bounce")])
def test_the_operator_names_the_person_and_the_event_is_applied_to_them(etype, reason):
    s, key = waiting(etype)
    settle(s, key)
    [entry] = active(s, reason)
    assert (entry["contactRef"], entry["addressHashKeyId"], entry["addressHash"], entry["scope"]) \
        == ("ct_a", "key_v2", address_hash(ROTATED, A_ADDR), "all")
    assert [c["contactRef"] for c in s.consents if c["status"] == "revoked"] == (["ct_a"] if etype == "complained" else [])
    assert s.audit[0] == {"event": "email.webhook_event", "tenantId": T, "connectionRef": "con_main", "scheme": SES,
                          "code": "settled_by_operator", "waitingKey": key[1], "operator": OPERATOR, "contactRef": "ct_a"}
    assert audit_codes(s) == ["settled_by_operator", "applied"] and "@" not in repr(s.audit)
    assert s.events_waiting_for_key[key]["holds"] == {} and stopped(s) == "EML-005"  # by the list now


def test_the_operator_finds_that_it_is_no_mail_of_ours_and_the_person_gets_mail_again():
    s, key = waiting()
    assert stopped(s) == "EML-005"
    settle(s, key, None)
    assert (stopped(s), stopped(s, "ct_a", "marketing")) == (None, None) and active(s) == []
    assert audit_codes(s) == ["settled_by_operator"] and s.audit[0]["contactRef"] is None


@pytest.mark.parametrize("answer", ["ct_a", None])
def test_a_settled_event_never_begins_to_wait_again_while_the_key_is_lost(answer):
    s, key = waiting()
    settle(s, key, answer)
    before = stopped(s)
    for eid in ("ev_1", "ev_2", "ev_3"):
        assert receive(s, lost_event(SES, "complained", eid=eid)) == 200
    assert s.events_waiting_for_key[key]["holds"] == {} and stopped(s) == before


@pytest.mark.parametrize("operator", ["usr_sender", "usr_approver", "op_unknown", None, "op_job"])
def test_only_a_person_of_seshna_may_settle(operator):
    s, key = waiting()
    s.platform_operators["op_job"] = {"human": False}
    with pytest.raises(SettleRefused):
        settle(s, key, None, operator=operator)
    assert stopped(s) == "EML-005" and s.audit == []


@pytest.mark.parametrize("etype,contact_ref,change", [
    ("complained", "ct_b", {}), ("complained", "ct_none", {}), ("bounced", "ct_a", {"address": "new@inbox.example.test"}),
    ("complained", "ct_a", {"address": None})])
def test_a_person_the_event_cannot_be_about_is_refused(etype, contact_ref, change):
    s, key = waiting(etype, **change)
    with pytest.raises(SettleRefused):
        settle(s, key, contact_ref)
    assert active(s) == [] and s.audit == [] and "settledBy" not in s.events_waiting_for_key[key]


def test_an_event_is_settled_once_and_only_one_that_waits():
    s, key = waiting()
    with pytest.raises(SettleRefused):
        settle(s, (OTHER, key[1]))
    settle(s, key)
    with pytest.raises(SettleRefused):
        settle(s, key, None)
    assert stopped(s) == "EML-005"


def test_nothing_is_settled_without_its_audit_row():
    s, key = waiting()
    s.fail_tables = {"audit"}
    with pytest.raises(StoreUnavailable):
        settle(s, key, None)
    s.fail_tables = set()
    assert stopped(s) == "EML-005"


def test_a_newer_opt_in_of_the_person_wins_over_the_old_complaint():
    s, key = waiting()
    [grant] = [c for c in s.consents if (c["tenantId"], c["contactRef"]) == (T, "ct_a")]
    s.consents.append(dict(grant, id="cr_new", capturedBy="contact", capturedAt=NOW.isoformat(), recordedAt=NOW.isoformat()))
    settle(s, key, now=NOW + timedelta(hours=1))
    assert active(s) == [] and audit_codes(s) == ["settled_by_operator", "stale_revoke"] and stopped(s) is None
