"""What only the real database can show about the agent store (PLT-056): logins, processes, lost connections, time limits,
restored copies and the migrations. The shared rules are in test_agent_store_contract.py. Runs in CI (agents_pg.py)."""
import os
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from multiprocessing import get_context
from pathlib import Path

import pytest

from agents_pg import PgAgents, Proxy, skip_or_fail, store_in_a_process
from identity import IdentityError
from identity.run_registry import RunStatus
from identity import agent_pg
from test_agent_store_contract import again, grant, moment, pg, ready, refused, schedule  # noqa: F401
import test_agent_store_contract as contract

if skip_or_fail():
    pytest.skip(skip_or_fail(), allow_module_level=True)

FOUR = ("runtime", "control", "identity", "witness")
MAY = {"runtime": {"region", "start_scheduled", "end_own_run"},
       "control": {"region", "end_any_run", "stop_grant", "stop_schedule", "stale_companies", "sweep_company"},
       "identity": {"region", "grant_of", "stop_of", "schedule_of", "run_of", "heads", "put_grant", "confirm_schedule", "claim_mint"}}


@pytest.fixture
def db(pg):  # noqa: F811
    pg.empty()
    yield pg
    pg.close_stores()


@pytest.fixture
def store(db):
    return db.store()


def fails(act, text=""):
    import asyncpg

    with pytest.raises(asyncpg.PostgresError) as e:
        act()
    assert text in str(e.value), e.value


# -- who writes: real logins with the least rights ---------------------------------------------------------------------------
@pytest.mark.parametrize("who", sorted(MAY))
def test_each_login_may_run_its_own_functions_and_nothing_else(db, who):
    can = db.as_login(who, "SELECT p.proname FROM pg_proc p WHERE p.pronamespace = 'agents'::regnamespace "
                           "AND has_function_privilege(p.oid, 'EXECUTE')")
    assert {r[0] for r in can} == MAY[who]
    for sql in ("SELECT * FROM agents.agent_run", "UPDATE agents.agent_run SET version = 9", "DELETE FROM agents.agent_grant",
                "INSERT INTO agents.runtime_login VALUES (current_user, 'svc-x')", "SELECT agents.reopen_company('t-a', 5)",
                "TRUNCATE agents.company_head", "SET ROLE agents_owner"):
        fails(lambda: db.as_login(who, sql), "permission denied")


def test_a_runtime_login_writes_its_own_account_and_ends_only_its_own_runs(db, store):
    run = ready(store)()
    other = db.store(runtime="other_runtime")
    refused(lambda: other.end_run("t-a", run.run_id, "completed"), "IDN-079", "run_unknown")
    other.confirm_schedule(schedule(schedule_id="s2"))
    assert other.start_scheduled("t-a", "s2", 1, 0, 1).runtime_id == "svc-older"
    assert store.end_run("t-a", run.run_id, "completed") is True


def test_a_forged_field_has_no_place_to_go(db, store):
    ready(store)
    names = {n for r in db.admin("SELECT proargnames FROM pg_proc WHERE proname = 'start_scheduled'") for n in r[0]}
    assert names == {"p_tenant", "p_seen", "p_schedule", "p_version", "p_slot", "p_session_version", "head", "run"}
    fails(lambda: db.as_login("runtime", "SELECT agents.start_scheduled(p_tenant => 't-a', p_seen => 0, p_schedule => 's1', "
                                         "p_version => 1, p_slot => 0, p_session_version => 1, p_owner => 'p-2')"),
          "does not exist")


@pytest.mark.parametrize("sql", [
    "UPDATE agents.agent_run SET on_behalf_of = 'p-2', version = version + 1", "DELETE FROM agents.agent_run",
    "UPDATE agents.agent_run SET status = 'running', version = version + 1", "DELETE FROM agents.agent_grant",
    "UPDATE agents.agent_grant SET version = version", "UPDATE agents.agent_grant SET owner_id = 'p-2', version = 9"])
def test_the_rows_hold_even_against_the_owner_of_the_tables(db, store, sql):
    run = ready(store)()
    store.end_run("t-a", run.run_id, "completed")
    fails(lambda: db.run(f"BEGIN; SET LOCAL ROLE agents_owner; SET LOCAL agents.tenant = 't-a'; {sql}; COMMIT", script=True))
    assert store.get_run("t-a", run.run_id).on_behalf_of == "p-owner"


@pytest.mark.parametrize("changes", [{"user": "postgres", "password": os.environ["AGENTS_PG_PASSWORD"]}, "other role"])
def test_a_login_with_other_rights_is_not_used(db, changes):
    how = {"role": "agents_control"} if changes == "other role" else changes
    refused(lambda: db.database("identity", **how).call("heads"), "IDN-078")


def test_another_region_is_refused_before_anything_is_sent(db):
    refused(lambda: db.database("identity", region="r2").call("heads"), "IDN-078")
    for of in (lambda t: "r2", lambda t: None, lambda t: 1 / 0):
        refused(lambda: db.store(tenant_region=of).get_run("t-a", "r"), "IDN-078", "other_region")


def warm(store):
    """Connects every login. The first connection may take longer on a slow test machine than the real limits allow."""
    for act in (lambda: store.end_run("t-a", "none", "failed"), lambda: store.end_run("t-a", "none", "failed", control=True),
                lambda: store.get_run("t-a", "none")):
        for _ in range(20):
            try:
                act()
                break
            except IdentityError as exc:
                if exc.code == "IDN-079":
                    break
        else:
            pytest.fail("no connection")


def test_a_login_with_one_function_too_many_is_not_used(db, store, monkeypatch):
    store.put_grant(grant())
    extra = f"FUNCTION agents.reopen_company(text, bigint) {{}} {db.name}_identity"
    db.admin("GRANT EXECUTE ON " + extra.format("TO"))
    try:
        refused(lambda: db.database("identity").call("heads"), "IDN-078")
        monkeypatch.setattr(agent_pg, "_TOO_MUCH_TO_RUN", "")  # without this part nobody notices
        assert len(db.database("identity").call("heads")) == 1
    finally:
        db.admin("REVOKE EXECUTE ON " + extra.format("FROM"))


# -- two processes -------------------------------------------------------------------------------------------------------------
def _racer(logins, run_id, act, gate, out):
    try:
        store = store_in_a_process(logins)
        store.get_run("t-a", run_id)  # connected before the race
        gate.wait(60)
        won = store.claim_mint("t-a", run_id, 1) if act == "claim" else store.end_run("t-a", run_id, "killed", control=True)
        out.put((act, won))
    except Exception as exc:
        out.put((act, type(exc).__name__))


@pytest.mark.parametrize("acts", [("claim", "claim"), ("claim", "end")])
def test_two_processes_race_the_claim(db, store, acts):
    ctx, start = get_context("spawn"), ready(store)
    logins = {who: db.login(who) for who in FOUR}
    for n in range(4):
        store.confirm_schedule(schedule(schedule_id=f"r{n}"))
        run, gate, out = start(f"r{n}"), ctx.Barrier(2), ctx.Queue()
        both = [ctx.Process(target=_racer, args=(logins, run.run_id, a, gate, out)) for a in acts]
        [p.start() for p in both]
        got = sorted(out.get(timeout=90) for _ in both)
        [p.join(60) for p in both]
        kept = store.get_run("t-a", run.run_id)
        if "end" in acts:
            assert got[1] == ("end", True) and got[0][1] in (True, False), got
            assert kept.status is RunStatus.CANCELLED and kept.version == 2 + got[0][1]
            assert store.claim_mint("t-a", run.run_id, kept.version) is False
        else:
            assert got == [("claim", False), ("claim", True)] and kept.version == 2


def test_a_kill_and_a_new_grant_at_the_same_moment_leave_no_active_agent(db, store):
    """Whichever comes first: the kill refuses the new grant, or reaches it."""
    other = db.store()
    for n in range(8):
        agent, gate, got = f"agt_{n}", threading.Barrier(2), []
        store.put_grant(grant(grant_id=f"old_{n}", agent_id=agent))
        store.stop_grant("t-a", f"old_{n}", "revoked")

        def act(what):
            gate.wait(30)
            try:
                what()
            except IdentityError as exc:
                got.append(exc.reason)
        both = [threading.Thread(target=act, args=(what,)) for what in (
            lambda: store.stop_grant("t-a", f"old_{n}", "killed"),
            lambda: other.put_grant(grant(grant_id=f"new_{n}", agent_id=agent)))]
        [t.start() for t in both]
        [t.join(30) for t in both]
        kept = store.get_grant("t-a", f"new_{n}")
        assert (got, kept) == (["agent_killed"], None) or got == [] and kept.active is False, (got, kept)


def test_of_two_releases_at_the_same_moment_one_wins(db, store):
    other, gate, got = db.store(), threading.Barrier(2), []
    store.put_grant(grant())
    for state in ("killed", "revoked"):
        store.stop_grant("t-a", "gr_1", state)
    number = contract.seen(store)

    def act(which, grant_id):
        gate.wait(30)
        try:
            which.put_grant(grant(grant_id=grant_id), release=number)
            got.append("won")
        except IdentityError as exc:
            got.append(exc.reason)
    both = [threading.Thread(target=act, args=pair) for pair in ((store, "gr_2"), (other, "gr_3"))]
    [t.start() for t in both]
    [t.join(30) for t in both]
    assert sorted(got) == ["release_stale", "won"]


def test_a_release_and_a_later_kill_at_the_same_moment_leave_no_active_agent(db, store):
    """Whichever comes first: the kill makes the release stale, or stops the grant that it gave."""
    other = db.store()
    for n in range(8):
        agent, gate, got = f"agt_{n}", threading.Barrier(2), []
        store.put_grant(grant(grant_id=f"old_{n}", agent_id=agent))
        for state in ("killed", "revoked"):
            store.stop_grant("t-a", f"old_{n}", state)
        number = contract.seen(store, agent=agent)

        def release():
            gate.wait(30)
            try:
                other.put_grant(grant(grant_id=f"new_{n}", agent_id=agent), release=number)
            except IdentityError as exc:
                got.append(exc.reason)

        def kill():
            gate.wait(30)
            store.stop_grant("t-a", f"old_{n}", "killed")
        both = [threading.Thread(target=what) for what in (release, kill)]
        [t.start() for t in both]
        [t.join(30) for t in both]
        kept = store.get_grant("t-a", f"new_{n}")
        assert (got, kept) == (["release_stale"], None) or got == [] and kept.active is False, (got, kept)
        assert store.stop_of_agent("t-a", agent).why == "agent_killed"


@contextmanager
def held(db, tenant_id):
    """Another session in the middle of a write of this company."""
    import asyncio

    import asyncpg

    loop = asyncio.new_event_loop()
    conn = loop.run_until_complete(asyncpg.connect(host="127.0.0.1", port=db.port, user="postgres", database=db.name,
                                                   password=os.environ["AGENTS_PG_PASSWORD"], ssl=False))
    try:
        loop.run_until_complete(conn.execute("BEGIN"))
        loop.run_until_complete(conn.execute("SELECT * FROM agents.company_head WHERE tenant_id = $1 FOR UPDATE", tenant_id))
        yield
    finally:
        loop.run_until_complete(conn.close())
        loop.close()


def test_one_company_does_not_wait_for_another(db, store):
    ready(store)
    store.put_grant(grant(tenant_id="t-b"))
    quick = db.store(real_limits=True)
    warm(quick)
    with held(db, "t-a"):
        quick.stop_grant("t-b", "gr_1", "paused")
        assert quick.get_grant("t-a", "gr_1").active  # a read does not wait either
        began = time.monotonic()
        refused(lambda: quick.stop_grant("t-a", "gr_1", "paused"), "IDN-078")
        assert time.monotonic() - began < 2


# -- when: durable, crashed, swept -----------------------------------------------------------------------------------------------
CRASH = """
import json, os, sys
from agents_pg import store_in_a_process
store_in_a_process(json.loads(sys.argv[1])).start_scheduled("t-a", "s1", 1, 0, 1)
os._exit(9)
"""


def test_a_run_outlives_its_process_and_the_sweep_ends_it(db, store):
    import json

    ready(store)
    here = Path(__file__).resolve().parent
    done = subprocess.run([sys.executable, "-c", CRASH, json.dumps({who: db.login(who) for who in FOUR})],
                          env=os.environ | {"PYTHONPATH": f"{here}{os.pathsep}{here.parents[1]}"})
    assert done.returncode == 9
    run_id = moment(store)
    assert store.get_run("t-a", run_id).status is RunStatus.RUNNING and store.sweep() == ()
    for age in ("- 602", "+ 700"):  # too old, or dated ahead
        db.past_the_triggers("UPDATE agents.agent_run SET status = 'running', started_at = "
                             f"extract(epoch FROM now())::bigint {age}")
        assert store.sweep() == (("t-a", run_id),) and store.sweep() == ()
        assert store.get_run("t-a", run_id).status is RunStatus.FINISHED


def test_a_write_is_not_reported_done_when_the_witness_did_not_hear_of_it(store):
    run = ready(store)()
    real, store._witness.raise_to = store._witness.raise_to, lambda *a: refuse()

    def refuse():
        raise IdentityError("IDN-078", "store")
    refused(lambda: store.stop_grant("t-a", "gr_1", "killed"), "IDN-078")
    store._witness.raise_to = real
    assert store.get_grant("t-a", "gr_1").active is False and store.claim_mint("t-a", run.run_id, 2) is False


# -- lost and black-holed connections ---------------------------------------------------------------------------------------------
@pytest.fixture
def proxy(db):
    made = Proxy(db.port)
    yield made
    made.close()


def test_a_connection_lost_at_the_start_means_no_run(db, store, proxy):
    start = ready(store)
    far = db.store(ports={"runtime": proxy.port})
    refused(lambda: far.end_run("t-a", "none", "failed"), "IDN-079")  # connected
    proxy.cut = True
    refused(lambda: far.start_scheduled("t-a", "s1", 1, 0, 1), "IDN-078")
    assert store.get_run("t-a", moment(store)) is None
    assert start().run_id == moment(store)


@pytest.mark.parametrize("connected", [True, False])
@pytest.mark.parametrize("who", FOUR)
def test_every_call_ends_under_two_seconds_on_a_black_holed_connection(db, store, proxy, who, connected):
    run = ready(store)()
    far = db.store(ports={who: proxy.port}, real_limits=True)
    calls = {"runtime": [lambda: far.end_run("t-a", run.run_id, "completed"), lambda: far.start_scheduled("t-a", "s1", 1, 0, 1)],
             "control": [lambda: far.end_run("t-a", run.run_id, "killed", control=True),
                         lambda: far.stop_grant("t-a", "gr_1", "killed"), far.sweep],
             "identity": [lambda: far.get_grant("t-a", "gr_1"), lambda: far.get_run("t-a", run.run_id),
                          lambda: far.claim_mint("t-a", run.run_id, 1), lambda: far.put_grant(grant(version=2)), far.behind]}
    calls["witness"] = [act for acts in calls.values() for act in acts if act != far.sweep]
    if connected:
        warm(far)
    proxy.hole = True
    for act in calls[who]:
        began = time.monotonic()
        refused(act, "IDN-078")
        assert time.monotonic() - began < 2
    assert store.get_run("t-a", run.run_id) == run


# -- a restored old copy, for each company of its own ------------------------------------------------------------------------------
def test_an_old_copy_is_refused_company_by_company_until_a_person_reopens_it(db):
    store = db.store()
    run = ready(store)()
    store.put_grant(grant(tenant_id="t-b"))
    db.copy()
    store = db.store()
    store.end_run("t-a", run.run_id, "completed")
    store.stop_grant("t-a", "gr_1", "revoked")
    store.put_grant(grant(tenant_id="t-c"))  # a company that the copy does not know at all
    db.restore()
    store = db.store()
    assert store.behind() == ("t-a", "t-c")
    for act in (lambda: store.get_grant("t-a", "gr_1"), lambda: store.get_run("t-a", run.run_id),
                lambda: store.claim_mint("t-a", run.run_id, 1), lambda: store.get_grant("t-c", "gr_1"),
                lambda: store.put_grant(grant(tenant_id="t-c", grant_id="gr_2")),
                lambda: store.stop_grant("t-a", "gr_1", "killed")):
        for _ in range(4):  # trying again does not make the copy catch up
            refused(act, "IDN-078", "store_rolled_back")
    assert store.get_grant("t-b", "gr_1").active  # its rows are as new as the witness knows
    for tenant_id in ("t-a", "t-c"):
        db.admin("SELECT agents.reopen_company($1, $2)", tenant_id, store._witness.read(tenant_id))
    assert store.behind() == ()
    kept = store.get_grant("t-a", "gr_1")
    assert kept.active is False and kept.version > 2  # above the version that the lost stop had used
    assert store.get_run("t-a", run.run_id).status is RunStatus.CANCELLED
    kept = store.get_schedule("t-a", "s1")
    assert kept.active is False and kept.version > 1 and store.get_grant("t-c", "gr_1") is None
    fails(lambda: db.admin("SELECT agents.reopen_company('t-b', $1)", store._witness.read("t-b")), "not behind")


def test_a_sweep_does_not_help_an_old_copy_to_catch_up(db):
    ready(db.store())()
    db.copy()
    db.store().stop_grant("t-a", "gr_1", "revoked")
    db.restore()
    db.past_the_triggers("UPDATE agents.agent_run SET started_at = started_at - 5000")
    store = db.store()
    for _ in range(3):
        assert store.sweep() == ()
    assert store.behind() == ("t-a",)


@pytest.mark.parametrize("looked", [True, False])
def test_a_write_that_the_witness_missed_is_told_to_it_by_the_regular_check(db, looked):
    ready(db.store())
    db.copy()
    store = db.store()

    def lost(*_):
        raise IdentityError("IDN-078", "store")
    real, store._witness.raise_to = store._witness.raise_to, lost
    refused(lambda: store.stop_grant("t-a", "gr_1", "killed"), "IDN-078")
    store._witness.raise_to = real
    if looked:
        assert store.behind() == ()
    db.restore()
    store = db.store()
    if looked:
        refused(lambda: store.get_grant("t-a", "gr_1"), "IDN-078", "store_rolled_back")
    else:  # the gap until the next check, as ADR-0120 says
        assert store.get_grant("t-a", "gr_1").active


# -- each rule on its own: it refuses, and in a database that was made without it the same probe fails ----------------------------
def reopened(db, lose):
    """`lose` is done after the backup, which is then restored. Gives the store after the company was opened again."""
    ready(db.store())
    db.copy()
    lose(db.store())
    db.restore()
    store = db.store()
    db.admin("SELECT agents.reopen_company('t-a', $1)", store._witness.read("t-a"))
    return store


def probe_versions_after_a_restore(db):
    store = reopened(db, lambda s: again(s, cadence_s=600))
    store.put_grant(grant(version=store.get_grant("t-a", "gr_1").version + 1), release=contract.seen(store))
    now = store.get_grant("t-a", "gr_1").version
    held = store.get_schedule("t-a", "s1").held
    refused(lambda: store.confirm_schedule(schedule(version=2, grant_version=now), release=held), "IDN-079", "schedule_raced")


def probe_a_lost_moment_does_not_run_again(db):
    kept = schedule(schedule_id="s2")

    def lose(store):
        store.confirm_schedule(kept)
        store.end_run("t-a", store.start_scheduled("t-a", "s2", 1, 0, 1).run_id, "completed")
    store = reopened(db, lose)
    now = store.get_grant("t-a", "gr_1").version + 1
    store.put_grant(grant(version=now), release=contract.seen(store))
    store.confirm_schedule(contract.replace(kept, grant_version=now))
    refused(lambda: store.start_scheduled("t-a", "s2", 1, 0, 1), "IDN-079", "slot_before_restore")


def probe_a_lost_kill_cannot_be_walked_around(db):
    def lose(store):
        for state in ("killed", "revoked"):
            store.stop_grant("t-a", "gr_1", state)
    store = reopened(db, lose)
    store.stop_grant("t-a", "gr_1", "revoked")
    refused(lambda: store.put_grant(grant(grant_id="gr_2")), "IDN-077", "agent_restored")


def probe_a_release_from_before_a_restore_is_stale(db):
    store = db.store()
    ready(store)
    store.stop_grant("t-a", "gr_1", "killed")
    decided = contract.seen(store)
    db.copy()
    db.store().stop_grant("t-a", "gr_1", "revoked")
    db.restore()
    store = db.store()
    db.admin("SELECT agents.reopen_company('t-a', $1)", store._witness.read("t-a"))
    assert store.stop_of_agent("t-a", "agt_1").why == "agent_killed"
    store.stop_grant("t-a", "gr_1", "revoked")
    refused(lambda: store.put_grant(grant(grant_id="gr_2"), release=decided), "IDN-077", "release_stale")


def probe_a_suspension_does_not_hide_a_restore(db):
    store = reopened(db, lambda s: s.stop_grant("t-a", "gr_1", "killed"))
    decided = contract.seen(store)
    store.stop_grant("t-a", "gr_1", "suspended")
    now = store.get_grant("t-a", "gr_1").version + 1
    refused(lambda: store.put_grant(grant(version=now), release=decided), "IDN-077", "release_stale")
    assert store.stop_of_agent("t-a", "agt_1").why == "agent_restored", "the restore is hidden"
    refused(lambda: store.put_grant(grant(version=now)), "IDN-077", "agent_restored")
    store.put_grant(grant(version=now), release=contract.seen(store))
    assert store.stop_of_agent("t-a", "agt_1") is None


def probe_a_lost_stop_of_a_schedule_is_asked_about(db):
    store = reopened(db, lambda s: s.stop_schedule("t-a", "s1"))
    now = store.get_grant("t-a", "gr_1").version + 1
    store.put_grant(grant(version=now), release=contract.seen(store))
    refused(lambda: again(store, grant_version=now), "IDN-079", "schedule_stopped")


def probe_a_start_compares_the_owners(db):
    store = db.store()
    start = ready(store)
    db.past_the_triggers("UPDATE agents.agent_grant SET owner_id = 'p-2'")
    refused(start, "IDN-077", "grant_other")


def probe_the_index_alone_keeps_a_moment_single(db):
    store = db.store()
    store.end_run("t-a", ready(store)().run_id, "completed")
    columns = ("tenant_id, runtime_id, agent_id, grant_id, grant_version, on_behalf_of, obo_session_version, started_at, "
               "status, schedule_id, due_at")
    fails(lambda: db.admin(f"INSERT INTO agents.agent_run (run_id, {columns}) SELECT 'another', {columns} FROM agents.agent_run"),
          "one_run_a_moment")


def probe_the_catalog(db):
    """Rights and search paths as the database has them, for both schemas."""
    for schema, database, plain in (
            ("agents", db.name, {"keep_grant", "keep_run", "now_s", "enter", "begin_write", "end_open_runs", "finish", "stop_now"}),
            ("agents_witness", db.side, set())):
        rows = db.admin("SELECT p.proname, p.prosecdef, p.proconfig, EXISTS (SELECT FROM aclexplode(coalesce(p.proacl, "
                        "acldefault('f', p.proowner))) a WHERE a.grantee = 0) AS everybody FROM pg_proc p "
                        "WHERE p.pronamespace = $1::text::regnamespace", schema, database=database)
        assert rows and {r["proname"] for r in rows if not r["prosecdef"]} == plain, "catalog"
        assert [r["proname"] for r in rows if r["prosecdef"] and r["proconfig"] != ["search_path=pg_catalog, pg_temp"]] == [], "catalog"
        assert [r["proname"] for r in rows if r["everybody"]] == [], "catalog"
        assert db.admin("SELECT c.relname FROM pg_class c, aclexplode(c.relacl) a WHERE c.relnamespace = $1::text::regnamespace "
                        "AND a.grantee <> c.relowner", schema, database=database) == [], "catalog"
        assert db.admin("SELECT 1 FROM pg_namespace n, aclexplode(n.nspacl) a WHERE n.nspname = $1 AND (a.grantee = 0 OR "
                        "a.privilege_type = 'CREATE' AND a.grantee <> n.nspowner)", schema, database=database) == [], "catalog"


def probe_a_kill_outlives_a_restore(db):
    ready(db.store())
    db.store().stop_grant("t-a", "gr_1", "killed")
    db.copy()
    store = db.store()
    store.put_grant(grant(version=3), release=contract.seen(store))
    db.restore()
    db.admin("SELECT agents.reopen_company('t-a', $1)", db.store()._witness.read("t-a"))
    states = [r[0] for r in db.admin("SELECT state FROM agents.agent_grant")]
    assert states == ["killed"], "the kill is gone"


def probe_the_clock_is_read_after_the_wait(db):
    store, began, got = db.store(), int(time.time()), []
    start = ready(store, start_at=began, window_s=3)
    store.get_run("t-a", "none")

    def act():
        try:
            got.append(start().run_id)
        except IdentityError as exc:
            got.append(exc.reason)
    waiting = threading.Thread(target=act)
    with held(db, "t-a"):
        waiting.start()
        time.sleep(max(0, began + 3.3 - time.time()))
    waiting.join(20)
    assert got == ["slot_not_due"], "it used the time from before the wait"


def probe_a_table_shows_one_company(db):
    store = db.store()
    for tenant_id in ("t-a", "t-b"):
        store.put_grant(grant(tenant_id=tenant_id))
        store.confirm_schedule(schedule(tenant_id=tenant_id))
        store.start_scheduled(tenant_id, "s1", 1, 0, 1)
        store.stop_grant(tenant_id, "gr_1", "killed")
    for table in ("company_head", "agent_hold", "agent_grant", "confirmed_schedule", "agent_run"):
        sql = f"SELECT tenant_id FROM agents.{table}"
        assert [r[0] for r in db.as_owner(sql, "t-a")] == ["t-a"], "rows of another company"
        assert db.as_owner(sql) == [], "rows of another company"


def on_a_store(probe, *args):
    return lambda db: probe(db.store(), *args)


USED = """  IF due <= (SELECT max(r.due_at) FROM agents.agent_run r WHERE r.tenant_id = p_tenant AND r.schedule_id = p_schedule) THEN
    RAISE EXCEPTION USING ERRCODE = 'AG079', MESSAGE = 'slot_used';
  END IF;
"""
INDEX = "CREATE UNIQUE INDEX one_run_a_moment ON agents.agent_run (tenant_id, schedule_id, due_at);\n"
TURN = "  head := agents.begin_write(p_tenant, p_seen);\n", "  at := agents.now_s();  -- after the wait for the company's turn\n"
WHICH = """    SELECT g.grant_id, g.state INTO target, was FROM agents.agent_grant g
      WHERE g.tenant_id = p_tenant AND g.agent_id = whom AND g.state <> 'revoked';
"""
RESTORED = """  INSERT INTO agents.agent_hold AS h SELECT DISTINCT p_tenant, g.agent_id, 'restored', p_witness + 1
    FROM agents.agent_grant g WHERE g.tenant_id = p_tenant
    ON CONFLICT (tenant_id, agent_id) DO UPDATE SET n = excluded.n;  -- a kill stays a kill
"""
STALE = """  IF p_release IS NOT NULL AND p_release IS DISTINCT FROM stopped THEN
    RAISE EXCEPTION USING ERRCODE = 'AG077', MESSAGE = 'release_stale';
  END IF;
"""
SUSPENDED = "suspended", "grant_stopped"
NOT_RAISED = "DID NOT RAISE"
RULES = {  # name: the probe, what is taken out, and how the probe fails then
    "a moment runs once": (on_a_store(contract.test_a_due_moment_runs_once_however_it_ended_and_whatever_the_version, "cancelled"),
                           [(USED, ""), (INDEX, "")], NOT_RAISED),
    "an edit leaves later moments": (on_a_store(contract.test_an_edit_leaves_only_later_moments), [(USED, "")], NOT_RAISED),
    "one open run": (on_a_store(contract.test_the_next_slot_waits_for_an_open_run_and_then_starts),
                     [("CREATE UNIQUE INDEX one_open_run", "CREATE INDEX one_open_run")], NOT_RAISED),
    "a confirmation ends with the sessions": (
        on_a_store(contract.test_a_confirmation_ends_with_the_owners_sessions),
        [("IF p_session_version IS DISTINCT FROM s.session_version THEN", "IF false THEN")], NOT_RAISED),
    "a release is said": (on_a_store(contract.test_a_killed_or_suspended_grant_comes_back_only_as_a_release, *SUSPENDED),
                          [("AND g.state = 'suspended'\n", "AND false\n")], NOT_RAISED),
    "a release names its stop": (on_a_store(contract.test_a_release_does_not_lift_a_later_stop, "killed"), [(STALE, "")],
                                 "grant_raced"),
    "a release names its kill": (on_a_store(contract.test_a_release_by_a_new_grant_does_not_lift_a_later_kill), [(STALE, "")],
                                 NOT_RAISED),
    "a second kill counts": (on_a_store(contract.test_a_release_by_a_new_grant_does_not_lift_a_later_kill),
                             [("DO UPDATE SET why = 'killed', n = excluded.n;", "DO UPDATE SET why = 'killed';")], NOT_RAISED),
    "a second suspension counts": (on_a_store(contract.test_a_release_does_not_lift_a_later_stop, "suspended"),
                                   [(" OR p_state = was AND p_state IN ('suspended', 'killed')", "")], NOT_RAISED),
    "a confirmation names its stop": (on_a_store(contract.test_a_confirmation_does_not_lift_a_later_stop),
                                      [("IF p_release IS NOT NULL AND p_release IS DISTINCT FROM halted THEN", "IF false THEN")],
                                      NOT_RAISED),
    "a release from before a restore": (probe_a_release_from_before_a_restore_is_stale,
                                        [("DO UPDATE SET n = excluded.n;", "DO NOTHING;")], NOT_RAISED),
    "a kill stays with the agent": (on_a_store(contract.test_a_kill_stays_with_the_agent_when_its_grant_is_revoked),
                                    [("IF p_release IS NULL AND held IS NOT NULL THEN", "IF false THEN")], NOT_RAISED),
    "a kill names the agent": (on_a_store(contract.test_a_kill_stops_the_agent_whichever_of_its_grants_is_named),
                               [(WHICH, "")], "the agent goes on"),
    "a lost kill": (probe_a_lost_kill_cannot_be_walked_around, [(RESTORED, "")], NOT_RAISED),
    "a restore is not hidden": (probe_a_suspension_does_not_hide_a_restore,
                                [("ORDER BY x.why = 'grant_stopped' LIMIT 1", "ORDER BY x.n DESC, x.why LIMIT 1")],
                                "the restore is hidden"),
    "a suspension after a restore counts": (probe_a_suspension_does_not_hide_a_restore,
                                            [("SELECT x.why, max(x.n) OVER () FROM", "SELECT x.why, x.n FROM")], NOT_RAISED),
    "a lost stop of a schedule": (probe_a_lost_stop_of_a_schedule_is_asked_about, [("active = false, held = p_witness + 1,", "active = false,")],
                                  NOT_RAISED),
    "a schedule that others stopped": (on_a_store(contract.test_a_schedule_that_others_stopped_needs_a_release),
                                       [("IF p_release IS NULL AND halted IS NOT NULL THEN", "IF false THEN")], NOT_RAISED),
    "one owner of a schedule": (on_a_store(contract.test_a_second_person_cannot_take_over_a_schedule),
                                [(" AND excluded.owner_id = s.owner_id", "")], NOT_RAISED),
    "a confirmation needs an active grant": (on_a_store(contract.test_a_schedule_is_not_confirmed_on_a_stopped_grant),
                                             [("AND g.version = p_grant_version AND g.state = 'active'",
                                               "AND g.version = p_grant_version")], NOT_RAISED),
    "a start compares the owners": (probe_a_start_compares_the_owners, [(" AND g.owner_id = s.owner_id", "")], NOT_RAISED),
    "the index of moments": (probe_the_index_alone_keeps_a_moment_single, [(INDEX, "")], NOT_RAISED),
    "search paths": (probe_the_catalog, [("p_release bigint) RETURNS bigint\nLANGUAGE plpgsql SECURITY DEFINER SET search_path = "
                                          "pg_catalog, pg_temp AS $$\nDECLARE head bigint; done bigint; held text; stopped bigint;",
                                          "p_release bigint) RETURNS bigint\nLANGUAGE plpgsql SECURITY DEFINER AS $$\n"
                                          "DECLARE head bigint; done bigint; held text; stopped bigint;")], "catalog"),
    "rights of everybody": (probe_the_catalog, [("REVOKE ALL ON ALL FUNCTIONS IN SCHEMA agents FROM PUBLIC;\n", "")], "catalog"),
    "a stop is not weakened": (on_a_store(contract.test_a_killed_or_suspended_grant_comes_back_only_as_a_release, *SUSPENDED),
                               [("IF array_position(ranks, p_state) > array_position(ranks, was) OR", "IF was <> 'revoked' OR")],
                               NOT_RAISED),
    "versions after a restore": (probe_versions_after_a_restore, [("held = p_witness + 1, version = s.version + lost + 1", "held = p_witness + 1")],
                                 NOT_RAISED),
    "moments after a restore": (probe_a_lost_moment_does_not_run_again, [(", reopened_at = agents.now_s()", "")], NOT_RAISED),
    "a kill after a restore": (probe_a_kill_outlives_a_restore, [("g.state IN ('revoked', 'killed') THEN", "g.state = 'revoked' THEN")],
                               "the kill is gone"),
    "the clock after the wait": (probe_the_clock_is_read_after_the_wait, [("".join(TURN), "".join(reversed(TURN)))],
                                 "from before the wait"),
    "row-level security": (probe_a_table_shows_one_company, [("ENABLE ROW LEVEL SECURITY, FORCE", "ENABLE ROW LEVEL SECURITY, NO FORCE")],
                           "rows of another company"),
}


@pytest.mark.parametrize("name", sorted(RULES))
def test_each_rule_refuses_and_nothing_else_would(db, name):
    probe, taken_out, failure = RULES[name]
    probe(db)
    weak = PgAgents(without=taken_out)
    try:
        with pytest.raises((AssertionError, pytest.fail.Exception), match=failure):
            probe(weak)
    finally:
        weak.drop()


# -- the migrations ------------------------------------------------------------------------------------------------------------------
def test_the_migrations_go_back_only_while_nothing_was_written():
    fresh = PgAgents()
    try:
        fresh.script("0001_agents.down.sql")
        fresh.script("0001_witness.down.sql", fresh.side)
        for name, schema in ((fresh.name, "agents"), (fresh.side, "agents_witness")):
            assert fresh.admin("SELECT count(*) FROM pg_namespace WHERE nspname = $1", schema, database=name)[0][0] == 0
        fresh.script("0001_agents.sql")
        fresh.script("0001_witness.sql", fresh.side)
        fresh.admin("INSERT INTO agents.store (region) VALUES ('r1')")
        fresh.store().put_grant(grant())
        fails(lambda: fresh.script("0001_agents.down.sql"), "in use")
        fails(lambda: fresh.script("0001_witness.down.sql", fresh.side), "in use")
        assert fresh.store().get_grant("t-a", "gr_1").active
    finally:
        fresh.drop()
