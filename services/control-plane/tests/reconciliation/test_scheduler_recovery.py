"""PLT-038, the "next slice" of the #937 review: a run that was cut off, an operation settled meanwhile, one provider
that hangs for many tenants, a run by hand and the watch for missed runs. Made-up data."""
import threading

import pytest

from test_scheduler import CFG, DAY, NIGHT_0200, Alerts, Clock, _findings, _setup, rc, sc

from reconciliation.fakes import FakeApprovals, FakeJournal, FakeLease, FakeRunLedger  # noqa: E402

KEY = ("t1", "a", "R-PAY")


def returned(s, go):
    """Let the given-up collectors answer, and wait until their threads are done."""
    go.set()
    with s._turn:
        assert s._turn.wait_for(lambda: not s._running, 30)


class Stop:
    """A collector whose run is cut off by a stop of the process in the first `cuts` calls."""

    def __init__(self, monkeypatch, s, cuts=1):
        self.calls, self.cuts = 0, cuts
        wait = s._turn.wait_for

        def wait_for(done, timeout):
            wait(done, timeout)
            if self.calls <= self.cuts:
                raise KeyboardInterrupt
        monkeypatch.setattr(s._turn, "wait_for", wait_for)

    def __call__(self, ctx):
        self.calls += 1
        return []


# --- 2. stop and restart -------------------------------------------------------------------------------------
def test_a_run_cut_off_by_a_stop_runs_once_more_the_same_night(monkeypatch):
    s, clock, alerts = _setup()
    clock.t = NIGHT_0200
    job = Stop(monkeypatch, s, cuts=2)
    s.enrol(*KEY, job)
    for _ in range(2):
        with pytest.raises(KeyboardInterrupt):
            s.tick()
        clock.t += 300
    assert s.tick() == {} and job.calls == 2, "a job that ends the process each time is not tried for ever"
    clock.t += DAY
    assert s.tick() == {KEY: "ok"}


def test_after_a_killed_process_a_new_one_runs_the_job_once_its_lease_is_over():
    clock, alerts = Clock(NIGHT_0200), Alerts()
    stores = (FakeJournal(), FakeApprovals(), FakeLease(), FakeRunLedger())
    stores[3].enrol(KEY, clock.t)
    stores[2].acquire("t1", "a", clock.t, CFG.lease_ttl_seconds)  # what a killed run leaves behind
    stores[3].record_attempt(KEY, clock.t)
    s, (collect, calls) = sc.Scheduler(CFG, *stores, alerts, clock), _findings([])
    s.enrol(*KEY, collect)
    clock.t += 300
    assert s.tick() == {KEY: "not_due"} and calls == [] and alerts == [], "the first run may still be going"
    clock.t += CFG.lease_ttl_seconds
    assert s.tick() == {KEY: "ok"}
    assert s.tick() == {} and len(calls) == 1 and alerts == []


def test_a_run_cut_off_last_night_and_not_repeated_leaves_one_normal_run_tonight(monkeypatch):
    s, clock, _ = _setup()
    clock.t = NIGHT_0200
    job = Stop(monkeypatch, s)
    s.enrol(*KEY, job)
    with pytest.raises(KeyboardInterrupt):
        s.tick()
    clock.t += DAY
    assert s.tick() == {KEY: "ok"} and s.tick() == {} and job.calls == 2


def test_a_run_that_failed_is_over_and_waits_for_the_next_night():
    s, clock, _ = _setup()

    def broken(ctx):
        raise OSError
    s.enrol(*KEY, broken)
    assert s.tick() == {KEY: "failed"}
    clock.t += 300
    assert s.tick() == {}


# --- 3. an operation settled while its run was cut off -------------------------------------------------------
def test_an_operation_settled_in_a_run_that_was_cut_off_is_asked_again():
    s, clock, alerts = _setup(max_age_seconds=DAY)
    clock.t, engine, cut = NIGHT_0200, {"k1": "unknown", "k2": "in_progress"}, []

    def operations(ctx):
        listed = [k for k, v in engine.items() if v in ("unknown", "in_progress")]
        got = rc.unknown_outcome_findings(ctx.tenant_id, ctx.account, ctx.module, listed, ctx.state, engine.get)
        if cut:
            engine.update(k1="completed", k2="not_applied")  # the engine settles both, the answer is lost
            raise OSError
        return got
    s.enrol("t1", "a", "R-OPS", operations)
    s.enrol("t1", "a", "R-PAY", _findings([])[0])  # another module of the same chain asks for none of them
    s.tick()
    clock.t += DAY
    cut.append(1)
    s.tick()
    cut.clear()
    alerts.clear()
    for _ in range(3):
        clock.t += DAY
        s.tick()
    assert alerts == [], "nothing is left open"
    last = {e["key"]: (e["result"], e["at"]) for e in s.journal.entries("t1", "a")}
    assert last == {"op:k1": ("settled", NIGHT_0200 + 2 * DAY), "op:k2": ("settled", NIGHT_0200 + 2 * DAY)}


def test_open_operations_belong_to_the_module_that_journaled_them():
    journal = FakeJournal()
    for n, (module, key, result) in enumerate([("A", "op:k1", rc.UNKNOWN_OUTCOME), ("B", "op:k2", rc.PENDING),
                                               ("A", "op:k3", rc.UNKNOWN_OUTCOME), ("A", "op:k3", rc.SETTLED),
                                               ("A", "capture:c1", rc.MISMATCH)]):
        journal.append("t1", "a", n, {"module": module, "key": key, "result": result})
    state = rc.read_state(journal, "t1", "a")
    assert state.open_ops == {"A": ["k1"], "B": ["k2"]}
    got = rc.unknown_outcome_findings("t1", "a", "A", ["k9", "k1"], state, lambda k: "completed")
    assert [f["key"] for f in got] == ["op:k9", "op:k1"], "each is asked once"


# --- 4. a maximum number of findings -------------------------------------------------------------------------
def test_an_answer_with_too_many_findings_is_refused_whole():
    s, clock, alerts = _setup(max_findings=2)
    many, _ = _findings([rc.MATCHED] * 3)
    s.enrol(*KEY, many)
    s.enrol("t2", "a", "R-PAY", _findings([rc.MATCHED] * 2)[0])
    assert s.tick() == {KEY: "failed", ("t2", "a", "R-PAY"): "ok"}
    assert alerts[0][1]["error"] == "TooManyFindings" and s.journal.verify("t1", "a") == 0


# --- 5. the watch for missed runs ----------------------------------------------------------------------------
class Signs(list):
    def __call__(self, what, at):
        self.append((what, at))


def watched(ledger, alerts, **cfg):
    clock, signs = Clock(NIGHT_0200), Signs()
    s = sc.Scheduler(sc.ScheduleConfig(**cfg), FakeJournal(), FakeApprovals(), FakeLease(), ledger, alerts, clock,
                     on_alive=signs)
    s.enrol(*KEY, _findings([])[0])
    return s, clock, signs


def test_the_watch_gives_a_sign_of_life_after_every_check():
    s, clock, signs = watched(FakeRunLedger(), Alerts())
    s.check_missed()
    clock.t += 3 * DAY
    assert s.check_missed() == [KEY]
    assert signs == [("check_missed", NIGHT_0200), ("check_missed", clock.t)]


def test_a_ledger_that_hangs_ends_the_watch_with_an_alert_and_no_sign_of_life():
    go, asked = threading.Event(), []

    class Hangs(FakeRunLedger):
        def keys(self):
            asked.append(1)
            go.wait(60)
            return super().keys()
    alerts = Alerts()
    s, _, signs = watched(Hangs(), alerts, missed_check_limit_seconds=0.5)
    for _ in range(2):
        with pytest.raises(rc.ReconcileError):
            s.check_missed()
    assert alerts == [("missed_check_failed", {})] * 2 and signs == []
    assert len(asked) == 1, "one thread, not one for every call"
    go.set()
    s._watch.join(30)
    assert s.check_missed() == [] and len(signs) == 1


def test_a_ledger_that_fails_or_an_alert_that_is_lost_gives_no_sign_of_life():
    class Broken(FakeRunLedger):
        def keys(self):
            raise OSError("detail that is not repeated")
    alerts = Alerts()
    s, _, signs = watched(Broken(), alerts)
    with pytest.raises(rc.ReconcileError):
        s.check_missed()
    assert alerts == [("missed_check_failed", {})] and signs == []

    def lost(*_):
        raise OSError
    s, clock, signs = watched(FakeRunLedger(), lost)
    clock.t += 3 * DAY
    assert s.check_missed() == s.alert_lost == [KEY] and signs == []


def test_a_sign_of_life_that_cannot_be_sent_loses_no_result():
    def down(*_):
        raise OSError
    s, clock, _ = watched(FakeRunLedger(), Alerts())
    s._on_alive = down
    clock.t += 3 * DAY
    assert s.check_missed() == [KEY]


# --- 6. one provider down for many tenants -------------------------------------------------------------------
def test_a_provider_that_hangs_for_many_tenants_is_waited_for_twice_a_tick():
    s, clock, alerts = _setup(collector_limit_seconds=0.5)
    clock.t, go, calls = NIGHT_0200, threading.Event(), []
    good, ran = _findings([])

    def hangs(ctx):
        calls.append(ctx.tenant_id)
        go.wait(60)
        return []
    down = [(f"t{n}", "a", "R-PAY") for n in range(1, 6)]
    for key in down:
        s.enrol(*key, hangs, provider="gateway_x")
    s.enrol("t8", "a", "R-PAY", good, provider="gateway_y")
    s.enrol("t9", "a", "R-PAY", good)
    status = s.tick()
    assert calls == ["t1", "t2"] and len(ran) == 2, "others still run"
    assert [status[k] for k in down] == ["failed"] * 5
    assert [d["error"] for _, d in alerts] == ["CollectorTimeout"] * 2 + ["ProviderDown"] * 3
    assert [d["provider"] for _, d in alerts] == ["gateway_x"] * 5
    clock.t += 300
    assert s.tick() == dict.fromkeys(down[2:], "failed") and calls == ["t1", "t2", "t3", "t4"], "the next two"
    returned(s, go)
    assert s.tick() == {down[4]: "ok"}, "a refused start is no attempt: the next tick runs it"


@pytest.mark.parametrize("hanging", [("t1", "t2"), ("t4", "t7"), ("t1", "t2", "t3")])
def test_tenants_whose_collectors_never_return_do_not_stop_their_provider_for_the_others(hanging):
    """Fix-check of #1023, F2: three nights, a run by hand and a restart before the third night."""
    s, clock, alerts = _setup(collector_limit_seconds=0.5)
    go, (good, ran) = threading.Event(), _findings([])
    tenants = [f"t{n}" for n in range(1, 9)]
    healthy = [t for t in tenants if t not in hanging]

    def night(s, n, ticks):
        ran.clear()
        for m in range(ticks):
            clock.t = NIGHT_0200 + n * DAY + m * 300
            s.tick()
        return sorted(c.tenant_id for c in ran)

    def enrol(s):
        for t in tenants:
            s.enrol(t, "a", "R-PAY", (lambda ctx: go.wait(60) and []) if t in hanging else good, provider="gateway_x")
    clock.t = NIGHT_0200
    enrol(s)
    assert night(s, 0, 2) == healthy, "nobody has failed before, so the first tick may meet the hanging ones first"
    assert s.run_again(healthy[-1], "a", "R-PAY", "staff_7") == "ok", "their threads are still there"
    assert night(s, 1, 1) == healthy
    again = sc.Scheduler(s.config, s.journal, s.approvals, s.lease, s.ledger, alerts, clock)
    enrol(again)
    assert night(again, 2, 1) == healthy, "the ledger outlives the restart: those that failed last time start last"
    go.set()


def test_one_provider_never_holds_more_than_half_of_the_threads():
    s, clock, alerts = _setup(collector_limit_seconds=0.5, max_running_collectors=6)
    go, calls, (good, ran) = threading.Event(), [], _findings([])

    def hangs(ctx):
        calls.append(ctx.tenant_id)
        go.wait(60)
        return []
    for n in range(1, 6):
        s.enrol(f"t{n}", "a", "R-PAY", hangs, provider="gateway_x")
    s.enrol("t9", "a", "R-PAY", good, provider="gateway_y")
    for _ in range(3):
        s.tick()
        clock.t += 300
    assert calls == ["t1", "t2", "t3"] and len(ran) == 1
    assert (alerts[-1][1]["error"], alerts[-1][1]["provider"]) == ("ProviderDown", "gateway_x")
    returned(s, go)
    assert set(s.tick().values()) == {"ok"} and calls[3:] == ["t4", "t5"]


def test_only_the_jobs_that_failed_start_last_not_their_tenant():
    s, clock, _ = _setup()
    order, down = [], [1]

    def job(ctx):
        order.append((ctx.tenant_id, ctx.module))
        if down and (ctx.tenant_id, ctx.module) == ("t1", "R-MAP"):
            raise ConnectionError
        return []
    for tenant in ("t1", "t2"):
        for module in ("R-MAP", "R-PAY"):
            s.enrol(tenant, "a", module, job)
    s.tick()
    down.clear()
    order.clear()
    clock.t += DAY
    s.tick()
    assert order == [("t1", "R-PAY"), ("t2", "R-MAP"), ("t2", "R-PAY"), ("t1", "R-MAP")]
    clock.t += DAY
    s.tick()
    assert order[4:6] == [("t1", "R-MAP"), ("t2", "R-MAP")], "it succeeded, so it is in its old place"


def test_a_provider_that_answers_too_late_each_time_is_waited_for_twice_a_tick():
    s, _, _ = _setup(collector_limit_seconds=0.5)
    errors, waiting = [], []

    def alert(kind, detail):
        errors.append(detail["error"])
        if waiting:
            returned(s, waiting.pop())  # the late answer is there before the next job starts

    def late(ctx):
        waiting.append(threading.Event())
        waiting[-1].wait(60)
        return []
    s._on_alert = alert
    for n in range(4):
        s.enrol(f"t{n}", "a", "R-PAY", late, provider="gateway_x")
    s.tick()
    assert errors == ["CollectorTimeout"] * 2 + ["ProviderDown"] * 2


def test_one_tenant_whose_jobs_hang_does_not_stop_the_provider_for_others():
    s, _, alerts = _setup(collector_limit_seconds=0.5)
    go, (good, ran) = threading.Event(), _findings([])
    for module in ("R-MAP", "R-PAY", "R-POS"):
        s.enrol("t1", "a", module, lambda ctx: go.wait(60) and [], provider="gateway_x")
    s.enrol("t2", "a", "R-PAY", good, provider="gateway_x")
    s.tick()
    assert [d["error"] for _, d in alerts] == ["CollectorTimeout"] * 3 and len(ran) == 1
    returned(s, go)


def test_a_job_that_fails_fast_does_not_hold_up_its_provider():
    s, _, alerts = _setup()

    def refused(ctx):
        raise ConnectionError
    for n in range(4):
        s.enrol(f"t{n}", "a", "R-PAY", refused, provider="gateway_x")
    s.tick()
    assert [d["error"] for _, d in alerts] == ["ConnectionError"] * 4


# --- 7. run again by hand ------------------------------------------------------------------------------------
def test_a_person_runs_a_job_again_the_same_day_and_is_named_in_the_journal():
    s, clock, alerts = _setup()
    clock.t, up = NIGHT_0200 - DAY, []

    def job(ctx):
        if not up:
            raise ConnectionError
        return []
    s.enrol(*KEY, job)
    clock.t += DAY
    assert s.tick() == {KEY: "failed"}
    clock.t += 6 * 3600
    assert s.run_again(*KEY, "staff_7") == "failed"
    assert alerts[-1] == ("job_failed", {"tenant_id": "t1", "account": "a", "module": "R-PAY",
                                         "person_id": "staff_7", "error": "ConnectionError"})
    up.append(1)
    assert s.check_missed() == [KEY]
    assert s.run_again(*KEY, "staff_7") == "ok" and s.check_missed() == []
    [entry] = s.journal.entries("t1", "a")
    assert (entry["key"], entry["result"], entry["person_id"]) == ("run_by_hand", "clear", "staff_7")
    assert s.tick() == {}, "tonight's run is done"


def test_every_alert_of_a_run_by_hand_names_the_person():  # fix-check of #1023, F3
    s, clock, alerts = _setup(max_age_seconds=0)
    s.enrol(*KEY, _findings([rc.MISMATCH])[0])
    s.tick()
    assert len(alerts) == 1 and "person_id" not in alerts.pop()[1]
    clock.t += 60
    assert s.run_again(*KEY, "staff_7") == "ok"
    assert [(k, d["person_id"]) for k, d in alerts] == [(rc.MISMATCH, "staff_7"), ("aged_discrepancy", "staff_7")]


def test_a_run_by_hand_needs_a_person_a_known_job_and_the_lease():
    s, clock, alerts = _setup()
    collect, calls = _findings([])
    s.enrol(*KEY, collect)
    for args in ((*KEY, ""), (*KEY, None), ("t2", "a", "R-PAY", "staff_7")):
        with pytest.raises(rc.ReconcileError):
            s.run_again(*args)
    s.lease.acquire("t1", "a", clock.t, 60)
    s.ledger.record_attempt(KEY, clock.t)  # tonight's own run still goes on
    assert s.run_again(*KEY, "staff_7") == "overlap_refused" and calls == []
    assert alerts.kinds() == ["overlap_refused"]


def test_the_new_limits_are_checked():
    for name, bad in [("max_findings", 0), ("max_findings", None), ("max_hung_tenants_per_provider", 0),
                      ("max_hung_tenants_per_provider", True), ("missed_check_limit_seconds", 0),
                      ("missed_check_limit_seconds", float("inf"))]:
        with pytest.raises(rc.ReconcileError):
            sc.ScheduleConfig(**{name: bad})
    s, _, _ = _setup()
    with pytest.raises(rc.ReconcileError):
        s.enrol(*KEY, _findings([])[0], provider="")


@pytest.mark.parametrize("person", ["a" * 129, "Sara Example", "sara@example.com", "staff_7\n", 7, ["staff_7"]])
def test_a_run_by_hand_takes_the_id_of_a_person_only(person):  # partner side's review of #1023, F4
    s, _, alerts = _setup()
    collect, calls = _findings([])
    s.enrol(*KEY, collect)
    with pytest.raises(rc.ReconcileError):
        s.run_again(*KEY, person)
    assert calls == [] and alerts == [] and s.journal.rows == {}
    assert s.run_again(*KEY, "a" * 128) == "ok"


# --- the known limits, as the module text gives them (partner side's review of #1023, F5) ----------------------
def test_known_limits_one_hanging_provider_leaves_half_and_two_leave_nothing_until_a_restart():
    """Eight threads. At gateway_x two tenants hang with two jobs each, so with half of them; later at gateway_y too."""
    assert CFG.max_running_collectors // 2 == 32 == 8 * CFG.max_running_collectors_per_tenant  # the numbers in the text
    s, clock, alerts = _setup(collector_limit_seconds=0.5, max_running_collectors=8,
                              max_running_collectors_per_tenant=2)
    go, (good, ran) = threading.Event(), _findings([])
    x, y, z = ("t8", "a", "R-PAY"), ("t8", "b", "R-PAY"), ("t9", "c", "R-PAY")

    def enrol(s, hangs, *providers):
        for provider, tenants in providers:
            for t in tenants:
                for module in ("R-MAP", "R-PAY"):
                    s.enrol(t, "h", module, hangs, provider=provider)

    def night(s):
        """The third tick of the next night: what became of each job, and the error of each alert."""
        clock.t += DAY
        s.tick(), s.tick(), alerts.clear()
        return s.tick(), {(d["tenant_id"], d["account"], d["module"]): d["error"] for _, d in alerts}

    def hangs(ctx):
        go.wait(60)
        return []
    enrol(s, hangs, ("gateway_x", ("t1", "t2")))
    clock.t = NIGHT_0200 - DAY
    night(s)
    s.enrol(*x, good, provider="gateway_x")
    s.enrol(*y, good, provider="gateway_y")
    last, errors = night(s)
    assert last[x] == "failed" and errors.pop(x) == "ProviderDown", "refused at every tick, night after night"
    assert list(errors.values()) == ["CollectorStuck"] * 4, "beside it one for each hung thread: this needs a restart"
    assert [c.account for c in ran] == ["b"], "the other half is there for the other providers"
    enrol(s, hangs, ("gateway_y", ("t5", "t6")))
    night(s)
    s.enrol(*z, good, provider="gateway_z")
    ran.clear()
    last, errors = night(s)
    assert last[z] == "failed" and errors[z] == "CollectorsFull" and ran == [], "two of them fill all threads"
    again = sc.Scheduler(s.config, s.journal, s.approvals, s.lease, s.ledger, alerts, clock)
    for key, provider in ((x, "gateway_x"), (y, "gateway_y"), (z, "gateway_z")):
        again.enrol(*key, good, provider=provider)
    assert set(again.tick().values()) == {"ok"} and len(ran) == 3, "a restart ends it"
    go.set()


def test_a_provider_that_is_down_for_one_tick_has_no_stuck_collector_beside_it():
    s, _, alerts = _setup(collector_limit_seconds=0.5)
    go = threading.Event()
    for n in range(3):
        s.enrol(f"t{n}", "a", "R-PAY", lambda ctx: go.wait(60) and [], provider="gateway_x")
    s.tick()
    assert [d["error"] for _, d in alerts] == ["CollectorTimeout"] * 2 + ["ProviderDown"]
    returned(s, go)
    assert set(s.tick().values()) == {"ok"}, "the next tick runs it"
