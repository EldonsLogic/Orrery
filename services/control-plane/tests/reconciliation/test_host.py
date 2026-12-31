"""PLT-038, the program around the checks: R-OUTBOX every hour on a ledger of its own, and a real SIGTERM. Made-up
data; the stores are fakes."""
import json
import signal
import subprocess
import sys

import pytest

from test_outbox_checks import GAP, NIGHT_0200, SERVICE, T1, T2, WAIT, Gaps, ev, store_with
from test_scheduler import DAY, ROOT, Alerts, Clock, rc

from reconciliation import host  # noqa: E402
from reconciliation.fakes import FakeApprovals, FakeJournal, FakeLease, FakeRunLedger  # noqa: E402


def hourly(tenants, ledger=None, **more):
    clock, alerts = Clock(NIGHT_0200), Alerts()
    s = host.outbox_scheduler(tenants, Gaps(), FakeJournal(), FakeApprovals(), FakeLease(), ledger or FakeRunLedger(),
                              alerts, clock, **more)
    return s, clock, alerts


# --- the hourly scheduler of R-OUTBOX ------------------------------------------------------------------------
def test_the_outboxes_of_every_tenant_are_checked_every_hour():
    s, clock, alerts = hourly({T1: [store_with(ev("a1"), at=NIGHT_0200)], T2: [store_with(tenant=T2)]})
    every = [WAIT, GAP, (T2, SERVICE, "R-OUTBOX"), (T2, *GAP[1:])]
    for _ in range(3):
        assert s.tick() == dict.fromkeys(every, "ok") and s.tick() == {}
        clock.t += 3600
    assert [(k, d["oldest_seconds"]) for k, d in alerts] == [("outbox_aged", 7200)]
    assert s.check_missed() == []
    clock.t += 2 * 3600
    assert len(s.check_missed()) == 4, "a check that stays away is missed after hours, not after a night"


def test_the_nightly_and_the_hourly_checks_never_share_a_run_ledger():
    ledger = FakeRunLedger()
    ledger.enrol(("t1", "a", "R-PAY"), 1)  # a nightly job: held to the hour, it would be missed all day
    with pytest.raises(rc.ReconcileError):
        hourly({T1: [store_with()]}, ledger)
    assert ledger.keys() == [("t1", "a", "R-PAY")]
    s, clock, _ = hourly({T1: [store_with()]})
    again, _, _ = hourly({T1: [store_with()]}, s.ledger)  # after a restart it finds its own jobs there
    assert again.ledger.keys() == [WAIT, GAP]


def test_until_the_first_customer_it_runs_once_a_night():
    s, clock, _ = hourly({T1: [store_with()]}, cadence_seconds=DAY)
    s.tick()
    clock.t += 3600
    assert s.tick() == {}
    clock.t += DAY
    assert len(s.tick()) == 2


def test_after_a_kill_the_check_runs_again_in_the_same_hour():
    killed, _, _ = hourly({T1: [store_with()]})
    killed.lease.acquire(T1, SERVICE, NIGHT_0200, killed.config.lease_ttl_seconds)
    killed.ledger.record_attempt(WAIT, NIGHT_0200)  # and then nothing: neither lease nor attempt was closed
    again, clock, _ = hourly({T1: [store_with()]}, killed.ledger)
    again.lease = killed.lease
    assert again.tick() == {WAIT: "not_due", GAP: "ok"}
    clock.t += 45 * 60
    assert again.tick() == {WAIT: "ok"}


# --- the program ---------------------------------------------------------------------------------------------
def test_it_looks_often_enough_to_run_every_hour_and_to_try_again_within_it(monkeypatch):
    s, clock, _ = hourly({T1: [store_with()]})
    steps = []

    def step():
        steps.append(list(s.tick()))
        if clock.t >= NIGHT_0200 + 3 * 3600 or len(steps) > 200:
            signal.raise_signal(signal.SIGTERM)
    monkeypatch.setattr(host.time, "sleep", lambda seconds: setattr(clock, "t", clock.t + int(seconds)))
    host.serve(step, Alerts())
    assert sum(WAIT in ran for ran in steps) == 4 and 12 <= len(steps) <= 200


def test_it_waits_between_two_steps(monkeypatch):
    waited = []

    def step():
        waited.append(0)
        if len(waited) == 3:
            signal.raise_signal(signal.SIGTERM)

    def sleep(seconds):
        assert 0 < seconds <= 1, "a stop that does not end the sleep is seen after it"
        waited[-1] += seconds
    monkeypatch.setattr(host.time, "sleep", sleep)
    host.serve(step, Alerts(), wait_seconds=7.5)
    assert waited == [7.5, 7.5, 0]


@pytest.mark.parametrize("error", [OSError, RuntimeError, KeyError, rc.ReconcileError])
def test_a_step_that_fails_is_an_alert_and_the_next_one_still_runs(error):
    steps, alerts, before = [], [], signal.getsignal(signal.SIGTERM)

    def step():
        steps.append(1)
        if len(steps) == 1:
            raise error("detail that is not repeated")
        signal.raise_signal(signal.SIGTERM)

    def alert(kind, detail):
        alerts.append((kind, detail))
        raise ConnectionError  # an alert channel that is down does not end the program either
    assert host.serve(step, alert, wait_seconds=0) is None
    assert len(steps) == 2 and alerts == [("host_step_failed", {"error": error.__name__})]
    assert signal.getsignal(signal.SIGTERM) == before


def test_a_second_stop_does_not_cut_off_the_cleaning_up_of_the_first():
    cleaned = []

    def step():
        try:
            signal.raise_signal(signal.SIGTERM)
        finally:
            signal.raise_signal(signal.SIGTERM)
            cleaned.append(1)
    host.serve(step, Alerts(), wait_seconds=0)
    assert cleaned == [1]


CHILD = """
import json, os, sys, threading
sys.path.insert(0, sys.argv[1])
from reconciliation import host, scheduler as sc
from reconciliation.fakes import FakeApprovals, FakeJournal, FakeLease, FakeRunLedger
key, stores, alerts = ("t1", "a", "R-PAY"), (FakeJournal(), FakeApprovals(), FakeLease(), FakeRunLedger()), []

def program(collect):
    s = sc.Scheduler(sc.ScheduleConfig(), *stores, lambda *a: alerts.append(a), lambda: 1_000_000)
    s.enrol(*key, collect)
    return s

def hangs(ctx):
    os.write(1, b"running\\n")  # print in a daemon thread can hold the lock of stdout at exit, and Python then aborts
    threading.Event().wait()

host.serve(program(hangs).tick, lambda *a: alerts.append(a))
left = {"leases": len(stores[2]._held), "open": stores[3].attempt_open(key), "alerts": len(alerts)}
print(json.dumps({**left, "after a restart": list(program(lambda ctx: []).tick().values())}))
"""


def test_a_real_sigterm_frees_the_lease_and_the_job_runs_after_the_restart():
    """A process of its own, stopped while its collector hangs in a thread that never returns."""
    child = subprocess.Popen([sys.executable, "-c", CHILD, str(ROOT / "services" / "control-plane")],
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline() == "running\n"
        child.send_signal(signal.SIGTERM)
        out, _ = child.communicate(timeout=60)
    finally:
        child.kill()
    assert child.returncode == 0, "it ends by itself, the hung thread does not hold it up"
    assert json.loads(out) == {"leases": 0, "open": True, "alerts": 0, "after a restart": ["ok"]}
