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
        assert limited.later("a", print) is False
    assert not limited._out and not limited._late and not limited._kept and limited.call("a", lambda: 1) == 1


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


def takes(limited, go, places=L.MOST_OF_ONE):
    """That many calls of one company, all still in time, until the test lets them go."""
    asked = []
    for _ in range(places):
        in_a_thread(lambda: limited.call("a", lambda: (asked.append(1), go.wait())))
    until(lambda: len(asked) == places)
    return asked


def refusal(limited):
    with pytest.raises(L.NotAsked) as got:
        limited.call("a", lambda: 1)
    return str(got.value)


def test_one_company_never_has_more_than_its_share_of_the_places_and_the_others_go_on(go):
    limited, refused = Limited(LONG), []
    asked = takes(limited, go)
    limited.limit_s = SHORT
    more = [in_a_thread(lambda: refused.append(refusal(limited))) for _ in range(100)]
    until(lambda: len(refused) == len(more))
    assert len(asked) == L.MOST_OF_ONE and set(refused) == {"too many calls of this company at the same moment"}
    limited.limit_s = LONG
    assert limited.call("b", lambda: "b") == "b" and 10 * L.MOST_OF_ONE < L.MOST_LATE
    go.set()
    until(lambda: not limited._out)
    assert limited.call("a", lambda: "a") == "a"


def test_one_call_too_many_waits_for_a_place_as_long_as_none_is_late(go):
    limited = Limited(LONG)
    takes(limited, go)
    more = [in_a_thread(lambda n=n: limited.call("a", lambda: n)) for n in range(5)]
    time.sleep(10 * SHORT)
    assert all(t.is_alive() for t, _ in more) and limited._out == {"a": L.MOST_OF_ONE}
    go.set()
    for n, (t, said) in enumerate(more):
        t.join(LONG)
        assert said == [n]
    until(lambda: not limited._out)                               # a place is free a moment after the answer is there
    assert not limited._late


def test_who_waits_for_a_place_is_refused_as_soon_as_one_of_the_others_is_late(go):
    limited, last = Limited(LONG), []
    takes(limited, go, L.MOST_OF_ONE - 1)
    limited.limit_s = 10 * SHORT

    def late():
        with pytest.raises(TimeoutError, match="not back in time"):
            limited.call("a", lambda: (last.append(1), go.wait()))
    in_a_thread(late)
    until(lambda: last)
    limited.limit_s = LONG
    t, said = in_a_thread(lambda: refusal(limited))
    t.join(LONG / 2)
    assert said == ["an earlier call of this company was not back in time"]


def test_a_wait_for_a_place_costs_a_round_one_limit_too(go):
    limited = Limited(LONG)
    takes(limited, go)
    with limited.round():
        limited.limit_s = SHORT
        assert "at the same moment" in refusal(limited)
        limited.limit_s = LONG
        t, said = in_a_thread(lambda: refusal(limited))
        t.join(LONG / 2)
        assert said == ["an earlier call of this company was not back in time"], "it does not wait again in this round"
    go.set()
    until(lambda: not limited._out)
    assert limited.call("a", lambda: 1) == 1


def test_the_wait_for_a_place_and_the_call_have_one_limit_together(go, monkeypatch):
    limited, now, waits = Limited(LONG), [0.0], []
    takes(limited, go)

    def sleep(_):
        now[0] += 7
        go.set()
        until(lambda: not limited._out)

    class Event(threading.Event):
        def wait(self, timeout=None):
            waits.append(timeout)
            return super().wait(LONG)
    monkeypatch.setattr(L, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=sleep), raising=False)
    monkeypatch.setattr(L, "threading", SimpleNamespace(**vars(threading) | {"Event": Event}))
    assert limited.call("a", lambda: 1) == 1 and waits == [LONG - 7]


def test_an_audit_that_is_slow_but_well_refuses_none_of_many_changes_at_once(go):
    events = []
    s = scheduler(ScheduleStore.in_memory(), Clock(0), events)
    sch = s.create(OWNER, **ROOM)
    s._emit, s._sink.limit_s, count = lambda record: (go.wait(), events.append(record)), LONG, len(events)

    def refused(n):
        s.audit({"type": "agent.run_refused", "tenant_id": "t_acme", "subject": sch.id, "data": {"n": n}}, later=True)
        return "written"
    many = [in_a_thread(lambda n=n: refused(n)) for n in range(L.MOST_OF_ONE + 10)]
    until(lambda: s._sink._out.get("t_acme") == L.MOST_OF_ONE)
    go.set()
    for t, _ in many:
        t.join(LONG)
    assert [said for _, said in many] == [["written"]] * len(many) and not s._sink._late and not s._sink._kept
    assert sorted(e["data"]["n"] for e in events[count:]) == list(range(len(many))), "each once"


def test_what_is_to_follow_is_written_once_after_the_last_late_call_and_in_order(go):
    """Two calls that two threads made at the same moment, both late."""
    limited, said, second = Limited(SHORT), [], threading.Event()

    def asks(event, name):
        with pytest.raises(TimeoutError, match="not back in time"):
            limited.call("a", lambda: (event.wait(), said.append(name)))
    both = threading.Barrier(2)

    def both_have_asked():                                        # neither has gone out, so neither is late for the other
        limited._lock.release()
        both.wait(LONG)
        return limited._lock.acquire()
    real, limited._place = limited._place, both_have_asked
    threads = [in_a_thread(lambda e=e, n=n: asks(e, n))[0] for e, n in ((go, "first"), (second, "second"))]
    for t in threads:
        t.join(LONG)
    limited._place, limited.limit_s = real, LONG
    assert limited._late == {"a": 2}
    for n in range(3):
        assert limited.later("a", said.append, n)
    go.set()
    until(lambda: limited._late == {"a": 1})
    assert said == ["first"], "one of them is still out"
    second.set()
    until(lambda: not limited._late)
    assert said == ["first", "second", 0, 1, 2] and not limited._kept and limited.call("a", lambda: 1) == 1


def test_what_is_to_follow_goes_out_at_once_when_nothing_is_out_and_keeps_the_company_to_one_thread(go):
    limited, said = Limited(LONG), []
    assert limited.later("a", lambda: (go.wait(), said.append("one")))
    with pytest.raises(L.NotAsked, match="earlier call"):
        limited.call("a", lambda: 1)
    assert limited.later("a", lambda: 1 / 0) and limited.later("a", said.append, "three")
    assert limited.call("b", lambda: "b") == "b" and said == []
    go.set()
    until(lambda: not limited._late)
    assert said == ["one", "three"], "one that fails does not keep the next from going out"


def test_what_is_to_follow_has_a_limit_and_says_so(go, monkeypatch):
    monkeypatch.setattr(L, "MOST_KEPT", 2)
    limited = Limited(LONG)
    given_up(limited, "a", go.wait)
    assert [limited.later("a", print) for _ in range(3)] == [True, True, False]
    monkeypatch.setattr(L, "MOST_LATE", 1)
    assert limited.later("b", print) is False, "no place for one more thread"


def test_the_records_of_lost_drafts_are_kept_while_an_earlier_one_is_late_and_one_that_went_out_is_not_kept_twice(go):
    events = []
    s = scheduler(ScheduleStore.in_memory(), Clock(0), events)
    sch = s.create(OWNER, **ROOM)
    s._emit, s._sink.limit_s, count = lambda record: (go.wait(), events.append(record)), SHORT, len(events)
    with pytest.raises(TimeoutError, match="not back in time"):
        s.audit({"type": "agent.run_refused", "tenant_id": "t_acme", "subject": sch.id, "data": {}}, later=True)
    assert not s._sink._kept, "it is out already and may still be written"
    run = S.RunRecord("srun_1", sch.id, 0, "completed", drafts=({"tool": "x"},), tenant_id="t_acme")
    s._left_behind([run, S.replace(run, run_id="srun_2")], {"srun_1": (sch, None), "srun_2": (sch, None)}, 0)
    go.set()
    until(lambda: not s._sink._late)
    assert [(e["type"], e["data"].get("run_id"), e["data"].get("withheld")) for e in events[count:]] == [
        ("agent.run_refused", None, None), ("agent.run_failed", "srun_1", None), ("agent.run_failed", "srun_2", 1)]
