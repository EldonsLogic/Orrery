"""PLT-038: an event refused for good becomes a dead letter that holds up its own record only, and R-OUTBOX reports
waiting events, dead letters and sequence gaps per tenant (record-ownership.md 4.4, 4.5 and 6.4). Made-up data."""
import re
import threading

import pytest

from test_scheduler import CFG, DAY, NIGHT_0200, ROOT, _findings, _setup, rc, sc, sys

from reconciliation import outbox, outbox_check as oc, owners  # noqa: E402

sys.path.insert(0, str(ROOT / "services" / "blueprint" / "events"))
import evstream  # noqa: E402  the reference event store, so the codes here are the real ones

T1, T2, SERVICE = "t_one", "t_two", "seshna.mappings"
PAYLOAD = "example-payload-value"
WAIT, DEAD, GAP = (T1, SERVICE, "R-OUTBOX"), "dead_letter", (T1, "event_store", "R-OUTBOX")
TIMES = outbox.MAX_REFUSALS


def NO_LOG(tenant_id, entry):
    """An audit store that takes every entry."""


def ev(name, record="r1", tenant=T1, **more):
    subject = None if record is None else {"entity": "mapping", "id": record}
    return {"event_id": name, "tenant_id": tenant, "subject": subject, "data": {"note": PAYLOAD}, **more}


class Refused(Exception):
    def __init__(self, code):
        super().__init__(f"{code}: {PAYLOAD}")
        self.code = code


class Sink:
    """An event store that answers each event id in `bad` with that error or value, and stores the others."""

    def __init__(self, **bad):
        self.bad, self.got, self.asked = bad, [], []

    def append(self, event):
        eid = event["event_id"]
        self.asked.append(eid)
        answer = self.bad.get(eid)
        if isinstance(answer, Exception):
            raise answer
        if eid in self.bad:
            return answer
        self.got += [eid] if eid not in self.got else []
        return {**event, "sequence": self.got.index(eid) + 1}


class Alerts(list):
    def __call__(self, kind, detail):
        self.append((kind, detail))


def store_with(*events, tenant=T1, service=SERVICE, at=100):
    store = outbox.ServiceStore(service, tenant, clock=lambda: at)
    for e in events:
        with store.transaction() as tx:
            tx.emit(e)
    return store


def relay(store, sink, times=1):
    alerts = Alerts()
    for _ in range(times):
        outbox.relay(store, sink, alerts)
    return alerts


def dead(store):
    return [r for r in store.report() if r["status"] == "dead"]


# --- a refusal for good --------------------------------------------------------------------------------------
def test_an_event_refused_for_good_becomes_a_dead_letter_and_other_records_go_on():
    store = store_with(ev("a1"), ev("b1", "r2"), ev("n1", None), ev("b2", "r2"))
    sink = Sink(a1=Refused("EVS-DATA-001"))
    first = relay(store, sink)
    assert sink.got == ["b1", "n1", "b2"], "the others do not wait for the last refusal"
    own = {"service": SERVICE, "tenant_id": T1, "event_id": "a1", "reason": "EVS-DATA-001"}
    assert first == [("outbox_event_refused", own)] and dead(store) == []
    assert relay(store, sink, TIMES - 1)[-1] == ("outbox_dead_letter", own)
    assert dead(store) == [{"tenant_id": T1, "event_id": "a1", "status": "dead", "written_at": 100,
                            "reason": "EVS-DATA-001", "dead_at": 100}]
    asked = len(sink.asked)
    assert relay(store, sink) == [] and len(sink.asked) == asked, "a dead letter is not sent again by itself"


def test_a_later_event_never_overtakes_a_refused_one_of_its_own_record():
    store = store_with(ev("a1"), ev("a2"), ev("b1", "r2"), ev("a3"))
    sink = Sink(a1=Refused("EVS-DATA-001"))
    relay(store, sink, TIMES + 2)
    assert sink.got == ["b1"] and set(sink.asked) == {"a1", "b1"}
    assert [r["event_id"] for r in store.report() if r["status"] == "pending"] == ["a2", "a3"]
    with store.transaction() as tx:
        tx.emit(ev("a4"))
    sink.bad = {}
    relay(store, sink)
    assert sink.got == ["b1"], "only the release of the dead letter lets its record go on"
    store.requeue("a1", "staff_7", NO_LOG)
    relay(store, sink)
    assert sink.got == ["b1", "a1", "a2", "a3", "a4"] and store.report() == []


def test_a_released_event_has_all_its_tries_again_and_only_a_dead_letter_can_be_released():
    store = store_with(ev("a1"), ev("a2"))
    sink = Sink(a1=Refused("EVS-DATA-001"))
    relay(store, sink, TIMES)
    store.requeue("a1", "staff_7", NO_LOG)
    assert relay(store, sink)[0][0] == "outbox_event_refused" and dead(store) == []
    for name in ("a1", "a2", "unknown"):
        with pytest.raises(ValueError):
            store.requeue(name, "staff_7", NO_LOG)


def test_an_event_without_a_record_holds_up_no_other():
    store, sink = store_with(ev("n1", None), ev("n2", None)), Sink(n1=Refused("EVS-DATA-001"))
    relay(store, sink, TIMES + 1)
    assert sink.got == ["n2"] and len(dead(store)) == 1


def test_the_same_record_id_in_another_tenant_is_not_held():
    one, two, sink = store_with(ev("a1")), store_with(ev("z1", tenant=T2), tenant=T2), Sink(a1=Refused("EVS-DATA-001"))
    relay(one, sink, TIMES)
    assert relay(two, sink) == [] and sink.got == ["z1"]


def test_the_number_of_refusals_is_the_one_of_the_engine_outbox():
    code = (ROOT / "apps/engine/change_engine/change_engine/adapter/record_events.py").read_text()
    assert re.search(r"^_MAX_DELIVERY_ATTEMPTS = (\d+)$", code, re.M)[1] == str(TIMES)


# --- a fault that can pass -----------------------------------------------------------------------------------
@pytest.mark.parametrize("fault, name", [
    (ConnectionError(PAYLOAD), "ConnectionError"), (TimeoutError(), "TimeoutError"), (Refused(503), "Refused"),
    (Refused("HTTP-503"), "Refused"), (Refused("EVS-DATA-001 " + PAYLOAD), "Refused"), (None, "BadAcknowledgement"),
    ({"event_id": "a1", "tenant_id": T1}, "BadAcknowledgement"),
    ({"event_id": "a1", "tenant_id": T1, "sequence": True}, "BadAcknowledgement"),
    ({"event_id": "a1", "tenant_id": T1, "sequence": 0}, "BadAcknowledgement"),
    ({"event_id": "a2", "tenant_id": T1, "sequence": 1}, "BadAcknowledgement"),
    ({"event_id": "a1", "tenant_id": T2, "sequence": 1}, "BadAcknowledgement")])
def test_a_passing_fault_is_tried_again_and_never_a_dead_letter(fault, name):
    store, sink = store_with(ev("a1"), ev("b1", "r2")), Sink(a1=fault)
    alerts = relay(store, sink, 3 * TIMES)
    assert alerts == [("outbox_send_failed", {"service": SERVICE, "tenant_id": T1, "event_id": "a1",
                                              "error": name})] * 3 * TIMES
    assert dead(store) == [] and sink.got == [], "the event store is down: nothing else is sent into it"
    sink.bad = {"a1": Refused("EVS-DATA-001")}
    relay(store, sink, TIMES - 1)
    assert dead(store) == [], "faults do not count as refusals"
    sink.bad = {}
    assert relay(store, sink) == [] and sink.got == ["b1", "a1"]


def test_an_event_whose_cause_is_not_stored_yet_waits_and_is_never_a_dead_letter():
    store = store_with(ev("a1"), ev("a2"), ev("b1", "r2"))
    sink = Sink(a1=Refused("EVS-CAUSE-001"))
    assert relay(store, sink, 3 * TIMES)[-1][0] == "outbox_event_refused"
    assert dead(store) == [] and sink.got == ["b1"], "it holds up its own record only"
    sink.bad = {}
    relay(store, sink)
    assert sink.got == ["b1", "a1", "a2"]


def test_a_store_that_fails_while_a_result_is_written_stops_the_relay(monkeypatch):
    store, sink = store_with(ev("a1"), ev("b1", "r2")), Sink()

    def broken(*_):
        raise OSError
    monkeypatch.setattr(store, "mark_sent", broken)
    with pytest.raises(OSError):
        relay(store, sink)
    monkeypatch.undo()
    assert sink.got == ["a1"] and len(store.pending()) == 2
    assert relay(store, sink) == [] and sink.got == ["a1", "b1"], "the relay is free again, nothing is stored twice"


def test_an_alert_channel_that_is_down_does_not_hold_up_other_records():
    store, sink = store_with(ev("a1"), ev("b1", "r2")), Sink(a1=Refused("EVS-DATA-001"))

    def down(*_):
        raise OSError
    with pytest.raises(OSError):
        outbox.relay(store, sink, down)
    assert sink.got == ["b1"]


def test_one_relay_at_a_time_per_store():
    store, inside = store_with(ev("a1")), []

    class Slow(Sink):
        def append(self, event):
            inside.append(outbox.relay(store, Sink(), Alerts()))  # a second relay while the first one sends
            return super().append(event)
    assert outbox.relay(store, Slow(), Alerts()) == 1 and inside == [0]


@pytest.mark.parametrize("subject", ["r1", {}, {"entity": "mapping"}, {"entity": "", "id": "r1"},
                                     {"entity": "mapping", "id": 7}])
def test_an_event_whose_record_cannot_be_read_is_refused_at_write_time(subject):
    store = store_with()
    with pytest.raises(ValueError):
        with store.transaction() as tx:
            tx.put("S4", "r1", {})
            tx.emit(ev("a0"))
            tx.emit({**ev("a1"), "subject": subject})
    assert store.outbox == [] and store.records == {}


def test_the_reference_event_store_refuses_and_accepts_as_the_relay_reads_it():
    ctx = evstream.Context(tenant_id=T1, actor_kind="user", actor_id="u_1", service="mappings", correlation_id="c1")

    def make(record, **more):
        return evstream.build_event(ctx, "mapping.updated", {"changed": ["code"]},
                                    subject={"entity": "mapping", "id": record}, **more)
    bad, cause = make("r1"), make("r3")
    bad["data"] = {"whole_record": {"note": PAYLOAD}}
    effect, events = make("r2", causation_id=cause["event_id"]), evstream.MemoryStore()
    mine, other = store_with(bad, effect), store_with(cause, service="seshna.consent")
    alerts = relay(mine, events, TIMES)
    assert [r["event_id"] for r in dead(mine)] == [bad["event_id"]]
    assert {d["reason"] for _, d in alerts} == {"EVS-DATA-004", "EVS-CAUSE-001"}
    assert relay(other, events) == relay(mine, events) == []
    assert [e["event_id"] for e in events.read(T1)] == [cause["event_id"], effect["event_id"]]


# --- R-OUTBOX ------------------------------------------------------------------------------------------------
class Gaps:
    def __init__(self, **by_tenant):
        self.by_tenant = by_tenant

    def gaps(self, tenant_id):
        return self.by_tenant.get(tenant_id, [])


def checks(*tenants, events=None, **cfg):
    """A scheduler with the checks of each (tenant, sources), at two in the night."""
    s, clock, alerts = _setup(**cfg)
    clock.t = NIGHT_0200
    for tenant, sources in tenants:
        oc.enrol(s, tenant, sources, events or Gaps())
    return s, clock, alerts


def journaled(s, key):
    return {e["key"]: e for e in s.journal.entries(*key[:2])}


def test_it_reports_age_dead_letters_and_gaps_per_tenant_and_source():
    store = store_with(ev("a1"), ev("a2"), ev("b1", "r2"), at=NIGHT_0200 - 2 * 3600)
    relay(store, Sink(a1=Refused("EVS-DATA-001"), b1=Refused("EVS-DATA-005")), TIMES)
    s, _, alerts = checks((T1, [store]), (T2, [store_with(tenant=T2)]), events=Gaps(**{T1: [(3, 5), (9, 9)]}))
    assert set(s.tick().values()) == {"ok"}
    own = {"tenant_id": T1, "account": SERVICE}
    assert sorted(alerts, key=lambda a: a[0]) == [
        (DEAD, {**own, "key": "dead_letters", "dead": 2}),
        ("outbox_aged", {**own, "key": "waiting", "waiting": 1, "oldest_seconds": 7200, "unreadable_times": 0}),
        ("sequence_gap", {"tenant_id": T1, "account": "event_store", "key": "sequence", "gaps": 2, "missing": 4,
                          "first_missing": 3})]
    assert journaled(s, WAIT)["dead_letters"]["reasons"] == {"EVS-DATA-001": 1, "EVS-DATA-005": 1}
    assert {e["result"] for e in journaled(s, (T2, SERVICE)).values()} == {"clear"}
    assert PAYLOAD not in repr((alerts, s.journal.rows, store.report()))
    assert owners.FACTS["S8"] == (oc.EVENT_STORE, frozenset({oc.MODULE}))


def test_a_recent_event_is_no_alert_and_a_solved_problem_ends():
    store = store_with(ev("a1"), at=NIGHT_0200 - oc.MAX_WAIT_SECONDS)
    s, clock, alerts = checks((T1, [store]))
    s.tick()
    assert alerts == [] and journaled(s, WAIT)["waiting"]["figures"]["oldest_seconds"] == oc.MAX_WAIT_SECONDS
    clock.t += DAY
    s.tick()
    assert [k for k, _ in alerts] == ["outbox_aged"]
    relay(store, Sink())
    alerts.clear()
    clock.t += DAY
    s.tick()
    clock.t += 3 * DAY
    s.tick()
    assert alerts == [], "and it is not alerted as an old discrepancy either"


def test_it_can_run_every_hour_in_a_scheduler_of_its_own():  # record-ownership.md section 8 point 11 (b)
    s, clock, alerts = checks((T1, [store_with(ev("a1"), at=NIGHT_0200)]), cadence_seconds=3600, lease_ttl_seconds=1800)
    for _ in range(3):
        assert set(s.tick().values()) == {"ok"} and s.tick() == {}
        clock.t += 3600
    assert [(k, d["oldest_seconds"]) for k, d in alerts] == [("outbox_aged", 7200)], "an hour is allowed, two are not"
    assert s.check_missed() == []


@pytest.mark.parametrize("hanging, healthy", [("event_store", SERVICE), (SERVICE, "event_store")])
def test_a_store_that_hangs_for_every_tenant_is_waited_for_twice(hanging, healthy, monkeypatch):
    go, events, tenants = threading.Event(), Gaps(), [f"t_{n}" for n in range(5)]
    if hanging == SERVICE:
        monkeypatch.setattr(outbox.ServiceStore, "report", lambda _: go.wait(60) and [])
    else:
        events.gaps = lambda tenant_id: go.wait(60) and []
    s, _, alerts = checks(*((t, [store_with(tenant=t)]) for t in tenants), events=events, collector_limit_seconds=0.5)
    status = s.tick()
    go.set()
    assert [status[(t, healthy, "R-OUTBOX")] for t in tenants] == ["ok"] * 5
    assert sorted(d["error"] for _, d in alerts) == ["CollectorTimeout"] * 2 + ["ProviderDown"] * 3


def test_a_problem_that_stays_is_alerted_as_aged():
    s, clock, alerts = checks((T1, []), events=Gaps(**{T1: [(2, 2)]}))
    for _ in range(3):
        s.tick()
        clock.t += DAY
    assert [d["age"] for k, d in alerts if k == "aged_discrepancy"] == [2 * DAY]


@pytest.mark.parametrize("at", [None, "100", True, NIGHT_0200 + CFG.skew_seconds + 1])
def test_an_event_whose_time_cannot_be_used_counts_as_too_old(at):
    s, _, alerts = checks((T1, [store_with(ev("a1"), at=at)]))
    s.tick()
    assert [(k, d["unreadable_times"]) for k, d in alerts] == [("outbox_aged", 1)]


class Broken:
    """A source or event store whose answer is `answer`; an exception is raised."""
    service, tenant_id = SERVICE, T1

    def __init__(self, answer):
        self.answer = answer

    def report(self, *_):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer
    gaps = report


ROW = {"tenant_id": T1, "event_id": "a1", "status": "pending", "written_at": 1, "reason": None, "dead_at": None}


@pytest.mark.parametrize("answer", [OSError(PAYLOAD), None, {}, [None], [{**ROW, "tenant_id": T2}],
                                    [{**ROW, "status": "gone"}], [{"tenant_id": T1}]])
def test_an_outbox_that_does_not_answer_is_a_failed_check(answer):
    fails(WAIT, *checks((T1, [Broken(answer)])))


@pytest.mark.parametrize("answer", [OSError(PAYLOAD), None, {}, [None], [(5, 3)], [(0, 1)], [(1, "2")], [(1, 2.5)],
                                    [(True, 2)], [(1, 2, 3)]])
def test_an_event_store_that_does_not_answer_is_a_failed_check(answer):
    fails(GAP, *checks((T1, [store_with()]), events=Broken(answer)))


def fails(key, s, clock, alerts):
    """The check at `key` ends as a failure, never as "nothing found"; the tenant's other check still runs."""
    status = s.tick()
    assert status.pop(key) == "failed" and set(status.values()) == {"ok"}
    [(kind, detail)] = alerts
    assert kind == "job_failed" and PAYLOAD not in repr(detail) and T2 not in repr(detail)
    assert s.journal.verify(*key[:2]) == 0 and s.ledger.last_success(key) is None


def test_an_outbox_that_hangs_is_over_the_time_limit_and_holds_up_no_other_check():
    go, hanging = threading.Event(), Broken([])
    hanging.report = lambda: go.wait(60) or []
    s, _, alerts = checks((T1, [hanging, store_with(service="seshna.consent")]), collector_limit_seconds=0.2)
    s.enrol(T2, "a", "R-PAY", _findings([])[0])
    status = s.tick()
    go.set()
    assert status.pop(WAIT) == "failed" and list(status.values()) == ["ok"] * 3
    assert [(k, d["error"]) for k, d in alerts] == [("job_failed", "CollectorTimeout")]


def test_an_outbox_of_another_tenant_is_never_enrolled():
    s, _, _ = _setup()
    with pytest.raises(sc.ReconcileError):
        oc.enrol(s, T1, [store_with(), store_with(tenant=T2)], Gaps())
    for wait in (None, -1, "60"):
        with pytest.raises(sc.ReconcileError):
            oc.enrol(s, T1, [store_with()], Gaps(), wait)
    assert s.ledger.rows == {}


def unnamed():
    store = store_with()
    store.service = ""
    return store


@pytest.mark.parametrize("sources", [
    [store_with(), store_with(service="seshna.consent"), store_with()], [store_with(), unnamed()]])  # twice, no name
def test_the_checks_of_a_tenant_are_enrolled_all_or_none(sources):  # partner side's review of #1023, F6
    s, _, _ = _setup()
    with pytest.raises(sc.ReconcileError):
        oc.enrol(s, T1, sources, Gaps())
    assert s.ledger.rows == {} and s._collectors == {}
    oc.enrol(s, T1, sources[:1], Gaps())
    assert set(s.tick()) == {WAIT, GAP}


def test_a_ledger_that_fails_half_way_enrols_no_check_and_the_next_try_enrols_all(monkeypatch):
    s, clock, alerts = _setup()
    put, calls = s.ledger.enrol, []

    def fails_once(key, at):
        calls.append(key)
        if len(calls) == 2:
            raise OSError
        put(key, at)
    monkeypatch.setattr(s.ledger, "enrol", fails_once)
    with pytest.raises(OSError):
        oc.enrol(s, T1, [store_with()], Gaps())
    assert s.tick() == {}, "no job runs"
    clock.t += 2 * DAY
    assert s.check_missed() == calls[:1], "what the ledger holds already is reported as missed, never forgotten"
    oc.enrol(s, T1, [store_with()], Gaps())
    assert set(s.tick()) == {WAIT, GAP}


def test_a_reason_that_is_not_a_code_is_not_repeated():
    s, _, alerts = checks((T1, [Broken([{**ROW, "status": "dead", "reason": PAYLOAD}])]))
    s.tick()
    assert journaled(s, WAIT)["dead_letters"]["reasons"] == {"other": 1}
    assert PAYLOAD not in repr((alerts, s.journal.rows))


@pytest.mark.parametrize("figures", [{"dead": PAYLOAD}, {"dead": True}, {"dead": None}])
def test_an_alert_carries_whole_numbers_only(figures):
    journal, alerts = _setup()[0].journal, Alerts()
    with pytest.raises(rc.ReconcileError):
        run_one(figures, journal, alerts)
    assert journal.rows == {} and alerts == []
    run_one({"tenant_id": 7, "dead": 1}, journal, alerts)
    assert alerts == [(DEAD, {"tenant_id": T1, "account": SERVICE, "key": "k", "dead": 1})]


def run_one(figures, journal, alerts):
    finding = {"tenant_id": T1, "account": SERVICE, "key": "k", "result": rc.DEAD_LETTER, "figures": figures}
    rc.run_job(T1, SERVICE, "R-OUTBOX", [finding], rc.JournalState(0), 10, journal, None, alerts, DAY)
