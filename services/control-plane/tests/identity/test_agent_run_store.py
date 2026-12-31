"""PLT-056: the durable grant store, run registry and second check (ADR-0120 item 7). The names of the
README's wiring conditions are in the test names. SQLite is the real client here, so nothing is faked below the desk."""
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from multiprocessing import get_context
from pathlib import Path

import pytest

from identity import IdentityError, PrincipalKind, RoleInfo, StaffIdentity, VerifiedWorkload
from identity.agent_runs import AgentRunDesk, grant_digest, new_grant_id
from identity.agent_store import AgentStore, HeadWitness
from identity.agent_tokens import AgentGrant, AgentRunConfig, issue_run_token, verify_run_token
from identity.run_registry import RUN_MAX_AGE, RunStatus

from conftest import World
from test_agent_run_mint_caller import ISSUER, SIGNER

SERVICES = Path(__file__).resolve().parents[3]
DAY = 86400
CFG = AgentRunConfig(issuer="https://id.test", audience="https://agents.test", signer=SIGNER,
                     runtime_staff_id="svc-runtime", control_staff_ids=frozenset({"svc-control"}))


class Setup:
    """Company t-a with an owner's agent, a schedule of theirs that is due every 300 s, and an open chat thread."""

    def __init__(self, tmp):
        self.w = w = World()
        w.idn.workload_issuers = frozenset({ISSUER})
        for sid in ("svc-runtime", "svc-control", "svc-other"):
            w.repo.put_staff(StaffIdentity(sid, sid, kind=PrincipalKind.SERVICE, workload_id="wl-" + sid))
        self.main, self.side = tmp / "agents.db", tmp / "elsewhere.db"
        self.witness = HeadWitness.create(self.side)
        self.store = AgentStore.create(self.main, self.witness)
        self.approvals, self.threads = [], {("t-a", "th-1"): ("p-owner", "agt_1"), ("t-a", "th-2"): ("p-acct", "agt_1")}
        self.desk = AgentRunDesk(w.idn, CFG, self.store, max_grant_s=30 * DAY,
                                 approved=lambda *asked: self.approvals.append(asked) or True,
                                 thread_of=lambda *ids: self.threads.get(ids))
        self.grant = self.write_grant()
        self.confirm()

    def person(self, pid="p-owner"):
        return self.w.login(pid).access_token

    def service(self, sid="svc-runtime"):
        work = VerifiedWorkload("wl-" + sid, ISSUER, self.w.clock() + 300)
        return self.w.idn.issue_service_token(sid, workload=work, auth_time=self.w.clock()).access_token

    def write_grant(self, pid="p-owner", **over):
        spec = dict(grant_id=new_grant_id(), agent_id="agt_1", max_data_class="C1", expires_at=self.w.clock() + DAY) | over
        return self.desk.write_grant(self.person(pid), "t-a", **spec)

    def confirm(self, pid="p-owner", **over):
        spec = dict(schedule_id="s1", version=1, agent_id="agt_1", start_at=self.w.clock(), cadence_s=300) | over
        return self.desk.confirm_schedule(self.person(pid), "t-a", **spec)

    def scheduled(self, sid="svc-runtime", **over):
        named = dict(tenant="t-a", schedule_id="s1", version=1, slot=0, agent_id="agt_1", on_behalf_of="p-owner") | over
        return self.desk.start_scheduled(self.service(sid), **named)

    def chat(self, pid="p-owner", **over):
        named = dict(tenant="t-a", thread_id="th-1", agent_id="agt_1", on_behalf_of="p-owner") | over
        return self.desk.start_chat(self.service(), self.person(pid), **named)

    def mint(self, run, store=None):
        store = store or self.store
        return issue_run_token(self.w.idn, CFG, store, store, caller_token=self.service(), tenant=run.tenant_id,
                               agent_id=run.agent_id, grant_id=run.grant_id, grant_version=run.grant_version,
                               run_id=run.run_id, on_behalf_of=run.on_behalf_of,
                               obo_session_version=run.obo_session_version, thread_id=run.thread_id)[0]

    def verify(self, token):
        return verify_run_token(token, CFG, self.store, self.w.repo, now=self.w.clock(), tenant="t-a")

    def end(self, run, how="completed", sid="svc-runtime"):
        return self.desk.end(self.service(sid), run.tenant_id, run.run_id, how)


@pytest.fixture
def s(tmp_path):
    return Setup(tmp_path)


def refused(act, code, reason=None):
    with pytest.raises(IdentityError) as e:
        act()
    assert e.value.code == code and reason in (None, e.value.reason), (e.value.code, e.value.reason)


# -- a run that is what it says --------------------------------------------------------------------------------------
def test_a_scheduled_and_a_chat_run_mint_from_the_durable_stores(s):
    run, chat = s.scheduled(), s.chat()
    assert (run.run_id, run.thread_id, run.schedule_id, run.session_id) == ("srun_s1_v1_0", None, "s1", None)
    assert chat.session_id and chat.schedule_id is None and chat.thread_id == "th-1"
    for one in (run, chat):
        assert s.verify(s.mint(one)).run_id == one.run_id


# -- who writes --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("sid", ["svc-other", "svc-control"])
def test_who_writes_only_the_runtime_account_starts_a_run(s, sid):
    refused(lambda: s.scheduled(sid=sid), "IDN-070")
    refused(lambda: s.desk.start_scheduled(s.person(), tenant="t-a", schedule_id="s1", version=1, slot=0,
                                           agent_id="agt_1", on_behalf_of="p-owner"), "IDN-002")
    assert s.store.get_run("t-a", "srun_s1_v1_0") is None


def test_who_writes_an_end_comes_from_the_runtime_or_the_control_plane(s):
    run = s.scheduled()
    refused(lambda: s.end(run, sid="svc-other"), "IDN-070")
    refused(lambda: s.end(run, "whatever"), "IDN-051")
    assert s.end(run, "killed", sid="svc-control") is True
    kept = s.store.get_run("t-a", run.run_id)
    assert (kept.status, kept.version) == (RunStatus.CANCELLED, 2)


def test_who_writes_a_runtime_ends_only_its_own_runs(s):
    run = s.scheduled()
    refused(lambda: s.store.end_run("t-a", run.run_id, RunStatus.FINISHED, "completed", runtime_id="svc-older"),
            "IDN-079", "run_unknown")
    assert s.store.get_run("t-a", run.run_id).status is RunStatus.RUNNING


def test_who_writes_a_grant_only_its_owner_with_the_exact_approval(s):
    tenant, person, digest = s.approvals[0]
    assert (tenant, person, len(digest)) == ("t-a", "p-owner", 64)
    for no in (lambda *a: False, lambda *a: 1, lambda *a: 1 / 0, None):
        s.desk.approved = no
        refused(lambda: s.write_grant(agent_id="agt_2"), "IDN-077", "not_approved")
    refused(lambda: s.desk.write_grant(s.service(), "t-a", grant_id="gr_x", agent_id="agt_2", max_data_class="C1",
                                       expires_at=s.w.clock() + 60), "IDN-002")


def test_an_approval_given_beforehand_fits_exactly_the_grant_that_was_shown(s):
    shown = AgentGrant("t-a", "agt_2", new_grant_id(), 1, True, "C1", "p-owner", s.w.clock() + 60)
    s.desk.approved = lambda *asked: asked == ("t-a", "p-owner", grant_digest(shown))
    same = dict(grant_id=shown.grant_id, agent_id="agt_2", expires_at=shown.expires_at)
    for other in ({"max_data_class": "C2"}, {"expires_at": shown.expires_at - 1}, {"agent_id": "agt_3"},
                  {"grant_id": "gr_other"}):
        refused(lambda: s.write_grant(**same | other), "IDN-077", "not_approved")
    assert s.write_grant(**same) == shown
    refused(lambda: s.write_grant(**same), "IDN-077", "not_approved")
    s.approvals.clear()
    s.desk.approved = lambda *asked: True
    refused(lambda: s.write_grant("p-acct", **same), "IDN-077", "grant_unknown")


def test_the_approval_names_the_next_version_so_an_old_one_cannot_be_used_again(s):
    same = dict(grant_id=s.grant.grant_id, expires_at=s.grant.expires_at)
    s.write_grant(**same)
    s.write_grant(**same)
    assert len({digest for *_, digest in s.approvals}) == len(s.approvals) == 3


def test_who_writes_nobody_when_the_longest_lifetime_is_not_set(s):
    s.desk.max_grant_s = None
    refused(lambda: s.write_grant(agent_id="agt_2"), "IDN-051")
    s.desk.max_grant_s = 60
    refused(lambda: s.write_grant(agent_id="agt_2", expires_at=s.w.clock() + 61), "IDN-051")


def test_who_writes_a_stop_comes_from_the_owner_an_admin_or_the_control_plane(s):
    refused(lambda: s.desk.stop_grant("t-a", s.grant.grant_id, "revoked", person_token=s.person("p-acct")), "IDN-080")
    refused(lambda: s.desk.stop_grant("t-a", s.grant.grant_id, "revoked", service_token=s.service()), "IDN-070")
    refused(lambda: s.desk.stop_grant("t-a", s.grant.grant_id, "active", person_token=s.person()), "IDN-051")
    s.desk.stop_grant("t-a", s.grant.grant_id, "killed", service_token=s.service("svc-control"))
    s.w.resolver.roles[("t-a", "p-acct")] = (RoleInfo("Admin", is_admin=True, scope_type="company"),)
    s.desk.stop_grant("t-a", s.grant.grant_id, "revoked", person_token=s.person("p-acct"))
    assert s.store.get_grant("t-a", s.grant.grant_id).version == 3


# -- the grant ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("state", ["paused", "suspended", "killed", "revoked"])
def test_a_withdrawn_grant_is_refused_at_the_next_verify_and_ends_its_runs(s, state):
    run = s.scheduled()
    token = s.mint(run)
    assert s.verify(token)
    s.desk.stop_grant("t-a", s.grant.grant_id, state, person_token=s.person())
    refused(lambda: s.verify(token), "IDN-077")
    refused(lambda: s.mint(run), "IDN-079", "run_ended")
    refused(lambda: s.scheduled(slot=0, version=2), "IDN-077")


def test_a_changed_grant_is_refused_at_the_next_verify_and_ends_its_runs(s):
    run = s.scheduled()
    token = s.mint(run)
    s.write_grant(grant_id=s.grant.grant_id, max_data_class="C0")
    refused(lambda: s.verify(token), "IDN-077")
    refused(lambda: s.mint(run), "IDN-079", "run_ended")


def test_off_then_on_never_uses_a_version_again_and_revoked_is_final(s):
    gid = s.grant.grant_id
    token = s.mint(s.scheduled())
    s.desk.stop_grant("t-a", gid, "suspended", person_token=s.person())
    assert s.write_grant(grant_id=gid).version == 3
    refused(lambda: s.verify(token), "IDN-077")
    s.desk.stop_grant("t-a", gid, "revoked", person_token=s.person())
    refused(lambda: s.write_grant(grant_id=gid), "IDN-077")
    assert s.write_grant().grant_id != gid


def test_grant_expiry_refuses_from_that_second_on_in_mint_and_verify(s):
    s.write_grant(grant_id=s.grant.grant_id, expires_at=s.w.clock() + 100)
    run = s.scheduled()
    token = s.mint(run)
    s.w.clock.advance(99)
    assert s.verify(token)
    s.w.clock.advance(1)
    refused(lambda: s.verify(token), "IDN-077")
    refused(lambda: s.mint(run), "IDN-077")
    refused(s.chat, "IDN-077")


def test_an_agent_has_one_grant_at_a_time(s):
    refused(s.write_grant, "IDN-077", "grant_raced")


# -- the second check (Q-936) --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("named,reason", [
    ({"on_behalf_of": "p-acct"}, "run_mismatch"), ({"agent_id": "agt_2"}, "run_mismatch"),
    ({"schedule_id": "s2"}, "schedule_unknown"), ({"schedule_id": "S1"}, "schedule_unknown"),
    ({"tenant": "t-b"}, "schedule_unknown"), ({"slot": 1}, "slot_not_due"), ({"slot": -1}, "slot_not_due"),
    ({"version": 0}, None), ({"slot": True}, None)])
def test_a_broken_in_runtime_cannot_register_another_scheduled_run(s, named, reason):
    refused(lambda: s.scheduled(**named), "IDN-079" if reason else "IDN-051", reason)
    with sqlite3.connect(s.main) as c:
        assert c.execute("SELECT COUNT(*) FROM agent_run").fetchone() == (0,)


@pytest.mark.parametrize("pid,named", [
    ("p-owner", {"on_behalf_of": "p-acct"}), ("p-acct", {}), ("p-acct", {"on_behalf_of": "p-acct"}),
    ("p-owner", {"thread_id": "th-2"}), ("p-owner", {"thread_id": "th-9"}), ("p-owner", {"agent_id": "agt_2"})])
def test_a_broken_in_runtime_cannot_register_another_chat_run(s, pid, named):
    refused(lambda: s.chat(pid, **named), "IDN-079", "run_mismatch")


def test_a_chat_run_needs_a_live_session_and_a_thread_source(s):
    old = s.person()
    s.w.repo.bump_membership_session("p-owner", "t-a")
    named = dict(tenant="t-a", thread_id="th-1", agent_id="agt_1", on_behalf_of="p-owner")
    for bad in (old, "", None, s.service()):
        with pytest.raises(IdentityError):
            s.desk.start_chat(s.service(), bad, **named)
    s.desk.thread_of = None
    refused(s.chat, "IDN-078", "thread_lookup")


def test_only_the_owner_confirms_a_schedule_and_only_on_their_own_grant(s):
    refused(lambda: s.desk.confirm_schedule(s.service(), "t-a", schedule_id="s2", version=1, agent_id="agt_1",
                                            start_at=0, cadence_s=300), "IDN-002")
    refused(lambda: s.confirm("p-acct", schedule_id="s2"), "IDN-077", "owner_mismatch")
    refused(lambda: s.confirm(version=1), "IDN-079", "schedule_raced")


def test_a_schedule_that_is_off_or_changed_ends_its_run_and_starts_none(s):
    run = s.scheduled()
    s.desk.stop_schedule("t-a", "s1", person_token=s.person())
    refused(lambda: s.mint(run), "IDN-079", "run_ended")
    refused(lambda: s.scheduled(version=2), "IDN-079", "schedule_off")
    s.confirm(version=2)
    refused(lambda: s.scheduled(version=1), "IDN-079", "run_mismatch")
    assert s.scheduled(version=2).run_id == "srun_s1_v2_0"


def test_an_owner_who_left_has_no_scheduled_run(s):
    s.w.repo.delete_membership("p-owner", "t-a")
    refused(s.scheduled, "IDN-009")


# -- identity of a run ---------------------------------------------------------------------------------------------------
def test_identity_a_run_id_is_used_once_and_an_end_is_final(s):
    run = s.scheduled()
    refused(s.scheduled, "IDN-079", "run_id_used")
    assert s.end(run) is True and s.end(run, "cancelled") is False
    kept = s.store.get_run("t-a", run.run_id)
    assert kept.status is RunStatus.FINISHED and s.store.claim_mint("t-a", run.run_id, kept.version) is False
    refused(s.scheduled, "IDN-079", "run_id_used")
    refused(lambda: s.mint(run), "IDN-079", "run_ended")


def test_identity_one_open_run_per_schedule(s):
    s.scheduled()
    refused(lambda: s.scheduled(version=2), "IDN-079", "run_id_used")


def test_identity_keys_are_compared_byte_for_byte(s):
    s.confirm(schedule_id="S1", version=1)
    small, large = s.scheduled(), s.scheduled(schedule_id="S1")
    s.end(small)
    assert s.store.get_run("t-a", large.run_id).status is RunStatus.RUNNING
    for tenant, run_id in (("T-A", small.run_id), ("t-b", small.run_id), ("t-a", small.run_id + " "),
                           ("t-a", small.run_id.upper())):
        assert s.store.get_run(tenant, run_id) is None
        assert s.store.claim_mint(tenant, run_id, 1) is False
    s.confirm(schedule_id="\u00e9", version=1)
    refused(lambda: s.scheduled(schedule_id="e\u0301"), "IDN-079", "schedule_unknown")


def test_identity_the_server_makes_the_id_of_a_chat_run(s):
    first, second = s.chat(), s.chat()
    assert first.run_id != second.run_id and re.fullmatch(r"crun_[\w-]{22}", first.run_id)


# -- when, time, sweep ---------------------------------------------------------------------------------------------------
def test_time_started_at_is_identitys_own_clock(s):
    s.w.clock.advance(17)
    assert s.scheduled().started_at == s.w.clock()


CRASH = """
import os, sqlite3, sys
from identity.agent_store import AgentStore, HeadWitness
from identity.run_registry import AgentRun
main, side, grant_id, when, now = sys.argv[1:]
store = AgentStore(main, HeadWitness(side))
if when == "inside":
    class Dies(sqlite3.Connection):
        def execute(self, sql, *args):
            return os._exit(9) if sql == "COMMIT" else super().execute(sql, *args)
    real = sqlite3.connect
    sqlite3.connect = lambda *a, **k: real(*a, **k | {"factory": Dies})
store.start_run(AgentRun("t-a", "run_x", "svc-runtime", "agt_1", grant_id, 1, "p-owner", 1, None, int(now),
                         session_id="sid"), int(now))
os._exit(9)
"""


@pytest.mark.parametrize("when,there", [("after", True), ("inside", False)])
def test_when_a_start_is_durable_once_it_returns_and_the_sweep_ends_a_crashed_run(s, when, there):
    done = subprocess.run([sys.executable, "-c", CRASH, str(s.main), str(s.side), s.grant.grant_id, when,
                           str(s.w.clock())], env=os.environ | {"PYTHONPATH": str(SERVICES / "control-plane")})
    assert done.returncode == 9
    run = AgentStore(s.main, s.witness).get_run("t-a", "run_x")
    assert (run is not None) is there
    assert s.desk.sweep(s.service()) == ()
    s.w.clock.advance(RUN_MAX_AGE + 1)
    assert [r.run_id for r in s.desk.sweep(s.service("svc-control"))] == (["run_x"] if there else [])
    assert s.desk.sweep(s.service()) == ()
    refused(lambda: s.desk.sweep(s.service("svc-other")), "IDN-070")


def test_the_sweep_also_ends_a_run_dated_far_ahead(s):
    s.scheduled()
    s.w.clock.advance(-RUN_MAX_AGE - 1)
    assert len(s.store.sweep(s.w.clock())) == 1


# -- the atomic claim ----------------------------------------------------------------------------------------------------
def _racer(main, side, run_id, act, gate, out):
    store = AgentStore(main, HeadWitness(side))
    gate.wait()
    try:
        if act == "end":
            out.put(("end", store.end_run("t-a", run_id, RunStatus.FINISHED, "completed"), time.monotonic_ns()))
        else:
            out.put(("claim", store.claim_mint("t-a", run_id, 1), time.monotonic_ns()))
    except IdentityError:
        out.put((act, "busy", 0))


@pytest.mark.parametrize("acts,wins", [(("claim", "claim"), {1}), (("claim", "end"), {0, 1})])
def test_atomic_claim_two_processes_race(s, acts, wins):
    ctx = get_context("spawn")
    for _ in range(6):
        run, gate, out = s.chat(), ctx.Barrier(2), ctx.Queue()
        both = [ctx.Process(target=_racer, args=(str(s.main), str(s.side), run.run_id, a, gate, out)) for a in acts]
        [p.start() for p in both]
        got = [out.get(timeout=60) for _ in both]
        [p.join(60) for p in both]
        assert "busy" not in [g[1] for g in got]
        assert sum(g[:2] == ("claim", True) for g in got) in wins
        kept = s.store.get_run("t-a", run.run_id)
        if "end" in acts:
            assert kept.status is RunStatus.FINISHED
            assert s.store.claim_mint("t-a", run.run_id, kept.version) is False
        else:
            assert kept.version == 2


# -- time limit and failure -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("held", ["main", "side"])
def test_time_limit_every_call_ends_in_an_error_under_two_seconds(s, held):
    run = s.scheduled()
    blocker = sqlite3.connect(getattr(s, held), isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    try:
        acts = {"end": lambda: s.store.end_run("t-a", run.run_id, RunStatus.FINISHED, "completed"),
                "sweep": lambda: s.store.sweep(s.w.clock()),
                "stop": lambda: s.store.stop_grant("t-a", s.grant.grant_id, "killed")}
        if held == "main":
            acts["claim"] = lambda: s.store.claim_mint("t-a", run.run_id, 1)
        for name, act in acts.items():
            began = time.monotonic()
            refused(act, "IDN-078")
            assert time.monotonic() - began < 2, name
        if held == "main":
            refused(lambda: s.mint(run), "IDN-078", "run_lookup")
    finally:
        blocker.close()


@pytest.mark.parametrize("harm", ["missing", "empty", "foreign", "later", "garbage"])
def test_a_store_that_fails_is_idn_078_and_never_a_pass(s, harm):
    run = s.scheduled()
    token = s.mint(run)
    if harm == "later":
        with sqlite3.connect(s.main) as c:
            c.execute("PRAGMA user_version = 99")
    else:
        for extra in ("", "-wal", "-shm"):
            Path(str(s.main) + extra).unlink(missing_ok=True)
        if harm == "foreign":
            sqlite3.connect(s.main).execute("CREATE TABLE x (y)").connection.close()
        elif harm != "missing":
            s.main.write_bytes(b"" if harm == "empty" else b"no database" * 500)
    refused(lambda: s.verify(token), "IDN-078")
    refused(lambda: s.mint(run), "IDN-078")
    refused(s.scheduled, "IDN-078")
    refused(lambda: s.end(run), "IDN-078")
    refused(lambda: AgentStore(s.main, s.witness), "IDN-078")


def test_the_set_up_step_never_replaces_a_store_and_a_new_file_does_not_hide_a_lost_one(s, tmp_path):
    refused(lambda: AgentStore.create(s.main, s.witness), "IDN-078")
    refused(lambda: AgentStore.create(tmp_path / "new.db", s.witness), "IDN-078", "store_rolled_back")
    assert s.main.stat().st_mode & 0o777 == 0o600


# -- a restored old copy ---------------------------------------------------------------------------------------------------
def test_a_restored_old_copy_is_refused_and_the_way_back_brings_nothing_to_life(s, tmp_path, caplog):
    run = s.scheduled()
    token, copy = s.mint(run), tmp_path / "copy.db"
    with closing(sqlite3.connect(s.main)) as c, closing(sqlite3.connect(copy)) as to:
        c.backup(to)
    s.end(run)
    s.desk.stop_grant("t-a", s.grant.grant_id, "revoked", person_token=s.person())
    for extra in ("-wal", "-shm"):
        Path(str(s.main) + extra).unlink(missing_ok=True)
    shutil.copy(copy, s.main)
    refused(lambda: s.verify(token), "IDN-078")
    refused(lambda: s.mint(run), "IDN-078")
    assert "older than its witness" in caplog.text
    back = AgentStore.reopen_after_restore(s.main, s.witness)
    refused(lambda: s.mint(run, back), "IDN-079", "run_ended")
    refused(lambda: s.verify(token), "IDN-077")
    kept = back.get_grant("t-a", s.grant.grant_id)
    assert not kept.active and kept.version > 2
    refused(lambda: s.scheduled(version=2), "IDN-079", "schedule_off")
    refused(lambda: AgentStore.reopen_after_restore(s.main, s.witness), "IDN-078")


# -- nothing leaks, nothing is routed ----------------------------------------------------------------------------------------
def test_audit_lines_name_who_and_why_and_hold_no_token(s):
    tokens = s.service(), s.person()
    s.desk.start_chat(*tokens, tenant="t-a", thread_id="th-1", agent_id="agt_1", on_behalf_of="p-owner")
    refused(lambda: s.scheduled(agent_id="agt_2"), "IDN-079")
    events = s.w.audit.events()
    starts = [e for e in events if e.action == "agent_run.start"]
    assert [(e.decision, e.subject, e.tenant) for e in starts] == [("allow", "svc-runtime", "t-a"),
                                                                   ("deny", "svc-runtime", "t-a")]
    assert starts[1].detail.startswith("reason=run_mismatch")
    assert not any(t in e.detail for t in tokens for e in events)


def test_every_statement_on_a_companys_rows_names_the_company():
    text = (SERVICES / "control-plane" / "identity" / "agent_store.py").read_text()
    for sql in re.findall(r'"((?:SELECT|UPDATE|DELETE)[^"]*(?:"\s*\n?\s*f?"[^"]*)*)"', text):
        if re.search(r"agent_(grant|schedule|run)\b", sql):
            assert "tenant_id=?" in sql or "ALL_TENANTS" in sql, sql
    assert text.count("ALL_TENANTS */") == 4


def test_no_route_accepts_a_run_token():
    """Only identity itself may use these. Whoever wants to changes this list, in a reviewed PR."""
    names = re.compile(r"\b(verify_run_token|issue_run_token|start_chat|AgentRunClaims)\b|\bAgentRunDesk\(|\bRunIdentity\(")
    own = {"agent_tokens.py", "agent_runs.py", "run_registry.py", "agent_store.py"}
    files = [p for top in ("services", "apps", "connectors", "infra") for p in (SERVICES.parent / top).rglob("*.py")]
    found = [p for p in files if "tests" not in p.parts and "node_modules" not in p.parts
             and names.search(p.read_text(encoding="utf-8")) and not (p.parent.name == "identity" and p.name in own)]
    assert found == []
