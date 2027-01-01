"""One contract for both agent stores (PLT-056): the in-memory fake, and PostgreSQL, which runs in CI (agents_pg.py). Times
are real, because the durable store has a clock of its own."""
import time
from dataclasses import replace
from itertools import product

import pytest

from agents_pg import PgAgents, skip_or_fail
from identity import IdentityError
from identity.agent_pg import PostgresAgentStore
from identity.agent_store import ENDS, STOPPED, ConfirmedSchedule, InMemoryAgentStore
from identity.agent_tokens import AgentGrant, issue_run_token, verify_run_token
from identity.run_registry import RunStatus
from test_agent_run_mint_caller import _cfg, _service_token, _world

NO_SERVER = skip_or_fail()
TERMS = '{"caps":{"calls":5},"tools":["sales_order.list"]}'


@pytest.fixture(scope="module")
def pg():
    if NO_SERVER:
        pytest.skip(NO_SERVER)
    made = PgAgents()
    yield made
    made.drop()


@pytest.fixture(params=["fake", "postgres"])
def store(request):
    if request.param == "fake":
        yield InMemoryAgentStore()
        return
    pg = request.getfixturevalue("pg")
    pg.empty()
    yield pg.store()
    pg.close_stores()


def refused(act, code, reason=None):
    with pytest.raises(IdentityError) as e:
        act()
    assert e.value.code == code and reason in (None, e.value.reason), (e.value.code, e.value.reason)


def grant(**over):
    row = dict(tenant_id="t-a", agent_id="agt_1", grant_id="gr_1", version=1, active=True, max_data_class="C1",
               owner_id="p-owner", expires_at=int(time.time()) + 3600, terms=TERMS)
    return AgentGrant(**row | over)


def schedule(**over):
    row = dict(tenant_id="t-a", schedule_id="s1", version=1, owner_id="p-owner", agent_id="agt_1", grant_id="gr_1",
               grant_version=1, start_at=int(time.time()) - 5, cadence_s=300, window_s=300, session_version=1)
    return ConfirmedSchedule(**row | over)


def seen(store, tenant="t-a", agent="agt_1"):
    """The number of the stop that this agent has now: what a release names."""
    return store.stop_of_agent(tenant, agent).number


def again(store, **over):
    """The next version of s1, the same but for `over`, confirmed."""
    kept = store.get_schedule("t-a", "s1")
    store.confirm_schedule(replace(kept, version=kept.version + 1, **over))


def ready(store, **over):
    """A grant, and a schedule on it whose slot 0 is due. Gives the start."""
    store.put_grant(grant())
    store.confirm_schedule(schedule(**over))
    return lambda sid="s1", version=1, slot=0, tenant="t-a": store.start_scheduled(tenant, sid, version, slot, 1)


# -- grants (ADR-0120 item 6, AgentGrantPort, ALP-022) -------------------------------------------------------------------
def test_a_grant_is_kept_whole_with_its_owner_expiry_and_terms(store):
    store.put_grant(grant())
    assert store.get_grant("t-a", "gr_1") == store.grant_of_agent("t-a", "agt_1") == grant(
        expires_at=store.get_grant("t-a", "gr_1").expires_at)
    for terms in ("[]", '{"b":1, "a":2}', '{"b":1,"a":2}', "{", '{"a":1,"a":1}'):
        refused(lambda: store.put_grant(grant(grant_id="gr_2", agent_id="agt_2", terms=terms)), "IDN-051", "terms")


@pytest.mark.parametrize("state", sorted(STOPPED))
def test_every_stop_makes_a_grant_inactive_raises_its_version_and_ends_its_runs(store, state):
    run = ready(store)()
    store.stop_grant("t-a", "gr_1", state)
    kept = store.get_grant("t-a", "gr_1")
    assert (kept.active, kept.version) == (False, 2)
    ended = store.get_run("t-a", run.run_id)
    assert (ended.status, ended.version) == (RunStatus.CANCELLED, 2)
    assert store.claim_mint("t-a", run.run_id, 2) is False
    refused(lambda: store.confirm_schedule(schedule(version=2)), "IDN-077", "grant_other")


def test_off_then_on_never_uses_a_version_again(store):
    store.put_grant(grant())
    store.stop_grant("t-a", "gr_1", "paused")
    for used in (1, 2):
        refused(lambda: store.put_grant(grant(version=used)), "IDN-077", "grant_raced")
    store.put_grant(grant(version=3))
    assert store.get_grant("t-a", "gr_1").active and store.get_grant("t-a", "gr_1").version == 3
    refused(lambda: store.put_grant(grant(version=5)), "IDN-077", "grant_raced")


@pytest.mark.parametrize("state,why", [("suspended", "grant_stopped"), ("killed", "agent_killed")])
def test_a_killed_or_suspended_grant_comes_back_only_as_a_release(store, state, why):
    store.put_grant(grant())
    store.stop_grant("t-a", "gr_1", state)
    refused(lambda: store.put_grant(grant(version=3)), "IDN-077", why)
    for weaker in ("paused", "expired"):  # no way around it
        store.stop_grant("t-a", "gr_1", weaker)
        next_one = store.get_grant("t-a", "gr_1").version + 1
        refused(lambda: store.put_grant(grant(version=next_one)), "IDN-077", why)
    assert next_one == 3 and store.get_grant("t-a", "gr_1").active is False
    assert store.stop_of_agent("t-a", "agt_1").why == why
    store.put_grant(grant(version=3), release=seen(store))
    assert store.stop_of_agent("t-a", "agt_1") is None
    assert store.get_grant("t-a", "gr_1").active


def test_a_kill_stays_with_the_agent_when_its_grant_is_revoked(store):
    store.put_grant(grant())
    store.put_grant(grant(tenant_id="t-b"))
    for state in ("killed", "revoked"):
        store.stop_grant("t-a", "gr_1", state)
    refused(lambda: store.put_grant(grant(grant_id="gr_2")), "IDN-077", "agent_killed")
    assert store.grant_of_agent("t-a", "agt_1") is None
    store.put_grant(grant(grant_id="gr_3", agent_id="agt_2"))  # another agent
    store.put_grant(grant(tenant_id="t-b", version=2))  # the same agent id in another company
    store.put_grant(grant(grant_id="gr_2"), release=seen(store))
    assert store.grant_of_agent("t-a", "agt_1").active
    store.stop_grant("t-a", "gr_2", "revoked")
    store.put_grant(grant(grant_id="gr_4"))  # the release ended the kill, so a plain revoke asks for no other


def test_a_refused_release_does_not_end_the_kill(store):
    store.put_grant(grant())
    store.stop_grant("t-a", "gr_1", "killed")
    refused(lambda: store.put_grant(grant(grant_id="gr_2"), release=seen(store)), "IDN-077", "grant_raced")  # gr_1 is not revoked
    store.stop_grant("t-a", "gr_1", "revoked")
    refused(lambda: store.put_grant(grant(grant_id="gr_2")), "IDN-077", "agent_killed")


@pytest.mark.parametrize("state", ["suspended", "killed"])
def test_a_release_does_not_lift_a_later_stop(store, state):
    """Decided, then somebody stops the agent again: they were told that it worked, so it must hold."""
    store.put_grant(grant())
    store.stop_grant("t-a", "gr_1", state)
    decided = seen(store)
    store.stop_grant("t-a", "gr_1", state)
    for version in (3, 4):
        refused(lambda: store.put_grant(grant(version=version), release=decided), "IDN-077", "release_stale")
    assert store.get_grant("t-a", "gr_1").active is False
    refused(lambda: store.put_grant(grant(version=3), release=seen(store)), "IDN-077", "grant_raced")
    store.put_grant(grant(version=4), release=seen(store))


def test_a_release_by_a_new_grant_does_not_lift_a_later_kill(store):
    store.put_grant(grant())
    for state in ("killed", "revoked"):
        store.stop_grant("t-a", "gr_1", state)
    decided = seen(store)
    store.stop_grant("t-a", "gr_1", "killed")
    refused(lambda: store.put_grant(grant(grant_id="gr_2"), release=decided), "IDN-077", "release_stale")
    refused(lambda: store.put_grant(grant(grant_id="gr_2")), "IDN-077", "agent_killed")
    store.put_grant(grant(grant_id="gr_2"), release=seen(store))


def test_a_release_is_for_a_stop_that_is_there(store):
    refused(lambda: store.put_grant(grant(), release=1), "IDN-077", "release_stale")
    store.put_grant(grant())
    refused(lambda: store.confirm_schedule(schedule(), release=1), "IDN-079", "release_stale")
    for wrong in (True, 0, "1"):
        refused(lambda: store.put_grant(grant(version=2), release=wrong), "IDN-051")
        refused(lambda: store.confirm_schedule(schedule(), release=wrong), "IDN-051")


def test_a_confirmation_does_not_lift_a_later_stop(store):
    ready(store)
    store.stop_schedule("t-a", "s1")
    kept = store.get_schedule("t-a", "s1")
    store.stop_schedule("t-a", "s1")
    refused(lambda: store.confirm_schedule(replace(kept, version=2), release=kept.held), "IDN-079", "release_stale")
    store.confirm_schedule(replace(kept, version=2), release=store.get_schedule("t-a", "s1").held)


def test_a_suspension_ends_with_its_grant(store):
    """Unlike a kill: ADR-0120 item 7 says so, and that a kill is the stop that stays."""
    store.put_grant(grant())
    for state in ("suspended", "revoked"):
        store.stop_grant("t-a", "gr_1", state)
    assert store.stop_of_agent("t-a", "agt_1") is None
    store.put_grant(grant(grant_id="gr_2"))


def test_a_kill_stops_the_agent_whichever_of_its_grants_is_named(store):
    store.put_grant(grant())
    store.stop_grant("t-a", "gr_1", "revoked")
    store.put_grant(grant(grant_id="gr_2"))
    store.confirm_schedule(schedule(grant_id="gr_2"))
    run = store.start_scheduled("t-a", "s1", 1, 0, 1)
    store.stop_grant("t-a", "gr_1", "killed")
    assert not store.get_grant("t-a", "gr_2").active, "the agent goes on"
    assert store.get_run("t-a", run.run_id).status is RunStatus.CANCELLED
    store.stop_grant("t-a", "gr_2", "revoked")
    refused(lambda: store.put_grant(grant(grant_id="gr_3")), "IDN-077", "agent_killed")


def test_a_kill_is_not_weakened_to_a_suspension(store):
    store.put_grant(grant())
    for state, version in (("suspended", 2), ("killed", 3), ("suspended", 3), ("revoked", 4)):
        store.stop_grant("t-a", "gr_1", state)
        assert store.get_grant("t-a", "gr_1").version == version


def test_revoked_is_final_and_its_id_is_not_used_again(store):
    store.put_grant(grant())
    store.stop_grant("t-a", "gr_1", "revoked")
    store.stop_grant("t-a", "gr_1", "suspended")
    assert store.get_grant("t-a", "gr_1").version == 2 and store.grant_of_agent("t-a", "agt_1") is None
    for version in (1, 3):
        refused(lambda: store.put_grant(grant(version=version)), "IDN-077", "grant_raced")
    store.put_grant(grant(grant_id="gr_2"))
    assert store.grant_of_agent("t-a", "agt_1").grant_id == "gr_2"


def test_one_grant_for_an_agent_and_no_other_owner_or_agent_for_a_grant(store):
    store.put_grant(grant())
    refused(lambda: store.put_grant(grant(grant_id="gr_2")), "IDN-077", "grant_raced")
    for other in ({"owner_id": "p-2"}, {"agent_id": "agt_2"}):
        refused(lambda: store.put_grant(grant(version=2, **other)), "IDN-077", "grant_raced")


def test_a_grant_is_off_from_the_second_it_expires(store):
    refused(lambda: store.put_grant(grant(expires_at=int(time.time()) - 1)), "IDN-077", "grant_expired")
    ends = int(time.time()) + 2
    store.put_grant(grant(expires_at=ends))
    store.confirm_schedule(schedule())
    assert store.get_grant("t-a", "gr_1").active
    time.sleep(max(0, ends - time.time()) + 0.05)
    assert store.get_grant("t-a", "gr_1").active is False
    refused(lambda: store.start_scheduled("t-a", "s1", 1, 0, 1), "IDN-077", "grant_other")


def test_what_nobody_has_is_none_or_refused(store):
    assert store.get_grant("t-a", "gr_9") is None and store.get_schedule("t-a", "s9") is None
    assert store.get_run("t-a", "r9") is None and store.claim_mint("t-a", "r9", 1) is False
    refused(lambda: store.stop_grant("t-a", "gr_9", "killed"), "IDN-077", "grant_unknown")
    refused(lambda: store.stop_schedule("t-a", "s9"), "IDN-079", "schedule_unknown")
    refused(lambda: store.end_run("t-a", "r9", "failed"), "IDN-079", "run_unknown")
    refused(lambda: store.stop_grant("t-a", "gr_9", "active"), "IDN-051")
    refused(lambda: store.end_run("t-a", "r9", "whatever"), "IDN-051")


def moment(store, version=1, slot=0):
    """The id of the run of this slot: it names the moment, start_at + slot * cadence."""
    s = store.get_schedule("t-a", "s1")
    return f"srun_s1_v{version}_{s.start_at + slot * s.cadence_s}"


# -- the second check (Q-936) ----------------------------------------------------------------------------------------------
def test_a_run_is_made_from_what_the_owner_confirmed(store):
    before = int(time.time())
    run = ready(store)()
    assert (run.tenant_id, run.run_id, run.runtime_id, run.agent_id, run.grant_id, run.grant_version, run.on_behalf_of,
            run.thread_id, run.schedule_id, run.session_id, run.status, run.version) == (
        "t-a", moment(store), "svc-runtime", "agt_1", "gr_1", 1, "p-owner", None, "s1", None, RunStatus.RUNNING, 1)
    assert before - 1 <= run.started_at <= time.time() + 1
    assert store.get_run("t-a", run.run_id) == run


@pytest.mark.parametrize("named,reason", [
    ({"sid": "s2"}, "schedule_unknown"), ({"sid": "S1"}, "schedule_unknown"), ({"tenant": "t-b"}, "schedule_unknown"),
    ({"version": 2}, "schedule_other"), ({"slot": 1}, "slot_not_due"), ({"slot": -1}, "slot_not_due"),
    ({"slot": 2 ** 62}, "slot_not_due")])
def test_only_the_due_slot_of_the_confirmed_schedule_starts(store, named, reason):
    start = ready(store)
    refused(lambda: start(**named), "IDN-079", reason)
    assert store.get_run("t-a", moment(store)) is None


def test_a_slot_starts_only_inside_its_window(store):
    refused(ready(store, start_at=int(time.time()) - 100, window_s=60), "IDN-079", "slot_not_due")


def test_a_schedule_needs_the_owners_own_grant_exactly_as_it_is(store):
    store.put_grant(grant())
    for other in ({"owner_id": "p-2"}, {"agent_id": "agt_2"}, {"grant_id": "gr_2"}, {"grant_version": 2}):
        refused(lambda: store.confirm_schedule(schedule(**other)), "IDN-077", "grant_other")
    assert store.get_schedule("t-a", "s1") is None


def test_an_old_confirmation_starts_nothing_on_a_changed_grant(store):
    start = ready(store)
    store.put_grant(grant(version=2))
    refused(start, "IDN-077", "grant_other")


def test_a_schedule_is_not_confirmed_on_a_stopped_grant(store):
    store.put_grant(grant())
    store.stop_grant("t-a", "gr_1", "paused")
    refused(lambda: store.confirm_schedule(schedule(grant_version=2)), "IDN-077", "grant_other")


def test_a_second_person_cannot_take_over_a_schedule(store):
    ready(store)
    kept = store.get_schedule("t-a", "s1")
    store.put_grant(grant(grant_id="gr_2", agent_id="agt_2", owner_id="p-2"))
    refused(lambda: store.confirm_schedule(schedule(version=2, owner_id="p-2", agent_id="agt_2", grant_id="gr_2")),
            "IDN-079", "schedule_raced")
    assert store.get_schedule("t-a", "s1") == kept


def test_a_schedule_that_others_stopped_needs_a_release(store):
    ready(store)
    store.stop_schedule("t-a", "s1")
    store.stop_schedule("t-a", "s1", by_owner=True)  # does not weaken the first stop
    assert store.get_schedule("t-a", "s1").held
    refused(lambda: again(store), "IDN-079", "schedule_stopped")
    kept = store.get_schedule("t-a", "s1")
    store.confirm_schedule(replace(kept, version=2), release=kept.held)
    kept = store.get_schedule("t-a", "s1")
    assert (kept.active, kept.held) == (True, None)
    store.stop_schedule("t-a", "s1", by_owner=True)
    again(store)  # their own stop: their next yes is enough


def test_a_changed_grant_needs_a_new_confirmation(store):
    start = ready(store)
    run = start()
    store.put_grant(grant(version=2))
    assert store.get_run("t-a", run.run_id).status is RunStatus.CANCELLED
    refused(lambda: store.confirm_schedule(schedule(grant_version=2)), "IDN-079", "schedule_raced")
    again(store, grant_version=2)
    refused(lambda: start(version=2), "IDN-079", "slot_used")  # the cancelled run was for this moment
    again(store, start_at=int(time.time()))
    assert start(version=3).grant_version == 2


def test_a_schedule_that_is_off_or_changed_ends_its_run(store):
    start = ready(store)
    run = start()
    store.stop_schedule("t-a", "s1", by_owner=True)
    assert store.get_run("t-a", run.run_id).status is RunStatus.CANCELLED
    assert store.get_schedule("t-a", "s1").active is False
    refused(start, "IDN-079", "schedule_off")
    again(store)
    refused(lambda: start(version=2), "IDN-079", "slot_used")
    again(store, start_at=int(time.time()))
    second = start(version=3)
    again(store)
    assert store.get_run("t-a", second.run_id).status is RunStatus.CANCELLED


@pytest.mark.parametrize("why", sorted(ENDS))
def test_a_due_moment_runs_once_however_it_ended_and_whatever_the_version(store, why):
    start = ready(store)
    store.end_run("t-a", start().run_id, why, control=True)
    again(store)
    refused(lambda: start(version=2), "IDN-079", "slot_used")


def test_an_edit_leaves_only_later_moments(store):
    now = int(time.time())
    start = ready(store, start_at=now - 100)
    first = start()  # late: it began after the next moment below was due, and that one is still free
    store.end_run("t-a", first.run_id, "completed")
    again(store, start_at=now - 50)
    store.end_run("t-a", start(version=2).run_id, "completed")
    again(store, start_at=now - 200, cadence_s=120, window_s=120)  # slot 1 was due 80 s ago
    refused(lambda: start(version=3, slot=1), "IDN-079", "slot_used")
    again(store, start_at=now - 30, cadence_s=200, window_s=200)
    assert start(version=4).run_id == moment(store, version=4)


def test_the_next_slot_waits_for_an_open_run_and_then_starts(store):
    began = int(time.time())
    start = ready(store, start_at=began, cadence_s=3, window_s=3)
    first = start()
    time.sleep(max(0, began + 3.2 - time.time()))
    refused(lambda: start(slot=1), "IDN-079", "run_open")
    store.end_run("t-a", first.run_id, "completed")
    assert start(slot=1).run_id == moment(store, slot=1)


def test_a_confirmation_ends_with_the_owners_sessions(store):
    ready(store)
    for now_is in (2, 0):
        refused(lambda: store.start_scheduled("t-a", "s1", 1, 0, now_is), "IDN-079", "confirmation_ended")
    again(store, session_version=2)
    assert store.start_scheduled("t-a", "s1", 2, 0, 2).obo_session_version == 2


# -- a run's identity and end ------------------------------------------------------------------------------------------------
def test_a_run_id_is_used_once_and_an_end_is_final(store):
    start = ready(store)
    run = start()
    refused(start, "IDN-079", "slot_used")
    assert store.end_run("t-a", run.run_id, "completed") is True
    assert store.end_run("t-a", run.run_id, "killed", control=True) is False
    kept = store.get_run("t-a", run.run_id)
    assert (kept.status, kept.version) == (RunStatus.FINISHED, 2) and store.claim_mint("t-a", run.run_id, 2) is False
    refused(start, "IDN-079", "slot_used")


def test_one_company_never_sees_or_changes_another_ones_rows(store):
    run = ready(store)()
    store.put_grant(grant(tenant_id="t-b"))
    assert store.get_run("t-b", run.run_id) is None and store.claim_mint("t-b", run.run_id, 1) is False
    refused(lambda: store.end_run("t-b", run.run_id, "killed", control=True), "IDN-079", "run_unknown")
    store.stop_grant("t-b", "gr_1", "killed")
    assert store.get_grant("t-a", "gr_1").active and store.get_run("t-a", run.run_id) == run


def test_ids_are_compared_byte_for_byte(store):
    start = ready(store)
    store.confirm_schedule(schedule(schedule_id="S1"))
    store.confirm_schedule(schedule(schedule_id="\u00e9"))
    small, large = start(), start("S1")
    assert small.run_id.startswith("srun_s1_v1_") and large.run_id.startswith("srun_S1_v1_")
    store.end_run("t-a", small.run_id, "failed")
    assert store.get_run("t-a", large.run_id).status is RunStatus.RUNNING
    refused(lambda: start("e\u0301"), "IDN-079", "schedule_unknown")
    assert store.get_run("t-a", small.run_id + " ") is None and store.get_grant("t-a", "GR_1") is None


def test_the_claim_moves_the_version_once(store):
    run = ready(store)()
    assert [store.claim_mint("t-a", run.run_id, v) for v in (1, 1, 2, 9)] == [True, False, True, False]


def test_the_sweep_leaves_a_run_that_is_not_old(store):
    ready(store)()
    assert store.sweep() == ()


# -- with the mint -----------------------------------------------------------------------------------------------------------
def live_world(store, offset=0):
    w, _ = _world()
    w.clock = w.idn.clock = lambda: int(time.time()) + offset
    return w


def mint(w, store, run):
    return issue_run_token(w.idn, _cfg(), store, store, caller_token=_service_token(w), tenant=run.tenant_id,
                           agent_id=run.agent_id, grant_id=run.grant_id, grant_version=run.grant_version, run_id=run.run_id,
                           on_behalf_of=run.on_behalf_of, obo_session_version=run.obo_session_version, thread_id=None)[0]


@pytest.mark.parametrize("stop", [lambda s, r: s.end_run("t-a", r.run_id, "completed"),
                                  lambda s, r: s.stop_grant("t-a", "gr_1", "killed"),
                                  lambda s, r: s.stop_schedule("t-a", "s1")], ids=["end", "kill of the agent", "schedule"])
def test_mint_and_verify_work_on_the_store_and_stop_with_it(store, stop):
    run = ready(store)()
    w = live_world(store)
    token = mint(w, store, run)

    def verify():
        return verify_run_token(token, _cfg(), store, store, w.repo, now=w.idn.now(), tenant="t-a")
    assert verify().run_id == run.run_id
    stop(store, run)
    for act in (verify, lambda: mint(w, store, run)):
        with pytest.raises(IdentityError) as e:
            act()
        assert e.value.code in ("IDN-077", "IDN-079")


def test_a_registry_ahead_of_identity_gets_its_new_runs_refused(store):
    run = ready(store)()
    refused(lambda: mint(live_world(store, offset=-30), store, run), "IDN-079", "run_time")


# -- the client, without a server ---------------------------------------------------------------------------------------------
def test_the_regular_check_reports_what_is_behind_even_if_the_witness_takes_no_news():
    class Witness:
        def companies(self):
            return {"t-old": 5, "t-new": 1}

        def raise_to(self, tenant_id, n):
            raise IdentityError("IDN-078", "store")

    class Identity:
        def call(self, function):
            return [("t-old", 4), ("t-new", 2)]
    store = PostgresAgentStore(region="r1", witness=Witness(), tenant_region=lambda t: "r1", runtime=None, control=None,
                               identity=Identity())
    assert store.behind() == ("t-old",)


def test_a_start_compares_the_owner_of_the_grant_in_the_fake_too():
    store = InMemoryAgentStore()
    start = ready(store)
    store._grants[("t-a", "gr_1")] = replace(store._grants[("t-a", "gr_1")], owner_id="p-2")
    refused(start, "IDN-077", "grant_other")


# -- a release lifts only what the releaser was shown, in every order of events ----------------------------------------------
EVENTS = ("restore", "suspend", "kill", "revoke", "release")
AFTER = {  # what the agent is before the event: what it is after each of EVENTS
    "active": ("agent_restored", "grant_stopped", "agent_killed", "no grant", "active"),
    "no grant": ("agent_restored", "no grant", "agent_killed", "no grant", "active"),
    "grant_stopped": ("agent_restored", "grant_stopped", "agent_killed", "no grant", "active"),
    "agent_restored": ("agent_restored", "agent_restored", "agent_killed", "agent_restored", "active"),
    "agent_killed": ("agent_killed", "agent_killed", "agent_killed", "agent_killed", "active"),
}
ORDERS = [(first, *rest) for first in ("restore", "kill") for more in range(4) for rest in product(EVENTS, repeat=more)]


def reopen_fake(store, tenant):
    """What agents.reopen_company does to the grants of a company, for the fake."""
    n = store._next()
    for key, g in list(store._grants.items()):
        if key[0] == tenant:
            store._grants[key] = replace(g, version=g.version + 1)
            store._states[key] = store._states[key] if store._states[key] in ("revoked", "killed") else "suspended"
            killed = store._stops.get((tenant, g.agent_id), ("",))[0] == "agent_killed"
            store._stops[(tenant, g.agent_id)] = ("agent_killed" if killed else "agent_restored", n)


def follow(store, reopen, order):
    """One agent in a company of its own, with `stop_of_agent` read after each event. Then every number that was read before a
    later stop or release is tried, and no release, and the number of now. True: each was answered as AFTER says."""
    tenant, state, stop, grants, shown, old, got, want = "-".join(order), "active", None, [], [], [], [], []

    def put(release):
        live = store.grant_of_agent(tenant, "agt_1")
        new = dict(grant_id=live.grant_id, version=live.version + 1) if live else dict(grant_id=f"gr_{len(grants) + 1}")
        try:
            store.put_grant(grant(tenant_id=tenant, **new), release=release)
        except IdentityError as e:
            return e.reason
        grants.append(new["grant_id"])
        return "accepted"
    put(None)
    for event in order:
        if event == "restore":
            reopen(store, tenant)
        elif event == "release":
            got.append(put(stop and stop.number))
            want.append("accepted")
        else:
            store.stop_grant(tenant, grants[-1], {"suspend": "suspended", "kill": "killed", "revoke": "revoked"}[event])
        if event != "revoke":  # another stop, or a release: what was read before it is worth nothing now
            old, shown = old + shown, []
        state, stop = AFTER[state][EVENTS.index(event)], store.stop_of_agent(tenant, "agt_1")
        shown += [stop.number] if stop else []
    stopped = state in ("grant_stopped", "agent_restored", "agent_killed")
    got += [stop and stop.why, *(put(n) for n in (old if stopped else old + shown)), put(None)]
    want += [state if stopped else None, *["release_stale"] * len(old if stopped else old + shown), state if stopped else "accepted"]
    if stopped:
        got.append(put(stop and stop.number))
        want.append("accepted")
    return got == want and store.stop_of_agent(tenant, "agt_1") is None


@pytest.mark.parametrize("first", ["restore", "kill"])
def test_a_release_lifts_only_what_was_shown_in_every_order(store, first, request):
    reopen = reopen_fake if isinstance(store, InMemoryAgentStore) else request.getfixturevalue("pg").reopen
    assert ["-".join(o) for o in ORDERS if o[0] == first and not follow(store, reopen, o)] == []
