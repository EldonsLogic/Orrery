"""WEB-062, ADR-0141 items 6 and 7: the judge approves what waits in their own practice company. Each rule has a test that
fails without it. The company itself: test_online_practice.py."""
from __future__ import annotations

import json
import socket
import threading
import time
from decimal import Decimal

import pytest

from services.studio import online, online_answers, online_practice, pace
from services.studio.online_store import DAY, Limits
from services.studio.practice import PracticeError
from owner_approval import REASONS  # noqa: E402  (services.studio put the package on the path)
from test_online import ORIGIN, Browser, Provider, make, static  # noqa: F401  (fixtures)
from studio_testlib import at_once
from test_online_limits import still
from test_online_practice import FIGURES, PATH, RECORDS, answer, approved, full, refused, sid, until

RELEASE = "/v1/demo/practice/release"


def test_the_plan_pages_wait_for_a_decision_that_is_being_written(make):
    """The approval record is read in two steps, and a decision in between would make a page say that it was tampered with."""
    app = make(Provider())
    b, got = approved(app), []
    paths = ("/v1/discovery/draft", "/v1/discovery/review", "/v1/demo/next")
    threads = [threading.Thread(target=lambda p=p: got.append(b.call("GET", p).status)) for p in paths]
    with app.spaces.get(sid(b))._deciding_lock:  # as a decision holds it
        for t in threads:
            t.start()
        for t in threads:
            t.join(0.3)
        assert not got
    for t in threads:
        t.join(10)
    assert got == [200] * 3


@pytest.fixture()
def small(monkeypatch):
    """A quick company with three items, in the place of the real one; `calls` are the ids of each calculation."""
    calls = []

    def company(plan, approved=()):
        calls.append(list(approved))
        return answer(plan, month={"approved": list(approved)}, held=[{"id": i} for i in ("INV-1", "INV-2", "SO-1") if i not in approved])
    monkeypatch.setattr(online_practice, "practise", lambda plan, month, approved_digest: company(plan))
    monkeypatch.setattr(online_practice, "release", lambda plan, month, ids, approved_digest: company(plan, ids))
    for name in ("company_records", "figures"):
        monkeypatch.setattr(online_practice, name, lambda plan, month, ids, approved_digest: answer(plan, approved=list(ids)))
    return calls


def digest(b):
    """Of the plan whose list this judge sees."""
    space = b.app.spaces.get(sid(b)) if sid(b) else None
    plan = space and space.approved_plan()
    return online.content_digest(plan) if plan else "0" * 64


def release(b, *ids, plan=None, **env):
    return b.call("POST", RELEASE, {"ids": list(ids), "planDigest": plan or digest(b)}, **env)


def waiting(b):
    return [h["id"] for h in b.call("GET", PATH).json["held"]]


def kept(b):
    return b.app.store.practice(sid(b))


def kpis(b):
    return {k["id"]: k["value"] for k in b.call("GET", FIGURES).json["home"]["kpis"]}


# ---- what an approval does
def test_every_page_moves_together_and_agrees(make):
    b = approved(make(Provider()))
    first, ids = b.call("GET", PATH).json, waiting(b)
    assert kpis(b)["sales_month"]["amount"] == "0.00" and len(ids) == 16
    seen = []
    for step in (["INV-0003"], ["PAY-0001", "SO-0012"], ids):
        r = release(b, *step)
        page, records, figures = (b.call("GET", path).json for path in (PATH, RECORDS, FIGURES))
        done = set(page["approved"])
        assert r.status == 200 and r.json == {"approved": len(done), "waiting": len(page["held"])}
        assert set(step) <= done and done | {h["id"] for h in page["held"]} == set(ids) and page["build"] == first["build"]
        rows = [row for kind in records["rows"].values() for row in kind]
        assert {row["id"] for row in rows if row.get("waiting")} == set(ids) - done
        assert {a["id"] for a in figures["home"]["approvals"]} == set(ids) - done and figures["waiting"] == len(ids) - len(done)
        sales = sum(Decimal(row["total_amount"]["value"]) - Decimal(row["vat_amount"]["value"]) for row in records["rows"]["sales_invoice"] if not row.get("waiting"))
        owed = sum(Decimal(row["outstanding_amount"]["value"]) for row in records["rows"]["sales_invoice"] if "outstanding_amount" in row)
        now = kpis(b)
        assert Decimal(now["sales_month"]["amount"]) == sales and Decimal(now["receivables"]["amount"]) == owed
        seen.append(sales)
    month = {row["metric"]: row for row in page["month"]["rows"]}
    assert page["held"] == [] and page["month"]["verdict"] == "pass" and all(row["actual"] == row["expected"] for row in month.values())
    assert 0 < seen[0] < seen[-1] == Decimal(month["sales_net"]["actual"]) and owed == Decimal(month["receivables"]["actual"])


def test_a_payment_waits_for_its_invoice(make):
    """Released first, it would settle an invoice that is not entered yet. Both in one request are fine, in any order."""
    b = approved(make(Provider()))
    invoice = next(h["against"] for h in b.call("GET", PATH).json["held"] if h["id"] == "PAY-0001")
    row, r = kept(b), release(b, "PAY-0001")
    assert refused(r, 409, "PRACTICE-PAYMENT") and kept(b) == row and "PAY-0001" in waiting(b)
    assert release(b, "PAY-0001", invoice).status == 200 and not {"PAY-0001", invoice} & set(waiting(b))


def test_the_same_id_twice_changes_nothing(make, small):
    b = approved(make(Provider()))
    assert release(b, "INV-1", "INV-1").json == {"approved": 1, "waiting": 2}
    row, n = kept(b), len(small)
    for ids in (["INV-1"], ["INV-1", "INV-1"]):
        assert release(b, *ids).json == {"approved": 1, "waiting": 2}
    assert kept(b) == row and len(small) == n
    assert release(b, "INV-1", "SO-1").json == {"approved": 2, "waiting": 1} and waiting(b) == ["INV-2"]


# ---- who may ask, and with what
def test_it_needs_a_session_our_origin_and_our_host(make, small):
    app = make(Provider())
    b = approved(app)
    assert release(Browser(app), "INV-1").status == 401
    assert release(b, "INV-1", HTTP_ORIGIN="https://evil.test").status == 403
    assert release(b, "INV-1", HTTP_ORIGIN=None).status == 403
    assert release(b, "INV-1", HTTP_SEC_FETCH_SITE="cross-site").status == 403
    assert release(b, "INV-1", HTTP_HOST="evil.test").status == 421
    assert b.call("GET", RELEASE).status == 404
    assert small == [] and release(b, "INV-1", HTTP_ORIGIN=ORIGIN).status == 200


def test_only_the_plan_this_judge_approved_can_be_worked_in(make, small):
    b = Browser(make(Provider())).sign_in()
    assert refused(release(b, "INV-1"), 409, "not_approved")
    b.to_plan()
    assert refused(release(b, "INV-1"), 409, "not_approved") and small == []
    assert b.approve().status == 200 and release(b, "INV-1").status == 200
    b.answers()["q_branches"]["values"] = {"branches": 3}
    assert refused(release(b, "INV-2"), 409, "not_approved")


@pytest.mark.parametrize("ids", [["INV-9"], ["INV-1", "INV-9"], [""], ["inv-1"], ["PO-1; DROP TABLE spaces"], ["\ud800"]])
def test_an_id_that_does_not_wait_here_approves_nothing(make, small, ids):
    b = approved(make(Provider()))
    assert waiting(b) == ["INV-1", "INV-2", "SO-1"]
    row = kept(b)
    r = release(b, *ids)
    assert refused(r, 409, "not_waiting") and kept(b) == row and waiting(b) == ["INV-1", "INV-2", "SO-1"]


def test_a_list_of_an_earlier_plan_approves_nothing(make, small):
    """The numbers repeat from plan to plan: what the judge saw in one tab is no decision on the plan approved in another."""
    b = approved(make(Provider()))
    seen = b.call("GET", PATH).json["planDigest"]
    assert seen == digest(b)
    b.app.store.close()
    b.app = make(Provider())  # a fresh test phone too, whose code can be used at once
    b.answers()["q_branches"]["values"] = {"branches": 3}
    assert b.approve().status == 200 and waiting(b) == ["INV-1", "INV-2", "SO-1"] and digest(b) != seen
    row = kept(b)
    for other in (seen, "0" * 64, "\ud800"):
        assert refused(release(b, "INV-1", plan=other), 409, "not_waiting") and kept(b) == row
    assert release(b, "INV-1").status == 200


@pytest.mark.parametrize("body", [
    {}, [], {"ids": []}, {"ids": "INV-1"}, {"ids": {"INV-1": 1}}, {"ids": [1]}, {"ids": [None]}, {"ids": [["INV-1"]]},
    {"ids": ["INV-1"] * (online_practice.MOST_IDS + 1)}, {"ids": ["INV-1"], "amount": "1.00"}, {"ids": ["INV-1"], "month": {}},
    {"ids": ["INV-1"], "planDigest": 1}, {"ids": ["INV-1"], "planDigest": None}, b"not json", b""])
def test_the_browser_sends_ids_and_their_plan_and_nothing_else(make, small, body):
    b = approved(make(Provider()))
    r = b.call("POST", RELEASE, {"planDigest": digest(b), **body} if isinstance(body, dict) else body)
    assert b.call("POST", RELEASE, {"ids": ["INV-1"]}).status == 400
    assert r.status in (400, 413) and r.json["error"]["code"] == "invalid_request" and small == []


def test_the_body_has_the_limit_of_the_other_decisions(make, small):
    b = approved(make(Provider()))
    assert release(b, "x" * online.OBJECT_BYTES).status == 413 and small == []


# ---- what is kept, and for how long
def test_approvals_outlive_a_restart_and_newer_code(make, small, monkeypatch):
    b = approved(make(Provider()))
    release(b, "INV-1", "SO-1")
    b.app.store.close()
    b.app = make(Provider())
    n = len(small)
    assert waiting(b) == ["INV-2"] and len(small) == n
    monkeypatch.setattr(online_practice, "CODE", "another version")
    assert waiting(b) == ["INV-2"] and len(small) > n
    assert b.call("GET", RECORDS).json["approved"] == b.call("GET", FIGURES).json["approved"] == ["INV-1", "SO-1"]


def test_an_item_that_newer_code_no_longer_holds_is_dropped(make, small, monkeypatch):
    b = approved(make(Provider()))
    release(b, "INV-1", "SO-1")
    monkeypatch.setattr(online_practice, "CODE", "another version")
    monkeypatch.setattr(online_practice, "practise", lambda plan, month, approved_digest: answer(plan, held=[{"id": "INV-1"}]))
    assert b.call("GET", PATH).json["approved"] == ["INV-1"]


def test_a_new_approval_starts_with_nothing_approved_also_of_an_earlier_plan(make, small):
    b = approved(make(Provider()))
    release(b, "INV-1")
    for branches in (3, 2):  # another plan, never opened, and back to the first one
        b.app.store.close()
        b.app = make(Provider())  # a fresh test phone too, whose code can be used at once
        b.answers()["q_branches"]["values"] = {"branches": branches}
        assert b.approve().status == 200 and kept(b) == (None,) * 4
    assert b.call("GET", PATH).json["approved"] == [] and waiting(b) == ["INV-1", "INV-2", "SO-1"]


def test_start_again_clears_them(make, small):
    b = approved(make(Provider()))
    release(b, "INV-1")
    assert all(kept(b))
    assert b.call("POST", "/v1/demo/restart", {}).status == 200 and kept(b) == (None,) * 4
    assert refused(release(b, "INV-1"), 409, "not_approved")


def test_they_are_deleted_with_the_space_after_30_days(make, small):
    b = approved(make(Provider()))
    release(b, "INV-1")
    store, now = b.app.store, time.time()
    store._clock = lambda: now + store.limits.keep_days * DAY + 1
    b.app._purged = 0
    assert release(b, "INV-2").status == 401
    assert store._db.execute("SELECT COUNT(*) FROM spaces").fetchone() == (0,)


def test_ids_written_into_the_database_do_not_count(make, small, monkeypatch):
    app = make(Provider())
    a, b = approved(app), approved(app, ip="203.0.113.77")
    release(a, "INV-1")
    waiting(b)
    monkeypatch.setattr(online_practice, "CODE", "another version")  # so the company is made from the stored ids
    for ids, seal in (('["INV-1", "INV-2", "SO-1"]', kept(b)[3]), ('["INV-2"]', "0" * 64), ('["INV-2"]', None), ("[", "x"), kept(a)[2:]):
        app.store._db.execute("UPDATE spaces SET practice = NULL, approvals = ?, approvals_seal = ? WHERE id = ?", (ids, seal, sid(b)))
        assert b.call("GET", PATH).json["approved"] == []


def test_approved_ids_of_another_judge_with_the_same_plan_do_not_count(make, small, monkeypatch):
    app = make(Provider())
    a, b = approved(app), Browser(app, "203.0.113.77").sign_in()
    b.to_plan()
    one, two = app.spaces.get(sid(a)), app.spaces.get(sid(b))
    two._stamps = dict.fromkeys(two._stamps, next(iter(one._stamps.values())))  # drafted in the same second
    assert b.approve().status == 200 and one.approved_plan() == two.approved_plan()
    release(a, "INV-1")
    waiting(b)
    monkeypatch.setattr(online_practice, "CODE", "another version")  # so the company is made from the stored ids
    app.store._db.execute("UPDATE spaces SET approvals = ?, approvals_seal = ? WHERE id = ?", (*kept(a)[2:], sid(b)))
    assert b.call("GET", PATH).json["approved"] == [] and a.call("GET", PATH).json["approved"] == ["INV-1"]


def test_one_judge_never_approves_for_another(make, small):
    app = make(Provider())
    a, b = approved(app), approved(app, ip="203.0.113.77")
    assert release(a, "INV-1").status == 200
    assert waiting(a) == ["INV-2", "SO-1"] and waiting(b) == ["INV-1", "INV-2", "SO-1"]


# ---- load and faults
def test_approvals_count_as_messages_of_the_day_also_when_refused(make, small):
    b = Browser(make(Provider(), Limits(messages_per_day=6))).sign_in()
    b.to_plan()  # three messages
    assert b.approve().status == 200
    assert waiting(b)  # the build is the fourth
    assert [release(b, i).status for i in ("INV-9", "INV-1", "INV-2", "INV-2")] == [409, 200, 429, 429]
    assert refused(release(b, "INV-2"), 429, "daily_limit") and waiting(b) == ["INV-2", "SO-1"]


def test_it_takes_the_judges_one_lock_and_a_place_in_the_line(make, small):
    b = approved(make(Provider()))
    assert waiting(b)
    space = b.app.spaces.get(sid(b))
    with space.busy:
        assert refused(release(b, "INV-1"), 429, "busy")
    assert release(b, "INV-1").status == 200 and not space.busy.locked()


DECISION = "/v1/discovery/decision"


def pressed(b, what):
    """The press of "Send" on the plan, or of "Approve" on an invoice, with all that the page read before it."""
    if what == "invoice":
        body = {"ids": ["INV-1"], "planDigest": digest(b)}
        return lambda **env: b.call("POST", RELEASE, body, **env)
    real, sent = b.call, []
    b.call = lambda method, path, body=None, **env: sent.append(body) if path == DECISION else real(method, path, body, **env)
    b.approve()
    b.call = real
    return lambda **env: b.call("POST", DECISION, sent[0], **env)


def before(app, what, **who):
    """A judge who is about to approve the plan, or an invoice of the company."""
    if what == "invoice":
        b = approved(app, **who)
        assert waiting(b)
    else:
        b = Browser(app, **who).sign_in()
        b.to_plan()
    return b, pressed(b, what)


def nothing_approved(b, what):
    if what == "invoice":
        return waiting(b) == ["INV-1", "INV-2", "SO-1"]
    return b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "awaiting"


@pytest.fixture()
def turn(monkeypatch):
    """`turn(app)`: somebody else's approval is being worked out until the returned event is set."""
    ends = []

    def taken(app):
        go, there = threading.Event(), threading.Event()

        def somebody():
            with app._approvals.mine():
                there.set()
                go.wait(60)
        threading.Thread(target=somebody, daemon=True).start()
        assert there.wait(10)
        ends.append(go)
        return go
    yield taken
    for go in ends:
        go.set()


@pytest.mark.parametrize("what", ["plan", "invoice"])
def test_ten_judges_in_one_room_who_approve_in_the_same_instant_are_all_heard(make, small, monkeypatch, what):
    monkeypatch.setattr(pace, "TURN_SECONDS", 600.0)  # the end of the wait has a test of its own
    app = make(Provider())
    judges = [before(app, what) for _ in range(10)]
    assert [r.status for r in at_once(*(press for _, press in judges))] == [200] * 10
    assert not any(nothing_approved(b, what) for b, _ in judges)
    assert not app._approvals.waiting() and not app.pace._inside


@pytest.mark.parametrize("what", ["plan", "invoice"])
def test_ten_judges_at_one_address_and_one_elsewhere_in_the_same_instant_are_all_heard(make, small, monkeypatch, what):
    monkeypatch.setattr(pace, "TURN_SECONDS", 600.0)
    app = make(Provider())
    judges = [before(app, what) for _ in range(10)] + [before(app, what, ip="203.0.113.10")]
    assert [r.status for r in at_once(*(press for _, press in judges))] == [200] * 11
    assert not any(nothing_approved(b, what) for b, _ in judges)


@pytest.mark.parametrize("what", ["plan", "invoice"])
def test_one_address_leaves_places_in_the_line_to_judges_elsewhere(make, small, monkeypatch, turn, what):
    monkeypatch.setattr(pace, "TURNS", 4)
    monkeypatch.setattr(pace, "TURNS_ADDRESS", 2)
    app = make(Provider())
    room = [before(app, what) for _ in range(3)]
    other, press = before(app, what, ip="203.0.113.10")
    go, said = turn(app), []
    waits = [threading.Thread(target=lambda p=p: said.append(p().status)) for p in (room[0][1], room[1][1], press)]
    for n, t in enumerate(waits[:2], 2):
        t.start()
        until(lambda n=n: app._approvals.waiting() == n)
    assert refused(room[2][1](), 429, "busy") and nothing_approved(room[2][0], what)  # their address has its share
    waits[2].start()
    until(lambda: app._approvals.waiting() == 4)
    go.set()
    for t in waits:
        t.join(60)
    assert said == [200] * 3 and not nothing_approved(other, what)


@pytest.mark.parametrize("wrong,code", [({}, "OA-001"), ({"decision": "approve", "reason": "agree", "note": 5}, "OA-001"),
                                       ({"decision": "approve", "reason": "agree"}, "OA-014"), ({"decision": "reject", "reason": "other"}, "OA-006")])
def test_a_decision_that_is_wrong_in_itself_takes_no_place_in_the_line(make, turn, wrong, code):
    app = make(Provider())
    b = Browser(app).sign_in()
    b.to_plan()
    turn(app)
    if code == "OA-006":
        wrong = {**wrong, "reason": "other" if "other" in REASONS["reject"] else REASONS["reject"][0]}
    began = time.monotonic()
    r = b.call("POST", DECISION, wrong)
    assert (r.status, r.json) == (409, {"error": {"code": code}})
    assert time.monotonic() - began < 5 and app._approvals.waiting() == 1 and not app.spaces.get(sid(b)).busy.locked()


def test_decisions_on_the_plan_are_paced_like_approvals_in_the_company(make):
    app = make(Provider())
    app.pace = pace.Pace(lambda: 0.0)  # no request is given back
    b = Browser(app).sign_in()
    said = [b.call("POST", DECISION, {}).status for _ in range(pace.WORK_SPACE[0] + 1)]
    assert said == [409] * pace.WORK_SPACE[0] + [429]


@pytest.mark.parametrize("who", ["this judge", "the room"])
def test_questions_that_are_used_up_take_no_place_of_a_decision_on_the_plan(make, small, monkeypatch, who):
    """No question is left for this judge, because they or the people beside them asked so many, and the plan is still approved."""
    if who == "the room":
        monkeypatch.setattr(pace, "WORK_ADDRESS", (3, 0.0))
    app = still(make(Provider()))
    b, press = before(app, "plan")
    asks, most = (b, pace.WORK_SPACE[0]) if who == "this judge" else (Browser(app).sign_in(), 3)
    asked = [asks.call("GET", "/v1/demo/reminders").status for _ in range(most)]  # there is no company yet, and each question counts
    assert asked == [409] * most and b.call("GET", "/v1/demo/reminders").status == 429
    assert press().status == 200


def test_the_same_decision_sent_twice_says_that_it_was_already_made(make, small):
    app = make(Provider())
    b, press = before(app, "plan")
    assert press().status == 200
    again = press()
    assert (again.status, again.json) == (409, {"error": {"code": "OA-007"}}) and not nothing_approved(b, "plan")


@pytest.mark.parametrize("decision,state", [("approve", "approved"), ("reject", "rejected")])
@pytest.mark.parametrize("restart", [False, True], ids=["at once", "after a restart"])
def test_a_press_on_the_old_plan_hears_that_the_plan_changed_when_another_one_was_decided_on(make, small, decision, state, restart):
    """Two tabs: this one still shows the plan from before, and the judge changed an answer and decided in the other."""
    b, press = before(make(Provider()), "plan")
    b.answers()["q_branches"]["values"] = {"branches": 9}
    assert b.approve(decision=decision).status == 200
    if restart:
        b.app = make(Provider())  # the same database, a new process
    old = press()
    assert (old.status, old.json) == (409, {"error": {"code": "OA-006"}})
    assert b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == state
    assert b.approve(decision=decision).json == {"error": {"code": "OA-007"}}  # the plan that was decided on


@pytest.mark.parametrize("what", ["plan", "invoice"])
def test_who_waits_too_long_is_told_to_press_again_and_nothing_is_approved(make, small, monkeypatch, turn, what):
    monkeypatch.setattr(pace, "TURN_SECONDS", 0.3)
    app = make(Provider())
    b, press = before(app, what)
    go = turn(app)
    assert refused(press(), 429, "busy") and app._approvals.waiting() == 1 and nothing_approved(b, what)
    go.set()
    assert press().status == 200 and not nothing_approved(b, what)


@pytest.mark.parametrize("what", ["plan", "invoice"])
def test_one_judge_has_one_place_in_that_line_and_all_together_a_few(make, small, monkeypatch, turn, what):
    monkeypatch.setattr(pace, "TURNS", 3)
    app = make(Provider())
    judges, said = [before(app, what) for _ in range(3)], []
    go = turn(app)
    waits = [threading.Thread(target=lambda press=press: said.append(press().status)) for _, press in judges[:2]]
    for n, t in enumerate(waits, 2):
        t.start()
        until(lambda n=n: app._approvals.waiting() == n)
    began = time.monotonic()
    assert refused(judges[0][1](), 429, "busy") and app._approvals.waiting() == 3  # a second press of the same judge
    assert refused(judges[2][1](), 429, "busy") and nothing_approved(judges[2][0], what)  # the line is full
    assert time.monotonic() - began < 5
    go.set()
    for t in waits:
        t.join(60)
    assert said == [200, 200] and judges[2][1]().status == 200


@pytest.mark.parametrize("what", ["plan", "invoice"])
def test_a_judge_who_closes_the_page_leaves_the_line_and_nothing_is_approved(make, small, turn, what):
    app = make(Provider())
    b, press = before(app, what)
    turn(app)
    ours, theirs = socket.socketpair()
    said = []
    t = threading.Thread(target=lambda: said.append(press(**{"gunicorn.socket": ours})))
    t.start()
    until(lambda: app._approvals.waiting() == 2)
    theirs.close()
    t.join(10)
    assert refused(said[0], 429, "busy") and app._approvals.waiting() == 1 and nothing_approved(b, what)
    assert not app.spaces.get(sid(b)).busy.locked() and not app.pace._inside
    ours.close()


@pytest.mark.parametrize("what", ["plan", "invoice"])
def test_start_again_while_an_approval_waits_works_at_once_and_nothing_is_approved(make, small, turn, what):
    app = make(Provider())
    b, press = before(app, what)
    go, said = turn(app), []
    t = threading.Thread(target=lambda: said.append(press()))
    t.start()
    until(lambda: app._approvals.waiting() == 2)
    assert b.call("POST", "/v1/demo/restart", {}).status == 200
    go.set()
    t.join(30)
    assert refused(said[0], 429, "busy") and b.call("GET", "/v1/demo/next").json == {"next": []}
    assert "INV-1" not in json.dumps(b.app.store.practice(sid(b)))


@pytest.mark.parametrize("what", ["plan", "invoice", "reminders", "message"])
def test_start_again_while_something_is_worked_out_brings_nothing_of_the_old_space_back(make, small, monkeypatch, what):
    """In a second tab, in the middle of the work: what comes out of it is neither kept nor sent."""
    app = make(Provider())
    b, press = before(app, "plan" if what == "plan" else "invoice")
    if what in ("reminders", "message"):
        press = {"reminders": lambda: b.call("GET", "/v1/demo/reminders"), "message": lambda: b.send("hello")}[what]
    where, name = {"plan": (online.Space, "decision"), "invoice": (online.Space, "approve_items"), "message": (online.Space, "stream"),
                   "reminders": (online_answers, "sample_month")}[what]
    work, there = getattr(where, name), []

    def and_start_again(*args, **more):
        done = work(*args, **more)
        there.append(b.call("POST", "/v1/demo/restart", {}).status)
        return done
    with monkeypatch.context() as during:
        during.setattr(where, name, and_start_again)
        said = press()
    assert there == [200] and refused(said, 429, "busy")
    assert b.call("GET", "/v1/discovery/review").json == {"status": "incomplete"} and app.store.practice(sid(b)) == (None,) * 4
    assert b.call("POST", "/v1/demo/restart", {}).status == 200  # its own answer is sent


class Then:
    """The lock of a line; `then` happens in the moment in which the one who waits gets it."""
    def __init__(self, lock, then):
        self.lock, self.then = lock, then

    def __enter__(self):
        self.lock.acquire()
        self.then()

    def __exit__(self, *_):
        self.lock.release()


@pytest.mark.parametrize("ends", ["start again", "close the page", "run out of time"])
@pytest.mark.parametrize("order", ["before the turn is free", "after it is free"])
def test_an_approval_that_waits_for_a_new_company_is_dropped_when_nobody_waits_for_it(make, small, monkeypatch, ends, order):
    """The company is made again first, for example after a new version, so the approval waits with those who make one."""
    app, clock, real = make(Provider()), [0.0], time.monotonic
    b, press = before(app, "invoice")
    app.store.keep_practice(sid(b))  # none is kept
    monkeypatch.setattr(online.time, "monotonic", lambda: real() + clock[-1])
    ours, theirs = socket.socketpair()
    said, made = [], len(small)
    t = threading.Thread(target=lambda: said.append(press(**{"gunicorn.socket": ours})))

    def over():
        if ends == "start again":
            assert b.call("POST", "/v1/demo/restart", {}).status == 200
        elif ends == "close the page":
            theirs.close()
        else:
            clock.append(pace.TURN_SECONDS + 1)
    turn = app._line.turn
    if order == "after it is free":
        app._line.turn = Then(turn, over)
    with turn:
        t.start()
        until(lambda: app.spaces.get(sid(b)).busy.locked() and not app._approvals.waiting())
        time.sleep(0.05)
        if order == "before the turn is free":
            over()
    t.join(30)
    assert refused(said[0], 429, "busy") and len(small) == made and app.store.practice(sid(b)) == (None,) * 4
    assert not app.pace._inside
    ours.close()


def test_the_plan_may_change_while_its_approval_waits_and_then_nothing_is_approved(make, turn):
    app = make(Provider())
    b, press = before(app, "plan")
    go, said = turn(app), []
    t = threading.Thread(target=lambda: said.append(press()))
    t.start()
    until(lambda: app._approvals.waiting() == 2)
    b.answers()["q_branches"]["values"] = {"branches": 9}
    go.set()
    t.join(30)
    assert (said[0].status, said[0].json) == (409, {"error": {"code": "OA-006"}}) and nothing_approved(b, "plan")


@pytest.mark.parametrize("what", ["plan", "invoice"])
def test_judges_who_wait_to_approve_keep_no_place_of_the_pages(make, small, turn, what):
    app = make(Provider())
    judges = [before(app, what, ip=f"203.0.113.{9 + n // pace.TURNS_ADDRESS}") for n in range(pace.TURNS - 1)]  # one address has a share
    go = turn(app)
    waits = [threading.Thread(target=press) for _, press in judges]
    for t in waits:
        t.start()
    until(lambda: app._approvals.waiting() == pace.TURNS)
    assert not app.pace._inside["all"] and pace.TURNS < pace.MESSAGES_AT_ONCE
    beside = Browser(app).sign_in()  # the same address
    assert beside.call("GET", "/v1/demo/next").status == judges[0][0].call("GET", "/v1/discovery/draft").status == 200
    go.set()
    for t in waits:
        t.join(60)


def test_an_approval_never_waits_behind_companies_that_are_being_made(make, small):
    """A new company takes five times as long as an approval, so a room of judges who open theirs held up everybody who approves."""
    b = approved(make(Provider()))
    assert waiting(b)
    done = full(b.app._line)
    with b.app._line.turn:  # and one is at work
        assert release(b, "INV-1").status == 200 and waiting(b) == ["INV-2", "SO-1"]
    done()


def test_approvals_have_a_measured_share_per_judge_and_per_address_that_no_question_uses_up(make, small, monkeypatch):
    """One line for all, as above, and a pace as wide as the one of the questions, but not the same one."""
    app = still(make(Provider()))
    a, b, far = approved(app), approved(app), approved(app, ip="203.0.113.77")
    assert all(waiting(judge) for judge in (a, b, far))
    app.now += 1000
    asked = [a.call("GET", "/v1/demo/reminders").status == 429 for _ in range(pace.WORK_SPACE[0] + 1)]
    assert asked == [False] * pace.WORK_SPACE[0] + [True] and release(a, "INV-9").status == 409  # their questions are used up, not this
    app.now += 1000
    monkeypatch.setattr(pace, "WORK_SPACE", (3, 0.2))
    assert [release(a, i).status for i in ("INV-1", "INV-2", "INV-9", "SO-1")] == [200, 200, 409, 429] and waiting(a) == ["SO-1"]
    assert release(b, "INV-1").status == 200  # the judge beside them
    app.now += 5
    assert release(a, "SO-1").status == 200
    monkeypatch.setattr(pace, "WORK_ADDRESS", (3, 0.0))
    app.pace = pace.Pace(lambda: app.now)
    assert [release(judge, "INV-9").status for judge in (a, b, a, b)] == [409, 409, 409, 429] and release(far, "INV-1").status == 200


def test_nothing_that_is_read_before_the_judges_turn_refuses_an_approval(make, small):
    """In another tab a message is being read, and in the middle of it the answers make another plan."""
    b = approved(make(Provider()))
    assert waiting(b)
    space, sent = b.app.spaces.get(sid(b)), {"ids": ["INV-1"], "planDigest": digest(b)}
    before = b.answers()["q_branches"]["values"]
    with space.busy:
        b.answers()["q_branches"]["values"] = {"branches": 9}
        assert refused(b.call("POST", RELEASE, sent), 429, "busy")  # to be sent again, and not "approve your plan first"
        b.answers()["q_branches"]["values"] = before
    assert b.call("POST", RELEASE, sent).status == 200


def test_an_approval_that_must_make_the_company_first_waits_with_the_others_who_make_one(make, small):
    b = approved(make(Provider()))
    before, space = waiting(b), b.app.spaces.get(sid(b))
    b.app.store.keep_practice(space.sid)  # nothing is kept any more, as after newer code
    done = full(b.app._line)
    assert refused(release(b, "INV-1"), 429, "busy")
    done()
    assert release(b, "INV-1").status == 200 and len(waiting(b)) == len(before) - 1


@pytest.mark.parametrize("exc,status,code", [(PracticeError("PRACTICE-RELEASE", "post"), 409, "PRACTICE-RELEASE"), (KeyError("inside detail"), 500, "internal_error")])
def test_a_fault_leaves_the_company_as_it_was(make, small, monkeypatch, capfd, exc, status, code):
    b = approved(make(Provider()))
    release(b, "INV-1")
    row = kept(b)

    def fail(*args, **kw):
        raise exc
    monkeypatch.setattr(online_practice, "release", fail)
    r = release(b, "INV-2")
    assert (r.status, r.json["error"]["code"]) == (status, code) and b"inside" not in r.raw and "inside" not in capfd.readouterr().err
    assert kept(b) == row and waiting(b) == ["INV-2", "SO-1"] and not b.app.spaces.get(sid(b)).busy.locked()


def test_the_log_names_no_item(make, small, capfd):
    b = approved(make(Provider()))
    release(b, "INV-1", "SO-1")
    err = capfd.readouterr().err
    assert '"event": "practice_release"' in err and "INV-1" not in err and "SO-1" not in err
