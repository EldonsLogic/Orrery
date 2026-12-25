"""WEB-062, ADR-0141 item 7: the practice company of the online judge demo. Each rule has a test that fails without it.
Approving items in it: test_online_approvals.py."""
from __future__ import annotations

import json
import threading
import time

import pytest

from services.datasets.plan_month import sample_month
from services.studio import online, online_practice
from services.studio.online_store import DAY, Limits, Store
from services.studio.practice import PracticeError, ask, practise
from services.studio.practice.figures import figures
from services.studio.practice.records import company_records
from services.studio.practice.reminders import reminders
from test_online import ORIGIN, Browser, Provider, make, static  # noqa: F401  (fixtures)
from test_practice import digest_of
from test_practice_records import PLANS

PATH, RECORDS, FIGURES = PATHS = ("/v1/demo/practice", "/v1/demo/records", "/v1/demo/figures")


@pytest.fixture()
def built(monkeypatch):
    """Counts the builds and puts a quick answer in the place of the real one."""
    plans = []

    def quick(plan, month, approved_digest):
        plans.append(plan["company"]["legalName"]["en"])
        return answer(plan, n=len(plans))
    monkeypatch.setattr(online_practice, "practise", quick)
    for name in ("company_records", "figures"):
        monkeypatch.setattr(online_practice, name, lambda plan, month, approved, approved_digest: answer(plan, n=len(plans)))
    return plans


def answer(plan, **more):
    return {"planDigest": online.content_digest(plan), "held": [], **more}


def approved(app, **who):
    b = Browser(app, **who).sign_in()
    b.to_plan()
    assert b.approve().status == 200
    return b


def sid(b):
    return b.app._sid({"HTTP_COOKIE": b.cookie})


def stored(b):
    return b.app.store._db.execute("SELECT practice, practice_seal FROM spaces WHERE id = ?", (sid(b),)).fetchone()


def refused(r, status, code):
    said = r.json["error"]
    return (r.status, said["code"]) == (status, code) and all(said["message"][lang] for lang in ("en", "ar"))


def test_the_answer_is_the_practice_company_of_the_approved_plan(make):
    b = approved(make(Provider()))
    plan = b.call("GET", "/v1/discovery/draft").json["blueprint"]
    month = sample_month(plan)
    d = {"approved_digest": online.content_digest(plan)}
    made = practise(plan, month, **d)
    of = {d["id"]: d["against"] for kind in month["documents"].values() for d in kind if "against" in d}
    held = [{**h, "against": of.get(h["id"])} for h in made["held"]]
    assert {h["id"]: h["against"] for h in held if h["kind"] == "payment_in"} == {"PAY-0001": "INV-0003", "PAY-0002": "INV-0004"}
    for path, made in zip(PATHS, ({**made, "held": held, "vatRegistered": False, "approved": []}, company_records(plan, month, **d), figures(plan, month, **d))):
        r = b.call("GET", path)
        assert r.status == 200 and r.json == made
        assert r.json["realSystemBuilt"] is False and r.headers["Cache-Control"] == "no-store"
    assert b.call("GET", PATH).json["build"]["stepCount"] == 86


def test_every_part_gets_the_digest_of_the_approval_not_of_the_plan_it_is_given(make):
    """The digest is the one stored when the judge approved, so another plan is refused whatever it is asked with."""
    b = approved(make(Provider()))
    space = b.app.spaces.get(sid(b))
    plan, given = space.approved_plan(), space.given[-1]
    assert given == online.content_digest(plan) == b.app.store.load(sid(b))[0]["approvedDigest"]
    other = {**plan, "company": {**plan["company"], "legalName": {"en": "Another", "ar": "شركة أخرى"}}}
    assert space.make_practice(other)[1] == "PRACTICE-PLAN"
    month = sample_month(other)
    for part in (practise, company_records, figures):
        with pytest.raises(PracticeError, match="PRACTICE-PLAN"):
            part(other, month, approved_digest=given)


def test_an_approval_without_its_own_digest_opens_nothing(make, built):
    """The seal of the approval covers the digest: one that was changed in the database, or that is missing, is none."""
    b = approved(make(Provider()))
    saved, stamp = b.app.store.load(sid(b))
    for forged in ("0" * 64, "", None, 7, "\ud800"):
        b.app.store.save(sid(b), {**saved, "approvedDigest": forged}, stamp)
        b.app = make(Provider())
        assert refused(b.call("GET", PATH), 409, "not_approved") and built == []
        assert b.app.spaces.get(sid(b)).given == []  # so no part is ever asked with it
    b.app.store.save(sid(b), saved, stamp)
    b.app = make(Provider())
    assert b.call("GET", PATH).status == 200


def test_back_to_an_earlier_approved_plan_opens_that_one(make, built):
    b = approved(make(Provider()))
    was = b.answers()["q_branches"]["values"]
    b.answers()["q_branches"]["values"] = {"branches": 3}
    assert refused(b.call("GET", PATH), 409, "not_approved")
    space = b.app.spaces.get(sid(b))
    space.identity = online.TestPhone(space.tenant, online.SUBJECT)  # its code can be used at once
    assert b.approve().status == 200 and b.call("GET", PATH).status == 200
    b.answers()["q_branches"]["values"] = was
    assert b.call("GET", PATH).status == 200 and len(built) == 2


def test_one_build_answers_all_three_addresses(make, built):
    b = approved(make(Provider()))
    assert [b.call("GET", path).json["n"] for path in reversed(PATHS)] == [1, 1, 1] and len(built) == 1


# ---- who may ask
@pytest.mark.parametrize("path", PATHS)
def test_it_needs_a_session_our_origin_and_our_host(make, built, path):
    app = make(Provider())
    b = approved(app)
    assert Browser(app).call("GET", path).status == 401
    assert b.call("GET", path, HTTP_ORIGIN="https://evil.test").status == 403
    assert b.call("GET", path, HTTP_SEC_FETCH_SITE="cross-site").status == 403
    assert b.call("GET", path, HTTP_HOST="evil.test").status == 421
    assert b.call("POST", path, {}).status == 404
    assert built == []
    assert b.call("GET", path, HTTP_ORIGIN=ORIGIN).status == 200


@pytest.mark.parametrize("path", PATHS)
def test_it_opens_only_for_the_plan_this_judge_approved(make, built, path):
    b = Browser(make(Provider())).sign_in()
    assert refused(b.call("GET", path), 409, "not_approved")  # no plan
    b.to_plan()
    assert refused(b.call("GET", path), 409, "not_approved")  # a plan, no decision
    assert built == [] and b.approve().status == 200
    assert b.call("GET", path).status == 200
    b.answers()["q_branches"]["values"] = {"branches": 3}  # another answer makes another plan
    assert refused(b.call("GET", path), 409, "not_approved")
    assert len(built) == 1


def test_a_plan_changed_while_the_request_waited_is_not_built(make, built, monkeypatch):
    b = approved(make(Provider()))
    space = b.app.spaces.get(sid(b))
    plans = [space.approved_plan(), None]  # approved when the request came, no longer when its turn came
    monkeypatch.setattr(space, "approved_plan", lambda: plans.pop(0))
    assert refused(b.call("GET", PATH), 409, "not_approved") and built == []


@pytest.mark.parametrize("decision", ["reject", "request_changes"])
def test_a_plan_that_was_sent_back_makes_no_practice_company(make, built, decision):
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    assert b.approve(decision=decision).status == 200
    for _ in range(2):
        assert refused(b.call("GET", PATH), 409, "not_approved")
        b.app = make(Provider())  # nor after a restart
    assert built == []


def test_only_the_services_own_plan_counts_and_nothing_the_browser_sends(make, built):
    b = approved(make(Provider()))
    plan = b.call("GET", "/v1/discovery/draft").json["blueprint"]
    plan["company"]["legalName"]["en"] = "Sent by the browser"
    r = b.call("GET", PATH, {"blueprint": plan, "month": {}, "planDigest": "x"}, QUERY_STRING="plan=1&planDigest=x")
    assert r.json["planDigest"] == b.call("GET", "/v1/discovery/review").json["view"]["blueprintDigest"]
    assert built == ["Al Noor Trading"]


@pytest.mark.parametrize("name", ["practise", "company_records", "figures"])
def test_an_answer_about_another_plan_is_not_shown_or_stored(make, built, monkeypatch, name):
    b = approved(make(Provider()))
    monkeypatch.setattr(online_practice, name, lambda *args, **kw: {"planDigest": "0" * 64, "held": []})
    assert b.call("GET", PATH).status == 500 and stored(b) == (None, None)


# ---- one answer per space and plan
def test_it_is_built_once_and_again_only_for_a_new_approval(make, built):
    b = approved(make(Provider()))
    first = b.call("GET", PATH).raw
    assert b.call("GET", PATH).raw == first
    b.app.store.close()
    b.app = make(Provider())
    assert b.call("GET", PATH).raw == first and len(built) == 1  # also after a restart
    b.answers()["q_branches"]["values"] = {"branches": 3}
    assert b.approve().status == 200
    second = b.call("GET", PATH)
    assert second.status == 200 and second.raw != first and len(built) == 2
    assert b.call("GET", PATH).raw == second.raw and len(built) == 2


def test_new_code_makes_a_new_answer(make, built, monkeypatch):
    b = approved(make(Provider()))
    b.call("GET", PATH)
    monkeypatch.setattr(online_practice, "CODE", "another version")
    assert b.call("GET", PATH).json["n"] == 2


def test_nothing_of_one_space_is_visible_in_another(make, built, monkeypatch):
    app = make(Provider())
    a, b = Browser(app).sign_in(), Browser(app).sign_in()
    plans = []
    for x in (a, b):
        x.to_plan()
        space = app.spaces.get(sid(x))
        space._stamps = {k: "2026-12-24T00:00:00Z" for k in space._stamps}  # two judges in the same second
        assert x.approve().status == 200
        plans.append(space.approved_plan())
    assert plans[0] == plans[1]
    assert a.call("GET", PATH).json["n"] == 1
    assert b.call("GET", PATH).json["n"] == 2  # the very same plan, and still an answer of its own
    app.store._db.execute("UPDATE spaces SET practice = ?, practice_seal = ? WHERE id = ?", (*stored(a), sid(b)))
    assert b.call("GET", PATH).json["n"] == 3  # an answer copied from another space is none


def test_an_answer_changed_in_the_database_is_not_shown(make, built):
    b = approved(make(Provider()))
    b.call("GET", PATH)
    for text, seal in (('{"n": "forged"}', stored(b)[1]), ('{"n": "forged"}', "0" * 64), ("[1", None), ("", "")):
        b.app.store._db.execute("UPDATE spaces SET practice = ?, practice_seal = ? WHERE id = ?", (text, seal, sid(b)))
        r = b.call("GET", PATH)
        assert r.status == 200 and "forged" not in r.raw.decode()


# ---- how long it is kept
def test_start_again_deletes_it(make, built):
    b = approved(make(Provider()))
    b.call("GET", PATH)
    assert stored(b)[0]
    assert b.call("POST", "/v1/demo/restart", {}).status == 200
    assert stored(b) == (None, None)
    assert refused(b.call("GET", PATH), 409, "not_approved")


def test_it_is_deleted_with_the_space_after_30_days(make, built):
    b = approved(make(Provider()))
    b.call("GET", PATH)
    store, now = b.app.store, time.time()
    store._clock = lambda: now + store.limits.keep_days * DAY + 1
    b.app._purged = 0
    assert b.call("GET", PATH).status == 401
    assert store._db.execute("SELECT COUNT(*) FROM spaces").fetchone() == (0,)
    assert not [t for (t,) in store._db.execute("SELECT name FROM sqlite_master WHERE type = 'table'") if "practice" in t]


def test_a_build_that_ends_after_start_again_leaves_nothing_behind(make, monkeypatch):
    b = approved(make(Provider()))
    old = b.app.spaces.get(sid(b))
    plan = old.approved_plan()

    def late(plan, month, approved_digest):
        b.app.spaces.drop(old.sid, b.app.store.erase)
        return answer(plan, n=1)
    monkeypatch.setattr(online_practice, "practise", late)
    old.make_practice(plan)
    assert stored(b) == (None, None)


# ---- load
class Slow:
    """Holds every build open until `go`, and counts how many run at the same time."""

    def __init__(self, monkeypatch):
        self.go, self.inside, self.now, self.most = threading.Event(), threading.Semaphore(0), 0, 0
        monkeypatch.setattr(online_practice, "practise", self)

    def __call__(self, plan, month, approved_digest):
        self.now += 1
        self.most = max(self.most, self.now)
        self.inside.release()
        assert self.go.wait(20)
        self.now -= 1
        return answer(plan)


def ask_together(browsers):
    got = [None] * len(browsers)

    def ask(i):
        got[i] = browsers[i].call("GET", PATH)
    threads = [threading.Thread(target=ask, args=(i,)) for i in range(len(browsers))]
    for t in threads:
        t.start()
    return threads, got


def full(line):
    """All places of a line, taken until the returned `done` is called."""
    places = [line.place() for _ in range(1 + online_practice.WAITING)]
    for place in places:
        place.__enter__()
    return lambda: [place.__exit__(None, None, None) for place in places]


def until(true):
    end = time.monotonic() + 10
    while not true() and time.monotonic() < end:
        time.sleep(0.01)
    assert true()


def test_one_build_runs_a_few_wait_and_the_rest_hear_try_again(make, monkeypatch):
    app = make(Provider())
    line = 1 + online_practice.WAITING
    judges = [approved(app, ip=f"203.0.113.{i + 1}") for i in range(line + 1)]
    slow = Slow(monkeypatch)
    threads, got = ask_together(judges[:line])
    assert slow.inside.acquire(timeout=10)
    until(lambda: sum(app.spaces.get(sid(j)).busy.locked() for j in judges) == line)
    r = judges[-1].call("GET", PATH)
    assert refused(r, 429, "busy") and int(r.headers["Retry-After"]) > 0
    assert judges[-1].say("hello")  # everything else goes on
    slow.go.set()
    for t in threads:
        t.join(20)
    assert [r.status for r in got] == [200] * line and slow.most == 1
    assert judges[-1].call("GET", PATH).status == 200


def test_one_judge_holds_one_place_in_the_line(make, monkeypatch):
    app = make(Provider())
    b, other = approved(app), approved(app, ip="203.0.113.77")
    slow = Slow(monkeypatch)
    threads, got = ask_together([b])
    assert slow.inside.acquire(timeout=10)
    for _ in range(10):
        assert refused(b.call("GET", PATH), 429, "busy")
    more, theirs = ask_together([other])
    until(lambda: app.spaces.get(sid(other)).busy.locked())
    slow.go.set()
    for t in (*threads, *more):
        t.join(20)
    assert got[0].status == theirs[0].status == 200


@pytest.mark.parametrize("path", ["/v1/demo/restart", "/v1/demo/sign-out"])
def test_what_is_made_for_a_visit_that_ended_is_not_kept(make, monkeypatch, path):
    b = approved(make(Provider()))
    was, space = b.cookie, sid(b)
    slow = Slow(monkeypatch)
    threads, got = ask_together([b])
    assert slow.inside.acquire(timeout=10)
    began = time.monotonic()
    assert b.call("POST", path, {}).status == 200 and time.monotonic() - began < 2
    slow.go.set()
    threads[0].join(20)
    assert b.app.store.practice(space) == (None,) * 4 and b.app.store.load(space) == (None, None)
    b.cookie = was
    assert b.call("GET", PATH).status == (409 if path.endswith("restart") else 401)
    assert path.endswith("restart") or got[0].status == 401  # nobody gets what was made


# ---- made ahead, once the plan is approved
@pytest.fixture()
def jobs(make):
    """(a judge whose plan is approved, the work the service put off)."""
    app, put_off = make(Provider()), []
    app._later = put_off.append
    b = Browser(app).sign_in()
    b.to_plan()
    assert b.approve(code="000000").status != 200 and not put_off  # nothing for a decision that did not count
    assert b.approve().status == 200 and len(put_off) == 1
    return b, put_off[0]


def test_the_company_is_made_once_after_the_approval_and_the_first_visit_finds_it(jobs, built):
    b, ahead = jobs
    assert built == []  # the answer to the approval waited for nothing
    ahead()
    assert len(built) == 1 and [b.call("GET", path).json["n"] for path in PATHS] == [1, 1, 1]
    ahead()
    assert len(built) == 1


def test_only_an_approval_makes_a_company(make, built):
    app, put_off = make(Provider()), []
    app._later = put_off.append
    b = Browser(app).sign_in()
    b.to_plan()
    assert b.approve(decision="reject").status == 200 and put_off == []


def test_work_that_was_put_off_does_nothing_for_a_visit_that_ended_or_a_plan_that_changed(jobs, built):
    b, ahead = jobs
    space, was = b.app.spaces.get(sid(b)), stored(b)
    with space.busy:  # the judge is writing a message
        ahead()
    assert built == [] and stored(b) == was
    b.answers()["q_branches"]["values"] = {"branches": 3}
    assert refused(b.call("GET", PATH), 409, "not_approved")
    ahead()
    assert built == [] and stored(b) == was
    assert b.call("POST", "/v1/demo/restart", {}).status == 200
    ahead()
    assert built == [] and stored(b) == was


def test_a_failure_nobody_waits_for_is_one_line_in_the_log_and_the_visit_tries_again(jobs, monkeypatch, capfd):
    b, ahead = jobs
    monkeypatch.setattr(online_practice, "make", lambda *a: 1 / 0)
    ahead()
    said = capfd.readouterr().err.splitlines()[-1]
    assert '"practice_ahead_failed"' in said and '"ZeroDivisionError"' in said and "Al Noor" not in said
    monkeypatch.undo()
    assert b.call("GET", PATH).status == 200


def test_judges_who_are_there_keep_their_places_while_companies_are_made_ahead(jobs, built):
    b, ahead = jobs
    with b.app._line.turn:  # another company is being made
        t = threading.Thread(target=ahead)
        t.start()
        time.sleep(0.05)
        places = [b.app._line.place() for _ in range(1 + online_practice.WAITING)]
        for place in places:
            place.__enter__()  # all of them are free
        for place in places:
            place.__exit__(None, None, None)
        assert b.say("hello")  # and this judge can go on
    t.join(10)
    assert not t.is_alive()


def test_a_visitor_waits_behind_one_company_that_is_made_ahead_at_most(make, monkeypatch):
    app, put_off = make(Provider()), []
    app._later = put_off.append
    judges = [approved(app, ip=f"203.0.113.{i + 1}") for i in range(4)]
    slow = Slow(monkeypatch)
    ahead = [threading.Thread(target=job) for job in put_off[:3]]
    for t in ahead:
        t.start()
    assert slow.inside.acquire(timeout=10)
    threads, got = ask_together(judges[3:])
    until(lambda: app.spaces.get(sid(judges[3])).busy.locked())
    assert app._line.turn.locked() and app._ahead_one.locked() and sum(app.spaces.get(sid(j)).busy.locked() for j in judges[:3]) == 1
    slow.go.set()
    for t in (*ahead, *threads):
        t.join(20)
    assert got[0].status == 200 and slow.most == 1


def test_the_running_service_puts_the_work_in_a_thread_of_its_own():
    here, seen = threading.get_ident(), []
    done = threading.Event()
    online.in_background(lambda: (seen.append(threading.get_ident()), done.set()))
    assert done.wait(5) and seen != [here]


def test_builds_count_as_messages_of_the_day(make, monkeypatch):
    calls = []

    def broken(plan, month, approved_digest):
        calls.append(1)
        raise KeyError("inside detail")
    monkeypatch.setattr(online_practice, "practise", broken)
    b = Browser(make(Provider(), Limits(messages_per_day=5))).sign_in()
    b.to_plan()  # three messages
    assert b.approve().status == 200
    assert [b.call("GET", PATH).status for _ in range(4)] == [500, 500, 429, 429] and len(calls) == 2
    assert refused(b.call("GET", PATH), 429, "daily_limit")


def test_a_failed_build_gives_its_place_back(make, monkeypatch):
    app = make(Provider())
    b = approved(app)
    monkeypatch.setattr(online_practice, "practise", lambda plan, month, approved_digest: 1 / 0)
    for _ in range(online_practice.WAITING + 3):
        assert b.call("GET", PATH).status == 500
    monkeypatch.setattr(online_practice, "practise", lambda plan, month, approved_digest: answer(plan, n=1))
    assert b.call("GET", PATH).json["n"] == 1


# ---- what an error says
def test_a_plan_that_cannot_be_built_gets_the_plain_answer_once(make, monkeypatch, capfd):
    calls = []

    def no(plan, month, approved_digest):
        calls.append(1)
        raise PracticeError("PRACTICE-PLAN", "tools: entity Al Noor Trading at /entities/3")
    monkeypatch.setattr(online_practice, "practise", no)
    b = approved(make(Provider()))
    for _ in range(3):
        r = b.call("GET", PATH)
        assert refused(r, 409, "PRACTICE-PLAN") and r.json == PracticeError("PRACTICE-PLAN").body()
    assert len(calls) == 1  # the same plan would be refused again
    err = capfd.readouterr().err
    assert "PRACTICE-PLAN" in err and "Al Noor" not in err and "entities" not in err


@pytest.mark.parametrize("exc,status,code", [
    (ValueError("approval rule 'x': the limit '75,000 Al Noor' is not a usable number"), 409, "PRACTICE-MONTH"),
    (KeyError("services/datasets/data/ae.json"), 500, "internal_error")])
def test_a_month_that_cannot_be_made_says_nothing_of_the_inside(make, monkeypatch, capfd, exc, status, code):
    def fail(plan):
        raise exc
    monkeypatch.setattr(online_practice, "sample_month", fail)
    b = approved(make(Provider()))
    r = b.call("GET", PATH)
    assert (r.status, r.json["error"]["code"]) == (status, code)
    for text in (r.raw.decode(), capfd.readouterr().err):
        assert "Al Noor" not in text and "usable" not in text and "datasets" not in text


def test_the_engine_name_never_leaves(make, monkeypatch):
    b = approved(make(Provider()))
    monkeypatch.setattr(online_practice, "practise", lambda plan, month, approved_digest: answer(plan, x="ERPNext"))
    r = b.call("GET", PATH)
    assert r.status == 500 and b"ERPNext" not in r.raw


def test_an_answer_over_the_size_is_neither_sent_nor_stored_and_says_what_can_be_changed(make, monkeypatch):
    b = approved(make(Provider()))
    monkeypatch.setattr(online_practice, "practise", lambda plan, month, approved_digest: answer(plan, x="y" * online_practice.MOST))
    r = b.call("GET", PATH)
    assert refused(r, 409, "PRACTICE-SIZE") and len(stored(b)[0]) < 1000
    said = r.json["error"]["message"]
    assert "too large" in said["en"] and "branches" in said["en"] and "أكبر من" in said["ar"] and "الفروع" in said["ar"]


def test_the_largest_plan_fits_well_within_the_size(make):
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    b.answers()["q_branches"]["values"] = {"branches": 50}
    assert b.approve().status == 200
    r = b.call("GET", PATH)
    assert r.status == 200 and r.json["build"]["stepCount"] == 182 and len(stored(b)[0]) * 1.5 < online_practice.MOST


# ---- the way there
def test_the_chat_offers_the_practice_company_only_when_its_page_is_open(make, monkeypatch):
    b = approved(make(Provider()))
    b.app._pages = (("chat",), ("demo",))
    assert b.next() == ["try", "plan"]
    b.app._pages = (("chat",), ("demo",), ("practice",))
    assert b.next() == ["practice", "try", "plan"]


def test_the_store_reads_back_what_it_kept_for_one_space():
    s = Store(":memory:")
    a, b = s.open_space("a")[0], s.open_space("b")[0]
    s.keep_practice(a, "text", "seal", "[]", "seal2")
    none = (None,) * 4
    assert s.practice(a) == ("text", "seal", "[]", "seal2") and s.practice(b) == none and s.practice("nobody") == none
    s.keep_practice(a)
    assert s.practice(a) == none


def test_the_stored_company_holds_no_spaces_between_its_parts():
    """Every tenth character would be one, and the size of a company is limited."""
    plan = PLANS["ae, registered"]
    text, refusal = online_practice.make(plan, digest_of(plan))
    assert refusal == "" and text == json.dumps(json.loads(text), separators=(",", ":"))


def test_the_stored_company_gives_the_same_answers_as_one_worked_out_anew():
    """Ask and the reminders read what the service stored (`make`); test_practice_ask.py compares the same with parts made by hand."""
    plan = PLANS["ae, registered"]
    month, given = sample_month(plan), {"approved_digest": digest_of(plan)}
    held = [h["id"] for h in practise(plan, month, **given)["held"]]
    for approved in ([], held[:3], held):
        text, refusal = online_practice.make(plan, digest_of(plan), approved)
        made = json.loads(text)
        assert refusal == "" and reminders(plan, month, approved, **given, made=made) == reminders(plan, month, approved, **given)
        for question in ask.IDS:
            assert ask.answer(question, plan, month, approved, "ar", **given, made=made) == ask.answer(question, plan, month, approved, "ar", **given), question
