"""OPR-015 send guards: when it is certain that the adapter was never called, the claim and the reserved unit are given
back, so the redelivery sends the message; in every other case both are kept."""
import logging
import threading

import pytest
from channel_helpers import PASSED, LimitEvent, wait_until
from test_channels_in_flight import send, sending, settle, stuck

import channels.service as service_mod
from channels import NotSent, SendResult


def held(go, then=None):
    """A thread that runs only once `go` is set; `then` is raised by `start` after the thread has started."""
    class Held(threading.Thread):
        def run(self):
            go.wait(120)
            super().run()

        def start(self):
            super().start()
            if then:
                raise then("late start failure")

    return Held


def dead(error):
    class Dead(threading.Thread):
        def start(self):
            raise error("can't start new thread")

    return Dead


def raiser(error):
    def raises(*a):
        raise error("injected")

    return raises


def exit_at_the_attempt_row(r, error):
    """Only the row written before the send raises; returns the sink to put back."""
    audit = r.svc._audit
    r.svc._audit = lambda e: raiser(error)() if e["outcome"] == "attempt" else audit(e)
    return audit


def only(channel, **kw):
    """One channel with its one place to watch; `r.calls` grows with every call of the adapter."""
    r = stuck(free=("t1",), push=channel == "push", answer=lambda: SendResult("m-1", 1), **kw)
    target = r.push if channel == "push" else r.wa
    if channel == "push":
        real = target.send
        target.send = lambda m: r.calls.append("push") or real(m)
    r.svc._adapters = {channel: target}
    return r


def claimed(r, event="evt-1", channel="whatsapp"):
    return ("t1", event, "u1", channel) in r.claims.claimed


def used(r):
    return r.budget.used.get("t1", 0)


@pytest.mark.parametrize("channel", ["push", "whatsapp"])
@pytest.mark.parametrize("error", [RuntimeError, MemoryError, SystemExit])
def test_a_send_that_could_not_start_is_sent_by_the_redelivery(monkeypatch, error, channel):
    r = only(channel)
    with monkeypatch.context() as m:
        m.setattr(service_mod, "Thread", dead(error))
        if error is SystemExit:
            with pytest.raises(error):
                send(r, channel=channel)
        else:
            assert send(r, channel=channel).reason == "adapter_failed"
    assert r.calls == [] and not claimed(r, channel=channel) and used(r) == 0 and not r.svc._in_flight
    (row,) = [e for e in r.audit_log if e["channel"] == channel and e["outcome"] == "adapter_failed"]
    assert "units_reserved" not in row
    assert send(r, channel=channel).status == "sent" and len(r.calls) == 1 and used(r) == (channel == "whatsapp")


@pytest.mark.parametrize("error", [RuntimeError, OSError, ConnectionRefusedError, ValueError, TimeoutError, SystemExit])
def test_an_error_that_does_not_say_that_nothing_went_out_counts_as_maybe_sent(error):
    r = only("whatsapp")
    r.wa.send = raiser(error)
    assert (send(r).status, send(r).reason) == ("unknown", "duplicate") and claimed(r) and used(r) == 1
    (row,) = [e for e in r.audit_log if e["outcome"] == "outcome_unknown"]
    assert row["units_reserved"] == 1 and "injected" not in repr(r.audit_log)


def test_only_the_word_of_the_adapter_gives_the_unit_back():
    r = only("whatsapp")
    r.wa.send = raiser(NotSent)
    assert (send(r).reason, send(r).reason) == ("adapter_failed", "duplicate") and used(r) == 0


def test_a_start_that_fails_after_the_thread_started_never_sends_and_gives_back(monkeypatch):
    r, go = only("whatsapp"), threading.Event()
    with monkeypatch.context() as m:
        m.setattr(service_mod, "Thread", held(go, MemoryError))
        assert send(r).reason == "adapter_failed"
    assert not claimed(r) and used(r) == 0
    assert send(r).status == "sent"  # before the old thread has moved at all
    go.set()
    assert wait_until(lambda: not sending()) and len(r.calls) == 1 and used(r) == 1 and not r.svc._in_flight


@pytest.mark.parametrize("error", [KeyboardInterrupt, SystemExit])
def test_an_interrupt_before_the_started_thread_has_moved_cancels_it_and_gives_back(monkeypatch, error):
    class Interrupted(LimitEvent):
        def wait(self, timeout=None):
            raise error

    r, go = only("whatsapp"), threading.Event()
    with monkeypatch.context() as m:
        m.setattr(service_mod, "Thread", held(go))
        m.setattr(service_mod, "Event", Interrupted)
        with pytest.raises(error):
            send(r)
    go.set()
    assert wait_until(lambda: not sending()) and r.calls == []
    assert not claimed(r) and used(r) == 0 and not r.svc._in_flight
    assert r.outcomes("whatsapp") == ["attempt", "adapter_failed"]
    assert send(r).status == "sent" and len(r.calls) == 1


def test_giving_up_before_the_started_thread_has_moved_keeps_the_claim(monkeypatch):
    r, go = only("whatsapp", seconds=PASSED), threading.Event()
    monkeypatch.setattr(service_mod, "Thread", held(go))
    assert send(r).status == "unknown" and r.calls == []
    assert claimed(r) and used(r) == 1 and send(r).reason == "duplicate"
    go.set()
    assert wait_until(lambda: not sending()) and len(r.calls) == 1 and used(r) == 1 and not r.svc._in_flight


def test_a_start_that_fails_after_the_send_began_keeps_the_claim(monkeypatch):
    class Begun(threading.Thread):
        def start(self):
            super().start()
            wait_until(lambda: r.calls)
            raise MemoryError

    r = stuck(push=False)
    monkeypatch.setattr(service_mod, "Thread", Begun)
    assert send(r).status == "unknown" and claimed(r) and used(r) == 1
    assert send(r).reason == "duplicate"
    settle(r)
    assert len(r.calls) == 1


@pytest.mark.parametrize("channel", ["push", "whatsapp"])
@pytest.mark.parametrize("error", [KeyboardInterrupt, SystemExit])
def test_an_exit_during_the_attempt_audit_loses_nothing(error, channel):
    r = only(channel)
    audit = exit_at_the_attempt_row(r, error)
    with pytest.raises(error):
        send(r, channel=channel)
    assert r.calls == [] and not claimed(r, channel=channel) and used(r) == 0 and not r.svc._in_flight
    r.svc._audit = audit
    assert send(r, channel=channel).status == "sent" and len(r.calls) == 1


@pytest.mark.parametrize("path", ["exit in the attempt audit", "exit at the thread start"])
@pytest.mark.parametrize("broken", ["budget", "claims"])
@pytest.mark.parametrize("second", [OSError, KeyboardInterrupt])
def test_a_give_back_that_fails_does_not_hide_the_exit_or_stop_the_other(monkeypatch, second, broken, path):
    r = only("whatsapp")
    if path == "exit at the thread start":
        monkeypatch.setattr(service_mod, "Thread", dead(SystemExit))
    else:
        exit_at_the_attempt_row(r, SystemExit)
    getattr(r, broken).release = raiser(second)
    with pytest.raises(SystemExit):
        send(r)
    assert claimed(r) is (broken == "claims") and used(r) == (broken == "budget") and not r.svc._in_flight
    if path == "exit at the thread start":  # the row is still written, and shows a unit that stayed spent
        (row,) = [e for e in r.audit_log if e["outcome"] == "adapter_failed"]
        assert row.get("units_reserved", 0) == used(r)


def test_an_exit_from_a_give_back_alone_is_let_through_after_the_row(monkeypatch):
    r = only("whatsapp")
    monkeypatch.setattr(service_mod, "Thread", dead(MemoryError))
    r.budget.release = raiser(KeyboardInterrupt)
    with pytest.raises(KeyboardInterrupt):
        send(r)
    assert not claimed(r) and r.outcomes("whatsapp") == ["attempt", "adapter_failed"]


def test_an_exit_in_the_claim_leaves_the_claim_of_another_caller():
    r = only("whatsapp")
    r.claims.rows["t1", "evt-1", "u1", "whatsapp"] = "another attempt"
    r.claims.claim = raiser(SystemExit)
    with pytest.raises(SystemExit):
        send(r)
    assert claimed(r) and used(r) == 0


def test_an_exit_from_a_give_back_after_an_ordinary_refusal_is_let_through():
    r = only("whatsapp")
    exit_at_the_attempt_row(r, OSError)
    r.budget.release = raiser(KeyboardInterrupt)
    with pytest.raises(KeyboardInterrupt):
        send(r)
    assert r.calls == [] and not claimed(r) and used(r) == 1 and not r.svc._in_flight


def test_a_claim_that_cannot_be_given_back_is_logged_with_ids_only(caplog):
    secret = "https://push.example.test/abc +971500000000 message text"

    def broken(*a):
        raise OSError(secret)

    r = only("whatsapp")
    audit = exit_at_the_attempt_row(r, OSError)
    release, r.claims.release = r.claims.release, broken
    with caplog.at_level(logging.DEBUG, logger="seshna.channels"):
        assert send(r).reason == "audit_unavailable"
    (rec,) = [x for x in caplog.records if x.name == "seshna.channels"]
    assert rec.levelno == logging.CRITICAL and rec.exc_info is None and rec.stack_info is None
    assert rec.getMessage() == ("channel claim not given back, the message may never be sent: "
                                "tenant=t1 event=evt-1 channel=whatsapp")
    assert secret not in caplog.text
    r.svc._audit, r.claims.release = audit, release
    assert send(r).reason == "duplicate" and r.calls == []


def ended(r):
    """The refusal reason of one send, or the type of what it raised. A plain `except`: a `KeyboardInterrupt` that the
    test does not catch would stop the whole run instead of failing this test."""
    try:
        return send(r).reason
    except BaseException as e:
        return type(e)


@pytest.mark.parametrize("log_error", [OSError, KeyboardInterrupt])
@pytest.mark.parametrize("start_error", [MemoryError, SystemExit])
def test_a_broken_log_does_not_lose_the_row_or_hide_the_exit(monkeypatch, start_error, log_error):
    r = only("whatsapp")
    monkeypatch.setattr(service_mod, "Thread", dead(start_error))
    r.claims.release = raiser(OSError)
    monkeypatch.setattr(service_mod._LOG, "filters", [raiser(log_error)])
    exits = [e for e in (start_error, log_error) if not issubclass(e, Exception)]
    assert ended(r) == (exits[0] if exits else "adapter_failed")  # the first exit met is the one that goes up
    assert claimed(r) and used(r) == 0 and not r.svc._in_flight
    assert r.outcomes("whatsapp") == ["attempt", "adapter_failed"]


@pytest.mark.parametrize("stop, end", [(OSError, "audit_unavailable"), (SystemExit, SystemExit)])
def test_a_broken_log_does_not_replace_what_stopped_the_attempt_audit(monkeypatch, stop, end):
    r = only("whatsapp")
    exit_at_the_attempt_row(r, stop)
    r.claims.release = raiser(OSError)
    monkeypatch.setattr(service_mod._LOG, "filters", [raiser(RuntimeError)])
    assert ended(r) == end
    assert r.calls == [] and claimed(r) and used(r) == 0 and not r.svc._in_flight
