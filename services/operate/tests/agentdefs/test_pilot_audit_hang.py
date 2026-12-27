"""OPR-013 (ADR-0173 item 9, Proposed): the audit of one company gives no answer. The round still ends, the other company
keeps its drafts and its slots, and nothing of the first company happens without its record.

No test here depends on the speed of the machine: a call that hangs does so until the test lets it go, only on those a
limit runs, and every other call may take LONG."""
import threading
import time
from types import SimpleNamespace

import pytest

from agentdefs.desk import Bounded
from pilot_world import A, B, WHO, WHO_B
from runtime import kill_switch
from runtime import schedule as S
from runtime.limited import Limited
from test_pilot_host import world  # noqa: F401  (a fixture)

LONG = 60       # more than any step here takes on any machine: whoever waits this long is held up, not slow


@pytest.fixture
def hang(world, monkeypatch):  # noqa: F811
    """Two companies with one agent each. A record of A for which `sink.when` is true is not taken before `sink.go`; then
    it is written after all. `out` holds what went out and hung, `limits` what the scheduler waits for it."""
    sink = SimpleNamespace(when=lambda record: False, go=threading.Event(), out=[], limits=[], alerts=[])
    w = world

    def hangs(record):
        return record["tenant_id"] == A and sink.when(record)

    def emit(record):
        if hangs(record):
            sink.out.append(record)
            sink.go.wait()
        w.events.append(record)
    asked, ask = Bounded.call, Limited.call

    def limited(self, tenant, port, *args):
        given = self.limit_s
        if hung := isinstance(args[0], dict) and hangs(args[0]) and not sink.go.is_set():
            sink.limits.append(given)
        self.limit_s = 0.05 if hung else LONG
        try:
            return ask(self, tenant, port, *args)
        finally:
            self.limit_s = given
    monkeypatch.setattr(Limited, "call", limited)
    monkeypatch.setattr(Bounded, "call", lambda self, t, port, *a, timeout_s=None: asked(self, t, port, *a, timeout_s=LONG))
    monkeypatch.setattr(kill_switch, "LOOKUP_TIMEOUT_S", LONG)
    monkeypatch.setattr(S, "NOTICE_PASS_S", LONG)
    w.host = w.another_host(emit=emit, on_alert=lambda *a: sink.alerts.append(a))
    w.sink, w.a, w.b = sink, w.pilot(), w.pilot(WHO_B)
    yield w
    sink.go.set()


def tick(w):
    """One round, which has to end while the sink of A still hangs."""
    failed = []

    def work():
        try:
            w.host.tick()
        except BaseException as exc:
            failed.append(exc)
    round_ = threading.Thread(target=work, daemon=True)
    round_.start()
    round_.join(2 * LONG)
    assert not round_.is_alive(), "one company holds up the clock of all"
    assert failed == []


def until(true):
    over = time.monotonic() + LONG
    while not true():
        assert time.monotonic() < over, "it never came"
        time.sleep(0.005)


def last(w, who, sch):
    run = w.host.status(who, sch.id, "en")["runs"][-1]
    return run["outcome"], run["code"], run["drafts"]


def b_kept_its_work(w, runs=1):
    got = w.host.status(WHO_B, w.b.id, "en")["runs"]
    assert [r["outcome"] for r in got] == ["completed"] * runs and got[0]["drafts"] == 1
    assert len(w.host.drafts(WHO_B, w.b.id)) == 1
    ends = [e for e in w.events if e["tenant_id"] == B and e["type"] in ("agent.run_completed", "agent.run_failed")]
    assert [e["type"] for e in ends] == ["agent.run_completed"] * runs


def of_a(w, type_):
    return [e for e in w.events if e["tenant_id"] == A and e["type"] == type_]


def test_a_notice_whose_record_hangs_holds_up_nobody_and_stays_for_the_next_try(hang):
    w, sink = hang, hang.sink
    w.roles[(A, "u_owner")] = ("viewer",)
    sink.when = lambda record: record["type"] == "agent.notice_sent"
    tick(w)
    b_kept_its_work(w)
    assert w.host.status(WHO, w.a.id, "en")["state"] == "paused" and of_a(w, "agent.notice_sent") == []
    assert sink.alerts == [("audit_no_answer", A, w.a.id)] and sink.limits == [S.AUDIT_TIMEOUT_S]
    for _ in range(4):                                        # the tries go on, and none goes out beside the one that hangs
        w.later()
        tick(w)
    b_kept_its_work(w, 5)
    assert len(sink.out) == 1 and len(sink.alerts) == 1 and len(w.host._scheduler.pending_notices(A)) == 1


@pytest.mark.parametrize("type_", ["agent.run_started", "agent.tool_proposed", "agent.run_completed"])
def test_a_run_whose_record_hangs_hands_over_nothing_and_holds_up_nobody(hang, type_):
    w, sink = hang, hang.sink
    sink.when = lambda record: record["type"] == type_
    for days in range(1, 5):
        tick(w)
        b_kept_its_work(w, days)
        assert last(w, WHO, w.a) == ("failed", "audit_unavailable", 0) and w.host.drafts(WHO, w.a.id) == []
        w.later()
    assert len(sink.out) == 1, "one call of A is left waiting, however many rounds pass"
    assert sink.alerts == [("audit_no_answer", A, w.a.id)] and sink.limits[0] == S.AUDIT_TIMEOUT_S


def test_a_refusal_whose_record_hangs_holds_up_nobody(hang):
    w, sink = hang, hang.sink
    w.grants.pop((A, f"ag_{w.a.id}"))
    sink.when = lambda record: record["type"] == "agent.run_refused"
    tick(w)
    b_kept_its_work(w)
    assert len(sink.out) == 1 and sink.alerts == [("audit_no_answer", A, w.a.id)] and w.host.drafts(WHO, w.a.id) == []


def test_a_record_of_the_host_that_hangs_holds_up_nobody(hang):
    """The host writes one itself: that it could not keep the drafts of a finished run."""
    w, sink, real = hang, hang.sink, hang.inbox.put
    w.inbox.put = lambda tenant, *a: 1 / 0 if tenant == A else real(tenant, *a)
    sink.when = lambda record: "withheld" in record["data"]
    tick(w)
    b_kept_its_work(w)
    assert last(w, WHO, w.a) == ("failed", "platform_unavailable", 0) and w.host.drafts(WHO, w.a.id) == []
    assert len(sink.out) == 1 and sink.alerts == [("audit_no_answer", A, w.a.id)] and sink.limits == [S.AUDIT_TIMEOUT_S]


def test_a_record_that_is_written_after_all_changes_nothing_and_the_next_run_is_audited_again(hang):
    w, sink = hang, hang.sink
    sink.when = lambda record: record["type"] == "agent.run_completed"
    tick(w)
    late = sink.out[0]
    sink.go.set()
    until(lambda: not w.host._scheduler._sink._late)
    assert of_a(w, "agent.run_completed") == [late], "the sink wrote it when it could"
    assert last(w, WHO, w.a) == ("failed", "audit_unavailable", 0) and w.host.drafts(WHO, w.a.id) == []
    w.later()
    tick(w)
    ends = of_a(w, "agent.run_completed")
    assert len(ends) == 2 and ends[0]["data"]["run_id"] != ends[1]["data"]["run_id"], "one record for each run"
    assert last(w, WHO, w.a)[0] == "completed" and len(w.host.drafts(WHO, w.a.id)) == 4
    sink.go.clear()
    w.later()
    tick(w)
    assert len(sink.alerts) == 2, "a new outage is told again"


def test_the_alert_names_ids_only_and_comes_again_when_it_was_not_heard(hang, caplog):
    w, sink = hang, hang.sink
    w.host._scheduler._on_alert = lambda *a: (sink.alerts.append(a), 1 / 0)
    sink.when = lambda record: record["type"] == "agent.run_completed"
    tick(w)
    assert set(sink.alerts) == {("audit_no_answer", A, w.a.id)} and len(sink.alerts) > 1
    lines = [r.getMessage() for r in caplog.records if "was not written" in r.getMessage()]
    assert lines[0] == f"a record was not written in time: type=agent.run_completed tenant={A} schedule={w.a.id}"
    assert not any(word in caplog.text for word in ("Client", "77.00", "1250"))


def test_a_company_whose_audit_answers_just_too_late_costs_the_others_one_wait_in_a_round(hang, monkeypatch):
    w, sink, limited = hang, hang.sink, Limited.call
    w.pilot()                                                 # A has two agents, both due

    def just_too_late(self, tenant, port, *args):
        try:
            return limited(self, tenant, port, *args)
        except TimeoutError:                                  # given up: the answer comes a moment later
            sink.go.set()
            until(lambda: not self._late)
            sink.go.clear()
            raise
    monkeypatch.setattr(Limited, "call", just_too_late)
    sink.when = lambda record: record["type"] == "agent.run_started"
    for rounds in (1, 2):
        tick(w)
        b_kept_its_work(w, rounds)
        assert len(sink.out) == rounds, "asked once in each round, not once for each agent"
        assert of_a(w, "agent.run_failed") == [], "and nothing else of A goes out in that round"
        w.later()
