"""OPR-013 (ADR-0064 items 5 and 7, ADR-0167, both Proposed): what the scheduler knows outlives a restart, workers of their
own run a slot once and count spend once, also when one of them stops in the middle, and no tenant holds up another."""
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from runtime import schedule as S
from runtime import schedule_store as B
from runtime.admin_notice import FakeAdminNotifier
from runtime.schedule import Principal
from runtime.schedule_store import ScheduleStore, StoreUnavailable
from schedule_state import before_the_last_look, fails, in_flight, ledger, rows, schedules
from schedule_worker import scheduler
from test_schedule import DAY, OWNER, SPEC, Clock, call, digest_agent, match_the_registry, refused

KEY, OTHER, WAIT = ("t_acme", "u_1"), Principal("t_beta", "u_9", ("sales",)), 30
ROOM = SPEC | {"period_cap": 50_000}
LEASE = S.MAX_RUN_S + S.LOST_AFTER_S


@pytest.fixture
def path(tmp_path):
    ScheduleStore.create(tmp_path / "s.db")
    return tmp_path / "s.db"


def worker(path, t=0.0, **more):
    """A scheduler as a new process would make it. Returns (scheduler, clock, events)."""
    clock, events = Clock(t), []
    return scheduler(ScheduleStore(path), clock, events, **more), clock, events


def boom(ctx):
    call(ctx)
    raise RuntimeError("x")


def of(events, type_):
    return [e["data"] for e in events if e["type"] == type_]


class Process:
    def __init__(self, path, at, what="runs"):
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
        self.p = subprocess.Popen([sys.executable, str(Path(__file__).with_name("schedule_worker.py")), str(path), str(at), what],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        assert self.p.stdout.readline() == "ready\n"

    def go(self):
        self.p.stdin.write("\n")
        self.p.stdin.flush()

    def end(self):
        out, _ = self.p.communicate(timeout=WAIT)
        return json.loads(out) if out else self.p.returncode


def at_once(path, at, count, what="runs"):
    ps = [Process(path, at, what) for _ in range(count)]
    [p.go() for p in ps]
    return [p.end() for p in ps]


# -- a restart ---------------------------------------------------------------------------------------------------------
def test_a_new_process_goes_on_where_the_old_one_stopped(path):
    s, clock, _ = worker(path)
    sch, bad = s.create(OWNER, **ROOM), s.create(OTHER, **ROOM)
    clock.t = 1000
    spent = {r.schedule_id: r.cost for r in s.tick(lambda ctx: boom(ctx) if bad.id in ctx.run_id else digest_agent(ctx))}
    s, clock, events = worker(path, 1001)
    assert schedules(s) == {sch.id: sch, bad.id: bad} and s.get(OWNER, sch.id).tools == SPEC["tools"]
    assert s.tick(digest_agent) == [] and events == [], "the slot has run"
    assert ledger(s, KEY) == [(1000, spent[sch.id])] and s.period_spent(OWNER, sch.id) == spent[sch.id] > 0
    assert fails(s) == {bad.id: 1}
    clock.t = 999
    refused("clock_fault", s.tick, digest_agent)                      # also the last accepted time was kept


def test_an_exhausted_budget_stays_exhausted_after_a_restart(path):
    s, clock, _ = worker(path)
    sch = s.create(OWNER, **SPEC)
    for day in range(2):
        clock.t = 1000 + day * DAY
        assert s.tick(digest_agent)[0].outcome == "completed"
    s, clock, _ = worker(path, 1000 + 2 * DAY)
    assert s.tick(digest_agent)[0].code == "budget_exhausted" and not s.get(OWNER, sch.id).active
    s, _, _ = worker(path)
    refused("budget_exhausted", s.resume, OWNER, sch.id)


def test_a_notice_not_yet_sent_is_sent_by_the_next_process(path):
    s, clock, _ = worker(path, roles_of=lambda t, u: ("viewer",))
    sch = s.create(OWNER, **SPEC)
    clock.t = 1000
    s.tick(digest_agent)
    admins = FakeAdminNotifier({"t_acme": ("u_admin",)})
    s, clock, _ = worker(path, 1300, notifier=admins)
    assert [n.schedule_id for n in s.pending_notices("t_acme")] == [sch.id]
    s.tick(digest_agent)
    assert [(n.schedule_id, n.reason, n.at) for n in admins.sent] == [(sch.id, "owner_permission_lost", 1000)]
    assert s.pending_notices("t_acme") == ()


def test_a_notice_is_with_one_worker_at_a_time(path):
    a, clock, _ = worker(path, roles_of=lambda t, u: ("viewer",))
    a.create(OWNER, **SPEC)
    clock.t = 1000
    a.tick(digest_agent)
    b, _, _ = worker(path, 1301, notifier=FakeAdminNotifier({"t_acme": ("u_admin",)}))

    class Slow(FakeAdminNotifier):
        def notify(self, notice):
            b.tick(digest_agent)                                      # the other worker looks while this one is sending
            super().notify(notice)
    a._notifier, clock.t = Slow({"t_acme": ("u_admin",)}), 1300
    a.tick(digest_agent)
    assert len(a._notifier.sent) == 1 and b._notifier.sent == [] and a.pending_notices("t_acme") == ()


def test_a_notice_two_workers_have_seen_is_taken_by_one_and_due_again_only_after_its_wait(path):
    a, clock, _ = worker(path, roles_of=lambda t, u: ("viewer",))
    sch, clock.t = a.create(OWNER, **SPEC), 1000
    a.tick(digest_agent)
    notice = f"{sch.id}_v1_suspended"
    with a._store.tx() as db:
        assert db.take_notice("t_acme", notice, 1000, lambda n: 300)[1] == 0
        assert db.take_notice("t_acme", notice, 1299, lambda n: 300) is None
        assert db.take_notice("t_acme", notice, 1300, lambda n: 600)[1] == 1
        assert db.take_notice("t_beta", notice, 9999, lambda n: 300) is None


# -- processes at the same moment --------------------------------------------------------------------------------------
def test_processes_that_tick_at_once_run_each_slot_once(path):
    s, _, _ = worker(path)
    ids = {s.create(OWNER, **ROOM).id for _ in range(5)}
    said = at_once(path, 1000, 4)
    ran = [r for p in said for r in p["out"]]
    assert sorted(r[0] for r in ran) == sorted(f"srun_{i}_v1_0" for i in ids) and {r[1] for r in ran} == {"completed"}
    assert sorted(c for _, c in ledger(s, KEY)) == sorted(r[3] for r in ran) and in_flight(s) == set()
    assert s.period_spent(OWNER, next(iter(ids))) == sum(r[3] for r in ran)


def test_processes_together_stay_under_the_owners_budget(path):
    """Four schedules of one owner, holds of 2,000 each and room for one: the runs overlap, so the holds must count."""
    s, _, _ = worker(path)
    for _ in range(4):
        s.create(OWNER, **SPEC)
    ran = [r for p in at_once(path, 1000, 4, "is slow") for r in p["out"]]
    assert sorted(r[2] for r in ran if r[1] == "refused") == ["budget_exhausted"] * (4 - len(ledger(s, KEY)))
    assert 1 <= len(ledger(s, KEY)) and sum(c for _, c in ledger(s, KEY)) <= SPEC["period_cap"]
    assert len({r[0] for r in ran}) == len(ran) == 4


def test_a_run_that_is_open_in_another_worker_already_counts_with_its_whole_cap(path):
    a, clock, _ = worker(path)
    b, other, _ = worker(path)
    a.create(OWNER, **SPEC | {"period_cap": 3_000})
    clock.t = other.t = 1000
    seen = []

    def agent(ctx):
        b.create(OWNER, **SPEC | {"period_cap": 3_000})
        seen.extend(b.tick(digest_agent))
        digest_agent(ctx)
    assert a.tick(agent)[0].outcome == "completed"
    assert [(r.outcome, r.code) for r in seen] == [("refused", "budget_exhausted")]


def test_processes_that_create_at_once_do_not_pass_the_limit(path):
    s, _, _ = worker(path)
    for _ in range(S.MAX_SCHEDULES_PER_OWNER - 1):
        s.create(OWNER, **SPEC)
    out = [p["out"] for p in at_once(path, 0, 3, "creates")]
    assert out.count("schedule_limit") == 2 and len(schedules(s)) == S.MAX_SCHEDULES_PER_OWNER


# -- a worker that stops in the middle ---------------------------------------------------------------------------------
def test_a_run_whose_worker_died_costs_its_hold_once_and_its_slot_never_runs_again(path):
    s, clock, events = worker(path)
    sch = s.create(OWNER, **ROOM)
    dead = Process(path, 1000, "dies")
    dead.go()
    assert dead.end() == 9
    clock.t = 1000 + LEASE
    assert s.tick(digest_agent) == [], "it may still be alive somewhere"
    assert (s.period_held(OWNER, sch.id), s.period_spent(OWNER, sch.id)) == (2_000, 0)
    events.clear()
    clock.t += 1
    assert s.tick(digest_agent) == []
    assert ledger(s, KEY) == [(1000 + S.MAX_RUN_S, 2_000)] and s.period_held(OWNER, sch.id) == 0
    told = of(events, "agent.run_failed")
    assert [(t["run_id"], t["slot"], t["code"], t["detail"], t["cost"]) for t in told] == [
        (f"srun_{sch.id}_v1_0", 0, "run_failed", "lost", 2_000)]
    assert fails(s) == {} and s.get(OWNER, sch.id).active, "not the agent's failure"
    match_the_registry(events)
    clock.t = 1000 + DAY
    assert [(r.slot, r.outcome) for r in s.tick(digest_agent)] == [(1, "completed")] and len(ledger(s, KEY)) == 2
    assert len(of(events, "agent.run_failed")) == 1


@pytest.mark.parametrize("step,runs_again", [("mark", True), ("open_run", True), ("settle", False)])
def test_a_worker_that_dies_inside_a_transaction_leaves_nothing_half_done(path, step, runs_again):
    s, clock, _ = worker(path)
    sch = s.create(OWNER, **ROOM)
    dead = Process(path, 1000, f"dies in {step}")
    dead.go()
    assert dead.end() == 9
    clock.t = 1001
    if runs_again:                                                    # the claim is undone as a whole
        assert ledger(s, KEY) == [] and in_flight(s) == set()
        assert [r.outcome for r in s.tick(digest_agent)] == ["completed"]
    else:                                                             # the hold stays until the run counts as lost
        assert ledger(s, KEY) == [] and in_flight(s) == {sch.id} and s.tick(digest_agent) == []
        clock.t = 1002 + LEASE
        s.tick(digest_agent)
        assert ledger(s, KEY) == [(1000 + S.MAX_RUN_S, 2_000)]


@pytest.mark.parametrize("told_already", [True, False])
@pytest.mark.parametrize("cost", [None, 9_000], ids=["less than the hold", "more than the hold"])
def test_a_worker_that_comes_back_after_its_run_was_given_up_counts_nothing_twice(path, cost, told_already, monkeypatch):
    a, clock, _ = worker(path)
    b, other, told = worker(path)
    sch, clock.t = a.create(OWNER, **ROOM), 1000
    with a._store.tx() as db:
        db.set_fails(sch, 2)

    def agent(ctx):
        digest_agent(ctx)
        other.t = 1001 + LEASE                                        # this worker stood still, the other one went on
        if not told_already:                                          # and could not write the end of the run yet
            b._emit = lambda record: 1 / 0
        b.tick(digest_agent)
        b._emit = told.append
        assert ledger(a, KEY) == [(1000 + S.MAX_RUN_S, 2_000)]
    if cost:                                                          # the calls cost more than the cap allowed
        monkeypatch.setattr(S._Meter, "settled", lambda self: cost)
    rec = a.tick(agent)[0]
    assert (rec.outcome, rec.code, rec.drafts) == ("failed", "run_timeout", ())
    assert [c for _, c in ledger(a, KEY)] == [cost or 2_000], "one row, never lowered"
    other.t += S.LOST_AFTER_S + 1
    b.tick(digest_agent)
    assert len(of(told, "agent.run_failed")) == 1 and in_flight(a) == set()
    assert fails(a) == {sch.id: 2}, "a run that came too late is no good one"


def test_a_lost_run_whose_end_cannot_be_audited_keeps_its_schedule_shut(path):
    s, clock, _ = worker(path)
    sch = s.create(OWNER, **ROOM)
    dead = Process(path, 1000, "dies")
    dead.go()
    dead.end()
    state, told = {"up": False}, []

    def emit(record):
        if not state["up"] and record["type"] == "agent.run_failed":
            raise OSError("audit down")
        told.append(record)
    s._emit, clock.t = emit, 1000 + DAY
    assert [r.code for r in s.tick(digest_agent)] == ["overlap"] and len(ledger(s, KEY)) == 1
    state["up"], clock.t = True, clock.t + S.LOST_AFTER_S + 1
    assert [r.outcome for r in s.tick(digest_agent)] == ["completed"]
    assert [d["detail"] for d in of(told, "agent.run_failed")] == ["lost"] and len(ledger(s, KEY)) == 2
    assert s.get(OWNER, sch.id).active


@pytest.mark.parametrize("wait", [400, 5_000])
def test_a_run_that_starts_late_in_its_tick_has_its_whole_time_before_it_counts_as_lost(path, wait):
    a, clock, events = worker(path)
    b, other, told = worker(path)
    a.create(OTHER, **ROOM)
    sch, start = a.create(OWNER, **ROOM), 1000 + wait

    def roles_of(tenant_id, user_id):
        if tenant_id == "t_beta":                                     # a slow look-up of a slot that is refused
            clock.t = start
            return None
        return ("sales",)

    def agent(ctx):
        other.t = start + LEASE
        b.tick(digest_agent)                                          # the other worker looks for lost runs
        clock.t = start + S.MAX_RUN_S
        digest_agent(ctx)
    a._roles_of, clock.t = roles_of, 1000
    assert [(r.outcome, r.code, len(r.drafts)) for r in a.tick(agent)] == [
        ("refused", "roles_unavailable", 0), ("completed", "", 1)]
    assert "lost" not in [d.get("detail") for d in of(events + told, "agent.run_failed")]
    assert [c for _, c in ledger(a, KEY)] == [rows(a, "SELECT cost FROM spend")[0][0]] and a.period_held(OWNER, sch.id) == 0


def test_the_time_of_a_run_and_its_lease_count_from_the_same_moment(path):
    s, clock, _ = worker(path)
    s.create(OWNER, **ROOM)

    def market_for(tenant_id):
        clock.t += 400                                                # slow, after the claim
        return "SA"
    seen = []

    def agent(ctx):
        seen.extend(rows(s, "SELECT until FROM open_run"))
        clock.t = 1000 + S.MAX_RUN_S + 1
        call(ctx)
    s._market_for, clock.t = market_for, 1000
    assert s.tick(agent)[0].code == "run_timeout" and seen == [(1000 + LEASE,)]


def test_without_a_time_nothing_is_claimed(path):
    s, clock, _ = worker(path)
    sch, broken = s.create(OWNER, **ROOM), [True]

    def roles_of(tenant_id, user_id):
        clock.t = float("nan") if broken else clock.t
        return ("sales",)
    s._roles_of, clock.t = roles_of, 1000
    assert s.tick(digest_agent) == [] and in_flight(s) == set()
    broken.clear()
    clock.t = 1001
    assert [(r.schedule_id, r.slot, r.outcome) for r in s.tick(digest_agent)] == [(sch.id, 0, "completed")]


def test_workers_read_the_time_one_after_the_other(path):
    s, _, _ = worker(path)
    s.create(OWNER, **ROOM)
    alone = []

    def clock():
        c = sqlite3.connect(path, timeout=0, isolation_level=None)
        try:
            c.execute("BEGIN IMMEDIATE")
            alone.append(False)
        except sqlite3.OperationalError:
            alone.append(True)                                        # nobody else can be inside
        finally:
            c.close()
        return 1000.0
    s._clock = clock
    s.tick(digest_agent)
    assert alone[:2] == [True, True] and False in alone, "at the start of a tick and at a claim; a step waits for nobody"


def test_a_run_that_is_still_open_here_is_not_taken_for_lost(path):
    s, clock, events = worker(path)
    s.create(OWNER, **ROOM)

    def agent(ctx):
        clock.t = 1000 + DAY
        assert [r.code for r in s.tick(digest_agent)] == ["overlap"]
    clock.t = 1000
    assert s.tick(agent)[0].code == "run_timeout" and "lost" not in [d.get("detail") for d in of(events, "agent.run_failed")]


def test_after_a_clock_that_ran_ahead_a_lost_run_is_not_waited_for_until_that_time_comes(path):
    s, clock, _ = worker(path)
    s.create(OWNER, **ROOM)
    dead = Process(path, 3_900_000_000, "dies")
    dead.go()
    dead.end()
    for i in range(S.REBASE_AFTER):
        clock.t = 2000 + i
        try:
            s.tick(digest_agent)
        except S.ScheduleRefused:
            pass
    clock.t = 2010 + LEASE
    s.tick(digest_agent)
    assert in_flight(s) == set() and [c for _, c in ledger(s, KEY)] == [2_000]


def test_a_notice_waits_no_longer_because_the_clock_ran_ahead(path):
    state = {"up": False}

    class Channel(FakeAdminNotifier):
        def notify(self, notice):
            if not state["up"]:
                raise OSError("down")
            super().notify(notice)
    s, clock, _ = worker(path, roles_of=lambda t, u: ("viewer",), notifier=Channel({"t_acme": ("u_admin",)}))
    s.create(OWNER, **SPEC)
    for clock.t in (1000, 1000 + 300 * DAY):                          # a wrong clock: the next attempt lies far ahead
        s.tick(digest_agent)
    state["up"] = True
    for clock.t in (2000, 2060, 2120):                                # it is set right again and followed
        try:
            s.tick(digest_agent)
        except S.ScheduleRefused:
            pass
    assert s._notifier.sent == []
    clock.t = 2120 + LEASE
    s.tick(digest_agent)
    assert len(s._notifier.sent) == 1 and s.pending_notices("t_acme") == ()


# -- one damaged row ---------------------------------------------------------------------------------------------------
def damage(path, sql, *args):
    c = sqlite3.connect(path, isolation_level=None)
    c.execute(sql, args)
    c.close()


ROW = "UPDATE schedule SET {} WHERE tenant_id='t_acme' AND id=?"


def refusals(events):
    """Who may not run because a row cannot be read, as the company's own audit has it."""
    return [(e["tenant_id"], e["subject"], e["data"]["detail"]) for e in events
            if e["type"] == "agent.run_refused" and e["data"]["code"] == "platform_unavailable"]


def test_every_damaged_schedule_is_in_the_audit_also_when_the_audit_was_down_and_again_after_a_repair(path):
    alerts, down = [], [True]
    s, clock, events = worker(path, on_alert=lambda *a: alerts.append(a))
    s._emit = lambda e: 1 / 0 if down[0] and e["type"] == "agent.run_refused" else events.append(e)
    bad, worse = s.create(OWNER, **ROOM), s.create(OWNER, **ROOM)
    for sch in (bad, worse):
        damage(path, ROW.format("tools='{'"), sch.id)
    for clock.t in (1000, 1015):
        s.tick(digest_agent)
    assert refusals(events) == [] and len(alerts) == 2, "we hear of it all the same"
    down[0] = False
    for clock.t in (1030, 1045):
        s.tick(digest_agent)
    both = {("t_acme", bad.id, "store_damaged"), ("t_acme", worse.id, "store_damaged")}
    assert len(refusals(events)) == 2 == len(alerts) and set(refusals(events)) == both
    match_the_registry(events)
    damage(path, ROW.format("tools='[\"customer.get\"]'"), bad.id)
    s.tick(digest_agent)
    damage(path, ROW.format("tools='{'"), bad.id)
    s.tick(digest_agent)
    told = ("t_acme", bad.id, "store_damaged")
    assert refusals(events)[2:] == [told] * 2 and len(alerts) == 3, "first its slot, for the other row; then its own row"


@pytest.mark.parametrize("sql,alerted", [("UPDATE schedule SET id=x'ff' WHERE id=?", 1), ("UPDATE schedule SET tenant_id=x'ff' WHERE id=?", 0)])
def test_a_row_whose_own_id_or_company_is_damaged_stops_no_tick(path, sql, alerted):
    alerts = []
    s, clock, events = worker(path, on_alert=lambda *a: alerts.append(a))
    bad, other = s.create(OWNER, **ROOM), s.create(OTHER, **ROOM)
    damage(path, sql, bad.id)
    clock.t = 1000
    assert [(r.schedule_id, r.outcome) for r in s.tick(digest_agent)] == [(other.id, "completed")]
    assert len(alerts) == 1 and refusals(events) == [("t_acme", None, "store_damaged")] * alerted


@pytest.mark.parametrize("sql", [ROW.format(x) for x in (
    "tools='{'", "tools='5'", "tools='[1]'", "cadence_s=0", "cadence_s='x'", "start_at='x'", "period_cap='x'", "version='x'",
    "last_slot='x'", "claimed_at='x'", "fails='x'", "owner_id=x'ff'", "agent_role=CAST(x'ff' AS TEXT)",
    "tools=CAST(x'ff' AS TEXT)")])
def test_a_damaged_row_closes_its_own_company_and_no_other(path, sql):
    alerts = []
    s, clock, events = worker(path, on_alert=lambda *a: alerts.append(a))
    bad, good, other = s.create(OWNER, **ROOM), s.create(OWNER, **ROOM), s.create(OTHER, **ROOM)
    damage(path, sql, bad.id)
    clock.t = 3000
    assert [(r.schedule_id, r.outcome, r.code, r.detail) for r in s.tick(digest_agent)] == [
        (good.id, "refused", "platform_unavailable", "store_damaged"), (other.id, "completed", "", "")]
    assert refusals(events) == [("t_acme", bad.id, "store_damaged"), ("t_acme", good.id, "store_damaged")], "both, once"
    match_the_registry(events)
    assert s.tick(digest_agent) == [], "told once for each slot"
    refused("platform_unavailable", s.get, OWNER, bad.id)
    assert not s.disable(OWNER, good.id).active and s.get(OTHER, other.id) == other
    for clock.t in (2000, 2001, 2002):                                 # also while a clock that was set back is followed
        try:
            s.tick(digest_agent)
        except S.ScheduleRefused as exc:
            assert exc.code == "clock_fault"
    clock.t = 1000 + DAY
    assert [(r.schedule_id, r.outcome) for r in s.tick(digest_agent)] == [(other.id, "completed")]
    assert alerts == [("store_damaged", "t_acme", bad.id)], "once, not at every tick"
    assert refusals(events)[2:] == [], "the good one is off, and the bad one was told"


@pytest.mark.parametrize("sql", [
    "UPDATE open_run SET version='x' WHERE schedule_id=?", "UPDATE open_run SET held='x' WHERE schedule_id=?",
    "UPDATE open_run SET slot='x' WHERE schedule_id=?", "UPDATE open_run SET owner_id='u_2' WHERE schedule_id=?",
    "DELETE FROM schedule WHERE id=?", "UPDATE schedule SET tools='{' WHERE id=?"])
def test_a_lost_run_that_cannot_be_read_stays_open_and_closes_its_own_company_only(path, sql):
    """Its hold alone stops the owner alone, who has both schedules here."""
    s, clock, _ = worker(path)
    sch, second = s.create(OWNER, **ROOM), s.create(OWNER, **ROOM)
    s.create(OTHER, **ROOM)
    with s._store.tx() as db:
        db.open_run(sch, f"srun_{sch.id}_v1_0", 0, 900)
    damage(path, sql, sch.id)
    clock.t = 1000
    ends = {r.schedule_id: (r.tenant_id, r.outcome, r.detail) for r in s.tick(digest_agent) if r.schedule_id != sch.id}
    assert ends.pop(second.id) == ("t_acme", "refused", "store_damaged") and [*ends.values()] == [("t_beta", "completed", "")]
    assert ledger(s, KEY) == [] and rows(s, "SELECT count(*) FROM open_run") == [(1,)], "nothing is guessed about it"


def test_a_row_damaged_while_runs_go_on_costs_only_its_own_drafts(path):
    s, clock, _ = worker(path)
    bad, other = s.create(OWNER, **ROOM), s.create(OTHER, **ROOM)
    before_the_last_look(s, lambda: damage(path, ROW.format("tools='{'"), bad.id))
    clock.t = 1000
    assert [(r.schedule_id, r.code, len(r.drafts)) for r in s.tick(digest_agent)] == [
        (bad.id, "schedule_changed", 0), (other.id, "", 1)]


def test_a_damaged_notice_holds_back_no_other_company(path):
    s, clock, _ = worker(path, roles_of=lambda t, u: ("viewer",))
    s.create(OWNER, **SPEC)
    for _ in range(3):                                                # all but the first come after the damaged one
        s.create(OTHER, **SPEC)
    clock.t = 1000
    s.tick(digest_agent)
    damage(path, "UPDATE notice SET attempts='x' WHERE tenant_id='t_acme'")
    s._notifier, clock.t = FakeAdminNotifier({"t_acme": ("u_1",), "t_beta": ("u_9",)}), 1300
    assert s.tick(digest_agent) == [] and [n.tenant_id for n in s._notifier.sent] == ["t_beta"] * 3
    assert len(s.pending_notices("t_acme")) == 1


@pytest.mark.parametrize("sql", ["UPDATE owner_window SET window_s='x' WHERE tenant_id='t_acme'",
                                 "UPDATE open_run SET held='x' WHERE tenant_id='t_acme'"])
def test_an_owner_whose_budget_cannot_be_read_runs_nothing_and_the_others_of_the_company_go_on(path, sql):
    alerts = []
    s, clock, events = worker(path, on_alert=lambda *a: alerts.append(a))
    sch, _ = s.create(OWNER, **ROOM), s.create(OTHER, **ROOM)
    s.create(S.Principal("t_acme", "u_2", ("sales",)), **ROOM)
    with s._store.tx() as db:                                         # another run of that owner, still inside its time
        db.open_run(S.replace(sch, id="sch_else"), "srun_else", 0, 3 * DAY)
    damage(path, sql + " AND owner_id='u_1'")
    clock.t = 1000
    assert [(r.outcome, r.code) for r in s.tick(digest_agent)] == [("refused", "platform_unavailable"), *[("completed", "")] * 2]
    assert s.tick(digest_agent) == [] and refusals(events) == [("t_acme", sch.id, "store_damaged")], "once for each slot"
    match_the_registry(events)
    clock.t = 1000 + DAY
    s.tick(digest_agent)
    assert len(refusals(events)) == 2 and alerts == [("store_damaged", "t_acme", sch.id)]
    refused("platform_unavailable", s.period_spent if "window" in sql else s.period_held, OWNER, sch.id)


@pytest.mark.parametrize("roles,told", [(None, "roles_unavailable"), (("hr",), "owner_permission_lost")])
def test_a_refusal_is_in_the_audit_also_when_the_spend_cannot_be_read(path, roles, told):
    """The figure is left out, the refusal is not; and we hear of the damaged amount."""
    alerts, found = [], {"u_1": ("sales",)}

    def roles_of(tenant_id, user_id):
        return found[user_id] or 1 / 0
    s, clock, events = worker(path, roles_of=roles_of, on_alert=lambda *a: alerts.append(a))
    sch = s.create(OWNER, **ROOM)
    damage(path, "UPDATE owner_window SET window_s='x' WHERE tenant_id='t_acme'")
    found["u_1"] = roles
    for clock.t in (1000, 1000 + DAY):
        s.tick(digest_agent)
    said = [(e["data"]["code"], "spent" in e["data"]) for e in events if e["type"] == "agent.run_refused"]
    assert said == [(told, False)] * (2 if roles is None else 1), "a lost role pauses the agent, so it has one slot"
    assert alerts == [("store_damaged", "t_acme", sch.id)]
    match_the_registry(events)


def test_a_hold_that_cannot_be_read_stops_its_owner_only_also_when_its_run_is_overdue(path):
    alerts = []
    s, clock, events = worker(path, on_alert=lambda *a: alerts.append(a))
    mine, _ = s.create(OWNER, **ROOM), s.create(OWNER, **ROOM)
    s.create(S.Principal("t_acme", "u_2", ("sales",)), **ROOM)
    with s._store.tx() as db:
        db.open_run(mine, "srun_gone", 0, 500)                        # its worker is gone, and its time is over
    damage(path, "UPDATE open_run SET held='x' WHERE tenant_id='t_acme'")
    clock.t = 1000
    ends = sorted((r.outcome, r.code) for r in s.tick(digest_agent))
    assert ends == [("completed", ""), *[("refused", "platform_unavailable")] * 2]
    clock.t = 1015
    assert s.tick(digest_agent) == [] and len(refusals(events)) == 2, "once for each slot, also for the schedule of the run"
    assert len(alerts) == 1 and rows(s, "SELECT run_id FROM open_run") == [("srun_gone",)], "nothing is guessed"
    damage(path, "UPDATE open_run SET held=2000 WHERE tenant_id='t_acme'")
    clock.t = 1030
    s.tick(digest_agent)
    assert [e["data"]["detail"] for e in events if e["type"] == "agent.run_failed"] == ["lost"]
    clock.t = 1000 + DAY
    assert [r.outcome for r in s.tick(digest_agent)] == ["completed"] * 3, "once a person has repaired the row"


@pytest.mark.parametrize("value", ["backward='{'", "backward='5'", "backward='[\"x\"]'", "last='x'"])
def test_a_shared_clock_that_cannot_be_read_stops_all_with_the_stores_own_refusal(path, value):
    s, clock, _ = worker(path)
    s.create(OWNER, **ROOM)
    damage(path, f"UPDATE clock SET {value}")
    clock.t = 1000
    refused("platform_unavailable", s.tick, digest_agent)


# -- the store cannot be used ------------------------------------------------------------------------------------------
def block(path):
    c = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    c.execute("BEGIN IMMEDIATE")
    return c


def test_every_call_ends_in_time_and_refuses_while_the_store_is_busy(path, monkeypatch):
    s, clock, _ = worker(path)
    sch = s.create(OWNER, **ROOM)
    assert B.WAIT_S == 2.0, "a stop does not wait longer than the founders' 2 seconds"
    monkeypatch.setattr(B, "WAIT_S", 0.2)
    busy, clock.t, began = block(path), 1000, time.monotonic()
    ran = []
    refused("platform_unavailable", s.tick, ran.append)
    refused("platform_unavailable", s.create, OWNER, **ROOM)
    refused("platform_unavailable", s.disable, OWNER, sch.id)
    refused("platform_unavailable", s.unless_changed, S.RunRecord("r", sch.id, 0, "completed", tenant_id="t_acme"), ran.append)
    assert time.monotonic() - began < 3 and ran == []
    assert s.get(OWNER, sch.id).active and s.period_spent(OWNER, sch.id) == 0, "what only reads does not wait"
    busy.close()
    assert [r.outcome for r in s.tick(digest_agent)] == ["completed"]


def test_a_stop_from_another_worker_cannot_fall_between_the_last_look_and_the_drafts(path, monkeypatch):
    monkeypatch.setattr(B, "WAIT_S", 0.2)
    a, clock, _ = worker(path)
    b, _, _ = worker(path)
    sch, clock.t = a.create(OWNER, **ROOM), 1000
    rec, kept = a.tick(digest_agent)[0], []

    def keep():
        refused("platform_unavailable", b.disable, OWNER, sch.id)     # it waits, here until its time is up
        kept.append(rec.drafts)
    a.unless_changed(rec, keep)
    assert len(kept) == 1 and not b.disable(OWNER, sch.id).active
    refused("schedule_changed", a.unless_changed, rec, keep)
    refused("schedule_changed", a.unless_changed, S.replace(rec, tenant_id="t_beta"), keep)
    assert len(kept) == 1


def test_what_is_kept_is_on_the_disk(path):
    with ScheduleStore(path).tx() as db:
        assert db.c.execute("PRAGMA synchronous").fetchone() == (2,)      # FULL
        assert db.c.execute("PRAGMA journal_mode").fetchone() == ("wal",)


def test_a_run_that_cannot_be_settled_hands_over_nothing_and_its_hold_stays(path, monkeypatch):
    monkeypatch.setattr(B, "WAIT_S", 0.2)
    s, clock, events = worker(path)
    sch = s.create(OWNER, **ROOM)
    clock.t, busy = 1000, []

    def emit(record):
        events.append(record)
        if record["type"] == "agent.run_completed":
            busy.append(block(path))
    s._emit = emit
    rec = s.tick(digest_agent)[0]
    assert (rec.outcome, rec.code, rec.drafts) == ("failed", "platform_unavailable", ())
    assert of(events, "agent.run_failed")[-1]["withheld"] == 1
    busy[0].close()
    assert (s.period_held(OWNER, sch.id), ledger(s, KEY)) == (2_000, [])
    clock.t = 1001 + LEASE
    s.tick(digest_agent)
    assert ledger(s, KEY) == [(1000 + S.MAX_RUN_S, 2_000)] and s.period_held(OWNER, sch.id) == 0


def test_a_missing_file_is_refused_and_never_starts_empty(path, tmp_path):
    s, clock, _ = worker(path)
    s.create(OWNER, **SPEC)
    with pytest.raises(StoreUnavailable):
        ScheduleStore(tmp_path / "none.db")
    with pytest.raises(StoreUnavailable):
        ScheduleStore.create(path)                                    # set-up never hides a file that is there
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    for f in tmp_path.glob("s.db*"):
        f.unlink()
    clock.t = 1000
    refused("platform_unavailable", s.tick, digest_agent)
    assert not path.exists() and not (tmp_path / "none.db").exists()
    path.touch()                                                      # put back empty: still not a store
    refused("platform_unavailable", s.tick, digest_agent)
    with pytest.raises(StoreUnavailable):
        ScheduleStore(path)


@pytest.mark.parametrize("step", ["not sql", "stop"])
def test_a_set_up_that_stops_in_the_middle_leaves_the_place_free(tmp_path, monkeypatch, step):
    path, seen, migrate = tmp_path / "new.db", [], ScheduleStore._migrate

    def stopped(self, new):
        seen.append(path.exists())
        if step == "stop":
            raise KeyboardInterrupt
        migrate(self, new)
    monkeypatch.setattr(ScheduleStore, "_migrate", stopped)
    monkeypatch.setattr(B, "MIGRATIONS", ((*B.MIGRATIONS[0], step),))
    with pytest.raises(KeyboardInterrupt if step == "stop" else StoreUnavailable):
        ScheduleStore.create(path)
    assert seen == [False] and list(tmp_path.iterdir()) == [], "it has its name only when it is complete"
    monkeypatch.undo()
    assert ScheduleStore.create(path) and [f.name for f in tmp_path.iterdir()] == ["new.db"]


@pytest.mark.parametrize("version", [0, 1])
def test_a_file_of_another_program_is_refused_and_not_touched(tmp_path, version):
    path = tmp_path / "other.db"
    c = sqlite3.connect(path)
    c.executescript(f"CREATE TABLE theirs (a); PRAGMA user_version = {version};")
    c.close()
    before = path.read_bytes()
    with pytest.raises(StoreUnavailable):
        ScheduleStore(path)
    assert path.read_bytes() == before


def test_a_file_that_another_program_swapped_in_runs_nothing(path):
    s, clock, _ = worker(path)
    s.create(OWNER, **SPEC)
    c = sqlite3.connect(path)
    c.execute("PRAGMA application_id = 1")
    c.close()
    clock.t = 1000
    refused("platform_unavailable", s.tick, digest_agent)


def test_the_format_only_moves_forward(path, monkeypatch):
    s, clock, _ = worker(path)
    sch = s.create(OWNER, **SPEC)
    monkeypatch.setattr(B, "MIGRATIONS", B.MIGRATIONS + (("ALTER TABLE schedule ADD COLUMN later INTEGER",),))
    refused("platform_unavailable", s.get, OWNER, sch.id)             # this program is newer than the file it has open
    made = at_once_in_threads(lambda: ScheduleStore(path), 4)
    assert len(made) == 4 and s.get(OWNER, sch.id) == sch, "moved once, with what was in it"
    monkeypatch.undo()
    refused("platform_unavailable", s.get, OWNER, sch.id)             # and an older program leaves it alone
    with pytest.raises(StoreUnavailable):
        ScheduleStore(path)


@pytest.mark.parametrize("where", ["file", "memory"])
def test_a_step_that_ends_in_an_error_is_undone_as_a_whole(path, where):
    store = ScheduleStore(path) if where == "file" else ScheduleStore.in_memory()
    s = scheduler(store, Clock(0), [])
    sch = s.create(OWNER, **SPEC)
    for error in (ValueError, KeyboardInterrupt):
        with pytest.raises(error):
            with store.tx() as db:
                db.put(S.replace(sch, active=False))
                raise error
    with pytest.raises(StoreUnavailable):
        with store.tx() as db:
            db.put(S.replace(sch, active=False))
            db.c.execute("not sql")
    assert s.get(OWNER, sch.id) == sch


def test_a_step_of_the_format_that_fails_changes_nothing(path, monkeypatch):
    monkeypatch.setattr(B, "MIGRATIONS", B.MIGRATIONS + (("CREATE TABLE half (a)", "not sql"),))
    with pytest.raises(StoreUnavailable):
        ScheduleStore(path)
    monkeypatch.undo()
    s, _, _ = worker(path)
    assert rows(s, "SELECT name FROM sqlite_master WHERE name='half'") == []


def at_once_in_threads(act, count):
    out, gate = [], threading.Barrier(count, timeout=WAIT)
    ts = [threading.Thread(target=lambda: (gate.wait(), out.append(act()))) for _ in range(count)]
    [t.start() for t in ts]
    [t.join(WAIT) for t in ts]
    return out


# -- nobody waits for somebody else's store or audit -------------------------------------------------------------------
def test_nothing_outside_is_asked_while_the_store_is_held(path):
    """Each port of the scheduler takes the store for itself while it is asked: that fails when a transaction is open."""
    asked = set()

    def port(name, answer):
        def ask(*args):
            c = sqlite3.connect(path, timeout=0, isolation_level=None)
            c.execute("BEGIN IMMEDIATE")
            c.close()
            asked.add(name)
            return answer(*args) if callable(answer) else answer
        return ask
    state = {"roles": ("sales",)}
    s, clock, events = worker(path, notifier=FakeAdminNotifier({"t_acme": ("u_admin",)}))
    for name in ("_defs", "_market_for", "_agent_classes", "_person_class", "_factory", "_emit"):
        setattr(s, name, port(name, getattr(s, name)))
    s._roles_of = port("_roles_of", lambda t, u: state["roles"])
    s._kill.source.flag = port("flag", s._kill.source.flag)
    s._notifier.notify = port("notify", s._notifier.notify)
    s._operator = port("operator", "aud_1")
    sch = s.create(OWNER, **ROOM)
    s.update(OWNER, sch.id, run_cap=1_500)
    s.disable(OWNER, sch.id)
    s.resume(OWNER, sch.id)
    clock.t = 1000
    assert s.tick(digest_agent)[0].outcome == "completed"
    clock.t += DAY
    assert s.tick(boom)[0].code == "run_failed"
    state["roles"], clock.t = (), clock.t + DAY
    assert s.tick(digest_agent)[0].code == "owner_permission_lost"
    s.reset_window("session", *KEY)
    assert asked == {"_defs", "_market_for", "_agent_classes", "_person_class", "_factory", "_emit", "_roles_of", "flag",
                     "notify", "operator"}


def test_keeping_a_runs_drafts_holds_the_store_so_a_slow_one_is_reported(path, monkeypatch, caplog):
    """The one thing of a host that runs inside a transaction (ADR-0167 item 3)."""
    monkeypatch.setattr(B, "WAIT_S", 0.2)
    monkeypatch.setattr(S, "ACT_S", 0.1)
    (a, clock, _), (b, _, _) = worker(path), worker(path)
    sch, clock.t = a.create(OWNER, **ROOM), 1000
    other, rec = a.create(OTHER, **ROOM), a.tick(digest_agent)[0]
    assert a.unless_changed(rec, lambda: "kept") == "kept" and "held the schedule store" not in caplog.text

    def slow():
        refused("platform_unavailable", b.disable, OTHER, other.id)   # nobody waits longer than the store's limit
        return "kept"
    assert a.unless_changed(rec, slow) == "kept" and f"run {rec.run_id}: keeping its drafts held the schedule store" in caplog.text
    b.disable(OTHER, other.id)
    b.disable(OWNER, sch.id)
    refused("schedule_changed", a.unless_changed, rec, slow)


@pytest.mark.parametrize("store", [{}, {"store": None}, {"store": object()}])
def test_a_scheduler_without_a_store_is_refused(store):
    given = scheduler(ScheduleStore.in_memory(), Clock(0), [])
    ports = {n: getattr(given, f"_{n}") for n in ("roles_of", "clock", "emit", "market_for", "agent_classes", "person_class")}
    with pytest.raises(TypeError, match="store"):
        S.Scheduler(tool_defs=given._defs, port_factory=given._factory, kill_switch=given._kill, **ports, **store)


def test_a_company_whose_lookup_hangs_does_not_stop_the_other_worker(path):
    go, stuck = threading.Event(), threading.Event()

    def person_class(tenant_id, user_id):
        if armed and tenant_id == "t_acme":
            stuck.set()
            go.wait(WAIT)
        return "C3"
    armed = []
    a, clock, _ = worker(path, person_class=person_class)
    b, other, _ = worker(path)
    first, second = a.create(OWNER, **ROOM), a.create(OTHER, **ROOM)
    armed.append(1)
    clock.t, out = 1000, []
    t = threading.Thread(target=lambda: out.extend(a.tick(digest_agent)), daemon=True)
    t.start()
    assert stuck.wait(WAIT)
    other.t = 1001
    b._person_class = lambda t, u: "C3" if t == "t_beta" else None
    assert {r.schedule_id: r.outcome for r in b.tick(digest_agent)} == {first.id: "refused", second.id: "completed"}
    assert not b.disable(OWNER, first.id).active, "and the owner can stop it"
    go.set()
    t.join(WAIT)
    assert out == [], "both slots were taken meanwhile"


# -- two changes at once -----------------------------------------------------------------------------------------------
def test_a_change_that_came_in_between_refuses_this_one_and_is_audited(path):
    a, _, events = worker(path)
    b, _, _ = worker(path)
    sch = a.create(OWNER, **ROOM)

    def emit(record):
        events.append(record)
        if record["type"] == "agent.schedule_updated":
            b.update(OWNER, sch.id, run_cap=1_000)
    a._emit = emit
    refused("schedule_changed", a.update, OWNER, sch.id, cadence_s=2 * DAY)
    kept = a.get(OWNER, sch.id)
    assert (kept.run_cap, kept.cadence_s, kept.version) == (1_000, DAY, 2)
    assert of(events, "agent.schedule_change_refused")[-1]["code"] == "schedule_changed"


def test_a_stop_holds_whatever_was_edited_meanwhile(path):
    a, _, events = worker(path)
    b, _, _ = worker(path)
    sch = a.create(OWNER, **ROOM)
    a._emit = lambda record: record["type"] == "agent.schedule_disabled" and b.update(OWNER, sch.id, run_cap=1_000)
    a.disable(OWNER, sch.id)
    kept = b.get(OWNER, sch.id)
    assert (kept.active, kept.run_cap) == (False, 1_000)


def test_an_edit_during_the_look_at_the_owner_leaves_the_slot_for_the_next_tick(path):
    s, clock, _ = worker(path)
    sch, armed = s.create(OWNER, **ROOM), []

    def roles_of(tenant_id, user_id):
        if armed:
            armed.clear()
            s.update(OWNER, sch.id, run_cap=1_000)
        return ("sales",)
    s._roles_of, clock.t = roles_of, 1000
    armed.append(1)
    assert s.tick(digest_agent) == [] and in_flight(s) == set()
    assert [r.run_id for r in s.tick(digest_agent)] == [f"srun_{sch.id}_v2_0"]


# -- the tenant is in every key and every question ---------------------------------------------------------------------
def test_every_statement_names_the_tenant_or_belongs_to_the_shared_clock():
    source = Path(B.__file__).read_text(encoding="utf-8")
    body = source[source.index("class Tx:"):]
    said = ["".join(re.findall(r'f?"([^"]*)"', part)) for part in re.findall(r"\.execute\((.*?)\)(?:\.|\n|\])", body, re.S)]
    assert len(said) >= 25 and all(re.match(r"(SELECT|INSERT|UPDATE|DELETE)", sql) for sql in said), said
    shared = [sql for sql in said if "ALL_TENANTS" in sql]
    # the clock (2), what is due (2), a gap (3), a clock set back (3), lost runs (1)
    assert len(shared) == 11, "a new one needs a reason: it reads or changes every tenant"
    assert not [sql for sql in said if sql not in shared and not re.search(r"WHERE (n\.)?tenant_id=\?|INSERT INTO", sql)]
    for sql in B.MIGRATIONS[0]:
        if sql.startswith("CREATE TABLE") and " clock " not in sql:
            assert "PRIMARY KEY (tenant_id, " in sql and "tenant_id TEXT NOT NULL" in sql, sql


def test_the_same_ids_in_two_companies_are_two_schedules_two_runs_and_two_budgets(path):
    s, _, _ = worker(path)
    sch = s.create(OWNER, **SPEC)
    twin = S.replace(sch, tenant_id="t_beta")
    with s._store.tx() as db:
        db.put(twin)
        db.set_window("t_beta", "u_1", 3 * DAY)
        for one in (sch, twin):
            db.mark(one, 4 if one is twin else 3, 500)
            db.set_fails(one, 2 if one is twin else 1)
            db.open_run(one, "srun_1", 3, 5000)
        assert db.settle("t_beta", "u_1", "srun_1", 900, 70)
        assert [db.held(t, "u_1") for t in ("t_acme", "t_beta")] == [2_000, 0]
        assert [db.spent(t, "u_1", 1000) for t in ("t_acme", "t_beta")] == [0, 70]
        assert [db.window(t, "u_1") for t in ("t_acme", "t_beta")] == [7 * DAY, 3 * DAY]
        assert [(k.last_slot, k.fails) for k in (db.get(t, sch.id) for t in ("t_acme", "t_beta"))] == [(3, 1), (4, 2)]
        assert db.open_of(sch) and not db.open_of(twin)
        db.spend_not_after("t_acme", "u_1", 10)
        assert db.c.execute("SELECT at FROM spend").fetchall() == [(900,)]
        assert [len(db.of_owner(t, "u_1")) for t in ("t_acme", "t_beta", "t_none")] == [1, 1, 0]


def test_spend_is_forgotten_a_year_after_the_longest_window_and_nothing_else(path):
    s, _, _ = worker(path)
    with s._store.tx() as db:
        for owner, run, at in (("u_1", "r1", 0), ("u_1", "r2", 1), ("u_2", "r3", 0)):
            db.settle("t_acme", owner, run, at, 5)
        db.settle("t_acme", "u_1", "r4", 63_244_800, 5)               # two years of 366 days (ADR-0167)
    assert rows(s, "SELECT run_id FROM spend ORDER BY run_id") == [("r2",), ("r3",), ("r4",)]


# -- our support shortens an owner's window (Q-664) --------------------------------------------------------------------
def operator(session, tenant_id, owner_id):
    if session == "breaks":
        raise OSError("sign-in down")
    return {"good": "aud_7", "no reference": 1.0, "a text": "Sara asked for it"}.get(session)


def test_a_reset_shortens_the_window_to_what_is_on_and_is_audited_first(path):
    s, clock, events = worker(path, operator=operator)
    year = s.create(OWNER, **(ROOM | {"period_s": S.MAX_PERIOD_S}))
    s.create(OWNER, **(ROOM | {"period_s": 3 * DAY}))
    clock.t = 1000
    s.tick(digest_agent)
    clock.t = 1000 + 5 * DAY
    s.tick(lambda ctx: None)
    s.disable(OWNER, year.id)
    assert s.period_spent(OWNER, year.id) > 0, "the year-long window still counts it"
    assert s.reset_window("good", *KEY) == 3 * DAY
    assert s.period_spent(OWNER, year.id) == 0 and len(ledger(s, KEY)) == 4, "nothing is erased"
    assert events[-1] == {"type": "agent.spend_window_reset", "tenant_id": "t_acme", "subject": None, "data": {
        "owner_id": "u_1", "audit_ref": "aud_7", "window_before_s": S.MAX_PERIOD_S, "window_after_s": 3 * DAY,
        "at": 1000 + 5 * DAY}}, "no staff id: the reference leads to our own audit"
    match_the_registry(events)
    s.resume(OWNER, year.id)                                          # on again: its long window is back
    assert s.period_spent(OWNER, year.id) == events[-1]["data"]["spent"] > 0


def test_a_resume_after_a_reset_counts_over_the_window_that_it_brings_back(path):
    s, clock, events = worker(path, operator=operator)
    year = s.create(OWNER, **(SPEC | {"period_s": S.MAX_PERIOD_S}))
    for day in range(3):
        clock.t = 1000 + day * DAY
        last = s.tick(digest_agent)[0]
    assert last.code == "budget_exhausted" and not s.get(OWNER, year.id).active
    clock.t = 1000 + 9 * DAY
    s.tick(digest_agent)
    assert s.reset_window("good", *KEY) == DAY and s.period_spent(OWNER, year.id) == 0
    refused("budget_exhausted", s.resume, OWNER, year.id)
    assert not s.get(OWNER, year.id).active and not of(events, "agent.schedule_resumed")
    s.update(OWNER, year.id, period_s=2 * DAY)                        # a shorter window of its own is the way on
    assert s.resume(OWNER, year.id).active
    clock.t = 1000 + 10 * DAY
    assert s.tick(digest_agent)[0].outcome == "completed"


def test_a_reset_reads_the_clock_itself_and_waits_for_one_that_agrees_with_the_ticks(path):
    s, clock, events = worker(path, operator=operator)
    sch = s.create(OWNER, **ROOM)
    clock.t = 1000 + 20 * DAY                                         # far ahead for one tick
    s.tick(digest_agent)
    count = len(events)
    for wrong in (1000 + DAY, float("nan"), None, -1):
        clock.t = wrong
        refused("clock_fault", s.reset_window, "good", *KEY)
    s._clock = lambda: 1 / 0
    refused("clock_fault", s.reset_window, "good", *KEY)
    assert len(events) == count, "nothing was reset, and nothing says so"
    s._clock = clock
    for n in range(S.REBASE_AFTER):                                   # the ticks follow the clock back
        clock.t = 1000 + DAY + n
        (s.tick(digest_agent) if n == S.REBASE_AFTER - 1 else refused("clock_fault", s.tick, digest_agent))
    clock.t = 2000 + DAY                                              # no tick has seen this time yet
    s.reset_window("good", *KEY)
    assert events[-1]["data"]["at"] == 2000 + DAY and [at for at, _ in ledger(s, KEY)] == [2000 + DAY]
    assert s.period_spent(OWNER, sch.id) > 0, "what the wrong clock dated ahead counts from now on"


def test_a_reset_that_fails_after_its_record_says_so_under_the_same_reference(path, monkeypatch):
    monkeypatch.setattr(B, "WAIT_S", 0.2)
    s, _, events = worker(path, operator=operator)
    s.create(OWNER, **(ROOM | {"period_s": S.MAX_PERIOD_S}))
    s.disable(OWNER, next(iter(schedules(s))))
    busy = []

    def emit(record):
        events.append(record)
        if record["type"] == "agent.spend_window_reset":
            busy.append(block(path))
    s._emit = emit
    refused("platform_unavailable", s.reset_window, "good", *KEY)
    busy[0].close()
    assert events[-1] == {"type": "agent.schedule_change_refused", "tenant_id": "t_acme", "subject": None, "data": {
        "owner_id": "u_1", "audit_ref": "aud_7", "change": "agent.spend_window_reset", "code": "platform_unavailable", "at": 0.0}}
    match_the_registry(events)
    assert rows(s, "SELECT window_s FROM owner_window") == [(S.MAX_PERIOD_S,)]


def test_a_reset_is_refused_when_a_schedule_was_switched_on_meanwhile(path):
    a, _, events = worker(path, operator=operator)
    b, _, _ = worker(path)
    year = a.create(OWNER, **(ROOM | {"period_s": S.MAX_PERIOD_S}))
    a.disable(OWNER, year.id)

    def emit(record):
        events.append(record)
        if record["type"] == "agent.spend_window_reset":
            b.resume(OWNER, year.id)
    a._emit = emit
    refused("schedule_changed", a.reset_window, "good", *KEY)
    assert rows(a, "SELECT window_s FROM owner_window") == [(S.MAX_PERIOD_S,)], "its long window is not cut short"
    assert events[-1]["data"]["code"] == "schedule_changed" and events[-1]["data"]["audit_ref"] == "aud_7"


@pytest.mark.parametrize("session", ["nobody", "breaks", "no reference", "a text", None])
def test_only_who_the_operator_check_names_may_reset(path, session):
    s, _, events = worker(path, operator=operator)
    s.create(OWNER, **(ROOM | {"period_s": S.MAX_PERIOD_S}))
    refused("role_escalation", s.reset_window, session, *KEY)
    without, _, _ = worker(path)
    refused("role_escalation", without.reset_window, "good", *KEY)
    assert rows(s, "SELECT window_s FROM owner_window") == [(S.MAX_PERIOD_S,)]
    assert not of(events, "agent.spend_window_reset")


def test_a_reset_without_an_audit_or_for_an_unknown_owner_changes_nothing(path):
    s, _, _ = worker(path, operator=operator)
    s.create(OWNER, **(ROOM | {"period_s": S.MAX_PERIOD_S}))
    for key in (("t_beta", "u_1"), ("t_acme", None), ("", "u_1")):
        refused("not_found", s.reset_window, "good", *key)

    def down(record):
        raise OSError("audit down")
    s._emit = down
    refused("audit_unavailable", s.reset_window, "good", *KEY)
    assert rows(s, "SELECT window_s FROM owner_window") == [(S.MAX_PERIOD_S,)]


def test_a_reset_refused_because_its_record_came_too_late_is_corrected_in_the_audit(path):
    s, _, events = worker(path, operator=operator)
    s.create(OWNER, **(ROOM | {"period_s": S.MAX_PERIOD_S}))
    s.disable(OWNER, next(iter(schedules(s))))
    go, count = threading.Event(), len(events)

    def emit(record):
        go.wait()
        events.append(record)
    s._emit, s._sink.limit_s = emit, 0.05
    refused("audit_unavailable", s.reset_window, "good", *KEY)
    assert rows(s, "SELECT window_s FROM owner_window") == [(S.MAX_PERIOD_S,)] and len(events) == count
    go.set()
    over = time.monotonic() + 60
    while s._sink._late and time.monotonic() < over:
        time.sleep(0.005)
    assert [e["type"] for e in events[count:]] == ["agent.spend_window_reset", "agent.schedule_change_refused"]
    assert {k: events[-1]["data"][k] for k in ("audit_ref", "change", "code")} == {
        "audit_ref": "aud_7", "change": "agent.spend_window_reset", "code": "audit_unavailable"}
    match_the_registry(events)


def test_a_reset_after_a_clock_that_ran_ahead_lets_the_schedule_run_again_and_forgives_nothing(path):
    s, clock, _ = worker(path, operator=operator)
    sch = s.create(OWNER, **ROOM)
    clock.t = 1000 + 20 * DAY                                         # a wrong reading, 20 days ahead
    first = s.tick(digest_agent)[0]
    for i in range(S.REBASE_AFTER):
        clock.t = 1000 + i
        try:
            s.tick(digest_agent)
        except S.ScheduleRefused:
            pass
    clock.t = 1000 + DAY
    assert s.tick(digest_agent) == [], "it waits for the slot mark of the wrong time"
    s.reset_window("good", *KEY)
    assert s.tick(digest_agent) == [], "not the slot of today"
    clock.t = 1000 + 2 * DAY
    assert [(r.slot, r.outcome) for r in s.tick(digest_agent)] == [(2, "completed")]
    assert ledger(s, KEY)[0] == (1000 + DAY, first.cost), "it counts from now on"
    clock.t = 1000 + 20 * DAY
    again = s.tick(digest_agent)[0]
    assert again.slot == first.slot == 20 and again.run_id != first.run_id and len(ledger(s, KEY)) == 3
    assert s.get(OWNER, sch.id).version == 2
