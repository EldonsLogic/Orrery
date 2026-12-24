"""A lost audit row after a send is retried, then alerted, never silently dropped (OPR-015, design section 13).

Covers the rows written once a send was attempted: `sent`, `adapter_failed` and `spend_record_failed`. The message
is never sent twice: retries touch only the audit sink, and the provider gets an idempotency key (the attempt id)."""
import logging

import pytest
from channel_helpers import Rig, by_channel, note

import channels


class FlakySink:
    """Fails the first `fail` writes of the given outcomes (all outcomes when None); `mode` is how it fails."""

    def __init__(self, fail, outcomes=None, mode="raise"):
        self.fail, self.outcomes, self.mode = fail, outcomes, mode
        self.calls, self.rows = [], []

    def __call__(self, event):
        self.calls.append(dict(event))
        if (self.outcomes is None or event["outcome"] in self.outcomes) and self.fail > 0:
            self.fail -= 1
            if self.mode == "false":
                return False
            raise OSError("sink down")
        self.rows.append(event)
        return None


def rig_with(sink, **kw):
    r = Rig(audit=sink, **kw)
    r.opt_in("push")
    return r


def tries(sink, outcome):
    return [c for c in sink.calls if c["outcome"] == outcome]


@pytest.mark.parametrize("mode", ["raise", "false"])
def test_sent_row_retried_until_written_no_alert_one_send(mode):
    sink = FlakySink(2, {"sent"}, mode)  # default retries is 3: the third try writes
    r = rig_with(sink)
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.status == "sent" and len(r.push.sent) == 1
    assert [e["outcome"] for e in sink.rows if e["channel"] == "push"] == ["attempt", "sent"]
    assert len(tries(sink, "sent")) == 3 and r.alerts == []


@pytest.mark.parametrize("mode", ["raise", "false"])
def test_sent_row_lost_after_all_tries_raises_alert_and_stays_sent(mode):
    sink = FlakySink(99, {"sent"}, mode)
    r = rig_with(sink)
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.status == "sent" and d.message_id == "fake-push-1" and len(r.push.sent) == 1
    assert len(tries(sink, "sent")) == 3
    assert len(r.alerts) == 1
    alert = r.alerts[0]
    assert alert["event"] == "channel.audit_lost" and alert["tries"] == 3
    row = alert["row"]
    assert row["outcome"] == "sent" and row["message_id"] == "fake-push-1" and row["event_id"] == "evt-0001"
    attempt = [e for e in sink.rows if e["outcome"] == "attempt"][0]
    assert row["attempt_id"] == attempt["attempt_id"]


def test_retries_reuse_the_identical_row_so_a_sink_can_deduplicate():
    sink = FlakySink(99, {"sent"})
    r = rig_with(sink)
    r.svc.notify(note())
    sent = tries(sink, "sent")
    assert all(c == sent[0] for c in sent)  # same attempt_id and the same `at`
    assert r.alerts[0]["row"] == sent[0]


def test_redelivery_after_a_lost_row_is_refused_and_not_sent_again():
    sink = FlakySink(99, {"sent"})
    r = rig_with(sink)
    r.svc.notify(note())
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.status == "refused" and d.reason == "duplicate" and len(r.push.sent) == 1


def test_alert_failure_falls_back_to_critical_log_and_never_raises(caplog):
    sink = FlakySink(99, {"sent"})

    def broken_alert(event):
        raise OSError("pager down")

    r = rig_with(sink, alert=broken_alert)
    with caplog.at_level(logging.CRITICAL, logger="seshna.channels"):
        d = by_channel(r.svc.notify(note()))["push"]
    assert d.status == "sent" and len(r.push.sent) == 1
    crit = [rec for rec in caplog.records if rec.levelno == logging.CRITICAL]
    assert len(crit) == 1
    msg = crit[0].getMessage()
    attempt = [e for e in sink.rows if e["outcome"] == "attempt"][0]
    assert attempt["attempt_id"] in msg and "sent" in msg


@pytest.mark.parametrize("answer", [False, None, 1, "ok"])
def test_alert_not_returning_true_falls_back_to_log(caplog, answer):
    sink = FlakySink(99, {"sent"})
    r = rig_with(sink, alert=lambda e: answer)
    with caplog.at_level(logging.CRITICAL, logger="seshna.channels"):
        r.svc.notify(note())
    assert [rec for rec in caplog.records if rec.levelno == logging.CRITICAL]


def test_clock_fault_after_send_does_not_lose_the_row():
    sink = FlakySink(0)
    r = rig_with(sink)
    real = r.svc._clock
    calls = []

    def clock():
        calls.append(1)
        if any(e["outcome"] == "attempt" for e in sink.rows):
            raise OSError("clock down")
        return real()

    r.svc._clock = clock
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.status == "sent"
    sent = [e for e in sink.rows if e["outcome"] == "sent"]
    assert len(sent) == 1 and sent[0]["at"] is None and sent[0]["at_unavailable"] is True


def test_adapter_failed_row_is_retried_then_alerted():
    sink = FlakySink(99, {"adapter_failed"})
    r = rig_with(sink)
    r.push.fail_with = RuntimeError("provider down")
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.status == "refused" and d.reason == "adapter_failed"
    assert len(tries(sink, "adapter_failed")) == 3
    assert len(r.alerts) == 1 and r.alerts[0]["row"]["outcome"] == "adapter_failed"


def test_spend_record_failed_row_is_retried_then_alerted():
    sink = FlakySink(99, {"spend_record_failed"})
    r = Rig(whatsapp=True, budget=10, audit=sink)
    r.opt_in("whatsapp")
    r.wa.send = lambda m: channels.SendResult(message_id="wa-1", cost_units=3)
    r.budget.fail_charge = True
    d = by_channel(r.svc.notify(note()))["whatsapp"]
    assert d.status == "sent"
    assert len(tries(sink, "spend_record_failed")) == 3
    lost = [a["row"] for a in r.alerts if a["row"]["outcome"] == "spend_record_failed"]
    assert len(lost) == 1 and lost[0]["cost_units"] == 2


def test_alert_and_log_carry_no_address_or_text(caplog):
    sink = FlakySink(99, {"sent"})
    r = Rig(audit=sink)
    r.opt_in("push", address="https://push.example.test/send/secret-device-token-xyz")
    with caplog.at_level(logging.CRITICAL, logger="seshna.channels"):
        r.svc.notify(note())
    text = r.push.sent[0].text
    blob = repr(r.alerts) + caplog.text
    assert "secret-device-token-xyz" not in blob and text not in blob and "/n/" not in blob


def test_pre_send_attempt_failure_still_refuses_without_alert():
    sink = FlakySink(99, {"attempt"})
    r = rig_with(sink)
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.status == "refused" and d.reason == "audit_unavailable" and r.push.sent == [] and r.alerts == []


def test_outbound_carries_attempt_id_as_provider_idempotency_key():
    sink = FlakySink(0)
    r = rig_with(sink)
    r.svc.notify(note())
    key = r.push.sent[0].idempotency_key
    attempt = [e for e in sink.rows if e["outcome"] == "attempt"][0]
    assert key == attempt["attempt_id"]
    assert "t1" not in key and "u1" not in key and "evt-0001" not in key


@pytest.mark.parametrize("bad", [0, -1, True, 2.0, "3", 11])
def test_audit_retries_must_be_a_small_positive_int(bad):
    with pytest.raises(ValueError):
        channels.ChannelConfig(platform_domain="app.example.test", audit_retries=bad)


@pytest.mark.parametrize("bad", [None, "pager", 3])
def test_alert_port_is_required_and_callable(bad):
    with pytest.raises(TypeError):
        Rig(alert=bad)


def test_audit_sink_cannot_double_as_the_alert():
    sink = FlakySink(0)
    with pytest.raises(TypeError):
        Rig(audit=sink, alert=sink)


def test_extra_whatsapp_cost_is_charged_before_the_sent_row():
    order = []
    r = Rig(whatsapp=True, budget=10)
    r.opt_in("whatsapp")
    r.wa.send = lambda m: channels.SendResult(message_id="wa-1", cost_units=3)
    charge = r.budget.charge
    r.budget.charge = lambda t, u: (order.append("charge"), charge(t, u))
    r.svc._audit = lambda e: order.append(e["outcome"])
    r.svc.notify(note())
    assert order.index("charge") < order.index("sent")


def test_row_that_cannot_be_built_is_still_written_with_its_ids():
    sink = FlakySink(0)
    r = rig_with(sink)

    def broken(*a):
        raise UnicodeEncodeError("utf-8", "x", 0, 1, "bad")

    real = r.svc._event
    r.svc._event = lambda *a: real(*a) if a[4] == "attempt" else broken(*a)
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.status == "sent"
    row = [e for e in sink.rows if e["outcome"] == "sent"][0]
    assert row["row_incomplete"] is True and row["event"] == "channel.notification"
    assert (row["tenant_id"], row["user_id"], row["event_id"]) == ("t1", "u1", "evt-0001")


def test_interrupt_in_the_sink_still_alerts_then_propagates(caplog):
    class Interrupting(FlakySink):
        def __call__(self, event):
            if event["outcome"] == "sent":
                raise KeyboardInterrupt
            return super().__call__(event)

    r = rig_with(Interrupting(0))
    with caplog.at_level(logging.CRITICAL, logger="seshna.channels"), pytest.raises(KeyboardInterrupt):
        r.svc.notify(note())
    assert len(r.push.sent) == 1 and len(r.alerts) == 1 and r.alerts[0]["row"]["outcome"] == "sent"
    assert not [rec for rec in caplog.records if rec.levelno == logging.CRITICAL]  # handed over: no false page


def test_interrupt_on_the_sent_row_still_writes_spend_record_failed():
    class Interrupting(FlakySink):
        def __call__(self, event):
            if event["outcome"] == "sent":
                raise KeyboardInterrupt
            return super().__call__(event)

    sink = Interrupting(0)
    r = Rig(whatsapp=True, budget=10, audit=sink)
    r.opt_in("whatsapp")
    r.wa.send = lambda m: channels.SendResult(message_id="wa-1", cost_units=3)
    r.budget.fail_charge = True
    with pytest.raises(KeyboardInterrupt):
        r.svc.notify(note())
    assert [e["outcome"] for e in sink.rows if e["channel"] == "whatsapp"] == ["attempt", "spend_record_failed"]


@pytest.mark.parametrize("interrupt", [KeyboardInterrupt, SystemExit])
def test_interrupt_in_the_extra_charge_still_writes_the_sent_row_and_sends_once(interrupt):
    sink = FlakySink(0)
    r = Rig(whatsapp=True, budget=10, audit=sink)
    r.opt_in("whatsapp")
    sends = []
    r.wa.send = lambda m: (sends.append(m), channels.SendResult(message_id="wa-1", cost_units=3))[1]

    def charge(t, u):
        raise interrupt

    r.budget.charge = charge
    with pytest.raises(interrupt):
        r.svc.notify(note())
    rows = [e for e in sink.rows if e["channel"] == "whatsapp"]
    assert [e["outcome"] for e in rows] == ["attempt", "sent", "spend_record_failed"]
    assert rows[1]["message_id"] == "wa-1" and rows[2]["cost_units"] == 2 and r.alerts == []
    d = by_channel(r.svc.notify(note()))["whatsapp"]  # the redelivery is refused: the message is never sent twice
    assert d.status == "refused" and d.reason == "duplicate" and len(sends) == 1


def test_each_attempt_gets_its_own_idempotency_key():
    r = Rig()
    r.opt_in("push")
    r.opt_in("push", user="u2")
    r.svc.notify(note())
    r.svc.notify(note(user_id="u2"))
    keys = [m.idempotency_key for m in r.push.sent]
    assert len(keys) == 2 and len(set(keys)) == 2 and all(keys)
