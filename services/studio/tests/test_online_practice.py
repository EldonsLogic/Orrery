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
from services.studio import decide  # noqa: E402  (online put its packages on the path)
from validator import accepted  # noqa: E402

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
    assert app._line.turn.locked() and app._making._work and sum(app.spaces.get(sid(j)).busy.locked() for j in judges[:3]) == 1
    slow.go.set()
    for t in (*ahead, *threads):
        t.join(20)
    assert got[0].status == 200 and slow.most == 1


def test_a_company_reads_each_document_against_its_schema_once(jobs, monkeypatch):
    """The plan was read by the decision. Here come the plan as the practice system takes it, and what the compiler made of both. The parts
    of the library are the same for everyone, so an earlier company may have read them."""
    b, ahead = jobs
    read, real = [], accepted.errors
    monkeypatch.setattr(accepted, "errors", lambda schema, document, check: real(schema, document, lambda d: (read.append(schema), check(d))[1]))
    ahead()
    read[:] = [schema for schema in read if schema != "component-manifest"]
    assert read == ["compiled-artifact", "blueprint", "compiled-artifact"]
    space = b.app.spaces.get(sid(b))
    decide.plan_errors(space.approved_plan())
    assert read[3:] == ["blueprint"]  # a decision reads the plan itself, whatever is known of it


def test_a_plan_the_schema_refuses_makes_no_company_however_often_it_is_asked(monkeypatch):
    bad = json.loads(json.dumps(next(iter(PLANS.values()))))
    bad["roles"][0]["id"] = "Not An Id"
    for _ in range(2):
        with pytest.raises(PracticeError):
            practise(bad, sample_month(bad), approved_digest=digest_of(bad))


# ---- a full room is served in turn
def start(*jobs):
    threads = [threading.Thread(target=job, daemon=True) for job in jobs]
    for t in threads:
        t.start()
    return threads


def all_done(threads):
    for t in threads:
        t.join(20)
    assert not any(t.is_alive() for t in threads)


def test_the_first_visit_waits_for_the_company_that_is_on_its_way(jobs, monkeypatch):
    """Before, it was refused as busy, and the page asked again two seconds later."""
    b, ahead = jobs
    slow = Slow(monkeypatch)
    making = start(ahead)
    assert slow.inside.acquire(timeout=10)
    threads, got = ask_together([b])
    until(lambda: b.app._making._here == {sid(b)})
    said = b.call("GET", RECORDS)
    assert said.json["error"]["making"] is True and refused(said, 429, "busy")  # one request of a judge waits, the page's others ask again
    slow.go.set()
    all_done([*making, *threads])
    assert got[0].status == 200 and slow.most == 1 and not slow.inside.acquire(blocking=False)  # made once
    assert b.app._making._here == set()


def test_a_judge_whose_company_is_on_its_way_hears_so_when_no_place_is_free_to_wait_in(jobs, monkeypatch):
    b, ahead = jobs
    slow = Slow(monkeypatch)
    making = start(ahead)
    assert slow.inside.acquire(timeout=10)
    done = full(b.app._line)
    said = b.call("GET", PATH)
    done()
    assert refused(said, 429, "busy") and said.json["error"]["making"] is True  # and nothing was begun for it a second time
    slow.go.set()
    all_done(making)
    assert b.call("GET", PATH).status == 200 and slow.most == 1 and not slow.inside.acquire(blocking=False)


def test_who_is_far_back_hears_when_to_ask_again_and_keeps_the_place(make, monkeypatch):
    app, put_off = make(Provider()), []
    app._later = put_off.append
    judges = [approved(app, ip=f"203.0.113.{i + 1}") for i in range(5)]
    app._making._takes = 4.0
    assert online.LATER <= online.SOON  # so whoever asks again is back before the company is there, and waits for it
    monkeypatch.setattr(online, "LATER", 15)
    slow = Slow(monkeypatch)
    making = []
    for n, job in enumerate(put_off, 1):  # in the order of the approvals
        making += start(job)
        until(lambda n=n: len(app._making._waits) + bool(app._making._work) == n)
    assert slow.inside.acquire(timeout=10)
    waits = []
    for b in judges[2:]:
        r = b.call("GET", PATH)
        assert refused(r, 429, "busy")
        waits.append(int(r.headers["Retry-After"]))
    assert waits[0] in (7, 8) and waits[1] in (11, 12) and waits[2] == online.LATER  # honest, and never longer than a page waits
    made, real = [], online_practice.make
    monkeypatch.setattr(online_practice, "make", lambda plan, digest, *a: made.append(digest) or real(plan, digest, *a))
    slow.go.set()
    all_done(making)
    of = [app.spaces.get(sid(b)).given[-1] for b in judges]
    assert made == [of[2], of[3], of[4], of[1]]  # who asked comes before who did not; the first was at work already
    assert [b.call("GET", PATH).status for b in judges] == [200] * 5 and len(made) == 4 and slow.most == 1


def test_the_wait_is_the_one_of_adr_0175():
    assert online_practice.YIELDS == 8  # services/blueprint/tests/test_accepted.py reads the same line, but does not run for a change of the studio alone


def test_companies_made_ahead_let_the_approvals_of_the_room_go_first(jobs, built, monkeypatch):
    b, ahead = jobs
    monkeypatch.setattr(online_practice, "YIELDS", 5)
    with b.app._approvals.mine():  # somebody else's approval is being worked out
        making = start(ahead)
        until(lambda: b.app._making._work)
        time.sleep(0.2)
        assert built == [] and not b.app._line.turn.locked()
        assert b.say("hello")
    all_done(making)
    assert len(built) == 1


def test_a_judge_whose_page_stopped_asking_is_told_to_try_again(jobs):
    """While a page asks again by itself it shows a line of its own. The service's sentence is read when the page has stopped."""
    b, ahead = jobs
    b.app._making._takes = 60.0
    with b.app._making.mine(sid(b)):
        said = b.call("GET", PATH)
    assert refused(said, 429, "busy") and said.json["error"]["making"] is True
    message = said.json["error"]["message"]
    assert "still being prepared" in message["en"] and "شركتك التجريبية" in message["ar"]
    assert "try again" in message["en"] and "حاول مرة أخرى" in message["ar"]
    assert "by itself" not in message["en"] and "وحدها" not in message["ar"]


def test_what_was_waited_for_approvals_is_not_taken_for_the_time_a_company_needs():
    now, asked = [100.0], []
    line = online_practice.Ahead(clock=lambda: now[0])
    line._takes = 3.0

    def quiet(seconds):
        asked.append(seconds)
        now[0] += 7
    with line.mine("a", quiet):
        now[0] += 1
    assert asked == [online_practice.YIELDS] and line._takes == 2.0  # half of what it was, half of the one second


def test_companies_made_ahead_do_not_wait_for_approvals_without_end(jobs, built, monkeypatch):
    b, ahead = jobs
    monkeypatch.setattr(online_practice, "YIELDS", 0.3)
    with b.app._approvals.mine():
        making = start(ahead)
        until(lambda: built)  # ten seconds at most
        all_done(making)
        assert len(built) == 1


def test_a_visit_that_came_before_the_company_was_stored_makes_no_second_one(jobs, built, monkeypatch):
    b, ahead = jobs
    ahead()
    monkeypatch.setattr(b.app, "_kept", lambda space: None)  # it looked, and found nothing yet
    assert b.call("GET", PATH).status == 200 and len(built) == 1


def test_a_company_that_could_not_be_made_ahead_is_made_by_the_visit_that_waited(jobs, monkeypatch, capfd):
    b, ahead = jobs
    go, inside, real = threading.Event(), threading.Event(), online_practice.make

    def fails_first(*a):
        if not inside.is_set():
            inside.set()
            assert go.wait(20)
            raise ZeroDivisionError
        return real(*a)
    monkeypatch.setattr(online_practice, "make", fails_first)
    making = start(ahead)
    assert inside.wait(10)
    threads, got = ask_together([b])
    until(lambda: b.app._making._here)
    go.set()
    all_done([*making, *threads])
    assert got[0].status == 200 and '"practice_ahead_failed"' in capfd.readouterr().err


def test_nobody_waits_in_a_place_for_long(jobs, monkeypatch):
    monkeypatch.setattr(online, "SOON", 0.1)
    b, ahead = jobs
    slow, b.app._making._takes = Slow(monkeypatch), 0.05
    making = start(ahead)
    assert slow.inside.acquire(timeout=10)
    assert refused(b.call("GET", PATH), 429, "busy")
    slow.go.set()
    all_done(making)


def test_the_line_of_companies_made_ahead_tells_the_time_and_forgets():
    now = [100.0]
    line = online_practice.Ahead(clock=lambda: now[0])
    line._takes = 3.0
    assert line.ready("a", 5) == 0  # nothing is made for this space
    with line.mine("a"):
        entered, go = [], threading.Event()

        def job(sid):
            with line.mine(sid):
                entered.append(sid)
                assert go.wait(10)
        others = []
        for n, s in enumerate("bcd", 1):
            others += start(lambda s=s: job(s))
            until(lambda n=n: len(line._waits) == n)
        assert [line.ready(s, 0) for s in "bcd"] == [6.0, 9.0, 12.0] and line.ready("e", 0) == 0
        now[0] += 2
        assert line.ready("a", 0) == 1.0 and line.ready("b", 0) == 4.0
        now[0] += 5  # longer than usual: never "ready" before it is
        assert line.ready("a", 0) == pytest.approx(0.1)
        now[0] -= 6
        for p in line._waits:
            p.asked = p.sid == "d"
        assert line.ready("d", 0) == 5.0 and line.ready("c", 0) == 5.0 and line.ready("d", 0) == 8.0  # both asked, "c" was approved first
    assert line._takes == 2.0  # half of what it was, half of the last one
    go.set()
    all_done(others)
    assert entered == ["c", "d", "b"]
    assert line._waits == [] and line._work is None and line._here == set() and line.ready("d", 5) == 0


class Late(threading.Condition):
    """Threads that are woken together go on in any order. Here "b" goes on last, not before `go`, and does `then` first."""

    def __init__(self, then):
        super().__init__()
        self.go, self.then, self.asleep = threading.Event(), then, {s: threading.Semaphore(0) for s in "bc"}

    def wait(self, timeout=None):
        me = threading.current_thread().name
        self.asleep[me].release()  # it still has the lock: who takes the lock next finds this thread asleep
        woken = super().wait(timeout)
        if me == "b":
            self.release()
            assert self.go.wait(10)
            self.acquire()
            self.then()
        return woken


def after_a(then=lambda: None):
    """(the line, its condition, the companies made, the threads): "b" and "c" waited for "a", which has ended. "c" has looked already, was
    not the first and sleeps again; "b" has not looked yet."""
    line, made = online_practice.Ahead(), []
    line._moved = Late(then)

    def job(sid):
        threading.current_thread().name = sid
        try:
            with line.mine(sid):
                made.append(sid)
        except MemoryError:
            pass
    with line.mine("a"):
        others = []
        for s in "bc":
            others += start(lambda s=s: job(s))
            assert line._moved.asleep[s].acquire(timeout=10)
    assert line._moved.asleep["c"].acquire(timeout=10)
    return line, line._moved, made, others


def test_who_asks_just_after_a_company_was_made_is_woken_to_make_theirs():
    line, moved, made, others = after_a()
    assert line.ready("c", 0) > 0  # from now on "c" comes before "b"
    moved.go.set()
    all_done(others)
    assert made == ["c", "b"] and line._waits == [] and line._work is None


def test_a_wait_that_fails_leaves_the_line_and_wakes_the_next():
    def fails():
        raise MemoryError
    line, moved, made, others = after_a(fails)
    moved.go.set()
    all_done(others)
    assert made == ["c"] and line._waits == [] and line._work is None


def test_a_wait_that_fails_takes_out_its_own_entry_and_not_the_one_of_another_job_for_the_same_space():
    line, made = online_practice.Ahead(), []

    class Fails(threading.Condition):
        def wait(self, timeout=None):
            if threading.current_thread() is failing:
                raise MemoryError
            return super().wait(timeout)
    line._moved = Fails()

    def job(name):
        with line.mine("b"):
            made.append(name)

    def fails():
        with pytest.raises(MemoryError):
            job("the one that fails")
    failing = threading.Thread(target=fails, daemon=True)
    with line.mine("a"):
        first = start(lambda: job("the first"))
        until(lambda: len(line._waits) == 1)
        entry = line._waits[0]
        failing.start()
        all_done([failing])
        assert len(line._waits) == 1 and line._waits[0] is entry
    all_done(first)
    assert made == ["the first"] and line._waits == [] and line._work is None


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


def pages_fixture_text() -> str:
    """To write web/app/src/records/company.fixture.json again: one line for each part."""
    bp = PLANS["ae, registered"]
    made = json.loads(online_practice.make(bp, digest_of(bp))[0])
    return "{\n" + ",\n".join(f"{json.dumps(part)}: {json.dumps(made[part], ensure_ascii=False, separators=(',', ':'))}" for part in online_practice.PARTS) + "\n}\n"


def shape(value):
    if isinstance(value, dict):
        return {key: shape(of) for key, of in value.items()}
    return sorted({json.dumps(shape(of), sort_keys=True) for of in value}) if isinstance(value, list) else type(value).__name__


def test_the_company_the_browser_pass_shows_has_the_shape_of_real_output():
    """QA-014: web/scripts/a11y-browser/demo-answers.mjs serves it to the demo's pages. Only the shape is compared: another
    wording or figure of the sample plan needs no new file."""
    kept = json.loads((online.P.REPO / "web/app/src/records/company.fixture.json").read_text(encoding="utf-8"))
    assert shape(kept) == shape(json.loads(pages_fixture_text()))
    assert shape({"rows": [{"id": "A", "total": "1"}]}) != shape({"rows": [{"id": "A"}]})
