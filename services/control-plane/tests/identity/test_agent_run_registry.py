"""PLT-034 run registry (Q-853 "for a run it started", Proposed ADR-0120 item 6): a run
token is minted only for a run the registry holds as running, started by this runtime
with the same agent, grant, person, session version and thread. Every refusal is audited,
and none says whether a run of another tenant exists."""

import base64
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from identity import IdentityError
from identity.agent_tokens import RUN_CLAIM_KEYS
from identity.audit import MAX_DETAIL
from identity.run_registry import REGISTRY_MAX_WAIT, RUN_MAX_AGE, AgentRun, RunStatus
from test_agent_run_mint_caller import _last_mint_event, _mint, _run, _service_token, _world


class _Registry:
    """The in-memory registry with its calls recorded and, if given, one answer changed."""

    def __init__(self, inner, get=lambda row: row, claim=lambda won: won):
        self.inner, self.get, self.claim, self.calls = inner, get, claim, []

    def get_run(self, *args):
        self.calls.append(("get_run", *args))
        return self.get(self.inner.get_run(*args))

    def claim_mint(self, *args):
        self.calls.append(("claim_mint", *args))
        return self.claim(self.inner.claim_mint(*args))


class _GrantRead:
    """The grant store, with `event` happening inside its read: after the run was read
    and before the token is signed."""

    def __init__(self, inner, event):
        self.inner, self.event = inner, event

    def get_grant(self, *args):
        self.event()
        return self.inner.get_grant(*args)


def _raise(_):
    raise RuntimeError("registry down: secret-host")


def _refused(w, grants, code, reason, runs=None, **over):
    """The mint is refused with `code`, and exactly one deny line names the reason."""
    caller, before = _service_token(w), len(w.audit.events())
    with pytest.raises(IdentityError) as e:
        _mint(w, grants, caller, runs=runs, **over)
    ev = _last_mint_event(w)
    assert (e.value.code, e.value.reason) == (code, reason)
    assert (ev.decision, ev.code, ev.subject, ev.tenant) == ("deny", code, "svc-runtime", "t-a")
    assert ev.detail.startswith(f"reason={reason} ") and "secret-host" not in ev.detail
    assert len([x for x in w.audit.events()[before:] if x.action == "agent_run.issue"]) == 1
    return e.value, ev


def test_mint_reads_the_run_then_claims_it_last():
    """Fails when either registry call is removed from the mint."""
    w, grants = _world()
    runs = _Registry(w.runs)
    _mint(w, grants, _service_token(w), runs=runs)
    assert runs.calls == [("get_run", "t-a", "run_1"), ("claim_mint", "t-a", "run_1", 1)]
    _mint(w, grants, _service_token(w), runs=runs)  # a longer run asks again
    assert runs.calls[-1] == ("claim_mint", "t-a", "run_1", 2)


def test_unknown_run_refused():
    w, grants = _world()
    _refused(w, grants, "IDN-079", "run_unknown", run_id="run_none")


def test_audit_reason_survives_long_ids_and_an_id_that_looks_like_one():
    w, grants = _world()
    _, ev = _refused(w, grants, "IDN-079", "run_unknown", agent_id="a" * 256,
                     run_id="r reason=run_late " + "r" * 200)
    assert len(ev.detail) == MAX_DETAIL


def test_registry_answering_with_another_run_of_the_same_tenant_refused():
    w, grants = _world()
    w.runs.start(_run(w, run_id="run_2"))
    other = _Registry(w.runs, get=lambda _: w.runs.get_run("t-a", "run_2"))
    _refused(w, grants, "IDN-079", "run_unknown", runs=other)


@pytest.mark.parametrize("status", [RunStatus.FINISHED, RunStatus.CANCELLED])
def test_ended_run_refused(status):
    w, grants = _world()
    _mint(w, grants, _service_token(w))
    w.runs.end("t-a", "run_1", status)
    _refused(w, grants, "IDN-079", "run_ended")


def test_run_of_another_tenant_looks_exactly_like_an_unknown_run():
    w, grants = _world()
    w.runs.start(_run(w, tenant_id="t-b", run_id="run_b"))
    leaky = _Registry(w.runs, get=lambda _: w.runs.get_run("t-b", "run_b"))
    seen = []
    for runs, run_id in ((None, "run_x"), (None, "run_b"), (leaky, "run_b")):
        err, ev = _refused(w, grants, "IDN-079", "run_unknown", runs=runs, run_id=run_id)
        seen.append((str(err), err.public_message, err.__cause__,
                     ev.detail.replace(run_id, "RUN")))
    assert seen[0] == seen[1] == seen[2]


@pytest.mark.parametrize("field,value", [
    ("on_behalf_of", "p-clerk"), ("agent_id", "agt_2"), ("grant_id", "gr_2"),
    ("grant_version", 2), ("obo_session_version", 99), ("thread_id", "th_2"),
    ("runtime_id", "svc-other")])
def test_run_started_with_something_else_refused(field, value):
    """The mint names a valid grant and member; only the run row differs."""
    w, grants = _world()
    w.runs.start(_run(w, run_id="run_2", **{field: value}))
    _refused(w, grants, "IDN-079", "run_other", run_id="run_2")


@pytest.mark.parametrize("age,ok", [(-1, False), (0, True), (RUN_MAX_AGE, True),
                                    (RUN_MAX_AGE + 1, False)])
def test_start_time_must_be_past_and_recent(age, ok):
    w, grants = _world()
    w.runs.start(_run(w, run_id="run_2", started_at=w.clock() - age))
    if ok:
        assert _mint(w, grants, _service_token(w), run_id="run_2")
    else:
        _refused(w, grants, "IDN-079", "run_time", run_id="run_2")


@pytest.mark.parametrize("step", ["get", "claim"])
def test_registry_failure_refused(step):
    w, grants = _world()
    _refused(w, grants, "IDN-078", "run_lookup", runs=_Registry(w.runs, **{step: _raise}))


def test_no_registry_refused():
    w, grants = _world()
    _refused(w, grants, "IDN-078", "run_lookup", runs=object())


@pytest.mark.parametrize("step", ["get", "claim"])
@pytest.mark.parametrize("seconds", [REGISTRY_MAX_WAIT + 1, -1])
def test_late_answer_or_clock_going_back_refused(step, seconds):
    w, grants = _world()

    def late(answer):
        w.clock.advance(seconds)
        return answer
    _refused(w, grants, "IDN-078", "run_late", runs=_Registry(w.runs, **{step: late}))


def test_only_the_registrys_own_time_counts():
    """Two answers within the limit and a slow grant store: no late registry."""
    w, grants = _world()

    def slow(answer):
        w.clock.advance(REGISTRY_MAX_WAIT)
        return answer
    slow_grants = _GrantRead(grants, lambda: w.clock.advance(REGISTRY_MAX_WAIT + 1))
    assert _mint(w, slow_grants, _service_token(w), runs=_Registry(w.runs, slow, slow))


def test_clock_going_back_between_the_two_registry_calls_refused():
    w, grants = _world()
    _refused(w, _GrantRead(grants, lambda: w.clock.advance(-1)), "IDN-078", "run_late")


def _odd_row(field, value):
    def change(row):
        object.__setattr__(row, field, value)
        return row
    return change


@pytest.mark.parametrize("get", [
    lambda row: dict(vars(row)), lambda row: "run_1", lambda row: True, lambda row: object(),
    _odd_row("status", "running"), _odd_row("started_at", 1.5), _odd_row("version", None),
    _odd_row("tenant_id", 7)])
def test_run_of_the_wrong_type_refused(get):
    w, grants = _world()
    _refused(w, grants, "IDN-078", "run_row", runs=_Registry(w.runs, get=get))


@pytest.mark.parametrize("answer", [None, 1, "yes", object()])
def test_claim_answer_of_the_wrong_type_refused(answer):
    w, grants = _world()
    _refused(w, grants, "IDN-078", "run_claim",
             runs=_Registry(w.runs, claim=lambda _: answer))


@pytest.mark.parametrize("over", [{"tenant": ""}, {"tenant": {}}, {"run_id": None},
                                  {"run_id": "r" * 257}])
def test_bad_tenant_or_run_id_never_reaches_the_registry(over):
    w, grants = _world()
    runs = _Registry(w.runs)
    with pytest.raises(IdentityError) as e:
        _mint(w, grants, _service_token(w), runs=runs, **over)
    assert e.value.code == "IDN-051" and runs.calls == []


def test_other_caller_never_reaches_the_registry():
    w, grants = _world()
    runs = _Registry(w.runs)
    with pytest.raises(IdentityError) as e:
        _mint(w, grants, _service_token(w, "svc-other", "wl-other"), runs=runs)
    assert e.value.code == "IDN-070" and runs.calls == []


def test_run_that_ends_while_the_token_is_built_gets_none():
    """Fails when the claim is moved before the signing."""
    w, grants = _world()
    ends = _GrantRead(grants, lambda: w.runs.end("t-a", "run_1", RunStatus.CANCELLED))
    _refused(w, ends, "IDN-079", "run_raced")


@pytest.mark.parametrize("field,value", [("tenant_id", "t-b"), ("run_id", "run_2"),
                                         ("version", 2)])
def test_row_changed_after_the_read_cannot_move_the_claim(field, value):
    """The claim names the run that was asked for and the version that was read, even if
    the port changes its row object meanwhile. Each value here is of a claimable run."""
    w, grants = _world()
    w.runs.start(_run(w, tenant_id="t-b"))
    w.runs.start(_run(w, run_id="run_2"))
    row = w.runs.get_run("t-a", "run_1")

    def change():
        assert w.runs.claim_mint("t-a", "run_1", 1)  # another mint: run_1 is now version 2
        object.__setattr__(row, field, value)
    _refused(w, _GrantRead(grants, change), "IDN-079", "run_raced")


@pytest.mark.parametrize("ends,wins", [(True, 0), (False, 1)])
def test_two_mints_that_read_the_same_running_run(ends, wins):
    """Both read `running` before either claims. If the run ends in between neither
    gets a token; if it does not, only one does."""
    w, grants = _world()
    caller, won, depth = _service_token(w), [], []

    def attempt():
        try:
            won.append(_mint(w, grants, caller, runs=runs))
        except IdentityError as err:
            assert (err.code, err.reason) == ("IDN-079", "run_raced")

    def between(row):
        depth.append(1)
        if len(depth) == 1:
            attempt()  # the second mint, inside the first one's read
        elif ends:
            w.runs.end("t-a", "run_1", RunStatus.CANCELLED)
        return row
    runs = _Registry(w.runs, get=between)
    attempt()
    assert len(depth) == 2 and len(won) == wins


def test_two_mints_and_the_end_on_three_threads():
    w, grants = _world()
    caller = _service_token(w)
    for i in range(50):
        run_id, gate = f"run_t{i}", threading.Barrier(3, timeout=10)
        w.runs.start(_run(w, run_id=run_id))

        def hold(row, gate=gate):
            gate.wait()
            return row

        def attempt(run_id=run_id, runs=_Registry(w.runs, get=hold)):
            try:
                return bool(_mint(w, grants, caller, runs=runs, run_id=run_id))
            except IdentityError as err:
                assert (err.code, err.reason) == ("IDN-079", "run_raced")
                return False

        def end(run_id=run_id, gate=gate):
            gate.wait()
            w.runs.end("t-a", run_id, RunStatus.FINISHED)
        with ThreadPoolExecutor(3) as pool:
            mints, ended = [pool.submit(attempt) for _ in range(2)], pool.submit(end)
        ended.result()
        assert sum(m.result() for m in mints) <= 1
        _refused(w, grants, "IDN-079", "run_ended", run_id=run_id)


def test_token_carries_no_tools_or_permissions():
    w, grants = _world()
    token, _ = _mint(w, grants, _service_token(w))
    payload = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
    assert set(payload) == RUN_CLAIM_KEYS
    assert not {k for k in payload if "tool" in k or "role" in k or "perm" in k or "scope" in k}


def test_run_ids_are_used_once_and_an_end_is_final():
    w, _ = _world()
    w.runs.end("t-a", "run_1", RunStatus.CANCELLED)
    assert w.runs.get_run("t-a", "run_1").version == 2  # an end raises the version
    w.runs.end("t-a", "run_1", RunStatus.FINISHED)
    assert w.runs.get_run("t-a", "run_1").status is RunStatus.CANCELLED
    assert w.runs.claim_mint("t-a", "run_1", 2) is False
    with pytest.raises(IdentityError):
        w.runs.start(_run(w))


def test_run_record_validates_itself():
    w, _ = _world()
    for bad in ({"tenant_id": ""}, {"runtime_id": None}, {"grant_version": 0},
                {"obo_session_version": True}, {"thread_id": ""}, {"started_at": 1.0},
                {"status": "running"}, {"version": 0}):
        with pytest.raises(IdentityError) as e:
            _run(w, **bad)
        assert e.value.code == "IDN-051", bad
    assert type(_run(w)) is AgentRun


def test_audit_takes_a_reason_only_from_an_identity_error():
    """An outside error with a `reason` of its own stays out of the audit line."""
    w, grants = _world()
    caller = _service_token(w)

    class StoreDown(Exception):
        reason = "outside-text db-host.internal " * 20

    def down(_):
        raise StoreDown

    w.repo.get_staff = down
    with pytest.raises(StoreDown):
        _mint(w, grants, caller)
    ev = _last_mint_event(w)
    assert (ev.decision, ev.code) == ("deny", "ERROR")
    assert " run=run_1 " in ev.detail
    assert not [x for x in w.audit.events() if "outside-text" in x.detail]
