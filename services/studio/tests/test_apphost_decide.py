"""WEB-062, ADR-0133: owner decisions on the loopback demo host with a real TOTP step-up (synthetic owner only)."""
from __future__ import annotations

import http.client
import json
import re
import select
import threading
import time

import pytest

from services.studio import apphost, digests, decide as decisions, review as read_only
from services.studio.decide import StepUp
from services.studio.demo_identity import DemoIdentity, IdentityError
from test_apphost import ORIGIN, TOKEN, call, finish, review

from identity.mfa import totp


class Clock:
    def __init__(self):
        self.t = int(time.time())

    def __call__(self):
        return self.t


def code(idn, clock, step=0):
    f = idn.factors.get_factor(idn._factor)
    key = idn.box.open(f.sealed_secret, f"{f.realm}:{f.subject_id}:{f.factor_id}")
    return totp.hotp(key, totp.counter_at(clock()) + step)


def fresh(idn, clock):
    clock.t += 30  # a new TOTP step, so each code is unused
    return code(idn, clock)


def enrolled():
    clock = Clock()
    idn = DemoIdentity(apphost.TENANT, apphost.SUBJECT, clock=clock)
    idn.begin_enrolment()
    idn.confirm_enrolment(code(idn, clock))
    return idn, clock


def serve(identity):
    srv = apphost.make_server(port=0, token=TOKEN, identity=identity)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


@pytest.fixture()
def world():
    idn, clock = enrolled()
    srv = serve(idn)
    finish(srv)
    yield srv, idn, clock
    srv.shutdown()
    srv.server_close()


def view(srv):
    status, body = review(srv)
    assert status == 200 and body["status"] == "review"
    return body["view"]


def draft_of(srv):
    status, _, raw = call(srv, "GET", "/v1/discovery/draft", token=TOKEN)
    assert status == 200
    return json.loads(raw)


def decide(srv, body, headers=None, token=TOKEN):
    status, _, raw = call(srv, "POST", "/v1/discovery/decision", json.dumps(body), token=token,
                          headers={"Content-Type": "application/json", **(headers or {})})
    return status, json.loads(raw)


def body_for(v, decision="approve", reason="agree", **extra):
    out = {"decision": decision, "reason": reason, "note": "", "seenBlueprintDigest": v["blueprintDigest"],
           "seenQuoteDigest": v["quoteDigest"], "confirmations": ["gaps", "quote", "summary"] if decision == "approve" else []}
    return {**out, **extra}


def test_no_decision_before_the_owner_enrolled():
    clock = Clock()
    idn = DemoIdentity(apphost.TENANT, apphost.SUBJECT, clock=clock)
    idn.begin_enrolment()
    srv = serve(idn)
    try:
        finish(srv)
        v = view(srv)
        assert v["canDecide"] is False and not any(d["allowed"] for d in v["decisions"])
        assert decide(srv, body_for(v, code=code(idn, clock))) == (403, {"error": {"code": "permission_denied"}})
    finally:
        srv.shutdown()
        srv.server_close()


def test_an_order_can_be_tried_only_after_the_approval_and_from_the_app(world):
    srv, idn, clock = world

    def order(body='{"amount": "80000"}', **headers):
        status, _, raw = call(srv, "POST", "/v1/discovery/try", body, token=TOKEN,
                              headers={"Content-Type": "application/json", **headers})
        return status, json.loads(raw)
    assert order() == (409, {"error": {"code": "not_approved"}})
    assert decide(srv, body_for(view(srv), code=fresh(idn, clock)))[0] == 200
    status, got = order()
    assert status == 200 and [s["role"]["en"] for s in got["steps"]] == ["General manager"]
    status, got = order('{"kind": "purchase_order", "amount": "120,000"}')
    assert status == 200 and [s["role"]["en"] for s in got["steps"]] == ["General manager", "Owner"]
    assert order('{"kind": "credit_note", "amount": "5"}') == (400, {"error": {"code": "invalid_request"}})
    assert order(Origin="http://evil.test")[0] == 403


def test_approve_with_a_fresh_code_reaches_owner_approved(world):
    srv, idn, clock = world
    v = view(srv)
    assert v["canDecide"] is True and [d["allowed"] for d in v["decisions"]] == [True, True, True]
    gaps = next(s for s in v["sections"] if s["id"] == "gaps")
    assert gaps["blocksProductionKey"] == "oa.gaps.blocks_production"  # the sample library never goes live
    assert "buildState" not in draft_of(srv)
    code_now = fresh(idn, clock)
    status, out = decide(srv, body_for(v, code=code_now))
    assert status == 200 and out["ok"] is True and out["state"]["buildState"] == "owner_approved"
    sent = draft_of(srv)  # the plan page reads this: approved, and the plan itself is the one that was read
    assert sent["buildState"] == "owner_approved" and sent["blueprint"]["meta"]["buildState"] == "draft"
    assert code_now not in json.dumps(out)
    after = view(srv)
    assert after["buildState"] == "owner_approved" and len(after["history"]) == 1 and after["canDecide"] is False
    assert not idn.factors._grants  # the single ticket was spent


@pytest.mark.parametrize("extra", [{}, {"code": ""}, {"code": None}, {"code": 123456}])
def test_no_step_up_seals_nothing(world, extra):
    srv, _, _ = world
    v = view(srv)
    assert decide(srv, body_for(v, **extra)) == (403, {"error": {"code": "step_up_failed"}})
    assert view(srv)["history"] == []


def test_a_wrong_code_is_refused_and_the_real_attempt_lock_applies(world):
    srv, idn, clock = world
    v = view(srv)
    wrong = f"{(int(code(idn, clock)) + 1) % 1_000_000:06d}"
    for _ in range(5):
        assert decide(srv, body_for(v, code=wrong)) == (403, {"error": {"code": "step_up_failed"}})
    assert decide(srv, body_for(v, code=fresh(idn, clock))) == (429, {"error": {"code": "step_up_locked"}})
    assert view(srv)["history"] == []


def test_a_used_code_cannot_be_replayed(world):
    srv, idn, clock = world
    v = view(srv)
    used = fresh(idn, clock)
    status, out = decide(srv, body_for(v, decision="reject", reason="not_for_us", code=used))
    assert status == 200 and out["ok"] is True
    again = body_for(v, decision="request_changes", reason="unclear", code=used)
    assert decide(srv, again) == (403, {"error": {"code": "step_up_failed"}})
    assert len(view(srv)["history"]) == 1


def test_a_stale_digest_is_refused_and_its_ticket_burnt(world):
    srv, idn, clock = world
    v = view(srv)
    stale = body_for(v, code=fresh(idn, clock), seenQuoteDigest="0" * 64)
    assert decide(srv, stale) == (409, {"error": {"code": "OA-006"}})
    assert view(srv)["history"] == [] and not idn.factors._grants


@pytest.mark.parametrize("bad, expected", [
    ({"confirmations": []}, "OA-014"),
    ({"seenBlueprintDigest": "0" * 64}, "OA-006"),
    ({"reason": "not_a_reason"}, "OA-001"),
    ({"decision": "maybe"}, "OA-001"),
    ({"note": 7}, "OA-001"),
])
def test_a_refusable_request_does_not_use_up_the_code(world, bad, expected):
    srv, idn, clock = world
    v = view(srv)
    code_now = fresh(idn, clock)
    assert decide(srv, body_for(v, code=code_now, **bad)) == (409, {"error": {"code": expected}})
    status, out = decide(srv, body_for(v, code=code_now))  # the same code still works for the corrected request
    assert status == 200 and out["ok"] is True


def test_the_review_shows_no_emirates_id_or_phone_number_that_the_owner_wrote_in_the_note(world):
    srv, idn, clock = world
    assert decide(srv, body_for(view(srv), decision="request_changes", reason="unclear", note="my ID is 784-1990-1234567-1, call 055 123 4567", code=fresh(idn, clock)))[0] == 200
    status, shown = review(srv)
    assert status == 200 and [h["note"] for h in shown["view"]["history"]] == ["my ID is …, call …"] and not re.search("1234567|123 4567", json.dumps(shown))


def test_every_approval_flow_of_the_demo_masks_its_notes(world, monkeypatch):
    srv, idn, clock = world
    plan, asked = draft_of(srv)["blueprint"], []
    for host in (decisions, read_only):
        monkeypatch.setattr(host, "OwnerApproval", lambda real=host.OwnerApproval, **options: asked.append(options.get("mask_notes")) or real(**options))
    decisions.Approvals(plan, idn, clock)
    read_only.owner_view(plan, apphost.Principal(tenant_id=apphost.TENANT, subject=apphost.SUBJECT, role_ids=(apphost.OWNER,)))
    assert asked == [True, True]


def test_a_note_naming_the_engine_is_refused_before_anything_is_sealed(world):
    srv, idn, clock = world
    v = view(srv)
    note = "please use " + "Frap" + "pe here"
    body = body_for(v, decision="request_changes", reason="unclear", note=note, code=fresh(idn, clock))
    assert decide(srv, body) == (409, {"error": {"code": "OA-001"}})
    after = view(srv)  # the review still answers
    assert after["history"] == []


def test_an_expired_owner_session_says_so(world):
    srv, idn, clock = world
    v = view(srv)
    clock.t += 8 * 24 * 3600  # past the session's whole life: refresh fails too
    status, body = review(srv)
    assert (status, body) == (401, {"error": {"code": "session_expired"}})
    assert decide(srv, body_for(v, code=code(idn, clock))) == (401, {"error": {"code": "session_expired"}})


@pytest.mark.parametrize("origin", [{"Origin": "http://evil.example"}, {"Origin": "http://localhost:3001"}])
def test_a_foreign_origin_is_refused(world, origin):
    srv, idn, clock = world
    v = view(srv)
    assert decide(srv, body_for(v, code=fresh(idn, clock)), headers=origin)[0] == 403
    assert view(srv)["history"] == []


@pytest.mark.parametrize("path,headers,status", [("/v1/discovery/decision", {"Origin": "http://evil.example"}, 403),
                                                 ("/v1/agent/stream", {"Host": "evil.example"}, 421), ("/nothing", {}, 404)])
def test_a_refusal_waits_for_the_whole_request(world, path, headers, status):
    """Closing on an unread body resets the connection, and the client can lose the answer."""
    srv, _, _ = world
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
    c.putrequest("POST", path, skip_host="Host" in headers)
    for k, v in {**headers, "Content-Length": "2"}.items():
        c.putheader(k, v)
    c.endheaders()
    assert not select.select([c.sock], [], [], 0.3)[0]  # no answer yet
    c.send(b"{}")
    assert c.getresponse().status == status
    c.close()


def test_a_missing_origin_is_refused(world, monkeypatch):
    srv, idn, clock = world
    v = view(srv)
    monkeypatch.setattr(apphost.Handler, "_host", lambda self: "127.0.0.1")  # get past the shared Origin check
    status, _, raw = call(srv, "POST", "/v1/discovery/decision", json.dumps(body_for(v, code=fresh(idn, clock))),
                          headers={"Origin": ""})
    assert status == 403 and json.loads(raw) == {"error": {"code": "forbidden"}}


@pytest.mark.parametrize("token", [None, "wrong" * 8])
def test_a_decision_needs_the_demo_token(world, token):
    srv, idn, clock = world
    v = view(srv)
    assert decide(srv, body_for(v, code=fresh(idn, clock)), token=token) == (401, {"error": {"code": "permission_denied"}})


def test_a_rejection_blocks_a_later_approval(world):
    srv, idn, clock = world
    v = view(srv)
    assert decide(srv, body_for(v, decision="reject", reason="not_for_us", code=fresh(idn, clock)))[0] == 200
    status, out = decide(srv, body_for(v, code=fresh(idn, clock)))
    assert status == 409 and out["error"]["code"] in ("OA-007", "OA-008"), (status, out)
    assert view(srv)["buildState"] == "draft"


@pytest.mark.parametrize("decision,reason,state", [("approve", "agree", "approved"), ("reject", "not_for_us", "rejected"), ("request_changes", "unclear", "changes_requested")])
def test_a_decision_works_out_the_digest_again_and_takes_nothing_from_an_earlier_page(world, decision, reason, state):
    srv, idn, clock = world
    seen = view(srv)
    assert digests._known  # the page left something behind
    for key in digests._known:
        digests._known[key] = "f" * 64  # and now it is wrong
    body = body_for(seen, decision, reason, code=fresh(idn, clock))
    assert decide(srv, body)[0] == 200
    digests._known.clear()
    assert view(srv)["state"]["value"] == state


def test_the_record_is_read_once_between_two_decisions_and_a_decision_reads_it_itself(world, monkeypatch):
    srv, idn, clock = world
    seen, reads = view(srv), []
    approvals, = srv.deps.runtime._worlds.values()
    real = approvals.flow.status
    monkeypatch.setattr(approvals.flow, "status", lambda *a: reads.append(bool(digests.deciding())) or real(*a))
    draft_of(srv), draft_of(srv), view(srv)
    assert len(reads) <= 1 and approvals.state() == "awaiting"
    approvals._state = "approved"  # what is kept is wrong
    with digests.worked_out_anew():
        assert approvals.state() == "awaiting"
    reads.clear()
    assert decide(srv, body_for(seen, code="000000"))[0] != 200 and draft_of(srv).get("buildState") != "owner_approved"
    assert decide(srv, body_for(seen, code=fresh(idn, clock)))[0] == 200
    reads.clear()
    assert draft_of(srv)["buildState"] == draft_of(srv)["buildState"] == "owner_approved" and reads == [False]


@pytest.mark.parametrize("ends", ["well", "with an error"])
def test_after_a_decision_the_record_is_read_again_however_it_ended(world, monkeypatch, ends):
    srv, idn, clock = world
    view(srv)
    approvals, = srv.deps.runtime._worlds.values()
    assert approvals.state() == "awaiting"
    monkeypatch.setattr(approvals.flow, "decide", lambda *a, **k: {} if ends == "well" else 1 / 0)
    try:
        approvals.decide(StepUp(access=type("A", (), {"tenant": "t"})(), ticket=""), {})
    except ZeroDivisionError:
        pass
    monkeypatch.setattr(approvals.flow, "status", lambda *a: {"state": "rejected"})
    assert approvals.state() == "rejected"


def test_the_plan_page_waits_for_a_decision_that_is_being_written(world):
    """The approval record is read in two steps, and a decision in between would make the page say that it was tampered with."""
    srv, idn, clock = world
    assert decide(srv, body_for(view(srv), code=fresh(idn, clock)))[0] == 200
    got = []
    t = threading.Thread(target=lambda: got.append(draft_of(srv)))
    with srv.deps.runtime._deciding_lock:  # as a decision holds it
        t.start()
        t.join(0.5)
        assert not got
    t.join(10)
    assert got[0]["buildState"] == "owner_approved"


def test_two_decisions_at_once_are_serialised_and_none_is_lost(world, monkeypatch):
    """Partner review M1: with a store whose commit is slow (read, check, pause, write), two decisions sent together
    must not both answer 200 while history keeps only one of them."""
    from owner_approval import ledger
    srv, idn, clock = world
    v = view(srv)
    entered = threading.Event()

    def slow_commit(self, tenant, stream, record, manifest):
        log = self._logs.get((tenant, stream), [])
        old = self._manifests.get(tenant)
        if record["seq"] != len(log) + 1 or manifest["n"] != (old["n"] if old else 0) + 1:
            raise ValueError("cas")
        if not entered.is_set():  # only the first commit pauses: the window between the store's check and its write
            entered.set()
            time.sleep(0.5)
        self._logs[(tenant, stream)] = list(log) + [record]
        self._manifests[tenant] = manifest

    monkeypatch.setattr(ledger.MemoryStore, "commit", slow_commit)
    first = body_for(v, code=fresh(idn, clock))
    second = body_for(v, decision="reject", reason="not_for_us", code=fresh(idn, clock))
    out = {}
    a = threading.Thread(target=lambda: out.__setitem__("approve", decide(srv, first)))
    b = threading.Thread(target=lambda: out.__setitem__("reject", decide(srv, second)))
    a.start()
    assert entered.wait(10)  # the approval is inside the store's commit
    b.start()
    a.join(20)
    b.join(20)
    assert set(out) == {"approve", "reject"}, out
    answered = sorted(k for k, (status, _) in out.items() if status == 200)
    assert answered != ["approve", "reject"] or len(view(srv)["history"]) == 2, out  # both 200 only if both kept
    assert sorted(h["decision"] for h in view(srv)["history"]) == answered, (out, view(srv)["history"])


def test_the_step_up_check_reads_the_same_single_use_ticket_without_spending_it():
    idn, clock = enrolled()
    claims = idn.session()
    ticket = idn.grant(claims, fresh(idn, clock), "bp-1", "a" * 64)
    assert idn.available(claims, ticket, "bp-1", "a" * 64) is True
    assert idn.available(claims, ticket, "bp-1", "a" * 64) is True  # non-consuming
    assert idn.available(claims, ticket, "bp-2", "a" * 64) is False
    assert idn.available(claims, ticket, "bp-1", "b" * 64) is False
    assert idn.available(claims, None, "bp-1", "a" * 64) is False
    idn.redeem(claims, ticket, "bp-1", "a" * 64)
    assert idn.available(claims, ticket, "bp-1", "a" * 64) is False
    with pytest.raises(IdentityError):
        idn.redeem(claims, ticket, "bp-1", "a" * 64)
    late = idn.grant(claims, fresh(idn, clock), "bp-1", "a" * 64)
    clock.t += 121  # past the grant's life
    assert idn.available(idn.session(), late, "bp-1", "a" * 64) is False


def test_the_identity_ports_refuse_anything_but_the_hosts_own_claims(world):
    srv, idn, _ = world
    from services.studio.decide import _Identity, FlowPrincipal
    port = _Identity(idn, FlowPrincipal)
    for bad in ("owner", {"subject": apphost.SUBJECT}, idn.session()):
        assert port.step_up_available(bad) is False
        with pytest.raises(PermissionError):
            port.resolve(bad, step_up=False)
    no_ticket = StepUp(idn.session(), target="bp", digest="a" * 64)
    assert port.step_up_available(no_ticket) is False
    with pytest.raises(IdentityError):
        port.resolve(no_ticket, step_up=True)


def test_terminal_enrolment_shows_the_secret_there_only_and_takes_the_code():
    clock = Clock()
    idn = DemoIdentity(apphost.TENANT, apphost.SUBJECT, clock=clock)
    lines, answers = [], iter(["000000", None])

    def read(prompt):
        nxt = next(answers)
        return code(idn, clock) if nxt is None else nxt

    assert apphost.enrol(idn, read=read, show=lines.append, tty=lambda: True) is True and idn.ready is True
    assert any("secret:" in x for x in lines) and any("otpauth://" in x for x in lines)


def test_enrolment_refuses_without_an_interactive_terminal():
    idn = DemoIdentity(apphost.TENANT, apphost.SUBJECT, clock=Clock())
    lines = []

    def read(prompt):
        raise AssertionError("no code is read")

    assert apphost.enrol(idn, read=read, show=lines.append, tty=lambda: False) is False and idn.ready is False
    assert idn._factor is None  # no secret was even made
    assert lines and not any("secret" in x.lower() or "otpauth" in x for x in lines)


def test_the_default_terminal_check_needs_both_stdin_and_stdout(monkeypatch):
    class Stream:
        def __init__(self, tty):
            self._tty = tty

        def isatty(self):
            return self._tty

    for stdin, stdout, want in ((True, True, True), (True, False, False), (False, True, False)):
        monkeypatch.setattr(apphost.sys, "stdin", Stream(stdin))
        monkeypatch.setattr(apphost.sys, "stdout", Stream(stdout))
        assert apphost.interactive() is want


def test_terminal_enrolment_stops_on_end_of_input():
    idn = DemoIdentity(apphost.TENANT, apphost.SUBJECT, clock=Clock())

    def read(prompt):
        raise EOFError

    assert apphost.enrol(idn, read=read, show=lambda *_: None, tty=lambda: True) is False and idn.ready is False


def test_the_draft_the_owner_reads_does_not_change_with_the_clock(world):
    srv, _, _ = world
    first = view(srv)["blueprintDigest"]
    time.sleep(1.1)  # the draft carries a creation time; a new second must not make it a new version
    assert view(srv)["blueprintDigest"] == first


def test_the_test_only_identity_parts_stay_inside_the_demo():
    """ADR-0133: only demo_identity.py imports the test-only signer and test helpers, and only apphost.py and demo_phone.py import it.
    ADR-0141: nothing on main imports demo_phone.py, the class that shows the code; the online service will."""
    import ast
    from services.studio import _paths as P
    allowed = {
        "TestOnlyHmacSha256Signer": {"services/control-plane/identity/__init__.py", "services/studio/demo_identity.py"},
        "mfa_helpers": {"services/studio/demo_identity.py"},
        "demo_identity": {"services/studio/apphost.py", "services/studio/demo_phone.py"},  # ADR-0141
        "demo_phone": {"services/studio/online.py"},
    }
    found = {name: set() for name in allowed}
    for path in P.REPO.rglob("*.py"):
        parts = path.relative_to(P.REPO).parts
        if any(part in ("tests", "node_modules", ".claude", ".git", ".venv") for part in parts):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""] + [a.name for a in node.names]
            else:
                continue
            for name in allowed:
                if any(name in n.split(".") for n in names):
                    found[name].add("/".join(parts))
    assert all(found[name] <= allowed[name] for name in allowed), found
    assert found == allowed  # the scan sees the real imports, so an empty result cannot pass by accident


def test_the_step_up_check_refuses_a_caller_who_is_no_longer_the_owner():
    from identity import RoleInfo
    idn, clock = enrolled()
    claims = idn.session()
    ticket = idn.grant(claims, fresh(idn, clock), "bp-1", "a" * 64)
    assert idn.available(claims, ticket, "bp-1", "a" * 64) is True

    class Clerk:
        def roles_for(self, tenant_id, person_id):
            return (RoleInfo("clerk", is_admin=False, functions=frozenset({"sales"})),)

        def permissions_for(self, tenant_id, person_id):
            return frozenset()

    idn.idn.roles = Clerk()
    assert idn.owner(claims) is False  # a live session, just not the owner's role
    assert idn.available(claims, ticket, "bp-1", "a" * 64) is False


def test_enrolment_accepts_a_correct_code_after_the_first_session_token_expired():
    clock = Clock()
    idn = DemoIdentity(apphost.TENANT, apphost.SUBJECT, clock=clock)
    idn.begin_enrolment()
    clock.t -= 700  # bootstrap claims minted before their 600 s life, while the pending factor is still live
    pair = idn.idn.issue_customer_token(idn.subject, idn.tenant, mfa_satisfied=True, auth_time=clock())
    idn._boot = idn.idn.verify_customer_token(pair.access_token, idn.tenant)
    clock.t += 700
    idn.confirm_enrolment(code(idn, clock))
    assert idn.ready is True


def test_terminal_enrolment_offers_a_new_secret_when_the_first_one_expired():
    clock = Clock()
    idn = DemoIdentity(apphost.TENANT, apphost.SUBJECT, clock=clock)
    lines, tries = [], []

    def read(prompt):
        tries.append(prompt)
        if len(tries) == 1:
            clock.t += 700  # the owner took longer than the pending window
        return code(idn, clock)

    assert apphost.enrol(idn, read=read, show=lines.append, tty=lambda: True) is True and idn.ready is True
    assert sum("secret:" in x for x in lines) == 2 and any("expired" in x for x in lines)
    assert not any("did not match" in x for x in lines)


def test_terminal_enrolment_names_an_error_that_is_not_a_wrong_code(monkeypatch):
    idn = DemoIdentity(apphost.TENANT, apphost.SUBJECT, clock=Clock())
    lines = []

    def broken(code):
        raise IdentityError("IDN-064")

    idn.begin_enrolment = lambda: type("S", (), {"secret": "S", "uri": "otpauth://x"})()
    monkeypatch.setattr(idn, "confirm_enrolment", broken)
    assert apphost.enrol(idn, read=lambda p: "123456", show=lines.append, tty=lambda: True) is False
    assert any("IDN-064" in x for x in lines) and not any("did not match" in x for x in lines)
