"""WEB-062, ADR-0141 item 8: how much of the online judge demo one visitor may take, and the findings of the security review
of 24 December 2026. In-process over WSGI; the AI and its library are fakes, no test calls a provider."""
from __future__ import annotations

import json
import logging
import socket
import sys
import threading
import time
from types import ModuleType, SimpleNamespace as NS

import pytest

from services.gateway.router import TransportFailure
from services.studio import online, online_practice, pace
from services.studio.online_store import Limits, Store
from services.studio.server import StudioConfigError
from test_online import END, HOST_KEY, ORIGIN, PASS, STORY, Browser, Provider, make, static  # noqa: F401  (make and static are fixtures)

READS = ("/v1/discovery/draft", "/v1/discovery/review", "/v1/demo/next", "/v1/demo/practice", "/v1/demo/records", "/v1/demo/figures",
         "/v1/demo/conversation", "/v1/demo/phone")
POSTS = ("/v1/discovery/try", "/v1/discovery/decision", "/v1/demo/practice/release", "/v1/agent/stream", "/v1/demo/restart", "/v1/demo/sign-out")


def busy(r):
    return r.status == 429 and r.json["error"]["code"] == "busy" and int(r.headers["Retry-After"]) > 0 and set(r.json["error"]["message"]) == {"en", "ar"}


def still(app):
    """The app with a clock that stands still, so that no request is given back."""
    app.now = 0.0
    app.pace = pace.Pace(lambda: app.now)
    return app


def held_open(app, monkeypatch, name="_draft"):
    """Every call of one route stays inside until `go` is set; `inside` counts them."""
    go, inside = threading.Event(), threading.Semaphore(0)

    def slow(env):
        inside.release()
        assert go.wait(20)
        return app._json(200, {})
    monkeypatch.setattr(app, name, slow)
    return go, inside


def at_once(*calls):
    """The answers of all calls, sent at the same moment."""
    out, line = [None] * len(calls), threading.Barrier(len(calls))

    def run(i):
        line.wait(10)
        out[i] = calls[i]()
    threads = [threading.Thread(target=run, args=(i,)) for i in range(len(calls))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    return out


# ------------------------------------------------------------------ one visitor, one address, everybody
def test_one_space_has_sixty_requests_at_once_and_two_a_second_after_that(make):
    app = still(make())
    a, b = Browser(app).sign_in(), Browser(app).sign_in()  # at one address
    assert [a.call("GET", "/v1/demo/next").status for _ in range(60)] == [200] * 60
    assert busy(a.call("GET", "/v1/demo/next"))
    for path in READS:  # one count for all of them
        assert busy(a.call("GET", path)), path
    for path in POSTS[:-1]:  # signing out always works (test_online_answers.py)
        assert busy(a.call("POST", path, {})), path
    assert a.call("GET", "/v1/demo/session").json == {"signedIn": True} and a.call("GET", "/chat/").status == 200
    assert b.call("GET", "/v1/demo/next").status == 200  # the judge beside them
    app.now += 1
    assert [a.call("GET", "/v1/demo/next").status for _ in range(3)] == [200, 200, 429]


def test_what_one_space_is_refused_is_not_taken_from_its_address(make):
    app = still(make())
    a, b = Browser(app).sign_in(), Browser(app).sign_in()
    for _ in range(pace.ADDRESS_RATE[0] + 50):
        a.call("GET", "/v1/demo/next")
    assert [b.call("GET", "/v1/demo/next").status for _ in range(60)] == [200] * 60


def test_one_address_has_a_wide_limit_and_another_one_is_not_touched(make, monkeypatch):
    monkeypatch.setattr(pace, "ADDRESS_RATE", (100, 10.0))
    app = still(make())
    judges = [Browser(app).sign_in() for _ in range(3)]
    got = [j.call("GET", "/v1/demo/next").status for j in judges for _ in range(40)]
    assert got == [200] * 100 + [429] * 20
    assert Browser(app, "203.0.113.10").sign_in().call("GET", "/v1/demo/next").status == 200


def test_one_space_has_three_requests_inside(make, monkeypatch):
    monkeypatch.setattr(pace, "PATIENCE", 0.05)
    app = make()
    a, b = Browser(app).sign_in(), Browser(app).sign_in()
    go, inside = held_open(app, monkeypatch)
    threads = [threading.Thread(target=a.call, args=("GET", "/v1/discovery/draft")) for _ in range(3)]
    for t in threads:
        t.start()
        assert inside.acquire(timeout=10)
    assert busy(a.call("GET", "/v1/demo/next"))
    assert b.call("GET", "/v1/demo/next").status == 200
    go.set()
    for t in threads:
        t.join(10)
    assert a.call("GET", "/v1/demo/next").status == 200  # the places are given back


def test_one_address_has_six_inside_and_the_whole_service_twelve(make, monkeypatch):
    assert pace.ADDRESS_AT_ONCE > 1 + online_practice.WAITING  # practice companies being made never take every place of a room
    monkeypatch.setattr(pace, "PATIENCE", 0.05)
    app = make()
    here, there = [[Browser(app, ip).sign_in() for _ in range(9)] for ip in ("203.0.113.9", "203.0.113.10")]
    go, inside = held_open(app, monkeypatch)
    threads = []

    def enter(b):
        threads.append(threading.Thread(target=b.call, args=("GET", "/v1/discovery/draft")))
        threads[-1].start()
        assert inside.acquire(timeout=10)
    for b in here[:6]:
        enter(b)
    assert busy(here[8].call("GET", "/v1/demo/next"))
    for b in there[:6]:
        enter(b)
    assert busy(Browser(app, "203.0.113.12").sign_in().call("GET", "/v1/demo/next"))
    # what everybody needs is never behind these limits
    fresh = Browser(app, "203.0.113.11")
    assert fresh.call("GET", "/healthz").status == fresh.call("GET", "/demo/").status == fresh.sign_in().call("GET", "/v1/demo/session").status == 200
    go.set()
    for t in threads:
        t.join(10)
    assert here[8].call("GET", "/v1/demo/next").status == 200 and not app.pace._inside and not app.pace._waiting


def test_a_failed_request_gives_its_place_back(make, monkeypatch):
    app = make()
    a = Browser(app).sign_in()
    monkeypatch.setattr(app, "_draft", lambda env: 1 / 0)
    assert [a.call("GET", "/v1/discovery/draft").status for _ in range(5)] == [500] * 5 and not app.pace._inside


def test_there_are_places_enough_for_ten_judges_in_one_room(make, monkeypatch):
    """Places only: six are answered and four wait. Whether the wait stays within PATIENCE depends on the machine. That is measured elsewhere: the
    load test runs on the host itself, and a page that is refused asks again by itself (web/app/src/demo/patient.ts)."""
    monkeypatch.setattr(pace, "PATIENCE", 60.0)
    app = make(Provider())
    judges = [Browser(app).sign_in() for _ in range(10)]
    for j in judges:
        j.to_plan()
    for path in ("/v1/discovery/review", "/v1/discovery/draft", "/v1/demo/next"):  # everybody opens the same page at the same moment
        got = at_once(*(lambda j=j: j.call("GET", path) for j in judges))
        assert [r.status for r in got] == [200] * 10, path


class Held(threading.Event):
    """The scripted AI answers when the test says so, however slow this machine is."""

    def wait(self, timeout=None):
        return super().wait(120)


def test_many_judges_wait_for_the_ai_and_every_page_still_opens(make):
    """A message takes seconds and costs little here, so it takes none of the places that the pages share."""
    ai, most = Provider(), pace.MESSAGES_AT_ONCE
    app = make(ai, Limits(source_micro_usd=9_000_000, day_micro_usd=9_000_000))  # money enough for all these calls at once
    judges = [Browser(app).sign_in() for _ in range(most)]
    ai.gate, out = Held(), []
    threads = [threading.Thread(target=lambda j=j: out.append(j.send("hello there, this is a longer story of our small company in Dubai today").status))
               for j in judges]
    for t in threads:
        t.start()
    end = time.monotonic() + 60
    while len(ai.calls) < most and time.monotonic() < end:
        time.sleep(0.01)
    assert app.pace._inside["messages"] == most > 16 and not app.pace._inside["all"]
    other = Browser(app).sign_in()
    assert other.call("GET", "/v1/demo/next").status == other.call("GET", "/v1/discovery/draft").status == 200
    assert busy(other.send("hello")) and busy(judges[0].send("and one more thing"))
    ai.gate.set()
    for t in threads:
        t.join(60)
    assert out == [200] * most and not app.pace._inside


def test_a_page_opened_while_the_ai_thinks_keeps_no_place(make):
    """The message has the answers for itself until the AI is done. Pages of the same judge do not queue behind it."""
    ai = Provider()
    b = Browser(make(ai)).sign_in()
    ai.gate, out = Held(), []
    t = threading.Thread(target=lambda: out.append(b.send("hello there, this is a longer story of our small company in Dubai today").status))
    t.start()
    assert ai.inside.wait(60)
    began = time.monotonic()
    for path in ("/v1/demo/next", "/v1/discovery/draft", "/v1/discovery/review", "/v1/demo/practice", "/v1/demo/records", "/v1/demo/figures"):
        assert busy(b.call("GET", path)), path
    assert b.call("GET", "/v1/demo/conversation").status == 200  # what was said so far needs no wait
    assert time.monotonic() - began < 30 and not b.app.pace._inside["all"]
    ai.gate.set()
    t.join(60)
    assert out == [200] and b.call("GET", "/v1/discovery/draft").status == b.call("GET", "/v1/demo/next").status == 200


def test_pages_that_wait_when_the_ai_is_asked_leave_the_line():
    lock, said = online._Answers(), []

    def page():
        try:
            with lock:
                said.append("read")
        except online.Refused as exc:
            said.append(exc.code)
    with lock:
        t = threading.Thread(target=page)
        t.start()
        time.sleep(0.3)
        assert said == []  # a short piece of work is waited for
        assert lock.during(lambda: t.join(30) or list(said))() == ["busy"]
    page()
    assert said == ["busy", "read"]


def test_one_space_waits_for_the_ai_with_one_message():
    p = pace.Pace()
    with p.one("a", "x", long=True):
        with pytest.raises(pace.Busy), p.one("a", "x", long=True):
            pass
        with p.one("b", "x", long=True), p.one("a", "x"):
            pass


def test_the_memory_of_visitors_has_an_end(monkeypatch):
    monkeypatch.setattr(pace, "KNOWN", 10)
    p = pace.Pace(lambda: 0.0)
    for i in range(100):
        with p.one(str(i), str(i)):
            pass
    assert len(p._left) == 10


# ------------------------------------------------------------------ the plan is made once
def test_the_plan_of_the_same_answers_is_made_once_and_cannot_be_changed_by_a_reader(make, monkeypatch):
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    made, build = [], online.DiscoveryRuntime._build
    monkeypatch.setattr(online.DiscoveryRuntime, "_build", lambda self, s: made.append(1) or build(self, s))
    first = b.call("GET", "/v1/discovery/draft").json
    made.clear()
    assert all(b.call("GET", path).status == 200 for path in ("/v1/discovery/draft", "/v1/discovery/review", "/v1/demo/next")) and made == []
    space = b.app.spaces.get(b.app.store.space_of(b.cookie.split("=")[1]))
    space.draft(space.principal)["blueprint"]["company"]["legalName"]["en"] = "Somebody else"
    assert b.call("GET", "/v1/discovery/draft").json == first
    # the kept plan is the plan, to the digest an approval is bound to
    session = next(iter(space._sessions.values()))[0]
    assert online.content_digest(space._build(session)[0]) == online.content_digest(build(space, session)[0])


def test_a_changed_answer_or_start_again_makes_another_plan(make):
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    assert b.approve().status == 200
    b.answers()["q_company_name"]["values"]["name_en"] = "Another Company"
    draft = b.call("GET", "/v1/discovery/draft").json
    assert draft["blueprint"]["company"]["legalName"]["en"] == "Another Company" and "buildState" not in draft
    assert b.call("POST", "/v1/demo/restart", {}).status == 200
    assert b.call("GET", "/v1/discovery/draft").json == {"status": "incomplete"}


def test_a_space_holds_three_sealed_plans_and_still_knows_every_decision(make):
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    assert b.approve(decision="reject").status == 200
    name = b.answers()["q_company_name"]["values"]
    first = name["name_en"]
    for i in range(5):
        name["name_en"] = f"Company {i}"
        assert b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "awaiting"
    space = b.app.spaces.get(b.app.store.space_of(b.cookie.split("=")[1]))
    assert len(space._worlds) == online.MAX_WORLDS
    name["name_en"] = first
    view = b.call("GET", "/v1/discovery/review").json["view"]
    assert view["state"]["value"] == "rejected" and view["canDecide"] is False
    assert b.call("GET", "/v1/demo/practice").json["error"]["code"] == "not_approved"


# ------------------------------------------------------------------ the start
@pytest.mark.parametrize("secret,passcode", [("k" * 40, PASS), ("ab" * 20, PASS), (HOST_KEY, HOST_KEY)])
def test_a_secret_that_is_easy_to_guess_or_the_passcode_itself_stops_the_host(static, secret, passcode):
    with pytest.raises(StudioConfigError, match="DEMO_SECRET"):
        online.App(origin=ORIGIN, passcode=passcode, secret=secret, end_day=END, store=Store(":memory:"), static=static)


@pytest.mark.parametrize("passcode", ["seshnademo2026seshna", "abcdefghabcdefghabcd", "k7Rq-9876543210-mXw2Lp", "aabbccddaabbccddeeff", "xq7ZmPsesamexq7ZmPsesame",
                                      "k7Rqmmmmmm2vXw9LpTz4hB", "2914729417927141294712"[:20] + "49"])
def test_a_passcode_with_little_variety_stops_the_host(static, passcode):
    """L5: a piece that comes twice, a run such as abcde or 54321, or few different characters."""
    assert len(passcode) >= online.MIN_PASSCODE
    with pytest.raises(StudioConfigError, match="DEMO_PASSCODE is too easy"):
        online.App(origin=ORIGIN, passcode=passcode, secret=HOST_KEY, end_day=END, store=Store(":memory:"), static=static)


@pytest.mark.parametrize("passcode", [PASS, "9f3b1c07de5a48f6b2c94e7d10a86f35", "0c4e8a2b7d61f95380be17ca46d2f39b", "Tz4hB-k7Rqm2vXw9Lp"[:20] + "J8"])
def test_a_random_passcode_is_taken(static, passcode):
    assert online.App(origin=ORIGIN, passcode=passcode, secret=HOST_KEY, end_day=END, store=Store(":memory:"), static=static)


@pytest.fixture()
def host(monkeypatch, tmp_path, static):
    """`create_app` with the settings of a public host and a made-up AI library whose answer to the key check is `sdk.says`."""
    sdk = ModuleType("anthropic")
    for name in ("AuthenticationError", "PermissionDeniedError", "NotFoundError", "RateLimitError", "APIConnectionError", "InternalServerError", "APIStatusError"):
        setattr(sdk, name, type(name, (Exception,), {}))
    sdk.says, sdk.asked, sdk.made = None, [], []

    def retrieve(model, timeout):
        sdk.asked.append(model)
        if sdk.says:
            raise sdk.says("key sk-made-up is wrong")
    sdk.Anthropic = lambda **kw: sdk.made.append(kw) or NS(models=NS(retrieve=retrieve))
    monkeypatch.setitem(sys.modules, "anthropic", sdk)
    monkeypatch.setattr(logging.root, "handlers", [*logging.root.handlers])  # what `create_app` sets there ends with the test
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    for k, v in {"DEMO_ORIGIN": ORIGIN, "DEMO_PASSCODE": PASS, "DEMO_SECRET": HOST_KEY, "DEMO_DB": str(tmp_path / "h.sqlite"),
                 "DEMO_STATIC": str(static), "DEMO_END_DAY": END, "DEMO_IP_HEADER": "X-Client", "ANTHROPIC_API_KEY": "made-up"}.items():
        monkeypatch.setenv(k, v)
    return sdk


def events(capsys):
    return [json.loads(line) for line in capsys.readouterr().err.splitlines()]


@pytest.mark.parametrize("error", ["AuthenticationError", "PermissionDeniedError", "NotFoundError"])
def test_a_key_or_model_the_provider_refuses_stops_the_start_without_its_words(host, error):
    host.says = getattr(host, error)
    with pytest.raises(StudioConfigError) as stop:
        online.create_app()
    assert error in str(stop.value) and "sk-" not in str(stop.value) and host.asked == [online.DemoAI.model_id]


@pytest.mark.parametrize("error", ["APIConnectionError", "InternalServerError", "RateLimitError"])
def test_an_outage_of_the_provider_does_not_take_the_demo_down(host, capsys, error):
    host.says = getattr(host, error)
    assert online.create_app()
    said = events(capsys)
    assert {"event": "ai_unchecked", "type": error}.items() <= said[0].items() and [x["event"] for x in said[1:]] == ["rehearsed", "started"] and said[2]["ai"] is True
    assert "sk-" not in json.dumps(said)


def test_the_start_says_how_many_spaces_the_database_holds(host, capsys):
    app = online.create_app()
    assert events(capsys)[-1]["spaces"] == 0 and app._later is online.in_background
    for _ in range(2):
        app.store.open_space("s")
    app.store.close()
    online.create_app()
    assert events(capsys)[-1]["spaces"] == 2


def test_an_error_in_a_shared_part_leaves_its_type_and_place_in_the_log_and_no_word_of_the_judge(host, monkeypatch, capsys):
    """L1: the product's own log holds the whole traceback, and the message of an error can hold what the judge typed."""
    monkeypatch.setattr(logging.root, "handlers", [])  # as on the host: no handler of the test program
    app, words = online.create_app(), "Mr. Karim Haddad owes us 75,000"

    def broken(*_):
        raise KeyError(words)
    monkeypatch.setattr(online.Space, "run", broken)
    b = Browser(app)
    assert b.call("POST", "/v1/demo/sign-in", {"passcode": PASS}, HTTP_X_CLIENT="203.0.113.9").status == 200
    r = b.send(words, HTTP_X_CLIENT="203.0.113.9")
    logging.getLogger("another.part").warning("said %s", words)
    err = capsys.readouterr().err
    assert b"Karim" not in r.raw and "Karim" not in err and "Traceback" not in err
    said = [json.loads(line) for line in err.splitlines()]
    fault = next(x for x in said if x["event"] == "internal")
    assert (fault["type"], fault["part"]) == ("KeyError", "agui") and fault["at"].startswith("test_online_limits.py:")
    assert said[-1]["event"] == "internal" and said[-1]["part"] == "another.part" and said[-1]["type"] == "WARNING"


# ------------------------------------------------------------------ the end day
LAST = {"en": "This demo has ended. Write to hello@seshna.com.", "ar": "انتهى هذا العرض التجريبي. راسلنا على hello@seshna.com."}


def ending(app, moment):
    """`app` with a clock that the test moves, `moment` seconds before the end of the demo."""
    now = [online.end_of("2100-01-01") - moment]
    app._ends, app._clock = online.end_of("2100-01-01"), lambda: now[0]
    return now


def test_from_the_end_day_on_nobody_signs_in_the_ai_is_not_called_and_the_answer_says_why(make):
    ai = Provider()
    app = make(ai)
    b, late = Browser(app).sign_in(), Browser(app, ip="203.0.113.10")
    now = ending(app, 1)
    b.say(STORY)
    assert len(ai.calls) == 1 and b.call("GET", "/v1/demo/session").json == {"signedIn": True}
    now[0] += 1  # midnight UTC
    r = late.call("POST", "/v1/demo/sign-in", {"passcode": PASS})
    assert r.status == 401 and r.json == {"error": {"code": "ended", "message": LAST}} and "Set-Cookie" not in r.headers
    assert app.store.count() == 1
    for method, path, body in [("GET", "/v1/demo/session", None), ("GET", "/v1/demo/conversation", None), ("GET", "/v1/demo/records", None),
                               ("GET", "/v1/discovery/draft", None), *((("POST", p, {})) for p in POSTS if not p.endswith("sign-out"))]:
        r = b.call(method, path, body)
        assert (r.status, r.json["error"]["code"]) == (401, "ended"), path
    assert b.send(STORY).status == 401 and len(ai.calls) == 1
    assert b.call("GET", "/demo/").status == 200 and b.call("GET", "/healthz").status == 200  # the page that says it, and the host's check


@pytest.mark.parametrize("zone", ["Asia/Dubai", "UTC", "America/New_York"])
def test_the_end_day_begins_at_midnight_utc_wherever_the_server_stands(monkeypatch, zone):
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    try:
        assert online.end_of("2100-01-01") == 4_102_444_800
    finally:
        monkeypatch.undo()
        time.tzset()


def test_after_the_end_a_judge_can_still_delete_what_they_wrote_and_the_rest_goes_after_30_days(make):
    app = make(Provider())
    a, b = Browser(app).sign_in(), Browser(app).sign_in()
    a.say(STORY), b.say(STORY)
    ending(app, 0)
    held = "SELECT count(*) FROM spaces WHERE answers IS NOT NULL"
    assert a.call("POST", "/v1/demo/sign-out", {}).status == 200 and app.store._db.execute(held).fetchone() == (1,)
    later = app.store._now() + app.store.limits.keep_days * 86_400 + 1
    app.store._clock, app._purged = lambda: later, 0
    assert b.call("GET", "/healthz").status == 200 and app.store._db.execute(held).fetchone() == (0,)


def test_after_the_end_the_counts_per_address_go_too_although_nobody_signs_in(make):
    """The notice promises it. Nobody can open a space then, so what calls `purge` is any other request, at most once an hour: the
    host's health check, which goes on until the host is deleted."""
    app = make(Provider())
    Browser(app).sign_in()
    ending(app, 0)
    counted = lambda: [day for day, in app.store._db.execute("SELECT day FROM sources")]  # noqa: E731
    today = app.store._now() // 86_400
    app._purged = 0
    assert Browser(app).call("GET", "/healthz").status == 200 and counted() == [today]  # today's count still limits the address
    app.store._clock, app._purged = lambda: (today + 1) * 86_400, 0
    assert Browser(app).call("POST", "/v1/demo/sign-in", {"passcode": PASS}).status == 401
    assert Browser(app).call("GET", "/healthz").status == 200 and counted() == []


@pytest.mark.parametrize("day", ["", " ", "soon", "2100-1-1", "2100-02-30", "01-01-2100", "21000101", "2100-W01-1", "2100-01-01T00:00", "2100-01-01\n",
                                 "٢١٠٠-٠١-٠١", "4102444800"])
def test_without_a_real_end_day_the_service_does_not_start(host, monkeypatch, day):
    monkeypatch.setenv("DEMO_END_DAY", day)
    with pytest.raises(StudioConfigError, match="DEMO_END_DAY"):
        online.create_app()
    monkeypatch.delenv("DEMO_END_DAY")
    with pytest.raises(StudioConfigError, match="DEMO_END_DAY"):
        online.create_app()
    assert host.asked == []


def test_a_restart_after_the_end_still_says_so_without_asking_the_provider(host, monkeypatch, capsys):
    """By then the key may be deleted, and a service that does not start cannot tell a judge why."""
    host.says = host.AuthenticationError
    monkeypatch.setenv("DEMO_END_DAY", "2001-01-01")
    b = Browser(online.create_app())
    r = b.call("POST", "/v1/demo/sign-in", {"passcode": PASS}, HTTP_X_CLIENT="203.0.113.9")
    assert r.json["error"] == {"code": "ended", "message": LAST} and host.asked == []
    said = events(capsys)[0]
    assert said["event"] == "started" and said["ai"] is False and said["end_day"] == "2001-01-01"


LONG = "We are a trading company in Dubai with two branches and thirty people in the team"


@pytest.mark.parametrize("fault,charged,told", [
    (online.ProviderNotReached("refused"), False, ["provider"]), (online.ProviderNotReached("rate limited"), False, ["provider_busy"]),
    (ValueError("a request it did not take"), True, ["provider"]), (TransportFailure("provider unavailable"), True, [])],
    ids=["refused", "rate limited", "anything else", "outage"])
def test_what_the_provider_refused_unread_costs_nothing_and_a_founder_hears_of_it(make, monkeypatch, capsys, fault, charged, told):
    ai, heard = Provider(), []
    ai.fail = fault
    app = make(ai)
    monkeypatch.setattr(app.notify, "limit", heard.append)
    b = Browser(app).sign_in()
    b.say(LONG)
    assert ai.calls and (app.store.spent() > 0) == charged and heard == told
    assert app.store._db.execute("SELECT COUNT(*) FROM spend WHERE settled = 0").fetchone() == (0,)  # nobody waits for money that is gone
    assert set(told) <= set(json.loads((online.Path(online.__file__).parent / "online_labels.json").read_text(encoding="utf-8"))["alert"])
    assert "did not take" not in capsys.readouterr().err


def test_twenty_refusals_in_a_row_leave_the_days_money_to_the_judges(make):
    ai = Provider()
    ai.fail = online.ProviderNotReached("refused")
    app = make(ai)
    for i in range(20):
        Browser(app, f"203.0.113.{i + 1}").sign_in().say(LONG)
    assert len(ai.calls) == 20 and app.store.spent() == 0


def test_a_message_and_a_question_are_charged_to_the_address_they_came_from_today(make):
    app = make(Provider())
    b = Browser(app).sign_in()
    b.to_plan()
    assert b.approve().status == 200
    b.ip = "203.0.113.77"  # the same judge, now on a phone
    b.call("POST", "/v1/demo/ask", {"text": "zorp glim fandango", "lang": "en"})
    rows = [x for x, in app.store._db.execute("SELECT source FROM spend ORDER BY id")]
    digest = lambda ip: app._keyed("source", str(app.store._now() // 86_400), ip)  # noqa: E731
    assert len(rows) >= 2 and set(rows[:-1]) == {digest("203.0.113.9")} and rows[-1] == digest("203.0.113.77")
    assert "203.0.113" not in json.dumps(app.store._db.execute("SELECT * FROM spend").fetchall())


# ------------------------------------------------------------------ a room full of judges sends at one moment
class Room:
    """A provider that keeps every message until `open` is set, so that a slow machine changes nothing in who waits for whom."""
    def __init__(self):
        self.ai, self.app, self.most, self.inside, self.open = Provider(), None, 0, 0, threading.Event()
        self._lock = threading.Lock()

    def __call__(self, *request):
        with self._lock:
            self.inside += 1
            self.most = max(self.most, self.app.store.spent())
        assert self.open.wait(120)
        return self.ai(*request)

    def waiting(self) -> int:
        return sum(w.waits for w in self.app.spaces._line._line)


def together(judges, settled, room):
    """All send at the same moment, and nobody is let go before `settled(answered)` holds. The answers, and how many came before that."""
    said, begin = [None] * len(judges), threading.Barrier(len(judges))

    def go(i):
        begin.wait(60)
        said[i] = judges[i].send(STORY)
    threads = [threading.Thread(target=go, args=(i,)) for i in range(len(judges))]
    for t in threads:
        t.start()
    until, answered = time.monotonic() + 60, 0
    while not settled(answered) and time.monotonic() < until:
        time.sleep(0.01)
        answered = sum(r is not None for r in said)
    early = [room.inside, room.waiting(), answered]
    room.open.set()
    for t in threads:
        t.join(60)
    return said, early


def one_by_one(r) -> bool:
    return "one question at a time" in "".join(json.loads(x[6:]).get("delta", "") for x in r.raw.decode().splitlines() if x.startswith("data: "))


@pytest.fixture()
def room(make, monkeypatch):
    monkeypatch.setattr(pace, "LINE_SECONDS", 600.0)  # the end of the wait has a test of its own
    found = Room()
    found.app = make(found)
    yield found
    found.open.set()


def test_ten_judges_behind_one_address_who_send_at_the_same_moment_are_all_read(room):
    app = room.app
    said, early = together([Browser(app).sign_in() for _ in range(10)], lambda answered: room.inside + room.waiting() + answered == 10, room)
    assert early == [6, 4, 0]  # six at once, four in the line, and nobody was turned away
    assert [r.status for r in said] == [200] * 10 and not any(map(one_by_one, said)) and room.inside == 10
    assert room.most <= app.store.limits.source_micro_usd  # the share of the address holds at every moment
    assert not app.pace._inside and not app.spaces._line._line


def test_who_waits_is_bounded_and_the_rest_hear_at_once(room, monkeypatch):
    monkeypatch.setattr(pace, "LINE_ADDRESS", 2)
    said, early = together([Browser(room.app).sign_in() for _ in range(10)], lambda answered: room.inside + room.waiting() + answered == 10, room)
    assert early == [6, 2, 2]  # the two who are over the bound had their answer while all the others still waited
    assert room.inside == 8 and sum(map(one_by_one, said)) == 2 and [r.status for r in said] == [200] * 10


@pytest.mark.parametrize("addresses,bound", [(1, "LINE_ADDRESS"), (4, "LINE_ALL")])
def test_the_bound_of_the_line_holds_when_all_come_at_the_same_moment(addresses, bound):
    """The first one is held inside the look at the money until everybody else stands at the door."""
    line, most, crowd = pace.Line(), getattr(pace, bound), 24
    first, go, counts, refused = threading.Event(), threading.Event(), [], []

    def attempt(_turn):
        counts.append(sum(w.waits for w in line._line))
        first.set()
        assert go.wait(60)
        raise online.SpendRefused("source", soon=True)
    left = []

    def come(i):
        try:
            line.hold(f"address {i % addresses}", attempt, lambda: bool(left))
        except online.SpendRefused:
            refused.append(i)
        except pace.Gone:
            pass
    threads = [threading.Thread(target=come, args=(i,)) for i in range(crowd)]
    for t in threads:
        t.start()
    assert first.wait(10)
    go.set()
    until = time.monotonic() + 60
    while len(refused) + sum(w.waits for w in line._line) < crowd and time.monotonic() < until:
        time.sleep(0.01)
    with line._moved:
        waiting = [w.address for w in line._line if w.waits]
        assert len(waiting) == most == crowd - len(refused) and max(counts) <= most
        assert max(map(waiting.count, waiting)) <= pace.LINE_ADDRESS
        left.append(True)
    line.moved()
    for t in threads:
        t.join(10)
    assert not line._line


def test_an_address_that_used_up_its_share_hears_so_at_once_and_a_founder_too(make, monkeypatch):
    ai, heard = Provider(), []
    app = make(ai)
    monkeypatch.setattr(app.notify, "limit", heard.append)
    a, b = Browser(app).sign_in(), Browser(app).sign_in()
    here = app._today(app._source({"REMOTE_ADDR": "203.0.113.9"}))
    for cost in (240_000, 240_000, 240_000, 200_000):  # on spaces of earlier days
        app.store.settle(app.store.hold(app.store.open_space("before")[0], cost, here), cost)
    app.store.hold(app.store.space_of(a.cookie.split("=")[1]), 10_000, here)  # and something is running
    began = time.monotonic()
    assert one_by_one(b.send(STORY)) and time.monotonic() - began < 5 and not ai.calls and heard == ["source"]


def test_after_the_longest_wait_the_interview_goes_on_one_question_at_a_time(make, monkeypatch):
    monkeypatch.setattr(pace, "LINE_SECONDS", 0.6)
    ai, heard = Provider(), []
    app = make(ai)
    monkeypatch.setattr(app.notify, "limit", heard.append)
    b = Browser(app).sign_in()
    for _ in range(4):
        app.store.hold(app.store.open_space("before")[0], 240_000, app._today("203.0.113.9"))
    began = time.monotonic()
    assert one_by_one(b.send(STORY)) and not ai.calls and heard == []  # a crowd is no used-up share
    assert time.monotonic() - began < 5


def test_a_judge_who_leaves_while_waiting_gives_the_place_free_and_can_send_again(make):
    ai = Provider()
    app = make(ai)
    b = Browser(app).sign_in()
    holds = [app.store.hold(app.store.open_space("before")[0], 240_000, app._today("203.0.113.9")) for _ in range(4)]
    before = app.store.spent()
    ours, theirs = socket.socketpair()
    said = []
    t = threading.Thread(target=lambda: said.append(b.send(STORY, **{"gunicorn.socket": ours})))
    t.start()
    until = time.monotonic() + 10
    while not any(w.waits for w in app.spaces._line._line) and time.monotonic() < until:
        time.sleep(0.02)
    assert app.spaces._line._line and app.pace._inside
    theirs.close()
    t.join(5)
    assert not t.is_alive() and said[0].status == 429 and not app.pace._inside and not app.spaces._line._line
    assert not ai.calls and app.store.spent() == before
    assert app.store.space_of(b.cookie.split("=")[1]) not in app.spaces._open  # made again from what was stored before the message
    for h in holds:
        app.store.settle(h, 0)
    assert "Al Noor" in b.say(STORY) and len(ai.calls) == 1  # as if the first one had never been sent
    ours.close()


def test_a_message_that_waits_is_thrown_away_with_start_again_and_the_new_interview_goes_on(make):
    ai = Provider()
    app = make(ai)
    b = Browser(app).sign_in()
    holds = [app.store.hold(app.store.open_space("before")[0], 240_000, app._today("203.0.113.9")) for _ in range(4)]
    said = []
    t = threading.Thread(target=lambda: said.append(b.send(STORY)))
    t.start()
    until = time.monotonic() + 10
    while not any(w.waits for w in app.spaces._line._line) and time.monotonic() < until:
        time.sleep(0.02)
    with app.spaces._line._moved:  # the message can't look around between the two
        assert b.call("POST", "/v1/demo/restart", {}).status == 200
        new = app.spaces.get(app.store.space_of(b.cookie.split("=")[1]))
        for h in holds:  # and at the same moment there is money for it
            app.store.settle(h, 0)
    t.join(5)
    assert not t.is_alive() and not ai.calls and app.store.spent() == 0 and not app.pace._inside
    assert b"Al Noor" not in said[0].raw and "Al Noor" not in json.dumps(b.call("GET", "/v1/demo/conversation").json)
    assert app.spaces.get(new.sid) is new and not new.closed  # what was made in its place stays
    assert "Al Noor" in b.say(STORY) and len(ai.calls) == 1


def test_a_judge_who_waits_can_still_sign_out(make):
    app = make(Provider())
    b = Browser(app).sign_in()
    for _ in range(4):
        app.store.hold(app.store.open_space("before")[0], 240_000, app._today("203.0.113.9"))
    said = []
    t = threading.Thread(target=lambda: said.append(b.send(STORY)))
    t.start()
    until = time.monotonic() + 10
    while not any(w.waits for w in app.spaces._line._line) and time.monotonic() < until:
        time.sleep(0.02)
    began = time.monotonic()
    assert busy(b.call("GET", "/v1/discovery/draft")) and time.monotonic() - began < 2  # a page of theirs keeps no place while it can't answer
    began = time.monotonic()
    assert b.call("POST", "/v1/demo/sign-out", {}).status == 200 and time.monotonic() - began < 2
    t.join(5)
    assert not t.is_alive() and said[0].status == 401


class Money:
    """`attempt` for the line: `free` calls may go, the others are told to wait."""
    def __init__(self, limit="source"):
        self.free, self.limit, self.went = 0, limit, []

    def __call__(self, name, turn):
        if not turn or not self.free:
            raise online.SpendRefused(self.limit if turn else "", soon=True)
        self.free -= 1
        self.went.append(name)
        return name


def stand(line, money, name, address):
    t = threading.Thread(target=lambda: line.hold(address, lambda turn: money(name, turn), lambda: False), daemon=True)
    n = len(line._line)
    t.start()
    until = time.monotonic() + 5
    while (len(line._line) == n or not line._line[-1].waits) and time.monotonic() < until:
        time.sleep(0.005)
    return t


def test_first_come_first_served_and_nobody_new_goes_ahead():
    line, money = pace.Line(), Money()
    waiting = [stand(line, money, n, "home") for n in ("first", "second", "third")]
    with line._moved:  # money comes back, and at this moment somebody new asks who will not wait
        money.free = 1
        with pytest.raises(online.SpendRefused):
            line.hold("home", lambda turn: money("new", turn))
        money.free = 1
    for n in range(1, 4):
        line.moved()
        waiting[n - 1].join(5)
        assert money.went == ["first", "second", "third"][:n]
        money.free = 1


@pytest.mark.parametrize("limit,passes", [("source", True), ("day", False), ("total", False)])
def test_a_crowd_at_one_address_holds_another_address_up_only_for_the_money_of_all(limit, passes):
    line, money = pace.Line(), Money(limit)
    waiting = stand(line, money, "home", "home")
    with line._moved:
        money.free = 1
        if passes:
            assert line.hold("office", lambda turn: money("office", turn)) == "office"
            money.free = 1
        else:
            with pytest.raises(online.SpendRefused):
                line.hold("office", lambda turn: money("office", turn))
    waiting.join(5)
    assert money.went[-1] == "home"


def test_the_line_is_bounded_for_one_address_and_for_all_of_them(monkeypatch):
    monkeypatch.setattr(pace, "LINE_ADDRESS", 2)
    monkeypatch.setattr(pace, "LINE_ALL", 3)
    line, money = pace.Line(), Money()
    waiting = [stand(line, money, n, "home") for n in (1, 2)]
    for address, wait in (("home", False), ("office", True), ("shop", False)):
        if wait:
            waiting.append(stand(line, money, address, address))
            continue
        began = time.monotonic()
        with pytest.raises(online.SpendRefused):
            line.hold(address, lambda turn: money(address, turn), lambda: False)
        assert time.monotonic() - began < 0.4
    money.free = 3
    line.moved()
    for t in waiting:
        t.join(5)
    assert not line._line


def test_even_two_addresses_with_all_who_wait_leave_places_for_the_others():
    six = Limits().source_micro_usd // 156_000
    assert six == 6 and 2 * six + pace.LINE_ALL < pace.MESSAGES_AT_ONCE and pace.LINE_ADDRESS < pace.LINE_ALL
    assert pace.MESSAGES_AT_ONCE + pace.ALL_AT_ONCE < 48


def test_a_question_does_not_wait_and_does_not_go_ahead_of_a_message(make):
    ai = Provider()
    app = make(ai)
    b = Browser(app).sign_in()
    b.to_plan()
    assert b.approve().status == 200
    calls = len(ai.calls)
    line, money = app.spaces._line, Money()
    waiting = stand(line, money, "message", app._today("203.0.113.9"))
    began = time.monotonic()
    r = b.call("POST", "/v1/demo/ask", {"text": "zorp glim fandango", "lang": "en"})
    assert r.status == 200 and len(ai.calls) == calls and time.monotonic() - began < 10
    money.free = 1
    line.moved()
    waiting.join(5)
    assert money.went == ["message"]


# ------------------------------------------------------------------ slow bodies
class Slow:
    """A body that arrives when `go` is set."""
    def __init__(self, raw=b"{}"):
        self.raw, self.go, self.reading = raw, threading.Event(), threading.Event()

    def read(self, _n):
        self.reading.set()
        assert self.go.wait(20)
        return self.raw


@pytest.mark.parametrize("path", online.WAIT_FOR_AI)
def test_a_message_that_is_still_arriving_holds_no_place_of_the_ai(make, monkeypatch, path):
    """L2: 24 slow messages from one address answered every other judge with "busy"."""
    monkeypatch.setattr(pace, "MESSAGES_AT_ONCE", 2)
    app = make(Provider())
    slow, threads = [], []
    for _ in range(3):
        b, body = Browser(app).sign_in(), Slow()
        threads.append(threading.Thread(target=b.call, args=("POST", path, b""), kwargs={"CONTENT_LENGTH": "2", "wsgi.input": body}))
        threads[-1].start()
        assert body.reading.wait(10)
        slow.append(body)
    assert "Al Noor" in Browser(app, "203.0.113.10").sign_in().say(STORY)
    for body in slow:
        body.go.set()
    for t in threads:
        t.join(10)
    assert not app.pace._inside


def test_the_bodies_of_one_address_that_are_still_arriving_never_take_every_thread(make):
    app = make()
    waiting, threads = [], []
    judge = Browser(app).sign_in()
    for _ in range(pace.ARRIVING):
        b, body = Browser(app).sign_in(), Slow()
        threads.append(threading.Thread(target=b.call, args=("POST", "/v1/discovery/try", b""), kwargs={"CONTENT_LENGTH": "2", "wsgi.input": body}))
        threads[-1].start()
        assert body.reading.wait(10)
        waiting.append(body)
    assert busy(judge.call("POST", "/v1/discovery/try", {}))
    assert Browser(app, "203.0.113.10").sign_in()
    for body in waiting:
        body.go.set()
    for t in threads:
        t.join(10)
    assert Browser(app).sign_in() and not app.pace._inside
    assert 16 <= pace.ARRIVING <= 24  # a room of judges sends at one moment; the other threads stay free


def test_somebody_without_the_passcode_holds_up_only_the_sign_in_of_their_network(make):
    app = make(Provider())
    judge, go, threads = Browser(app).sign_in(), [], []
    for _ in range(pace.SIGNING_IN):
        body = Slow()
        threads.append(threading.Thread(target=Browser(app).call, args=("POST", "/v1/demo/sign-in", b""), kwargs={"CONTENT_LENGTH": "2", "wsgi.input": body}))
        threads[-1].start()
        assert body.reading.wait(10)
        go.append(body)
    assert busy(Browser(app).call("POST", "/v1/demo/sign-in", {"passcode": PASS}))
    assert "Al Noor" in judge.say(STORY)
    for body in go:
        body.go.set()
    for t in threads:
        t.join(10)
    assert Browser(app).sign_in() and not app.pace._inside


def test_slow_bodies_of_two_addresses_leave_the_pages_of_the_others_open(make):
    """R2 of the second look: 12 slow short requests held all the places of the pages."""
    app = make(Provider())
    judge, go, threads = Browser(app, "203.0.113.30").sign_in(), [], []
    for i in range(12):
        b, body = Browser(app, f"203.0.113.{10 + i % 2}").sign_in(), Slow()
        threads.append(threading.Thread(target=b.call, args=("POST", "/v1/discovery/try", b""), kwargs={"CONTENT_LENGTH": "2", "wsgi.input": body}))
        threads[-1].start()
        assert body.reading.wait(10)
        go.append(body)
    assert judge.call("GET", "/v1/demo/conversation").status == 200
    for body in go:
        body.go.set()
    for t in threads:
        t.join(10)
    assert not app.pace._inside


def test_a_message_that_is_too_long_is_refused_before_it_is_read(make):
    b = Browser(make()).sign_in()
    for path in online.WAIT_FOR_AI:
        assert b.call("POST", path, b"", CONTENT_LENGTH=str(online.MAX_BODY_BYTES + 1), **{"wsgi.input": None}).status == 413


# ------------------------------------------------------------------ addresses and signing out
@pytest.mark.parametrize("path", ["/chat/\r\nSet-Cookie: x=1", "/chat\r\nX: 1", "/chat/\n", "/\x7f", "/chat/\x00", "/v2\r\n"])
def test_a_line_break_in_an_address_is_no_page_and_reaches_no_header(make, path):
    r = Browser(make()).call("GET", path)
    assert r.status == 404 and "Location" not in r.headers


def test_after_signing_out_nobody_opens_the_space_again(make):
    app = make(Provider())
    b = Browser(app).sign_in()
    b.to_plan()
    assert b.approve().status == 200 and b.call("GET", "/v1/demo/practice").status == 200
    old, sid = b.cookie, app.store.space_of(b.cookie.split("=")[1])
    r = b.call("POST", "/v1/demo/sign-out", {})
    assert r.status == 200 and r.json == {"signedIn": False}
    cookie = r.headers["Set-Cookie"]
    assert cookie.startswith(f"{online.COOKIE}=; ") and all(x in cookie for x in ("Max-Age=0", "Secure", "HttpOnly", "SameSite=Strict", "Path=/;"))
    b.cookie = old
    assert b.call("GET", "/v1/demo/session").json == {"signedIn": False}
    assert b.call("GET", "/v1/discovery/draft").status == 401
    row = app.store._db.execute("SELECT answers, stamp, practice, practice_seal, approvals, approvals_seal FROM spaces WHERE id = ?", (sid,)).fetchone()
    assert row == (None,) * 6
    b.cookie = ""
    assert b.sign_in().call("GET", "/v1/discovery/draft").json == {"status": "incomplete"}


def test_signing_out_gives_no_new_ai_money_to_an_address(make):
    app = make(Provider())
    limit = app.store.limits
    held = 0
    for _ in range(limit.source_micro_usd // 200_000 + 3):
        b = Browser(app).sign_in()
        try:
            app.store.hold(app.store.space_of(b.cookie.split("=")[1]), 200_000, "today")
            held += 200_000
        except online.SpendRefused:
            pass
        assert b.call("POST", "/v1/demo/sign-out", {}).status == 200
    assert held == limit.source_micro_usd


def test_signing_out_needs_our_own_page(make):
    b = Browser(make()).sign_in()
    for env in ({"HTTP_ORIGIN": "https://evil.example"}, {"HTTP_ORIGIN": None}, {"HTTP_SEC_FETCH_SITE": "cross-site"}):
        assert b.call("POST", "/v1/demo/sign-out", {}, **env).status == 403
    assert b.call("GET", "/v1/demo/session").json == {"signedIn": True}
