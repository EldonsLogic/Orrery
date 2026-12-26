"""The Low findings that the reviews of #518, #666, #745 and #918 left open (OPR-015)."""
import dataclasses
import logging

import pytest
from channel_helpers import DOMAIN, Rig, by_channel, note
from test_channels_nothing_sent import only, raiser, send, used

import channels
from channels import ChannelConfig, SendResult


def rig(audit, **kw):
    r = Rig(whatsapp=True, audit=audit, **kw)
    r.opt_in("push")
    return r


def refusing(outcome, how=OSError):
    """An audit sink that keeps its rows and fails for one outcome."""
    rows = []

    def sink(event):
        if event["outcome"] == outcome:
            raise how
        rows.append(event)

    sink.rows = rows
    return sink


# --- #518: configuration ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("age", [0, -1, float("nan"), float("inf"), "90", None, True])
def test_binding_age_must_be_a_positive_number(age):
    with pytest.raises(ValueError):
        ChannelConfig(platform_domain=DOMAIN, binding_max_age=age)


@pytest.mark.parametrize("host", ["-app.example.test", "app-.example.test", "app.example.-test", "app.example.test-",
                                  "a" * 64 + ".test", "app..test"])
def test_a_domain_label_neither_starts_nor_ends_with_a_hyphen(host):
    with pytest.raises(ValueError):
        ChannelConfig(platform_domain=host)


# --- #666: a store row that only claims to match ----------------------------------------------------------------------
class Liar(str):
    def __eq__(self, other):
        return True

    __hash__ = str.__hash__


@pytest.mark.parametrize("field", ["tenant_id", "user_id", "channel", "purpose", "granted_by", "text_version"])
def test_a_consent_field_must_be_the_exact_text(field):
    r = rig(None)
    r.svc._audit = lambda e: r.audit_log.append(e)
    key = ("t1", "u1", "push", "notifications")
    r.consent._rows[key] = dataclasses.replace(r.consent._rows[key], **{field: Liar("x")})
    assert by_channel(r.svc.notify(note()))["push"].reason == "no_consent" and r.push.sent == []


@pytest.mark.parametrize("field, value", [("tenant_id", Liar("x")), ("user_id", Liar("x")), ("channel", Liar("x")),
                                          ("member_version", True), ("member_version", None), ("member_version", 1.0),
                                          ("member_version", 2), ("roles", frozenset()), ("roles", {"sales"}),
                                          ("roles", None), ("roles", frozenset({"sales", "approver"}))])
def test_a_binding_field_must_be_the_exact_value(field, value):
    r = rig(lambda e: None)
    b = r.bindings._rows["t1", "u1", "push"]
    r.bindings._rows["t1", "u1", "push"] = dataclasses.replace(b, **{field: value})
    assert by_channel(r.svc.notify(note()))["push"].reason == "no_binding" and r.push.sent == []


@pytest.mark.parametrize("answer", [1, True, channels.Person("t1", "u1", True, frozenset({"sales"})),
                                    channels.Person("t1", "u1", 1, ["sales"])])
def test_a_faulty_answer_about_the_person_refuses(answer):
    r = rig(lambda e: None)
    r.people.member = lambda *a: answer
    assert by_channel(r.svc.notify(note()))["push"].reason == "no_binding" and r.push.sent == []


def test_a_text_version_that_was_never_published_refuses():
    r = rig(lambda e: None)
    r.consent.grant("t1", "u1", "push", "notifications", 2.0, text_version="consent-v999", language="ar")
    assert by_channel(r.svc.notify(note()))["push"].reason == "no_consent"


# --- #745: rows after a send ------------------------------------------------------------------------------------------
def test_one_method_cannot_be_both_the_audit_sink_and_the_alert():
    class Store:
        def write(self, event):
            return True

    s = Store()
    with pytest.raises(TypeError):
        Rig(audit=s.write, alert=s.write)


def test_an_async_sink_has_written_nothing():
    async def sink(event):
        return None

    r = rig(sink)
    assert by_channel(r.svc.notify(note()))["push"].reason == "audit_unavailable" and r.push.sent == []


def test_the_alert_says_how_often_the_row_was_tried():
    for how, tries in ((OSError, 3), (KeyboardInterrupt, 1)):
        r = rig(refusing("sent", how))
        if how is OSError:
            r.svc.notify(note())
        else:
            with pytest.raises(how):
                r.svc.notify(note())
        assert [a["tries"] for a in r.alerts] == [tries]


def lost_everywhere(caplog, how=OSError, alert=raiser(OSError), **kw):
    r = Rig(whatsapp=True, audit=refusing("sent", how), alert=alert, **kw)
    r.opt_in("whatsapp")
    r.wa.send = lambda m: SendResult("wa-1", 3)
    return r


def test_the_last_resort_log_names_who_when_and_how_much(caplog):
    r = lost_everywhere(caplog)
    r.budget.fail_charge = True
    with caplog.at_level(logging.CRITICAL, logger="seshna.channels"):
        r.svc.notify(note())
    for part in ("outcome=sent", "tenant_id=t1", "user_id=u1", "event_id=evt-0001", "message_id=wa-1", "at=1000.0",
                 "cost_units=3"):
        assert part in caplog.text, part


def test_a_broken_log_changes_nothing_and_an_exit_from_it_goes_on(monkeypatch, caplog):
    log = logging.getLogger("seshna.channels")
    monkeypatch.setattr(log, "critical", raiser(RuntimeError))
    r = lost_everywhere(caplog)
    assert by_channel(r.svc.notify(note()))["whatsapp"].status == "sent"
    monkeypatch.setattr(log, "critical", raiser(SystemExit))
    with pytest.raises(SystemExit):
        lost_everywhere(caplog).svc.notify(note())


@pytest.mark.parametrize("sink, alert, first", [
    (OSError, raiser(KeyboardInterrupt), KeyboardInterrupt),  # an exit in the alert
    (KeyboardInterrupt, raiser(OSError), KeyboardInterrupt),  # an exit in the sink, and the alert fails too
    (SystemExit, raiser(KeyboardInterrupt), SystemExit),  # the first one counts
])
def test_an_exit_on_the_way_to_a_lost_row_is_logged_and_goes_on(caplog, sink, alert, first):
    r = lost_everywhere(caplog, sink, alert)
    with caplog.at_level(logging.CRITICAL, logger="seshna.channels"), pytest.raises(first):
        r.svc.notify(note())
    assert "outcome=sent" in caplog.text


@pytest.mark.parametrize("clock", ["exit", float("nan"), "text"])
def test_a_clock_that_fails_after_the_send_never_costs_the_row(clock):
    r = rig(None)
    rows = []

    def sink(e):
        rows.append(e)
        if e["outcome"] == "attempt":  # what comes next reads the clock for the last look; break it after the send
            real, r.push.send = r.push.send, lambda m: (real(m), setattr(r.svc, "_clock", broken))[0]

    def broken():
        if clock == "exit":
            raise KeyboardInterrupt
        return clock

    r.svc._audit = sink
    if clock == "exit":
        with pytest.raises(KeyboardInterrupt):
            r.svc.notify(note())
    else:
        r.svc.notify(note())
    (row,) = [e for e in rows if e["outcome"] == "sent"]
    assert row["at"] is None and row["at_unavailable"] is True and len(r.push.sent) == 1


def test_a_sink_that_edits_its_row_cannot_change_the_next_try():
    seen = []

    def sink(event):
        if event["outcome"] == "sent":
            seen.append(dict(event))
            event.clear()
            raise OSError

    r = rig(sink)
    r.svc.notify(note())
    assert len(seen) == 3 and seen[0] == seen[1] == seen[2] == r.alerts[0]["row"]


def test_lost_rows_of_two_companies_name_their_own():
    r = Rig(tenants=("t1", "t2"), audit=refusing("sent"))
    for t in ("t1", "t2"):
        r.opt_in("push", tenant=t)
        r.svc.notify(note(tenant_id=t))
    assert [a["row"]["tenant_id"] for a in r.alerts] == ["t1", "t2"]


# --- #918: claims and units given back by attempt ----------------------------------------------------------------------
@pytest.mark.parametrize("error", [OSError, KeyboardInterrupt])
def test_a_claim_that_was_written_although_the_call_failed_is_given_back(error):
    r = only("whatsapp")
    real = r.claims.claim

    def cut_off(*a):
        real(*a)
        raise error

    r.claims.claim = cut_off
    if error is OSError:
        assert send(r).reason == "store_unavailable"
    else:
        with pytest.raises(error):
            send(r)
    r.claims.claim = real
    assert r.claims.claimed == set() and send(r).status == "sent" and len(r.calls) == 1


@pytest.mark.parametrize("error", [OSError, KeyboardInterrupt])
def test_a_unit_that_was_reserved_although_the_call_failed_is_given_back(error):
    r = only("whatsapp")
    real = r.budget.reserve

    def cut_off(*a):
        real(*a)
        raise error

    r.budget.reserve = cut_off
    if error is OSError:
        assert send(r).reason == "budget_exhausted"
    else:
        with pytest.raises(error):
            send(r)
    assert used(r) == 0
    r.budget.reserve = real
    assert send(r).status == "sent"


def test_the_first_exit_counts_when_the_budget_and_the_log_both_raise_one(monkeypatch):
    r = only("whatsapp")
    r.svc._audit = raiser(OSError)
    r.budget.release, r.claims.release = raiser(SystemExit), raiser(OSError)
    monkeypatch.setattr(logging.getLogger("seshna.channels"), "critical", raiser(KeyboardInterrupt))
    with pytest.raises(SystemExit):
        send(r)
    assert r.calls == [] and channels.TABLE
