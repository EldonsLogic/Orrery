"""OPR-013 (ADR-0173 item 9, Proposed): what the scheduler waits for in the middle of a round has a limit, for each company
apart. Nothing here depends on the speed of the machine: a hanging call hangs until the test lets it go."""
import threading
import time
from types import SimpleNamespace

import pytest

from runtime import limited as L
from runtime import schedule as S
from runtime.limited import Limited
from runtime.schedule_store import ScheduleStore
from schedule_worker import scheduler
from test_schedule import OWNER, SPEC, Clock, digest_agent
from test_schedule_tell import OTHER

LONG, SHORT = 60, 0.05
ROOM = SPEC | {"period_cap": 50_000}


@pytest.fixture
def go():
    event = threading.Event()
    yield event
    event.set()


def until(true):
    over = time.monotonic() + LONG
    while not true():
        assert time.monotonic() < over, "it never came"
        time.sleep(0.005)


def in_a_thread(act):
    said = []
    t = threading.Thread(target=lambda: said.append(act()), daemon=True)
    t.start()
    return t, said


def given_up(limited, tenant, ask):
    def asks():
        with pytest.raises(TimeoutError, match="not back in time"):
            limited.call(tenant, ask)
        return "given up"
    limited.limit_s = SHORT
    t, said = in_a_thread(asks)
    t.join(LONG)
    assert said == ["given up"]
    limited.limit_s = LONG


def test_a_slow_call_gets_its_whole_time_and_the_others_of_its_company_do_not_wait_for_it(go):
    limited = Limited(LONG)
    slow = [in_a_thread(lambda n=n: limited.call("a", lambda: (go.wait(), n)[1])) for n in range(10)]
    assert limited.call("a", lambda: "at once") == "at once"
    go.set()
    for n, (t, said) in enumerate(slow):
        t.join(LONG)
        assert said == [n]


def test_an_answer_that_is_there_when_the_time_is_over_counts(monkeypatch):
    class Event(threading.Event):
        def wait(self, timeout=None):
            assert super().wait(LONG)
            return False
    monkeypatch.setattr(L, "threading", SimpleNamespace(**vars(threading) | {"Event": Event}))
    limited = Limited(SHORT)
    assert limited.call("a", lambda: "written") == "written" and limited.call("a", lambda: 2) == 2


def test_a_hang_keeps_one_thread_however_many_rounds_pass_and_others_are_served(go):
    limited, asked = Limited(LONG), []

    def hangs():
        asked.append(1)
        go.wait()
        return "late"
    with limited.round():
        given_up(limited, "a", hangs)
    for _ in range(50):
        with limited.round():
            with pytest.raises(TimeoutError, match="earlier call"):
                limited.call("a", hangs)
            assert limited.call("b", lambda: "b") == "b"
    assert len(asked) == 1
    go.set()
    until(lambda: not limited._late)
    assert limited.call("a", lambda: "new") == "new", "its own answer, not the late one"


def test_a_company_that_answers_just_too_late_costs_one_limit_in_a_round(go):
    limited = Limited(LONG)
    with limited.round():
        given_up(limited, "a", go.wait)
        go.set()
        until(lambda: not limited._late)
        for _ in range(3):
            with pytest.raises(TimeoutError, match="earlier call"):
                limited.call("a", lambda: 1)
    assert limited.call("a", lambda: 1) == 1


def test_outside_a_round_a_company_is_served_as_soon_as_its_late_call_is_back(go):
    limited = Limited(LONG)
    given_up(limited, "a", go.wait)
    go.set()
    until(lambda: not limited._late)
    assert limited.call("a", lambda: 1) == 1


def test_all_companies_together_have_a_limit_too(go, monkeypatch, caplog):
    monkeypatch.setattr(L, "MOST_LATE", 2)
    limited = Limited(LONG)
    given_up(limited, "a", go.wait)
    given_up(limited, "b", go.wait)
    with pytest.raises(TimeoutError, match="all companies"):
        limited.call("c", lambda: 1)
    assert "no place for a call" in caplog.text


def test_a_stop_signal_ends_the_wait_and_does_not_count_against_the_company(go, monkeypatch):
    cut = [SystemExit(0)]

    class Event(threading.Event):
        def wait(self, timeout=None):
            if cut:
                raise cut.pop()
            return super().wait(timeout)
    limited = Limited(LONG)
    monkeypatch.setattr(L, "threading", SimpleNamespace(**vars(threading) | {"Event": Event}))
    with pytest.raises(SystemExit):
        limited.call("a", go.wait)
    assert limited.call("a", lambda: "the end of the run") == "the end of the run"


@pytest.mark.parametrize("error", [OSError("x"), KeyboardInterrupt(), TimeoutError("its own")], ids=repr)
def test_what_the_call_raises_reaches_the_one_who_asked_and_refuses_nobody(error):
    def fails():
        raise error
    limited = Limited(LONG)
    with pytest.raises(type(error)) as got:
        limited.call("a", fails)
    assert got.value is error and limited.call("a", lambda: 1) == 1


def test_a_thread_that_cannot_start_leaves_no_trace(monkeypatch):
    limited = Limited(LONG)
    with monkeypatch.context() as m:
        m.setattr(threading.Thread, "start", lambda self: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            limited.call("a", lambda: 1)
    assert limited.call("a", lambda: 1) == 1


def test_a_channel_that_never_comes_back_holds_up_neither_the_round_nor_the_other_company(go, monkeypatch):
    """Any notifier, also one without limits of its own. `AppNotifier` is in tests/agentdefs/test_pilot_audit_hang.py."""
    told, out, clock, events = [], [], Clock(0), []

    class Channel:
        def notify(self, notice):
            if notice.tenant_id == "t_acme":
                out.append(notice)
                go.wait()
            told.append((notice.tenant_id, notice.notice_id))
    s = scheduler(ScheduleStore.in_memory(), clock, events, notifier=Channel())
    s.create(OWNER, **ROOM)
    s.create(OTHER, **ROOM)
    assert (s._sink.limit_s, s._channel.limit_s) == (S.AUDIT_TIMEOUT_S, S.NOTIFY_TIMEOUT_S)
    assert S.NOTIFY_TIMEOUT_S > 2 * S.AUDIT_TIMEOUT_S + 2.0, "`AppNotifier`: two looks into a store and one record"
    monkeypatch.setattr(S, "NOTICE_PASS_S", LONG)
    real = Limited.call
    s._sink.limit_s = LONG

    def call(self, tenant, ask, *args):
        if self is s._channel:
            self.limit_s = SHORT if tenant == "t_acme" else LONG
        return real(self, tenant, ask, *args)
    monkeypatch.setattr(Limited, "call", call)
    kept = []

    def rounds():
        for day in range(1, 5):
            clock.t = day * 86400
            kept.append(sorted((r.tenant_id, r.outcome, len(r.drafts)) for r in s.tick(digest_agent)))
    t, _ = in_a_thread(rounds)
    t.join(2 * LONG)
    assert not t.is_alive(), "one company holds up the clock of all"
    assert kept == [[("t_acme", "completed", 1), ("t_beta", "completed", 1)]] * 4
    assert len(out) == 1 and [tenant for tenant, _ in told] == ["t_beta"] * 4
    assert len(s.pending_notices("t_acme")) >= 1 and s.pending_notices("t_beta") == ()
