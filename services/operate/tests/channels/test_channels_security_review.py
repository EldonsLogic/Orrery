"""OPR-015 partner reviews of PR #518 at 4eb9fa99 (round 1 and the Tier 3 security review): fail-closed checks on bad
store data, idempotency, consent id in audit, push cost, budget release, cost clamp, URL lint, data minimisation to
adapters, audit sink failures and who granted consent. Invisible characters are written as \\u escapes only."""
import dataclasses
import math

import pytest
from channel_helpers import DOMAIN, LINK_ID, Rig, by_channel, note

from channels import ChannelFailure, Outbound, lint_text
from channels.models import Binding, Consent

LINK = f"https://{DOMAIN}/n/{LINK_ID}"
NAN = float("nan")


def _set_binding(r, channel, **changes):
    key = ("t1", "u1", channel)
    r.bindings._rows[key] = dataclasses.replace(r.bindings._rows[key], **changes)


def _set_consent(r, channel, **changes):
    key = ("t1", "u1", channel, "notifications")
    r.consent._rows[key] = dataclasses.replace(r.consent._rows[key], **changes)


def _push(r, n=None):
    return by_channel(r.svc.notify(n or note()))["push"]


# Security review item 6 (blocking): bad store data fails closed.
@pytest.mark.parametrize("active", ["no", 1, "yes", None])
def test_binding_active_must_be_literal_true(active):
    r = Rig()
    r.opt_in("push")
    _set_binding(r, "push", active=active)
    d = _push(r)
    assert (d.status, d.reason) == ("refused", "no_binding") and r.push.sent == []


@pytest.mark.parametrize("verified_at", [NAN, math.inf, -math.inf, "1000", True, None])
def test_binding_verified_at_must_be_a_finite_number(verified_at):
    r = Rig()
    r.opt_in("push")
    _set_binding(r, "push", verified_at=verified_at)
    d = _push(r)
    assert (d.status, d.reason) == ("refused", "binding_expired") and r.push.sent == []


@pytest.mark.parametrize("granted_at", [NAN, math.inf, "1.0", None, 1000.5])
def test_consent_granted_at_must_be_finite_and_not_in_the_future(granted_at):
    r = Rig()  # clock is 1000.0, so 1000.5 is in the future
    r.opt_in("push")
    _set_consent(r, "push", granted_at=granted_at)
    d = _push(r)
    assert (d.status, d.reason) == ("refused", "no_consent") and r.push.sent == []


@pytest.mark.parametrize("now", [NAN, math.inf, "1000", None])
def test_clock_must_return_a_finite_number(now):
    r = Rig()
    r.opt_in("push")
    r.now[0] = now
    d = _push(r)
    assert d.status == "refused" and d.reason == "store_unavailable" and r.push.sent == []


# Security review N5: a consent given by someone else (an admin for a staff member) is refused.
@pytest.mark.parametrize("granted_by", ["admin1", None, ""])
def test_consent_must_be_granted_by_the_user(granted_by):
    r = Rig()
    r.opt_in("push")
    _set_consent(r, "push", granted_by=granted_by)
    d = _push(r)
    assert (d.status, d.reason) == ("refused", "no_consent") and r.push.sent == []


# Round 1 item 1: a redelivered event is sent and charged once.
def test_redelivered_event_is_sent_and_charged_once():
    r = Rig(whatsapp=True)
    r.opt_in("push"); r.opt_in("whatsapp")
    first, second = r.svc.notify(note()), r.svc.notify(note())
    assert all(d.status == "sent" for d in first)
    assert [(d.status, d.reason) for d in second] == [("refused", "duplicate")] * 2
    assert len(r.push.sent) == 1 and len(r.wa.sent) == 1 and r.budget.used["t1"] == 1
    assert all(d.status == "sent" for d in r.svc.notify(note(event_id="evt-0002")))


def test_claim_is_per_tenant_and_channel():
    r = Rig(tenants=("t1", "t2"))
    r.opt_in("push"); r.opt_in("push", tenant="t2")
    assert _push(r).status == "sent"
    assert _push(r, note(tenant_id="t2")).status == "sent"


def test_claim_store_fault_refuses_and_sends_nothing():
    r = Rig()
    r.opt_in("push")
    r.claims.fail = True
    d = _push(r)
    assert (d.status, d.reason) == ("refused", "store_unavailable") and r.push.sent == []


@pytest.mark.parametrize("event_id", ["", "bad id!", None, 5])
def test_missing_or_bad_event_id_is_invalid(event_id):
    r = Rig()
    r.opt_in("push")
    assert _push(r, note(event_id=event_id)).reason == "invalid_notification"


def test_audit_rows_carry_the_event_id():
    r = Rig()
    r.opt_in("push")
    r.svc.notify(note())
    assert {e["event_id"] for e in r.audit_log} == {"evt-0001"}


# Security review N1: the consent that allowed a send is in its audit rows.
def test_attempt_sent_and_adapter_failed_rows_carry_consent_id():
    r = Rig(whatsapp=True)
    r.opt_in("push"); r.opt_in("whatsapp")
    r.wa.fail_with = RuntimeError("provider")
    r.svc.notify(note())
    ids = {c: r.consent._rows[("t1", "u1", c, "notifications")].consent_id for c in ("push", "whatsapp")}
    rows = {(e["channel"], e["outcome"]): e for e in r.audit_log}
    for key in (("push", "attempt"), ("push", "sent"), ("whatsapp", "attempt"), ("whatsapp", "adapter_failed")):
        assert rows[key]["consent_id"] == ids[key[0]]


# Round 1 item 2: push is not metered as cost 1; the minimum of 1 applies to WhatsApp only.
def test_free_push_is_audited_with_zero_cost_and_whatsapp_floor_is_one():
    r = Rig(whatsapp=True)
    r.opt_in("push"); r.opt_in("whatsapp")
    r.push.cost = 0
    r.wa.cost = 0
    r.svc.notify(note())
    sent = {e["channel"]: e for e in r.audit_log if e["outcome"] == "sent"}
    assert sent["push"]["cost_units"] == 0 and sent["whatsapp"]["cost_units"] == 1


# Round 1 item 5: a reserved unit is released when the attempt audit fails, so nothing sent spends nothing.
def test_reservation_released_when_attempt_audit_fails():
    def sink(e):
        if e["outcome"] == "attempt":
            raise OSError("audit down")
    r = Rig(whatsapp=True, budget=3, audit=sink)
    r.opt_in("whatsapp")
    for i in range(3):
        d = by_channel(r.svc.notify(note(event_id=f"evt-100{i}")))["whatsapp"]
        assert d.reason == "audit_unavailable"
    assert r.budget.used.get("t1", 0) == 0 and r.wa.sent == []


def test_release_fault_still_refuses():
    def sink(e):
        if e["outcome"] == "attempt":
            raise OSError("audit down")
    r = Rig(whatsapp=True, audit=sink)
    r.opt_in("whatsapp")
    r.budget.fail_release = True
    assert by_channel(r.svc.notify(note()))["whatsapp"].reason == "audit_unavailable" and r.wa.sent == []


# Round 1 item 7: an absurd provider cost is clamped to the configured maximum and flagged.
def test_adapter_cost_is_clamped():
    r = Rig(whatsapp=True)
    r.opt_in("whatsapp")
    r.wa.cost = 10 ** 9
    r.svc.notify(note())
    sent = [e for e in r.audit_log if e["channel"] == "whatsapp" and e["outcome"] == "sent"][0]
    cap = r.svc._cfg.whatsapp_max_cost_units
    assert sent["cost_units"] == cap and sent["cost_clamped"] is True and r.budget.used["t1"] == cap


# Round 1 item 8 and security review: URL lint catches glued, other-scheme and bare-domain tokens.
@pytest.mark.parametrize("text", [
    f"Open x_https://evil.example/x {LINK}",
    f"Open افتحhttps://evil.example/x {LINK}",
    f"Open 5https://evil.example/x {LINK}",
    f"Open evil.example/x {LINK}",
    f"Open ftp://{DOMAIN}/x {LINK}",
    f"Open //evil.example {LINK}",
    f"Write to mailto:a@b.example {LINK}",
    f"Open {LINK} and {LINK}",
    "Open the app",
])
def test_lint_refuses_any_link_but_the_one_rendered(text):
    with pytest.raises(ChannelFailure) as e:
        lint_text(text, DOMAIN, link=LINK)
    assert e.value.code == "lint_failed"


@pytest.mark.parametrize("text", [f"You have 2 items waiting in Seshna. Open the app to review: {LINK}",
                                  f"افتح: ⁨{LINK}⁩"])
def test_lint_accepts_the_rendered_link_once(text):
    lint_text(text, DOMAIN, link=LINK)


# Security review N2: adapters get no tenant or user id.
def test_outbound_carries_no_tenant_or_user_id():
    fields = {f.name for f in dataclasses.fields(Outbound)}
    assert not {"tenant_id", "user_id"} & fields
    r = Rig()
    r.opt_in("push")
    r.svc.notify(note())
    msg = r.push.sent[0]
    assert "t1" not in repr(msg) and "u1" not in repr(msg).replace("push-addr-u1", "")


# Security review N3: a sink that reports failure by returning False counts as not written.
def test_audit_sink_returning_false_is_a_failure():
    r = Rig(audit=lambda e: False)
    r.opt_in("push")
    d = _push(r)
    assert (d.status, d.reason) == ("refused", "audit_unavailable") and r.push.sent == []


def test_models_still_construct():
    assert Binding("t1", "u1", "push", "a", 1.0).active is True
    assert Consent("c", "t1", "u1", "push", "notifications", 1.0).granted_by is None
