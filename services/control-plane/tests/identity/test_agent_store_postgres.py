"""What only the real database can show about the agent store (PLT-056): logins, processes, lost connections, time limits,
restored copies and the migrations. The shared rules are in test_agent_store_contract.py. Runs in CI (agents_pg.py)."""
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from multiprocessing import get_context
from pathlib import Path

import pytest

from agents_pg import PgAgents, Proxy, skip_or_fail, store_in_a_process
from identity import IdentityError
from identity.run_registry import RunStatus
from test_agent_store_contract import grant, pg, ready, refused, schedule  # noqa: F401

if skip_or_fail():
    pytest.skip(skip_or_fail(), allow_module_level=True)

FOUR = ("runtime", "control", "identity", "witness")
MAY = {"runtime": {"region", "start_scheduled", "end_own_run"},
       "control": {"region", "end_any_run", "stop_grant", "stop_schedule", "stale_companies", "sweep_company"},
       "identity": {"region", "grant_of", "schedule_of", "run_of", "heads", "put_grant", "confirm_schedule", "stop_grant",
                    "stop_schedule", "claim_mint"}}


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
    assert store.get_run("t-a", "srun_s1_v1_0").status is RunStatus.RUNNING and store.sweep() == ()
    for age in ("- 602", "+ 700"):  # too old, or dated ahead
        db.past_the_triggers("UPDATE agents.agent_run SET status = 'running', started_at = "
                             f"extract(epoch FROM now())::bigint {age}")
        assert store.sweep() == (("t-a", "srun_s1_v1_0"),) and store.sweep() == ()
        assert store.get_run("t-a", "srun_s1_v1_0").status is RunStatus.FINISHED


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
    assert store.get_run("t-a", "srun_s1_v1_0") is None
    assert start().run_id == "srun_s1_v1_0"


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
    assert store.get_schedule("t-a", "s1").active is False and store.get_grant("t-c", "gr_1") is None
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
