import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "services" / "control-plane"))

from reconciliation import reconcile as rc, scheduler as sc  # noqa: E402
from reconciliation.fakes import FakeApprovals, FakeJournal, FakeLease, FakeRunLedger  # noqa: E402

DAY = 86_400
CFG = sc.ScheduleConfig()


class Clock:
    def __init__(self, t: int = 1_000_000) -> None:
        self.t = t

    def __call__(self) -> int:
        return self.t


class Alerts(list):
    def __call__(self, kind, detail):
        self.append((kind, dict(detail)))

    def kinds(self, tenant=None):
        return [k for k, d in self if tenant is None or d.get("tenant_id") == tenant]


def _setup(**cfg):
    clock, alerts = Clock(), Alerts()
    s = sc.Scheduler(sc.ScheduleConfig(**cfg) if cfg else CFG, FakeJournal(), FakeApprovals(), FakeLease(),
                     FakeRunLedger(), alerts, clock)
    return s, clock, alerts


def _findings(results):
    """A collector that returns one finding per result word, bound to the context's tenant and account."""
    calls = []

    def collect(ctx):
        calls.append(ctx)
        return [{"tenant_id": ctx.tenant_id, "account": ctx.account, "key": f"k:{i}", "result": r}
                for i, r in enumerate(results)]
    return collect, calls


# --- config ---------------------------------------------------------------------------------------------------
def test_defaults_are_the_cautious_side_and_bad_values_are_refused():
    # Placeholders until founder point 8.1: each errs toward an extra human alert, never a silent miss.
    assert CFG.cadence_seconds == DAY
    assert CFG.missed_tolerance_seconds <= 2 * 3600
    assert CFG.max_age_seconds <= DAY
    assert CFG.skew_seconds <= 300
    assert 0 < CFG.lease_ttl_seconds < CFG.cadence_seconds
    for bad in [{"cadence_seconds": 0}, {"lease_ttl_seconds": 0}, {"grace_seconds": -1}, {"skew_seconds": "5"},
                {"max_age_seconds": True}, {"lease_ttl_seconds": DAY}]:
        with pytest.raises(rc.ReconcileError):
            sc.ScheduleConfig(**bad)


def test_collector_gets_the_configured_grace_and_skew():
    s, clock, _ = _setup(grace_seconds=7, skew_seconds=3)
    collect, calls = _findings([])
    s.enrol("t1", "a", "R-PAY", collect)
    s.tick()
    assert (calls[0].grace_seconds, calls[0].skew_seconds, calls[0].now) == (7, 3, clock.t)


# --- nightly run per tenant -----------------------------------------------------------------------------------
def test_each_tenant_runs_once_per_night():
    s, clock, alerts = _setup()
    c1, calls1 = _findings([rc.MATCHED])
    c2, calls2 = _findings([rc.MATCHED])
    s.enrol("t1", "a", "R-PAY", c1)
    s.enrol("t2", "a", "R-PAY", c2)
    assert s.tick() == {("t1", "a", "R-PAY"): "ok", ("t2", "a", "R-PAY"): "ok"}
    clock.t += 3600
    assert s.tick() == {}  # inside the cadence: nothing is due
    clock.t += DAY
    assert set(s.tick().values()) == {"ok"}
    assert (len(calls1), len(calls2)) == (2, 2)
    assert alerts == []


def test_failed_run_waits_for_the_next_night_and_is_alerted():
    s, clock, alerts = _setup()

    def boom(ctx):
        raise ValueError("provider said <script>")
    s.enrol("t1", "a", "R-PAY", boom)
    assert s.tick() == {("t1", "a", "R-PAY"): "failed"}
    assert alerts == [("job_failed", {"tenant_id": "t1", "account": "a", "module": "R-PAY",
                                      "error": "ValueError"})]  # class name only, never the message
    clock.t += 600
    assert s.tick() == {}


def test_enrol_refuses_bad_ids_and_duplicates():
    s, _, _ = _setup()
    collect, _ = _findings([])
    for t, a, m in [("", "a", "m"), ("t", None, "m"), ("t", "a", 5)]:
        with pytest.raises(rc.ReconcileError):
            s.enrol(t, a, m, collect)
    s.enrol("t", "a", "m", collect)
    with pytest.raises(rc.ReconcileError):
        s.enrol("t", "a", "m", collect)


# --- overlap refused ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("module", ["R-PAY", "R-MAP"])  # same module, or another module on the same chain
def test_overlapping_run_on_one_chain_is_refused(module):
    s, clock, alerts = _setup()
    collect, calls = _findings([rc.MATCHED])
    s.enrol("t1", "a", module, collect)
    held = s.lease.acquire("t1", "a", clock.t, CFG.lease_ttl_seconds)  # a slow run still holds the chain
    assert s.tick() == {("t1", "a", module): "overlap_refused"}
    assert calls == [] and s.journal.verify("t1", "a") == 0
    assert alerts.kinds() == ["overlap_refused"]
    s.lease.release("t1", "a", held)
    assert s.tick() == {("t1", "a", module): "ok"}  # an overlap is not an attempt: the next tick runs it


def test_lost_lease_writes_nothing_further():
    s, clock, alerts = _setup()
    others = {}

    def slow(ctx):
        clock.t += CFG.lease_ttl_seconds + 1  # the run outlives its lease
        others["token"] = s.lease.acquire("t1", "a", clock.t, CFG.lease_ttl_seconds)  # the next run takes it
        return [{"tenant_id": "t1", "account": "a", "key": "k", "result": rc.MATCHED}]
    s.enrol("t1", "a", "R-PAY", slow)
    assert s.tick() == {("t1", "a", "R-PAY"): "failed"}
    assert s.journal.verify("t1", "a") == 0  # the fenced append refused: the chain is untouched
    assert s.lease.holds("t1", "a", others["token"], clock.t)  # the stale run did not release the new holder
    assert ("job_failed", {"tenant_id": "t1", "account": "a", "module": "R-PAY",
                           "error": "ReconcileError"}) in alerts


def test_two_modules_on_one_account_run_one_after_the_other():
    s, _, _ = _setup()
    c1, _ = _findings([rc.MATCHED])
    c2, _ = _findings([rc.MATCHED])
    s.enrol("t1", "a", "R-PAY", c1)
    s.enrol("t1", "a", "R-MAP", c2)
    assert set(s.tick().values()) == {"ok"}
    assert s.journal.verify("t1", "a") == 2


# --- missed run -----------------------------------------------------------------------------------------------
def test_missed_run_is_detected_and_alerted():
    s, clock, alerts = _setup()
    collect, _ = _findings([])
    s.enrol("t1", "a", "R-PAY", collect)
    ran = clock.t
    s.tick()
    clock.t = (ran // DAY + 1) * DAY + CFG.missed_tolerance_seconds - 1  # the next night, inside the tolerance
    assert s.check_missed() == []
    clock.t += 1
    missed = s.check_missed()  # the scheduler did not tick: a watchdog calls this on its own
    assert missed == [("t1", "a", "R-PAY")]
    assert alerts == [("run_missed", {"tenant_id": "t1", "account": "a", "module": "R-PAY", "since": ran})]


def test_never_run_and_always_failing_jobs_count_as_missed():
    s, clock, alerts = _setup()
    ok, _ = _findings([])

    def boom(ctx):
        raise RuntimeError
    s.enrol("t1", "a", "R-PAY", ok)        # enrolled, never ticked
    s.enrol("t2", "a", "R-PAY", boom)      # ticks every night and fails every night
    s.tick()
    for _ in range(2):
        clock.t += DAY
        s.tick()
    missed = s.check_missed()
    assert missed == [("t2", "a", "R-PAY")]  # t1 ran on the first tick
    s2, clock2, _ = _setup()
    s2.enrol("t9", "a", "R-PAY", ok)
    clock2.t += CFG.cadence_seconds + CFG.missed_tolerance_seconds + 1
    assert s2.check_missed() == [("t9", "a", "R-PAY")]  # counted from enrolment


def test_overlap_refused_run_does_not_count_as_success():
    s, clock, _ = _setup()
    collect, _ = _findings([])
    s.enrol("t1", "a", "R-PAY", collect)
    s.lease.acquire("t1", "a", clock.t, CFG.cadence_seconds - 1)  # a stuck holder (ttl as long as allowed)
    s.tick()
    clock.t += CFG.cadence_seconds + CFG.missed_tolerance_seconds + 1
    assert s.check_missed() == [("t1", "a", "R-PAY")]


def test_missed_check_survives_a_failing_alert_channel():
    clock = Clock()

    def bad_alert(kind, detail):
        raise OSError
    s = sc.Scheduler(CFG, FakeJournal(), FakeApprovals(), FakeLease(), FakeRunLedger(), bad_alert, clock)
    collect, _ = _findings([])
    s.enrol("t1", "a", "R-PAY", collect)
    s.enrol("t2", "a", "R-PAY", collect)
    clock.t += DAY * 2
    assert s.check_missed() == [("t1", "a", "R-PAY"), ("t2", "a", "R-PAY")]


# --- per-tenant isolation -------------------------------------------------------------------------------------
def test_same_account_id_in_two_tenants_is_two_chains():
    s, clock, alerts = _setup()
    c1, _ = _findings([rc.MISMATCH])
    c2, _ = _findings([])
    s.enrol("t1", "acct", "R-PAY", c1)
    s.enrol("t2", "acct", "R-PAY", c2)
    s.lease.acquire("t2", "acct", clock.t, CFG.lease_ttl_seconds)  # t2's chain is busy
    assert s.tick() == {("t1", "acct", "R-PAY"): "ok", ("t2", "acct", "R-PAY"): "overlap_refused"}
    assert (s.journal.verify("t1", "acct"), s.journal.verify("t2", "acct")) == (1, 0)
    assert alerts.kinds("t1") == [rc.MISMATCH] and alerts.kinds("t2") == ["overlap_refused"]
    assert all(d["account"] == "acct" for _, d in alerts)


def test_a_collector_cannot_write_into_another_tenant():
    s, clock, alerts = _setup()

    def forged(ctx):
        return [{"tenant_id": "t2", "account": ctx.account, "key": "k", "result": rc.MISMATCH}]
    good, _ = _findings([rc.MATCHED])
    s.enrol("t1", "a", "R-PAY", forged)
    s.enrol("t2", "a", "R-PAY", good)
    assert s.tick() == {("t1", "a", "R-PAY"): "failed", ("t2", "a", "R-PAY"): "ok"}
    assert s.journal.verify("t1", "a") == 0
    assert s.journal.entries("t2", "a")[0]["result"] == rc.MATCHED  # only t2's own finding
    assert alerts.kinds("t2") == []


def test_fenced_journal_is_bound_to_its_own_chain():
    lease, clock, journal = FakeLease(), Clock(), FakeJournal()
    token = lease.acquire("t1", "a", clock.t, 10)
    fence = sc.FencedJournal(journal, lease, token, "t1", "a", clock)
    for call in (lambda: fence.append("t2", "a", 0, {"key": "x", "result": rc.MATCHED}),
                 lambda: fence.entries("t2", "a"), lambda: fence.verify("t2", "a"),
                 lambda: fence.verify("t1", "b")):
        with pytest.raises(rc.ReconcileError):
            call()
    assert journal.verify("t2", "a") == 0 and fence.verify("t1", "a") == 0


def test_one_tenant_failing_does_not_stop_the_next_and_success_is_per_tenant():
    s, clock, alerts = _setup()

    def boom(ctx):
        raise KeyError
    good, calls = _findings([])
    s.enrol("t1", "a", "R-PAY", boom)
    s.enrol("t2", "a", "R-PAY", good)
    s.tick()
    assert len(calls) == 1
    clock.t += CFG.cadence_seconds
    s.tick()  # t1 fails again, t2 succeeds again
    clock.t += CFG.missed_tolerance_seconds + 1
    assert s.check_missed() == [("t1", "a", "R-PAY")]


def test_end_to_end_with_classify_opens_one_proposal_per_fact():
    s, clock, _ = _setup(grace_seconds=0)
    fact = rc.ProviderFact("t1", "a", "capture", "ch_1", "ref_1", 500, "SAR", True, True, clock.t - 10)

    def pay(ctx):
        return rc.classify(ctx.tenant_id, ctx.account, [fact], {}, {}, {"ref_1": "applied"}, ctx.now,
                           ctx.grace_seconds, ctx.skew_seconds, ctx.state)
    s.enrol("t1", "a", "R-PAY", pay)
    s.tick()
    clock.t += DAY
    s.tick()
    assert len(s.approvals.proposals) == 1


# --- review fixes (Sonnet security review) --------------------------------------------------------------------
def test_clock_stepped_back_is_due_and_a_future_success_is_missed():
    s, clock, alerts = _setup()
    collect, calls = _findings([])
    s.enrol("t1", "a", "R-PAY", collect)
    s.tick()
    clock.t -= 3600  # the clock steps back inside the slot: the job already ran in it
    assert s.due(clock.t) == []
    assert s.due(clock.t - DAY) == []  # one slot back: another host ahead across midnight already ran it
    assert s.due(clock.t - 2 * DAY) == [("t1", "a", "R-PAY")]  # further back: due, never "not yet"
    assert s.check_missed() == [("t1", "a", "R-PAY")]  # a future success is never "recent"
    assert alerts.kinds() == ["run_missed"]


def test_a_broken_ledger_row_does_not_stop_other_tenants():
    class Ledger(FakeRunLedger):
        def last_attempt(self, key):
            if key[0] == "t1":
                raise KeyError(key)
            return super().last_attempt(key)

        def last_success(self, key):
            if key[0] == "t1":
                raise KeyError(key)
            return super().last_success(key)
    clock, alerts = Clock(), Alerts()
    s = sc.Scheduler(CFG, FakeJournal(), FakeApprovals(), FakeLease(), Ledger(), alerts, clock)
    good, calls = _findings([])
    s.enrol("t1", "a", "R-PAY", good)
    s.enrol("t2", "a", "R-PAY", good)
    assert s.tick()[("t2", "a", "R-PAY")] == "ok"
    assert s.check_missed() == [("t1", "a", "R-PAY")]  # unreadable counts as missed


def test_failed_ledger_enrol_leaves_no_half_enrolled_job():
    class Ledger(FakeRunLedger):
        def enrol(self, key, at):
            raise OSError
    s = sc.Scheduler(CFG, FakeJournal(), FakeApprovals(), FakeLease(), Ledger(), Alerts(), Clock())
    collect, _ = _findings([])
    with pytest.raises(OSError):
        s.enrol("t1", "a", "R-PAY", collect)
    assert s.due(0) == [] and s.tick() == {}


def test_proposals_are_fenced_by_the_lease():
    s, clock, alerts = _setup(grace_seconds=0)
    fact = rc.ProviderFact("t1", "a", "capture", "ch_1", "ref_1", 500, "SAR", True, True, clock.t - 10)

    real_append = s.journal.append

    def append_then_lose(tenant_id, account, head, entry):  # the lease ends right after the journal append
        seq = real_append(tenant_id, account, head, entry)
        clock.t += CFG.lease_ttl_seconds + 1
        return seq
    s.journal.append = append_then_lose

    def pay(ctx):
        return rc.classify(ctx.tenant_id, ctx.account, [fact], {}, {}, {"ref_1": "applied"}, ctx.now,
                           ctx.grace_seconds, ctx.skew_seconds, ctx.state)
    s.enrol("t1", "a", "R-PAY", pay)
    assert s.tick() == {("t1", "a", "R-PAY"): "failed"}
    assert s.approvals.proposals == {}


def test_fenced_approvals_refuse_another_tenant():
    lease, clock = FakeLease(), Clock()
    token = lease.acquire("t1", "a", clock.t, 10)
    fence = sc.FencedJournal(FakeJournal(), lease, token, "t1", "a", clock)
    approvals = FakeApprovals()
    with pytest.raises(rc.ReconcileError):
        sc.FencedApprovals(approvals, fence, "t1").propose("t2", "prop_x", {})
    assert approvals.proposals == {}


def test_lost_missed_alert_is_reported_for_escalation():
    clock = Clock()

    def bad_alert(kind, detail):
        raise OSError
    s = sc.Scheduler(CFG, FakeJournal(), FakeApprovals(), FakeLease(), FakeRunLedger(), bad_alert, clock)
    collect, _ = _findings([])
    s.enrol("t1", "a", "R-PAY", collect)
    clock.t += DAY * 2
    assert s.check_missed() == s.alert_lost == [("t1", "a", "R-PAY")]


def test_one_module_settling_a_key_does_not_clear_another_modules_aged_item():
    s, clock, alerts = _setup(max_age_seconds=0)
    bad, _ = _findings([rc.MISMATCH])
    good, _ = _findings([rc.MATCHED])  # same key "k:0" on the same chain
    s.enrol("t1", "a", "R-PAY", bad)
    s.enrol("t1", "a", "R-MAP", good)
    s.tick()
    clock.t += DAY
    alerts.clear()
    s.tick()
    assert alerts.kinds().count("aged_discrepancy") == 1  # R-MAP's match on k:0 does not clear R-PAY's


# --- round-1 partner review -----------------------------------------------------------------------------------
NIGHT_0200 = 20 * DAY + 2 * 3600  # 02:00 UTC on a day boundary-aligned clock


def test_a_slow_first_tenant_does_not_make_the_next_one_miss_a_night():  # H1
    s, clock, _ = _setup()
    clock.t = NIGHT_0200

    def slow(ctx):
        clock.t += 600  # t1 takes ten minutes
        return []
    fast, calls = _findings([])
    s.enrol("t1", "a", "R-PAY", slow)
    s.enrol("t2", "a", "R-PAY", fast)
    for night in range(4):
        clock.t = NIGHT_0200 + night * DAY  # one tick a night, at 02:00
        assert s.tick() == {("t1", "a", "R-PAY"): "ok", ("t2", "a", "R-PAY"): "ok"}
    assert len(calls) == 4


def test_a_tick_slightly_earlier_than_the_night_before_still_runs():  # H1
    s, clock, _ = _setup()
    collect, calls = _findings([])
    s.enrol("t1", "a", "R-PAY", collect)
    clock.t = NIGHT_0200
    s.tick()
    clock.t = NIGHT_0200 + DAY - 2
    assert s.tick() == {("t1", "a", "R-PAY"): "ok"}
    assert len(calls) == 2


def test_a_late_night_does_not_move_later_nights():  # H1
    s, clock, _ = _setup()
    collect, calls = _findings([])
    s.enrol("t1", "a", "R-PAY", collect)
    clock.t = NIGHT_0200 + 6 * 3600  # a six-hour outage: tonight's run starts at 08:00
    s.tick()
    clock.t = NIGHT_0200 + DAY  # the next night is back at 02:00
    assert s.tick() == {("t1", "a", "R-PAY"): "ok"}
    clock.t += 300
    assert s.tick() == {}  # once per night
    assert [c.now for c in calls] == [NIGHT_0200 + 6 * 3600, NIGHT_0200 + DAY]


@pytest.mark.parametrize("tick_at, t1_takes", [(23 * 3600, 70 * 60), (23 * 3600 + 55 * 60, 10 * 60)])
def test_a_job_pushed_past_midnight_still_runs_every_night(tick_at, t1_takes):  # round-2 H1
    # One tick a night just before 00:00 UTC (02:00 or 02:55 in Riyadh); t1 pushes t2's start past midnight.
    s, clock, _ = _setup()

    def slow(ctx):
        clock.t += t1_takes
        return []
    fast, calls = _findings([])
    s.enrol("t1", "a", "R-PAY", slow)
    s.enrol("t2", "a", "R-PAY", fast)
    for night in range(6):
        clock.t = 20 * DAY + tick_at + night * DAY
        assert s.tick() == {("t1", "a", "R-PAY"): "ok", ("t2", "a", "R-PAY"): "ok"}
        assert calls[-1].now == clock.t  # the run itself sees the real time, after midnight
    assert len(calls) == 6
    clock.t = 26 * DAY + 1800  # 00:30 after the last night: its run past midnight counts for that night
    assert s.check_missed() == []


def test_a_tick_across_midnight_and_a_tick_after_it_run_a_job_once_for_each_night():  # round-2 H1
    s, clock, _ = _setup()
    collect, calls = _findings([])
    s.enrol("t1", "a", "R-PAY", collect)
    clock.t = 21 * DAY - 60  # listed in night 20 at 23:59
    s.tick()
    clock.t = 21 * DAY + 300  # a tick in night 21 still runs it for night 21
    assert s.tick() == {("t1", "a", "R-PAY"): "ok"}
    clock.t += 300
    assert s.tick() == {}
    assert len(calls) == 2


def test_a_tick_listed_before_midnight_skips_a_job_a_later_tick_already_ran():  # round-2 H1 with M1
    clock, alerts = Clock(21 * DAY - 60), Alerts()
    stores = (FakeJournal(), FakeApprovals(), FakeLease(), FakeRunLedger())
    a = sc.Scheduler(CFG, *stores, alerts, clock)
    b = sc.Scheduler(CFG, *stores, alerts, clock)
    c1, calls = _findings([])
    other = {}

    def t0(ctx):  # b listed both jobs at 23:59; while it is busy past midnight, a ticks at 00:05
        clock.t = 21 * DAY + 300
        other["status"] = a.tick()
        return []
    for s in (a, b):
        s.enrol("t0", "a", "R-PAY", t0 if s is b else _findings([])[0])
        s.enrol("t1", "a", "R-PAY", c1)
    status = b.tick()
    assert other["status"][("t1", "a", "R-PAY")] == "ok"
    assert status[("t1", "a", "R-PAY")] == "not_due"  # the next night's run already covers it
    assert len(calls) == 1


def test_a_tick_two_slots_old_stops_alerts_once_and_leaves_the_ledger():  # round-2 H1, tick overrun
    s, clock, alerts = _setup()
    clock.t = NIGHT_0200

    def hung(ctx):
        clock.t += 2 * DAY  # the first job holds the tick into the night after next
        return []
    later, calls = _findings([])
    s.enrol("t1", "a", "R-PAY", hung)
    s.enrol("t2", "a", "R-PAY", later)
    s.enrol("t3", "a", "R-PAY", later)
    before = {k: dict(v) for k, v in s.ledger.rows.items() if k[0] != "t1"}
    assert list(s.tick()) == [("t1", "a", "R-PAY")]  # t2 and t3 are left to the current night's tick
    assert alerts.kinds().count("tick_overran") == 1 and ("tick_overran", {}) in alerts
    assert calls == [] and {k: v for k, v in s.ledger.rows.items() if k[0] != "t1"} == before


def test_two_overlapping_ticks_run_a_job_once_per_night():  # M1
    clock, alerts = Clock(NIGHT_0200), Alerts()
    stores = (FakeJournal(), FakeApprovals(), FakeLease(), FakeRunLedger())
    a = sc.Scheduler(CFG, *stores, alerts, clock)
    b = sc.Scheduler(CFG, *stores, alerts, clock)
    c1, calls = _findings([rc.MISMATCH])
    other = {}

    def t0(ctx):  # while b is busy on t0, a runs its whole tick, a second later
        clock.t += 1
        other["status"] = a.tick()
        return []
    for s in (a, b):
        s.enrol("t0", "a", "R-PAY", t0 if s is b else _findings([])[0])
        s.enrol("t1", "a", "R-PAY", c1)
    status = b.tick()  # b built its due list before a ran t1
    assert other["status"][("t1", "a", "R-PAY")] == "ok"
    assert status[("t1", "a", "R-PAY")] == "not_due"
    assert len(calls) == 1 and stores[0].verify("t1", "a") == 1
    assert alerts.kinds("t1") == [rc.MISMATCH]


def test_an_unreadable_ledger_row_fails_and_alerts_its_own_job():  # M2, M5 (:176)
    class Ledger(FakeRunLedger):
        def last_attempt(self, key):
            if key[0] == "t1":
                raise KeyError(key)
            return super().last_attempt(key)
    clock, alerts = Clock(), Alerts()
    s = sc.Scheduler(CFG, FakeJournal(), FakeApprovals(), FakeLease(), Ledger(), alerts, clock)
    collect, calls = _findings([])
    s.enrol("t1", "a", "R-PAY", collect)
    for _ in range(3):
        assert s.tick() == {("t1", "a", "R-PAY"): "failed"}
        clock.t += 300
    assert calls == []  # the provider is never read
    assert alerts.kinds("t1") == ["job_failed"] * 3
    assert s.ledger.last_success(("t1", "a", "R-PAY")) is None


def test_a_ledger_time_of_the_wrong_type_fails_the_job():  # M5 (:164)
    class Ledger(FakeRunLedger):
        def last_attempt(self, key):
            return 1_000_000.0  # a float in this very slot would otherwise read as "already ran"
    s = sc.Scheduler(CFG, FakeJournal(), FakeApprovals(), FakeLease(), Ledger(), Alerts(), Clock())
    collect, calls = _findings([])
    s.enrol("t1", "a", "R-PAY", collect)
    assert s.tick() == {("t1", "a", "R-PAY"): "failed"} and calls == []


def test_the_collector_gets_no_journal():  # M3
    s, _, _ = _setup()
    seen = {}

    def peek(ctx):
        seen["ctx"] = ctx
        return []
    s.enrol("t1", "a", "R-PAY", peek)
    s.tick()
    assert not hasattr(seen["ctx"], "journal")
    assert {"append", "entries", "verify"}.isdisjoint(dir(seen["ctx"]))


def test_a_run_with_nothing_to_append_still_fails_on_a_lost_lease():  # M5 (:213)
    s, clock, alerts = _setup()

    def slow(ctx):
        clock.t += CFG.lease_ttl_seconds + 1
        return []
    s.enrol("t1", "a", "R-PAY", slow)
    assert s.tick() == {("t1", "a", "R-PAY"): "failed"}
    assert s.ledger.last_success(("t1", "a", "R-PAY")) is None
    assert alerts.kinds() == ["job_failed"]


def _broken_alerts_scheduler():
    clock = Clock()

    def bad_alert(kind, detail):
        raise OSError
    return sc.Scheduler(CFG, FakeJournal(), FakeApprovals(), FakeLease(), FakeRunLedger(), bad_alert, clock), clock


def test_an_overlap_whose_alert_is_lost_is_reported():  # M5 (:190)
    s, clock = _broken_alerts_scheduler()
    s.enrol("t1", "a", "R-PAY", _findings([])[0])
    s.lease.acquire("t1", "a", clock.t, CFG.lease_ttl_seconds)
    assert s.tick() == {("t1", "a", "R-PAY"): "failed_alert_lost"}


def test_a_failure_whose_alert_is_lost_is_reported():  # M5 (:194)
    s, _ = _broken_alerts_scheduler()

    def boom(ctx):
        raise RuntimeError
    s.enrol("t1", "a", "R-PAY", boom)
    assert s.tick() == {("t1", "a", "R-PAY"): "failed_alert_lost"}


def test_collector_output_must_be_a_list():  # M5 (:209)
    s, _, _ = _setup()
    s.enrol("t1", "a", "R-PAY", lambda ctx: ({"tenant_id": "t1", "account": "a", "key": "k",
                                              "result": rc.MATCHED},))
    assert s.tick() == {("t1", "a", "R-PAY"): "failed"}
    assert s.journal.verify("t1", "a") == 0


def test_clock_must_give_integer_seconds():  # M5 (:142)
    s, clock, _ = _setup()
    s.enrol("t1", "a", "R-PAY", _findings([])[0])
    clock.t = 1_000_000.5
    with pytest.raises(rc.ReconcileError):
        s.tick()
    with pytest.raises(rc.ReconcileError):
        s.check_missed()


def test_a_success_time_of_the_wrong_type_counts_as_missed():  # M5 (:232)
    class Ledger(FakeRunLedger):
        def last_success(self, key):
            return float(super().enrolled_at(key))
    s = sc.Scheduler(CFG, FakeJournal(), FakeApprovals(), FakeLease(), Ledger(), Alerts(), Clock())
    s.enrol("t1", "a", "R-PAY", _findings([])[0])
    assert s.check_missed() == [("t1", "a", "R-PAY")]


def test_enrolling_again_keeps_the_first_enrolment_time():  # M5 (fakes.py:92), L1
    ledger, clock = FakeRunLedger(), Clock()
    s = sc.Scheduler(CFG, FakeJournal(), FakeApprovals(), FakeLease(), ledger, Alerts(), clock)
    s.enrol("t1", "a", "R-PAY", _findings([])[0])
    first = clock.t
    clock.t += CFG.cadence_seconds  # a restart: a new scheduler enrols the same job on the same ledger
    s2 = sc.Scheduler(CFG, FakeJournal(), FakeApprovals(), FakeLease(), ledger, Alerts(), clock)
    s2.enrol("t1", "a", "R-PAY", _findings([])[0])
    assert ledger.enrolled_at(("t1", "a", "R-PAY")) == first
    clock.t += CFG.missed_tolerance_seconds + 1
    assert s2.check_missed() == [("t1", "a", "R-PAY")]  # a job that never succeeded is not hidden


def test_a_lost_finding_alert_does_not_stop_the_rest_of_the_job():  # L3
    clock = Clock()
    sent = []

    def first_fails(kind, detail):
        if not sent:
            sent.append(None)
            raise OSError
        sent.append((kind, detail))
    s = sc.Scheduler(CFG, FakeJournal(), FakeApprovals(), FakeLease(), FakeRunLedger(), first_fails, clock)
    s.enrol("t1", "a", "R-PAY", _findings([rc.MISMATCH, rc.MISMATCH, rc.MISMATCH])[0])
    assert s.tick() == {("t1", "a", "R-PAY"): "failed_alert_lost"}
    assert [e["key"] for e in s.journal.entries("t1", "a")] == ["k:0", "k:1", "k:2"]
    assert [d["key"] for k, d in sent[1:] if k == rc.MISMATCH] == ["k:1", "k:2"]
    assert s.ledger.last_success(("t1", "a", "R-PAY")) is None  # not a success: the watchdog escalates


def test_system_exit_in_one_job_does_not_stop_the_next():  # L4
    s, _, alerts = _setup(collector_limit_seconds=30)  # if the error were lost, the test would wait this long

    def leave(ctx):
        raise SystemExit(1)
    good, calls = _findings([])
    s.enrol("t1", "a", "R-PAY", leave)
    s.enrol("t2", "a", "R-PAY", good)
    assert s.tick() == {("t1", "a", "R-PAY"): "failed", ("t2", "a", "R-PAY"): "ok"}
    assert len(calls) == 1 and [(k, d["error"]) for k, d in alerts] == [("job_failed", "SystemExit")]


def test_keyboard_interrupt_still_stops_the_tick(monkeypatch):  # L4: an operator's Ctrl-C reaches the waiting tick
    s, _, _ = _setup()
    good, calls = _findings([])

    def stop(*_):
        raise KeyboardInterrupt
    s.enrol("t1", "a", "R-PAY", _findings([])[0])
    s.enrol("t2", "a", "R-PAY", good)
    monkeypatch.setattr(s._turn, "wait_for", stop)
    with pytest.raises(KeyboardInterrupt):
        s.tick()
    assert calls == []
    assert s.lease.acquire("t1", "a", 0, 1) is not None  # the lease was released


def test_malformed_ledger_keys_do_not_stop_the_missed_check():  # L5
    class Ledger(FakeRunLedger):
        def keys(self):
            return [(None, "a", "m"), ("t", "a"), *super().keys()]
    clock, alerts = Clock(), Alerts()
    s = sc.Scheduler(CFG, FakeJournal(), FakeApprovals(), FakeLease(), Ledger(), alerts, clock)
    s.enrol("t1", "a", "R-PAY", _findings([])[0])
    clock.t += 2 * DAY
    missed = s.check_missed()
    assert ("t1", "a", "R-PAY") in missed and len(missed) == 3
    assert alerts.kinds("t1") == ["run_missed"]
    assert alerts.kinds().count("run_ledger_invalid") == 2
    assert all(d == {} for k, d in alerts if k == "run_ledger_invalid")  # nothing of the bad row is echoed


def test_a_whole_skipped_night_is_missed_even_after_a_late_run():  # security review round 2, High
    s, clock, alerts = _setup()
    s.enrol("t1", "a", "R-PAY", _findings([])[0])
    clock.t = NIGHT_0200 - 2 * 3600 + DAY - 60  # 23:59 of night N
    s.tick()
    for t in range(clock.t, clock.t + DAY + 2 * 3600, 600):  # the scheduler is down all of night N+1
        clock.t = t
        if s.check_missed():
            break
    assert alerts.kinds() == ["run_missed"]
    assert clock.t <= NIGHT_0200 - 2 * 3600 + DAY + CFG.missed_tolerance_seconds + 600  # by 01:00 of N+1


def test_a_lost_alert_night_is_missed_when_the_next_night_succeeds():  # security review round 2, High
    clock, sent = Clock(NIGHT_0200 - 2 * 3600 + DAY - 60), []
    channel = {"up": True}

    def alert(kind, detail):
        if not channel["up"]:
            raise OSError
        sent.append(kind)
    s = sc.Scheduler(CFG, FakeJournal(), FakeApprovals(), FakeLease(), FakeRunLedger(), alert, clock)
    s.enrol("t1", "a", "R-PAY", _findings([rc.MISMATCH])[0])
    s.tick()  # 23:59 of night N: ok
    clock.t += 60
    channel["up"] = False
    assert s.tick() == {("t1", "a", "R-PAY"): "failed_alert_lost"}  # 00:00 of N+1
    channel["up"] = True
    clock.t += CFG.missed_tolerance_seconds + 1
    assert s.check_missed() == [("t1", "a", "R-PAY")] and sent[-1] == "run_missed"


def test_a_missed_alert_never_echoes_a_bad_ledger_value():  # security review round 2, Low
    class Ledger(FakeRunLedger):
        def last_success(self, key):
            return "secret <script>"
    alerts = Alerts()
    s = sc.Scheduler(CFG, FakeJournal(), FakeApprovals(), FakeLease(), Ledger(), alerts, Clock())
    s.enrol("t1", "a", "R-PAY", _findings([])[0])
    assert s.check_missed() == [("t1", "a", "R-PAY")]
    assert alerts[-1][1]["since"] is None
