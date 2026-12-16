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
    s.tick()
    clock.t += CFG.cadence_seconds + CFG.missed_tolerance_seconds
    assert s.check_missed() == []  # exactly at the limit: not yet
    clock.t += 1
    missed = s.check_missed()  # the scheduler did not tick: a watchdog calls this on its own
    assert missed == [("t1", "a", "R-PAY")]
    assert alerts == [("run_missed", {"tenant_id": "t1", "account": "a", "module": "R-PAY",
                                      "since": clock.t - CFG.cadence_seconds - CFG.missed_tolerance_seconds - 1})]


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


def test_context_journal_is_fenced_to_its_own_chain():
    s, _, _ = _setup()
    seen = {}

    def peek(ctx):
        seen["state"] = ctx.state
        with pytest.raises(rc.ReconcileError):
            ctx.journal.append("t2", "a", 0, {"key": "x", "result": rc.MATCHED})
        with pytest.raises(rc.ReconcileError):
            ctx.journal.entries("t2", "a")
        return []
    s.enrol("t1", "a", "R-PAY", peek)
    assert s.tick() == {("t1", "a", "R-PAY"): "ok"}
    assert s.journal.verify("t2", "a") == 0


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
    clock.t -= 3600  # the clock steps back: the last attempt now lies in the future
    assert s.due(clock.t) == [("t1", "a", "R-PAY")]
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
