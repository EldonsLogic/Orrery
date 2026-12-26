"""OPR-021 (Q-140, Q-157, Q-162; ADR-0116 items 6 to 8): the sandbox build and the go-live publish the plan's tool set
first and refuse when it is refused; the sealed log says which release is live."""
import copy
import re
from pathlib import Path

import pytest
from build_state import CODES, BuildStateError, BuildStateMachine, label
from bs_support import BP, T, World, content, plan_hash

CONTRACT = Path(__file__).resolve().parents[4] / "contracts" / "build-states.md"
REASONS = {"assistant_tools": "BS-019", "assistant_instructions": "BS-020", "tools": "BS-021", "stored": "BS-022"}


def refused(fn, *a, **kw):
    with pytest.raises(BuildStateError) as e:
        fn(*a, **kw)
    return e.value


def ready(kind):
    """A world one step before the sandbox build or the go-live."""
    w = World()
    if kind == "sandbox":
        return w.to("team_reviewed"), w.sandbox
    w.to("cutover").sign()
    return w, w.live


@pytest.mark.parametrize("kind", ["sandbox", "live"])
@pytest.mark.parametrize("reason,bs", sorted(REASONS.items()))
def test_a_refused_tool_set_stops_the_build_before_anything_is_applied(kind, reason, bs):
    w, go = ready(kind)
    before, calls = w.status(), len(w.engine.calls)
    w.tools.refusal, w.tools.items = reason, ["sales_assistant"]
    e = refused(go)
    assert (e.code, e.items) == (bs, ("sales_assistant",))
    assert w.tools.calls[-1] == ("publish", T, kind, BP)
    assert w.status() == before and len(w.engine.calls) == calls     # no record, no apply
    w.tools.refusal = None
    go()                                                            # the refusal was the only thing in the way


@pytest.mark.parametrize("kind", ["sandbox", "live"])
def test_a_machine_without_the_port_builds_nothing(kind):
    w, go = ready(kind)
    calls = len(w.engine.calls)
    w.m._tools = None
    assert refused(go).code == "BS-021" and len(w.engine.calls) == calls
    m = BuildStateMachine(identity=w.idn, blueprints=w.bps, validator=lambda c: [], reviews=w.rev, simulations=w.sims, signoffs=w.ledger,
                          engine=w.engine, clock=w.clock, owner_approvals=w.oa, integrity_keys={"k1": b"k" * 32})
    assert m._tools is None                                          # a host that wires no port gets the refusal


GOOD = {"revision": 3, "blueprintHash": plan_hash(content()), "artifactHash": "sha256:" + "b" * 64, "inputsHash": "sha256:" + "d" * 64,
        "setDigest": "sha256:" + "c" * 64}


@pytest.mark.parametrize("answer", [
    None, {}, [], "confirmed", True,
    {"tenantId": "other"}, {"blueprintId": "bp-other"}, {"kind": "live"}, {"extra": 1}, {"refusal": "tools"}, {"release": None},
    {"release": {}}, {"release": {**GOOD, "revision": 2}}, {"release": {**GOOD, "revision": 3.0}}, {"release": {**GOOD, "revision": True}},
    {"release": {**GOOD, "setDigest": None}}, {"release": {**GOOD, "setDigest": "sha256:" + "C" * 64}},
    {"release": {**GOOD, "artifactHash": "b" * 64}}, {"release": {**GOOD, "blueprintHash": GOOD["blueprintHash"] + "\n"}},
    {"release": {**GOOD, "inputsHash": ""}}, {"release": {k: v for k, v in GOOD.items() if k != "inputsHash"}},
    {"release": {**GOOD, "more": 1}}, {"refusal": "unknown word", "release": None}, {"refusal": ["tools"], "release": None}])
def test_an_answer_the_machine_cannot_read_is_a_refusal(answer):
    w, go = ready("sandbox")
    if isinstance(answer, dict) and answer:
        w.tools.patch = answer
    else:
        w.tools.override = [answer]
    e = refused(go)
    assert e.code == "BS-021" and w.state() == "team_reviewed" and w.engine.calls == []


def test_a_whole_release_of_this_plan_is_taken():
    w, go = ready("sandbox")
    w.tools.patch = {"release": GOOD}                                # so each refusal above is about the one thing changed
    assert go()["state"] == "built_in_sandbox"


@pytest.mark.parametrize("kind", ["sandbox", "live"])
def test_a_release_of_another_plan_is_not_sealed(kind):
    """The right company, plan id and revision, but made from other content."""
    w, go = ready(kind)
    before, calls = w.status(), len(w.engine.calls)
    w.tools.patch = {"release": {**GOOD, "blueprintHash": plan_hash(content(company={"name": "Changed"}))}}
    e = refused(go)
    assert (e.code, e.detail) == ("BS-021", "other_plan") and w.status() == before and len(w.engine.calls) == calls


def test_the_machine_hashes_a_plan_as_the_compiler_does():
    import json
    import sys
    from build_state.release import plan_hash as own
    sys.path.append(str(CONTRACT.parents[1] / "services" / "blueprint" / "diff"))
    from bpdiff.model import blueprint_hash
    example = json.loads((CONTRACT.parent / "examples" / "blueprint-modules-minimal.json").read_text(encoding="utf-8"))
    for plan in (example, content(), content(note="\u0634\u0631\u0643\u0629 \U0001f9ea \" \\ \u2028", n=[0, True, None, {}])):
        assert own(plan) == blueprint_hash(plan) == plan_hash(plan)


def test_a_port_that_fails_is_a_refusal():
    w, go = ready("sandbox")
    w.tools.raises = True
    assert refused(go).code == "BS-021" and w.engine.calls == []


@pytest.mark.parametrize("items", [None, "sales", [1], ["a b"], ["x"] * 40, ["ok_id", "<b>no</b>"]])
def test_names_that_are_no_ids_never_reach_the_message(items):
    w, go = ready("sandbox")
    w.tools.refusal, w.tools.items = "assistant_tools", items
    e = refused(go)
    assert e.code == "BS-019" and e.items == ()


def test_a_tool_set_is_published_only_after_every_approval_was_read_again():
    w, go = ready("sandbox")
    w.rev.hold = True
    assert refused(go).code == "BS-006" and w.tools.calls == []
    w, go = ready("live")
    n = len(w.tools.calls)
    w.oa.blocked = True
    assert refused(go).code == "BS-006" and len(w.tools.calls) == n


def test_the_engine_gets_the_hash_of_the_steps_that_were_checked():
    w = World().to("live")
    sealed = [r["body"]["data"]["release"]["artifactHash"] for r in w.m._log.read(T, BP) if r["body"]["type"] == "apply_started"]
    assert w.engine.artifacts == sealed and len(set(sealed)) == 2


def test_the_live_release_comes_from_the_sealed_log_and_only_once_live():
    w = World().to("cutover")
    assert refused(w.m.live_release, T).code == "BS-004"
    w.sign()
    w.live()
    started = [r["body"]["data"] for r in w.m._log.read(T, BP) if r["body"]["type"] == "apply_started"]
    assert w.m.live_release(T) == started[-1]["release"] and started[-1]["kind"] == "live"
    assert started[0]["release"] != started[-1]["release"]           # the sandbox build's own release is not the live one
    assert refused(w.m.live_release, "another-tenant").code == "BS-004"
    w.m.live_release(T)["setDigest"] = "changed"                      # a copy: the caller cannot change the log
    assert w.m.live_release(T) == started[-1]["release"]


def test_two_live_plans_in_one_company_give_no_release(monkeypatch):
    w = World().to("live")
    monkeypatch.setattr(w.m._log, "streams", lambda t: [BP, BP])
    assert refused(w.m.live_release, T).code == "BS-004"


def test_a_release_changed_in_the_log_is_not_read():
    w = World().to("live")
    for rec in w.m._log._logs[(T, BP)]:
        if rec["body"]["type"] == "apply_started":
            rec["body"]["data"]["release"]["setDigest"] = "sha256:" + "0" * 64
    assert refused(w.m.live_release, T).code == "BS-011"


@pytest.mark.parametrize("bad", [None, {}, {**GOOD, "revision": 4}, {**GOOD, "setDigest": "x"}])
def test_a_record_without_a_whole_release_is_refused_when_written_and_when_read(bad):
    w = World().to("team_reviewed")
    b = w.m._load(T, BP)
    from build_state import idempotency_key
    data = {"kind": "sandbox", "key": idempotency_key(T, BP, "sandbox", b.digest, 1), "digest": b.digest, "attempt": 1,
            "simulationId": None, "reportDigest": None, "release": bad}
    body = {"type": "apply_started", "at": w.clock(), "actor": {"subject": "svc-run", "kind": "service", "realm": "staff", "role": "build_runner"},
            "data": data}
    assert refused(w.m._step, b, copy.deepcopy(body), T, BP).code == "BS-021"
    w.m._log.append(T, BP, body)                                     # sealed by a bug, not by the machine's own write
    assert refused(w.status).code == "BS-011"
    good = {**body, "data": {**data, "release": GOOD}}
    assert w.m._step(b, good, T, BP).pending["release"] == GOOD      # the same record with a whole release passes


def test_an_unclear_apply_is_sent_again_only_when_the_stored_set_still_passes():
    w, go = ready("live")
    w.engine.script = [RuntimeError("timeout")]
    assert refused(go).code == "BS-010"
    sealed = [r["body"]["data"] for r in w.m._log.read(T, BP) if r["body"]["type"] == "apply_started"][-1]["release"]
    calls = len(w.engine.calls)
    w.tools.refusal = "stored"
    assert refused(w.m.resolve_apply, "runner", **w.args()).code == "BS-022"
    assert w.tools.calls[-1][:3] == ("verify", T, "live") and w.tools.asked == sealed
    assert len(w.engine.calls) == calls and w.status()["pending"]["status"] == "unknown"
    w.tools.refusal, w.tools.patch = None, {"release": GOOD}         # a good release, not the sealed one
    assert refused(w.m.resolve_apply, "runner", **w.args()).code == "BS-022" and len(w.engine.calls) == calls
    w.tools.patch = {}
    assert w.m.resolve_apply("runner", **w.args())["state"] == "live"
    assert w.engine.artifacts[-1] == sealed["artifactHash"] and w.m.live_release(T) == sealed


def test_a_failed_go_live_that_turns_out_confirmed_keeps_its_release():
    w, go = ready("live")
    w.engine.script = ["failed"]
    assert refused(go).code == "BS-015"
    w.engine.status_script = ["confirmed"]
    assert w.m.resolve_apply("owner", **w.args())["state"] == "live"
    assert w.m.live_release(T)["revision"] == content()["meta"]["revision"]


def test_the_messages_name_the_assistant_and_the_way_out_in_both_languages():
    for lang, way_out in (("en", "Ask your team"), ("ar", "اطلب من فريقك")):
        for bs in ("BS-019", "BS-020"):
            assert set(re.findall(r"{(\w+)}", label(f"bs.error.{bs}", lang))) == {"item"}
            assert "{" not in label(f"bs.error.{bs}.some", lang) and way_out in label(f"bs.error.{bs}.some", lang)
        for bs in REASONS.values():
            assert bs in CODES and way_out in label(f"bs.error.{bs}", lang)
            assert not re.search(r"BP-|TAPI|digest|signature|توقيع", label(f"bs.error.{bs}", lang))


def test_the_contract_names_the_check_for_both_steps():
    rows = [ln for ln in CONTRACT.read_text(encoding="utf-8").splitlines() if ln.startswith(("| team_reviewed | built", "| simulated | live"))]
    assert len(rows) == 2 and all("tool set" in r and "ADR-0116" in r for r in rows)
