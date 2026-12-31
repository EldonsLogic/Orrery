"""WEB-062, ADR-0141: the online judge demo over WSGI. The provider is a fake: no test calls one."""
from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import threading
import time
from types import SimpleNamespace as NS

import pytest

from services.gateway.router import ProviderNotReached, ProviderResponse, TransportFailure
from services.studio import _paths as P
from services.studio import online, review, stand_in_ai
from services.studio.demo_ai import MODEL
from services.studio.online_store import Limits, Store
from services.studio import apphost, sector
from services.studio.server import StudioConfigError
from services.studio.talk import NAMES, _norm, plain_yes_no
from limit_rewordings import PRIVATE, PRIVATE_GROUPED, SAID_PRIVATE
from test_apphost_number_marks import SAMPLE

ORIGIN, PASS = "https://demo.example.test", "correct-horse-battery-staple"
HOST_KEY = "a-made-up-key-for-these-tests-only"
END = "9999-12-31"  # the demo of these tests goes on
STORY = "We're Al Noor Trading in Dubai with 2 branches. Orders above 75,000 need my approval, I'm the owner."
FACTS = [("q_company_name", "Al Noor Trading", "Al Noor Trading"), ("q_country", "ae", "in Dubai"),
         ("q_branches", "2", "2 branches"), ("q_sales_order_threshold", "75000", "Orders above 75,000 need my approval"),
         ("q_sales_approver", "owner", "need my approval, I'm the owner")]


class Provider:
    """Answers STORY-like messages; `fail` raises instead; `gate` holds the call open."""

    def __init__(self):
        self.calls, self.fail, self.gate, self.inside = [], None, None, threading.Event()

    def __call__(self, route, request, ctx):
        self.calls.append(request.payload["user"])
        self.inside.set()
        if self.gate:
            assert self.gate.wait(10)
        if self.fail:
            raise self.fail
        said = json.loads(request.payload["user"])["message"]
        facts = [{"question": q, "value": v, "value_ar": "", "quote": w} for q, v, w in FACTS if w in said]
        return ProviderResponse(output=json.dumps({"facts": facts, "other_requests": []}), model_id=MODEL,
                                input_tokens=2000, output_tokens=500)


@pytest.fixture()
def static(tmp_path):
    root = tmp_path / "out"
    for page in ("demo", "chat", "blueprint", "approval", "login"):
        (root / page).mkdir(parents=True)
        (root / page / "index.html").write_text(page)
    (root / "_next" / "static").mkdir(parents=True)
    (root / "_next" / "static" / "a.js").write_text("1")
    (root / "secret.txt").write_text("x")
    (tmp_path / "outside.txt").write_text("outside")
    return root


@pytest.fixture()
def make(tmp_path, static):
    stores = {}

    def build(send=None, limits=Limits(), db="d.sqlite"):
        if db in stores:
            stores[db].close()  # a restart: one process has the file, so the old one ends first
        stores[db] = Store(str(tmp_path / db), limits)
        return online.App(origin=ORIGIN, passcode=PASS, secret=HOST_KEY, end_day=END, store=stores[db], static=static, send=send)
    return build


class Browser:
    def __init__(self, app, ip="203.0.113.9"):
        self.app, self.cookie, self.ip, self.thread = app, "", ip, "t-1"

    def call(self, method, path, body=None, **env):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else b""
        e = {"REQUEST_METHOD": method, "PATH_INFO": path, "HTTP_HOST": "demo.example.test", "REMOTE_ADDR": self.ip,
             "CONTENT_LENGTH": str(len(raw)), "CONTENT_TYPE": "application/json", "wsgi.input": io.BytesIO(raw),
             "HTTP_COOKIE": self.cookie, **({"HTTP_ORIGIN": ORIGIN} if method == "POST" else {}), **env}
        got = {}
        out = b"".join(self.app({k: v for k, v in e.items() if v is not None},
                                lambda s, h: got.update(status=int(s[:3]), headers=dict(h))))
        if "Set-Cookie" in got["headers"]:
            self.cookie = got["headers"]["Set-Cookie"].split(";")[0]
        kind = got["headers"].get("Content-Type", "")
        return NS(status=got["status"], headers=got["headers"], raw=out, json=json.loads(out) if "json" in kind else None)

    def sign_in(self):
        assert self.call("POST", "/v1/demo/sign-in", {"passcode": PASS}).status == 200
        return self

    def send(self, text, **env):
        r = self.call("POST", "/v1/agent/stream", {"threadId": self.thread, "runId": "r", "messages": [
            {"id": "m", "role": "user", "content": text}]}, **env)
        shown = re.search(rb'"messageId": ?"([^"]+)"', r.raw)
        self.thread = shown[1].decode() if shown else self.thread  # as the chat page: the next message names this reply
        return r

    def say(self, text):
        r = self.send(text)
        assert r.status == 200, r.raw
        return "".join(json.loads(line[6:]).get("delta", "") for line in r.raw.decode().splitlines() if line.startswith("data: "))

    def conversation(self):
        r = self.call("GET", "/v1/demo/conversation")
        assert r.status == 200
        return {k: r.json[k] for k in ("turns", "older")}

    def to_plan(self):
        self.say(STORY)
        self.say("yes")
        return self.say("usual settings")

    def approve(self, code=None, decision="approve"):
        view = self.call("GET", "/v1/discovery/review").json["view"]
        reason = next(d for d in view["decisions"] if d["key"] == decision)["reasons"][0]["value"]
        return self.call("POST", "/v1/discovery/decision", {
            "decision": decision, "reason": reason, "note": "",
            "seenBlueprintDigest": view["blueprintDigest"], "seenQuoteDigest": view["quoteDigest"],
            "confirmations": [c["key"] for c in view["confirmations"]] if decision == "approve" else [],
            "code": code or self.call("GET", "/v1/demo/phone").json["code"]})

    def next(self):
        r = self.call("GET", "/v1/demo/next")
        assert r.status == 200
        return r.json["next"]

    def answers(self):
        """The stored interview, for a change of answer without the AI."""
        space = self.app.spaces.get(self.app.store.space_of(self.cookie.split("=")[1]))
        return next(iter(space._sessions.values()))[0].answers


def test_a_judge_goes_from_a_story_to_an_approved_plan(make):
    b = Browser(make(Provider())).sign_in()
    assert "Your plan is ready" in b.to_plan()
    assert b.call("GET", "/v1/discovery/draft").json["blueprint"]["company"]["legalName"]["en"] == "Al Noor Trading"
    assert b.approve(code="000000").status == 403
    code = b.call("GET", "/v1/demo/phone").json["code"]
    r = b.approve(code)
    assert r.status == 200 and r.json["ok"] is True
    assert b.call("GET", "/v1/demo/phone").json["code"] != code  # used once: none until the phone's next half minute


def stand_in(route, request, ctx):
    said = stand_in_ai.reply_to({"messages": [{"content": request.payload["user"]}]})
    return ProviderResponse(output=said, model_id=MODEL, input_tokens=1, output_tokens=1)


@pytest.mark.parametrize("language", ["en", "ar"])
def test_the_example_story_of_the_demo_reaches_a_plan_with_one_yes(make, language):
    """The story that the button types, with the stand-in for the AI: its limit is on the list, and nothing about it is asked."""
    b, words, speaks = Browser(make(stand_in)).sign_in(), apphost.LABELS[language], {"HTTP_ACCEPT_LANGUAGE": language}

    def say(text):
        return "".join(json.loads(x[6:]).get("delta", "") for x in b.send(text, **speaks).raw.decode().splitlines() if x.startswith("data: "))
    listed = say(SAMPLE[language])
    assert words["understood"] in listed and "AED\u00a075,000" in listed and words["check"] in listed
    assert not any(words[k].split("{")[0] in listed for k in ("limit_set", "limit_next", "limit_pick"))
    reply = say("نعم" if language == "ar" else "yes")
    assert words["saved"] in reply and words["limit_set"].split("{")[0] not in reply
    say(words["usual_reply"])
    plan = b.call("GET", "/v1/discovery/draft").json["blueprint"]
    assert '"value": 75000' in json.dumps(plan) and b.answers()["q_sales_order_threshold"]["status"] == "confirmed"
    assert b.approve().status == 200


@pytest.mark.parametrize("language,doubt,named", [("en", "I'd rather have 90,000 for sales orders", "no, make it 95,000 for sales orders"), ("ar", "أبغى 90 ألف لأوامر البيع", "لا، خليها 95 ألف لأوامر البيع"),
                                                  ("en", "I'd be happier with 90,000", "yes 95,000"), ("en", "I'd be happier with 90000", "95,000"), ("ar", "أبغاها ٩٠ ألف", "نعم 95 ألف")])
def test_a_limit_of_the_example_story_that_the_owner_corrects_is_in_the_plan(make, language, doubt, named):
    """No button for a yes while two amounts stand; the yes that is typed keeps nothing, also after a restart. The number that is named goes into the plan."""
    b, words = Browser(make(stand_in)).sign_in(), apphost.LABELS[language]

    def say(text):
        return "".join(json.loads(x[6:]).get("delta", "") for x in b.send(text, HTTP_ACCEPT_LANGUAGE=language).raw.decode().splitlines() if x.startswith("data: "))

    def steps():
        return b.call("GET", "/v1/demo/next").json["next"]
    yes = "نعم" if language == "ar" else "yes"
    say(SAMPLE[language])
    assert steps() == ["confirm"] and "90,000" in say(doubt) and steps() == []
    b.app = make(stand_in)
    assert words["saved"] not in say(yes) and steps() == [] and "q_sales_order_threshold" not in {q for q, a in b.answers().items() if a["status"] == "confirmed"}
    assert "95,000" in say(named) and steps() == ["confirm"]
    assert words["saved"] in say(yes) and b.answers()["q_sales_order_threshold"]["values"] == {"q_sales_order_threshold": 95000}
    say(words["usual_reply"])
    assert '"value": 95000' in json.dumps(b.call("GET", "/v1/discovery/draft").json["blueprint"])


def test_what_the_plan_lacks_for_a_restaurant_is_listed_and_worked_out_once_for_the_same_answers(make, monkeypatch):
    monkeypatch.setitem(globals(), "FACTS", [*FACTS, ("q_sector", "restaurant", "a restaurant")])
    real, made = sector.not_covered, []
    monkeypatch.setattr(sector, "not_covered", lambda *a: made.append(1) or real(*a))
    app = make(Provider())
    b = Browser(app).sign_in()
    b.say(f"{STORY} We run a restaurant.")
    assert "for your restaurant or café and list what is missing" in b.say("yes")
    b.say("usual settings")
    lacks = [b.call("GET", f"/v1/discovery/{page}").json["notCovered"] for page in ("draft", "review", "draft")]
    assert lacks[0]["kind"] == "listed" and len(lacks[0]["needs"]) > 2 and lacks[0] == lacks[1] == lacks[2]
    assert len(made) == 1
    b.answers()["q_sector"]["values"]["q_sector"] = "retail"
    assert b.call("GET", "/v1/discovery/draft").json["notCovered"]["needs"] != lacks[0]["needs"] and len(made) == 2


def test_nothing_is_served_without_signing_in(make):
    b = Browser(make(Provider()))
    assert b.call("GET", "/v1/demo/session").json == {"signedIn": False}
    for method, path in (("GET", "/v1/discovery/draft"), ("GET", "/v1/discovery/review"), ("GET", "/v1/demo/phone"),
                         ("GET", "/v1/demo/conversation"), ("GET", "/v1/demo/next"), ("GET", "/v1/demo/practice"),
                         ("POST", "/v1/demo/restart"), ("POST", "/v1/discovery/decision"), ("POST", "/v1/agent/stream")):
        assert b.call(method, path, {} if method == "POST" else None).status == 401, path
    b.cookie = f"{online.COOKIE}={'x' * 43}"
    assert b.call("GET", "/v1/discovery/draft").status == 401


def test_a_message_that_does_not_say_it_is_json_is_refused(make):
    b = Browser(make(ai := Provider())).sign_in()
    for kind in ("text/plain", "application/x-www-form-urlencoded", None):
        assert b.send(STORY, CONTENT_TYPE=kind).status == 400, kind
    assert not ai.calls and b.send(STORY, CONTENT_TYPE="application/json; charset=utf-8").status == 200


def test_the_health_check_adds_nothing_up(make, monkeypatch):
    app = make()
    monkeypatch.setattr(app.store, "spent", lambda *_: pytest.fail("the whole list was added up"))
    assert Browser(app).call("GET", "/healthz").status == 200
    app.store.close()
    assert Browser(app).call("GET", "/healthz").status == 500  # a database that does not answer


def test_the_cookie_is_locked_down_and_a_second_sign_in_keeps_the_space(make):
    app = make()
    b = Browser(app)
    r = b.call("POST", "/v1/demo/sign-in", {"passcode": f" {PASS} "})
    cookie = r.headers["Set-Cookie"]
    assert cookie.startswith("__Host-") and all(x in cookie for x in ("; Secure", "; HttpOnly", "; SameSite=Strict", "; Path=/;"))
    assert b.call("POST", "/v1/demo/sign-in", {"passcode": PASS}).headers["Set-Cookie"] == cookie


def test_wrong_passcodes_are_limited_per_address(make):
    app = make()
    b = Browser(app)
    for bad in [None, 5, "", "x" * 500, *["wrong"] * (online.TRIES - 4)]:
        assert b.call("POST", "/v1/demo/sign-in", {"passcode": bad}).status == 403
    r = b.call("POST", "/v1/demo/sign-in", {"passcode": "wrong"})
    assert r.status == 429 and int(r.headers["Retry-After"]) > 0
    assert Browser(app, "203.0.113.10").call("POST", "/v1/demo/sign-in", {"passcode": "wrong"}).status == 403


def test_two_judges_never_see_each_other(make):
    app = make(Provider())
    a, b = Browser(app).sign_in(), Browser(app).sign_in()
    a.to_plan()
    assert b.call("GET", "/v1/discovery/draft").json == {"status": "incomplete"}
    b.thread = a.thread  # the same thread id in another space is another conversation
    assert "Al Noor" not in b.say("hello")
    b.to_plan()
    assert a.approve().status == 200
    states = [x.call("GET", "/v1/discovery/review").json["view"]["history"] for x in (a, b)]
    assert states[0] and not states[1]


def test_a_code_from_another_space_approves_nothing(make):
    app = make(Provider())
    a, b = Browser(app).sign_in(), Browser(app).sign_in()
    a.to_plan()
    assert a.approve(b.call("GET", "/v1/demo/phone").json["code"]).status == 403


def test_answers_survive_a_restart_and_the_conversation_goes_on(make):
    a = Browser(make(Provider())).sign_in()
    a.say(STORY)
    a.app.store.close()
    a.app = make(Provider())
    assert "Saved." in a.say("yes")  # the same open page: the message is not lost
    a.say("usual settings")
    before = a.call("GET", "/v1/discovery/draft").json
    talked = a.conversation()
    assert "Your plan is ready" in talked["turns"][-1]["text"]
    a.app = make(Provider())
    assert a.call("GET", "/v1/discovery/draft").json == before  # the same plan, to the second
    assert a.conversation() == talked


def test_a_message_after_leaving_the_chat_page_is_read(make):
    a = Browser(make(Provider())).sign_in()
    a.say(STORY)
    a.thread = a.call("GET", "/v1/demo/conversation").json["thread"]  # what the page names when it opens again
    assert "Saved." in a.say("yes")


def test_an_answer_from_a_tab_that_fell_behind_counts_for_nothing(make):
    a = Browser(make(Provider())).sign_in()
    a.say(STORY)
    old = a.thread
    assert "Saved." in a.say("yes")
    answers = json.dumps(a.answers(), sort_keys=True)
    a.thread = old
    again = a.say("usual settings")
    assert "Your plan is ready" not in again and json.dumps(a.answers(), sort_keys=True) == answers
    assert "Your plan is ready" in a.say("usual settings")  # that tab shows the current question now


@pytest.mark.parametrize("language,story", [("en", STORY), ("ar", "نحن شركة تجارية في دبي ولدينا فرعان. أي طلب بيع كبير يحتاج موافقتي.")])
def test_the_whole_conversation_comes_back_in_order(make, language, story):
    a = Browser(make(Provider())).sign_in()
    said = []
    for text in ("hello", story, "yes"):
        r = a.send(text, HTTP_ACCEPT_LANGUAGE=language)
        assert r.status == 200
        reply = "".join(json.loads(x[6:]).get("delta", "") for x in r.raw.decode().splitlines() if x.startswith("data: "))
        said += [{"role": "owner", "text": text}, {"role": "seshna", "text": reply}]
    assert a.conversation() == {"turns": said, "older": False}
    a.app = make(Provider())  # after a restart too
    assert a.conversation() == {"turns": said, "older": False}


def test_a_conversation_is_read_only_in_its_own_space(make):
    app = make(Provider())
    a, b = Browser(app).sign_in(), Browser(app).sign_in()
    a.say(STORY)
    assert b.conversation() == {"turns": [], "older": False}
    sid = app._sid({"HTTP_COOKIE": a.cookie})
    assert b.call("GET", "/v1/demo/conversation", QUERY_STRING=f"space={sid}").json["turns"] == []
    for cookie in (f"{online.COOKIE}={sid}", f"{a.cookie}; {b.cookie}", ""):
        r = b.call("GET", "/v1/demo/conversation", HTTP_COOKIE=cookie)
        assert r.status == 401 and b"Al Noor" not in r.raw
    assert b.call("GET", "/v1/demo/conversation", HTTP_ORIGIN="https://evil.example").status == 403


def test_a_long_conversation_keeps_its_latest_messages(make):
    a = Browser(make(Provider())).sign_in()
    a.say("hello")
    space = next(iter(a.app.spaces._open.values()))
    for i in range(online.MAX_TURNS):
        space._keep(("owner", f"message {i}"))
    got = a.conversation()
    assert len(got["turns"]) == online.MAX_TURNS and got["older"] is True
    assert [got["turns"][i]["text"] for i in (0, -1)] == ["message 0", f"message {online.MAX_TURNS - 1}"]
    space._keep(("owner", "x" * (online.MAX_TURNS_TEXT - 20)))
    assert len(a.conversation()["turns"]) == 3  # "message 98", "message 99" and the long one
    assert sum(len(x["text"]) for x in a.conversation()["turns"]) <= online.MAX_TURNS_TEXT
    space._keep(("seshna", "y" * (online.MAX_TURNS_TEXT + 1)))  # the latest message always stays
    assert [x["text"][0] for x in a.conversation()["turns"]] == ["y"]
    space._save()
    a.app = make(Provider())
    assert a.conversation()["older"] is True and len(a.conversation()["turns"]) == 1


def test_the_cookie_lasts_as_long_as_the_words_so_signing_out_always_deletes_them(make):
    app = make(Provider())
    now = [app.store._now()]
    app.store._clock = lambda: now[0]
    b = Browser(app)
    first = b.call("POST", "/v1/demo/sign-in", {"passcode": PASS}).headers["Set-Cookie"]
    b.say(STORY)
    now[0] += 20 * 86400
    again = b.call("GET", "/v1/demo/session")  # every page asks this when it opens
    assert again.json == {"signedIn": True} and again.headers["Set-Cookie"] == first  # the same cookie, 30 days from now
    now[0] += 20 * 86400  # day 40: the browser still has it
    assert b.conversation()["turns"]
    assert b.call("POST", "/v1/demo/sign-out", {}).status == 200
    assert app.store._db.execute("SELECT count(*) FROM spaces WHERE answers IS NOT NULL").fetchone()[0] == 0


def test_the_question_about_the_session_gives_a_cookie_only_to_who_is_signed_in(make):
    app = make(Provider())
    gone = Browser(app).sign_in()
    dead = gone.cookie
    gone.call("POST", "/v1/demo/sign-out", {})
    for cookie in ("", dead, f"{online.COOKIE}=made-up", f"{dead}; {dead}"):
        r = Browser(app).call("GET", "/v1/demo/session", HTTP_COOKIE=cookie)
        assert r.json == {"signedIn": False} and "Set-Cookie" not in r.headers


def test_the_conversation_is_deleted_with_the_space_after_30_days(make):
    a = Browser(make(Provider())).sign_in()
    a.say(STORY)
    store, now = a.app.store, time.time()
    store._clock = lambda: now + store.limits.keep_days * 86_400 + 1
    a.app._purged = 0
    assert a.call("GET", "/v1/demo/conversation").status == 401
    assert store._db.execute("SELECT COUNT(*) FROM spaces").fetchone() == (0,)


def test_a_reply_that_was_refused_comes_back_as_what_was_sent_and_its_question_takes_no_answer(make, monkeypatch):
    b = Browser(make()).sign_in()  # no AI: one question at a time
    b.say("hello")
    b.say("Al Noor Trading")
    space = b.app.spaces.get(b.app._sid({"HTTP_COOKIE": b.cookie}))
    key, words = (space.tenant, online.SUBJECT), space.labels["en"]
    known = lambda: list(space._sessions[key][0].answers)  # noqa: E731
    with monkeypatch.context() as m:
        m.setitem(words, "question", "`tabSales Order` {number} {total} {text}")
        assert b.say("yes") == words["not_shown"]
    assert b.conversation()["turns"][-2:] == [{"role": "owner", "text": "yes"}, {"role": "seshna", "text": words["not_shown"]}]
    assert b.call("GET", "/v1/demo/conversation").json["thread"] is None  # that reply showed no question
    assert "kind of business" in b.say("a restaurant") and known() == ["q_company_name"]
    b.say("a restaurant")  # the question has been shown now
    assert known() == ["q_company_name", "q_sector"]


@pytest.mark.parametrize("text", ["\u00efrappe", "\x0crappe"])  # the name appears only once escaped, as \u00ef + rappe
def test_a_message_the_reply_check_would_block_is_left_out_of_the_conversation(make, text):
    a = Browser(make(Provider())).sign_in()
    a.say(text)
    assert all("rappe" not in x["text"] for x in a.conversation()["turns"])


@pytest.mark.parametrize("turns", [None, 5, {"a": 1}, ["x"], [["owner"]], [["owner", 5]], [["system", "x"]], [[["owner"], "x"]], [["owner", "about ERPNext"]]])
def test_damaged_saved_turns_are_left_out_and_the_answers_stay(make, turns):
    a = Browser(make(Provider())).sign_in()
    a.say(STORY)
    sid = a.app._sid({"HTTP_COOKIE": a.cookie})
    saved, stamp = a.app.store.load(sid)
    a.app.store.save(sid, {**saved, "turns": turns if turns is None or not isinstance(turns, list) else [*turns, ["owner", "kept"]]}, stamp)
    a.app = make(Provider())
    assert [x["text"] for x in a.conversation()["turns"]] == (["kept"] if isinstance(turns, list) else [])
    assert "Saved." in a.say("yes")


def test_a_message_that_names_the_engine_does_not_block_the_conversation(make):
    a = Browser(make(Provider())).sign_in()
    a.say("hello")
    a.say(f"Can you replace ERPNext? {STORY}")
    texts = [x["text"] for x in a.conversation()["turns"]]
    assert texts[0] == "hello" and len(texts) == 3 and "erpnext" not in json.dumps(texts).lower()


def test_stored_text_is_sent_as_data(make):
    a = Browser(make(Provider())).sign_in()
    text = "<img src=x onerror=alert(1)></script> \ud800"
    a.say(text)
    r = a.call("GET", "/v1/demo/conversation")
    assert r.json["turns"][0]["text"] == text
    assert r.headers["Content-Type"].startswith("application/json") and r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Cache-Control"] == "no-store"


def test_damaged_saved_answers_start_a_new_interview(make):
    a = Browser(make(Provider())).sign_in()
    sid = a.app._sid({"HTTP_COOKIE": a.cookie})
    a.app.store.save(sid, {"session": {"id": "x", "language": "en", "state": "asking", "answers": {"nope": 1}}}, None)
    assert "in your own words" in a.say("hello")


def test_start_again_deletes_the_answers_and_the_approval_but_not_the_limits(make):
    a = Browser(make(Provider())).sign_in()
    a.to_plan()
    a.approve()
    sid = a.app._sid({"HTTP_COOKIE": a.cookie})
    spent = a.app.store.spent(sid)
    assert spent > 0 and a.call("POST", "/v1/demo/restart", {}).status == 200
    assert a.conversation() == {"turns": [], "older": False}
    assert a.app.store.load(sid) == (None, None) and a.app.store.spent(sid) == spent
    assert a.call("GET", "/v1/discovery/draft").json == {"status": "incomplete"}


def test_one_judges_slow_message_does_not_hold_up_another(make):
    slow = Provider()
    app = make(slow)
    a, b = Browser(app).sign_in(), Browser(app).sign_in()
    slow.gate = threading.Event()
    got = []
    t = threading.Thread(target=lambda: got.append(a.say(STORY)))
    t.start()
    assert slow.inside.wait(10)
    assert "in your own words" in b.say("hello")
    assert a.send("again").status == 429
    slow.gate.set()
    t.join(10)
    assert "Al Noor Trading" in got[0]


@pytest.mark.parametrize("limits", [Limits(space_micro_usd=1), Limits(day_micro_usd=1), Limits(total_micro_usd=1)])
def test_at_a_spending_limit_the_provider_is_not_called_and_the_interview_goes_on(make, limits):
    p = Provider()
    b = Browser(make(p, limits)).sign_in()
    b.say("hello")
    reply = b.say(STORY)
    assert p.calls == [] and "one question at a time" in reply and "75,000" in reply  # code read the limit: it waits for a yes
    assert "1/35" in b.say("yes")


def test_a_failed_call_stays_charged_unless_the_provider_was_never_reached(make):
    p = Provider()
    b = Browser(make(p)).sign_in()
    p.fail = ProviderNotReached("rate limited")
    b.say(STORY)
    assert b.app.store.spent() == 0
    p.fail = TransportFailure("cut off")
    b.say(STORY)
    assert b.app.store.spent() > 100_000


def test_an_order_can_be_tried_only_on_the_plan_this_judge_approved(make):
    app = make(Provider())
    b, other = Browser(app).sign_in(), Browser(app).sign_in()
    order = lambda who, amount="80,000": who.call("POST", "/v1/discovery/try", {"amount": amount})  # noqa: E731
    assert order(b).status == 409
    b.to_plan()
    other.to_plan()
    assert order(b).json == {"error": {"code": "not_approved"}}
    assert b.approve().status == 200
    got = order(b)
    assert got.status == 200 and (got.json["amount"], got.json["limit"], got.json["currency"]) == ("80,000", "75,000", "AED")
    assert b.call("GET", "/v1/discovery/review").json["view"]["currency"] == "AED"
    assert [s["role"]["en"] for s in got.json["steps"]] == ["Owner"]  # as the sample owner said
    assert order(b, "75000").json["steps"] == []
    assert order(b, "lots").status == 400 and b.call("POST", "/v1/discovery/try", {}).status == 400
    assert order(b, 80000).status == 400
    ask = lambda **body: b.call("POST", "/v1/discovery/try", body)  # noqa: E731
    got = ask(kind="discount", percent="12")
    assert got.status == 200 and [(s["role"]["en"], s["then"]) for s in got.json["steps"]] == [("Owner", None)] and got.json["rules"][0]["en"] == "Discount approval"
    assert [s["role"]["en"] for s in ask(kind="purchase_order", amount="120,000").json["steps"]] == ["General manager", "Owner"]
    assert ask(kind="discount", percent="101").json == {"error": {"code": "percent"}}
    assert ask(kind="refund", amount="5").json == ask(amount="5", role="owner").json == {"error": {"code": "invalid_request"}}
    assert order(other).status == 409  # another judge's approval opens nothing here
    assert b.call("POST", "/v1/discovery/try", {"amount": "1"}, HTTP_ORIGIN="https://evil.test").status == 403
    assert Browser(app).call("POST", "/v1/discovery/try", {"amount": "1"}).status == 401


def test_an_approval_outlives_a_restart_for_that_plan_and_that_judge_only(make):
    app = make(Provider())
    b, other = Browser(app).sign_in(), Browser(app).sign_in()
    b.to_plan()
    other.to_plan()
    assert b.approve().status == 200
    before = b.call("GET", "/v1/discovery/review").json["view"]
    app = make(Provider())  # the same database, a new process
    b.app = other.app = app
    after = b.call("GET", "/v1/discovery/review").json["view"]
    same = ("state", "buildStateKey", "decisions", "blockers", "canDecide", "blueprintDigest")
    assert {k: after[k] for k in same} == {k: before[k] for k in same} and after["state"]["value"] == "approved"
    assert b.approve().json == {"error": {"code": "OA-007"}}
    assert b.call("GET", "/v1/discovery/draft").json["buildState"] == "owner_approved"
    assert "buildState" not in other.call("GET", "/v1/discovery/draft").json
    assert b.call("POST", "/v1/discovery/try", {"amount": "80000"}).status == 200
    assert other.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "awaiting"
    assert other.call("POST", "/v1/discovery/try", {"amount": "80000"}).status == 409
    space = app.spaces.get(app.store.space_of(b.cookie.split("=")[1]))  # another answer: another plan, not approved
    next(iter(space._sessions.values()))[0].answers["q_branches"]["values"] = {"branches": 5}
    assert b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "awaiting"
    assert "buildState" not in b.call("GET", "/v1/discovery/draft").json
    assert b.call("POST", "/v1/discovery/try", {"amount": "80000"}).status == 409


@pytest.mark.parametrize("decision,state", [("reject", "rejected"), ("request_changes", "changes_requested")])
def test_a_plan_sent_back_stays_closed_after_a_restart(make, decision, state):
    app = make(Provider())
    b, other = Browser(app).sign_in(), Browser(app).sign_in()
    b.to_plan()
    other.to_plan()
    assert b.approve(decision=decision).status == 200
    same = ("state", "buildState", "decisions", "blockers", "canDecide", "blueprintDigest")
    before = b.call("GET", "/v1/discovery/review").json["view"]
    for _ in range(2):  # a second restart too
        b.app = other.app = make(Provider())  # the same database, a new process
        after = b.call("GET", "/v1/discovery/review").json["view"]
        assert {k: after[k] for k in same} == {k: before[k] for k in same}
        assert after["state"]["value"] == state and after["canDecide"] is False
        assert b.approve().json == {"error": {"code": "OA-007"}}
        assert b.call("POST", "/v1/discovery/try", {"amount": "80000"}).status == 409
        assert "buildState" not in b.call("GET", "/v1/discovery/draft").json
        b.say("hello")  # the space is saved again
    assert other.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "awaiting"


def test_a_rejected_plan_stays_closed_when_the_answers_come_back_to_it(make):
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    assert b.approve(decision="reject").status == 200
    b.app = make(Provider())
    b.answers()["q_branches"]["values"] = {"branches": 5}  # another plan: open, and approved
    assert b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "awaiting"
    assert b.approve().status == 200
    b.app = make(Provider())
    assert b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "approved"
    b.answers()["q_branches"]["values"] = {"branches": 2}  # back to the rejected one
    assert b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "rejected"
    assert b.approve().json == {"error": {"code": "OA-007"}}


def test_a_rejection_outlives_a_price_change_and_is_no_approval(make, monkeypatch):
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    assert b.approve(decision="reject").status == 200
    space = b.app.spaces.get(b.app.store.space_of(b.cookie.split("=")[1]))
    space.approved = space.sent_back["rejected"][0]  # copied in the database from one place to the other
    space.sent_back["rejected"] = []
    space._save()
    b.app = make(Provider())
    assert b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "awaiting"
    assert b.approve(decision="reject").status == 200
    monkeypatch.setattr(online, "PLANNED_DIGEST", "0" * 64)
    b.app = make(Provider())
    assert b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "rejected"


def test_the_chat_offers_every_step_from_the_first_yes_to_the_decision(make):
    b = Browser(make(Provider())).sign_in()
    assert b.next() == []
    assert "Is that right?" in b.say(STORY) and b.next() == ["confirm"]
    said = b.say("yes")
    assert "usual settings" in said and not re.search(r"\d+/\d+", said)
    choices = [f"say:{x}" for x in ("Trading: wholesale, import or distribution", "Shop", "Restaurant or café", "Services or agency", "Factory",
                                    "Something else, in your own words")]
    assert b.next() == ["usual", *choices]
    b.app = make(Provider())  # and after a restart, or a page change
    assert b.next() == ["usual", *choices]
    assert "Your plan is ready" in b.say("usual settings") and b.next() == ["plan", "approval"]
    assert b.approve().status == 200
    assert b.next() == ["practice", "try", "plan"]
    assert Browser(b.app).call("GET", "/v1/demo/next").status == 401


@pytest.mark.parametrize("language,hello", [("en", "hello"), ("ar", "مرحبا")])
def test_every_question_with_one_choice_offers_its_choices_and_reads_each_pressed_one(make, language, hello):
    b, seen = Browser(make()).sign_in(), set()  # no AI: code reads every answer
    space = lambda: b.app.spaces.get(b.app.store.space_of(b.cookie.split("=")[1]))  # noqa: E731
    say = lambda text: b.send(text, HTTP_ACCEPT_LANGUAGE=language)  # noqa: E731
    say(hello)
    assert b.next() == []  # a greeting is answered with no question
    say("Al Noor Trading")
    say({"en": "yes", "ar": "نعم"}[language])
    for _ in range(60):
        session = space()._sessions[(space().tenant, online.SUBJECT)][0]
        if session.state == "complete" or space().talk.open(session):
            break
        q = space().interviewer.catalog.get(session.current)
        labels = [names[language] for _, names in q.options] if q.type != "multi_choice" else []
        offered = b.next()
        assert [x for x in offered if x.startswith("say:")] == [f"say:{x}" for x in labels], q.id
        if not labels:
            say({"en": "I don't know", "ar": "لا أعرف"}[language])
            continue
        assert " · ".join(labels) in b.conversation()["turns"][-1]["text"]
        b.app = make()  # and after a restart
        assert b.next() == offered
        say(labels[0])
        value = space()._sessions[(space().tenant, online.SUBJECT)][0].answers[q.id]["values"]
        assert value == {q.keys[0]: q.options[0][0]}, q.id
        seen.add(q.type)
    assert seen == {"choice", "boolean"}


def test_a_choice_is_offered_only_below_the_reply_that_shows_it(make):
    b = Browser(make()).sign_in()
    for text in ("hello", "Al Noor Trading", "yes"):
        b.say(text)
    assert "say:Shop" in b.next()
    space = b.app.spaces.get(b.app.store.space_of(b.cookie.split("=")[1]))
    space._keep(("seshna", online.WORDS["en"]["tell"]))
    assert not any(x.startswith("say:") for x in b.next())


def test_questions_are_counted_until_the_usual_settings_are_offered(make):
    b = Browser(make()).sign_in()  # no AI: one question at a time
    b.say("hello")
    assert "you said: “Al Noor Trading”" in b.say("Al Noor Trading")  # a typed name counts once the owner says yes
    assert re.search(r"\d+/\d+\. ", b.say("yes"))


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("decision,state", [("reject", "rejected"), ("request_changes", "changes_requested"), ("approve", "approved")])
def test_the_chat_never_invites_an_approval_of_a_decided_plan(make, decision, state, language):
    words = online.WORDS[language]
    b = Browser(make(Provider())).sign_in()
    for text in (STORY, "yes", words["usual_reply"]):
        b.send(text, HTTP_ACCEPT_LANGUAGE=language)
    assert b.conversation()["turns"][-1]["text"].startswith(words["done"])
    assert b.approve(decision=decision).status == 200
    for _ in range(2):
        turns = b.conversation()["turns"]
        assert turns[-1] == {"role": "seshna", "text": words[f"done_{state}"]}
        assert words["done"].startswith(words["done_before"]) and any(words["done_before"] in t["text"] for t in turns)
        assert not any(words["done"] in t["text"] for t in turns)  # nothing still asks for the decision
        assert b.next() == (["practice", "try", "plan"] if decision == "approve" else ["plan"])
        b.app = make(Provider())
    b.send("I want a loyalty program and invoices that look different", HTTP_ACCEPT_LANGUAGE=language)  # nothing the plan can hold
    last = b.conversation()["turns"][-1]["text"]
    assert words[f"done_{state}"] in last and words["done"] not in last


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_the_chat_buttons_send_what_the_interview_reads(lang):
    said = json.loads((P.REPO / "web/app/messages" / f"{lang}.json").read_text(encoding="utf-8"))["demo"]["chat"]["next"]
    assert plain_yes_no(said["confirm"]) is True
    assert _norm(said["usualReply"]) == _norm(online.WORDS[lang]["usual_reply"])


def test_a_refused_decision_or_start_again_leaves_no_approval(make):
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    assert b.approve(code="000000").status == 403
    b.app = make(Provider())
    assert b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "awaiting"
    assert b.approve().status == 200
    assert b.call("POST", "/v1/demo/restart", {}).status == 200
    b.app = make(Provider())
    b.to_plan()
    assert b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "awaiting"


@pytest.mark.parametrize("language,line", [("en", "- Company name: Al Noor Trading ("), ("ar", "- اسم الشركة: Al Noor Trading (")])
def test_a_fact_line_has_a_short_label(make, language, line):
    b = Browser(make(Provider())).sign_in()
    r = b.send(STORY, HTTP_ACCEPT_LANGUAGE=language)
    said = "".join(json.loads(x[6:]).get("delta", "") for x in r.raw.decode().splitlines() if x.startswith("data: "))
    assert line in said and "?" not in said.split("- ", 1)[1].split("\n\n")[0]


def test_every_question_has_a_short_label():
    ids = {q.id for q in online.DiscoveryRuntime().interviewer.catalog.questions}
    assert ids <= set(NAMES["en"]) and ids <= set(NAMES["ar"])


def test_a_normal_call_is_charged_what_it_cost(make):
    b = Browser(make(Provider())).sign_in()
    b.say(STORY)
    assert b.app.store.spent() == 2000 * 4 + 500 * 20


def test_without_an_ai_the_interview_still_works(make):
    b = Browser(make()).sign_in()
    b.say("hello")
    assert "75,000" in b.say(STORY) and "1/35" in b.say("yes")
    assert "you said: “Al Noor Trading”" in b.say("Al Noor Trading") and "2/35" in b.say("yes")


def test_message_limits(make):
    b = Browser(make(Provider(), Limits(messages_per_day=1))).sign_in()
    assert b.send("x" * 2001).status == 413
    b.say("hello")
    r = b.send("again")
    assert r.status == 429 and r.json["error"]["code"] == "daily_limit"


def test_a_full_day_opens_no_more_spaces(make):
    app = make(limits=Limits(new_spaces_per_day=1))
    Browser(app).sign_in()
    assert Browser(app).call("POST", "/v1/demo/sign-in", {"passcode": PASS}).status == 503


def test_other_origins_and_hosts_are_refused(make):
    b = Browser(make(Provider())).sign_in()
    for origin in (None, "null", "https://evil.test", ORIGIN + ".evil.test"):
        assert b.send("hello", HTTP_ORIGIN=origin).status == 403
        assert b.call("POST", "/v1/demo/sign-in", {"passcode": PASS}, HTTP_ORIGIN=origin).status == 403
    assert b.call("GET", "/v1/demo/phone", HTTP_SEC_FETCH_SITE="cross-site").status == 403
    assert b.call("GET", "/v1/demo/phone", HTTP_ORIGIN="https://evil.test").status == 403
    assert b.call("GET", "/chat/", HTTP_HOST="evil.test").status == 421
    assert "Access-Control-Allow-Origin" not in b.call("GET", "/v1/demo/session").headers


def test_only_the_demo_pages_are_served(make):
    """Which pages these are: test_online_pages.py."""
    b = Browser(make())
    for page in ("demo", "chat", "blueprint", "approval"):
        r = b.call("GET", f"/{page}/")
        assert r.status == 200 and r.raw == page.encode() and "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert b.call("GET", "/_next/static/a.js").status == 200
    assert b.call("GET", "/chat").headers["Location"] == "/chat/"
    for path in ("/", "/secret.txt", "/login/", "/demo/../login/", "/demo/../../outside.txt", "//evil.test/"):
        r = b.call("GET", path)
        assert (r.status, r.headers.get("Location")) == (302, "/demo/"), path
    for path in ("/_next/../secret.txt", "/_next/../../outside.txt", "/_next/none.js"):
        assert b.call("GET", path).status in (302, 404) and b"x" != b.call("GET", path).raw
    assert b.call("POST", "/chat/", {}).status == 405


def test_the_engine_name_never_leaves(make, monkeypatch):
    b = Browser(make(Provider())).sign_in()
    monkeypatch.setattr(online.Space, "draft", lambda self, p: {"status": "ERPNext"})
    r = b.call("GET", "/v1/discovery/draft")
    assert r.status == 500 and b"ERPNext" not in r.raw
    monkeypatch.setattr(online.Space, "stream", lambda self, raw, lang: (200, (), b"data: Frappe"))
    assert b.send("hello").status == 500


def test_logs_hold_no_words_codes_or_secrets(make, capfd):
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    b.approve()
    b.call("POST", "/v1/demo/sign-in", {"passcode": "guess-secret"})
    err = capfd.readouterr().err
    assert '"event": "message"' in err and '"event": "decision"' in err
    for secret in ("Al Noor", "75,000", "75000", PASS, "guess-secret", b.cookie.split("=")[1]):
        assert secret not in err


def test_an_ended_phone_session_is_rebuilt(make, monkeypatch):
    from services.studio.apphost import SessionExpired
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    first = b.app.spaces.get(b.app._sid({"HTTP_COOKIE": b.cookie}))
    monkeypatch.setattr(first, "_session", lambda: (_ for _ in ()).throw(SessionExpired()))
    assert b.call("GET", "/v1/discovery/review").json["status"] == "review"
    assert b.approve().status == 200


def test_unsafe_settings_stop_the_host(static):
    ok = dict(origin=ORIGIN, passcode=PASS, secret=HOST_KEY, end_day=END, store=Store(":memory:"), static=static)
    for bad in ({"origin": "http://demo.example.test"}, {"origin": ORIGIN + "/x"}, {"passcode": "short"}, {"static": static / "chat"}):
        with pytest.raises(StudioConfigError):
            online.App(**{**ok, **bad})


def test_health_works_under_any_host_name(make):
    assert Browser(make()).call("GET", "/healthz", HTTP_HOST="10.0.0.1").json == {"ok": True}


def test_the_decision_is_sealed_against_the_planned_price_and_no_other_amount(make):
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    assert b.approve().status == 200
    space = next(iter(b.app.spaces._open.values()))
    flow = next(iter(space._worlds.values())).flow
    quote = flow._quotes.load(None, None)
    assert b.call("GET", "/v1/discovery/review").json["view"]["quoteDigest"] == quote["digest"]
    assert all(part["tax"]["labels"] == review.BEFORE_VAT for part in quote["totals"].values())
    assert review.NOT_FINAL in [w["labels"] for w in quote["warnings"]] and "No VAT applies" not in json.dumps(quote)
    amounts = {(m["currency"], m["minor"]) for rows in quote["lines"].values() for r in rows for m in (r["unit"], r["total"])}
    assert amounts <= {("AED", 200000), ("AED", 0)}
    assert [quote["totals"][k]["total"]["minor"] for k in ("recurring", "one_off")] == [200000, 0]
    for lang in ("en", "ar"):  # the words on the screen name the sealed price
        assert "2,000" in json.loads((online.P.REPO / "web/app/messages" / f"{lang}.json").read_text())["ownerApproval"]["cost"]["planned"]


@pytest.mark.parametrize("country", ["sa", "ae", "eg", "qa"])
def test_the_planned_price_is_the_same_in_every_country(country):
    bp = online.DiscoveryRuntime.__init__.__globals__["instantiate"](
        online.P.REPO / "services/discovery/templates/trading-distribution/blueprint.template.json",
        {"name_en": "A", "name_ar": "ب", "country": country, "vat_registered": False}, now="2026-12-23T00:00:00Z")
    quote = review.planned_quote(bp, review.analyse(bp, review.library(), "sandbox"), 1_798_000_000)
    assert quote["totals"]["recurring"]["total"]["minor"] == 200000 and quote["currency"] == "AED"
    assert quote["totals"]["one_off"]["total"]["minor"] == 0


def test_the_mark_of_a_kept_approval_covers_the_price_and_its_words():
    assert online.PLANNED_DIGEST == review.digest({"price": review.PLANNED, "words": [review.BEFORE_VAT, review.NOT_FINAL]})
    assert online.PLANNED_DIGEST != review.digest({"price": review.PLANNED, "words": [review.BEFORE_VAT, review.BEFORE_VAT]})


def test_an_approval_does_not_outlive_a_change_of_the_planned_price(make, monkeypatch):
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    assert b.approve().status == 200
    b.app = make(Provider())
    monkeypatch.setattr(online, "PLANNED_DIGEST", "0" * 64)
    assert b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "awaiting"


def test_a_limit_shows_the_currency_only_when_the_country_or_the_owner_gives_it(make):
    b = Browser(make(Provider())).sign_in()
    assert "Sales orders need approval above: AED\u00a075,000" in b.say(STORY)
    c = Browser(make(Provider(), db="e.sqlite")).sign_in()
    reply = c.say("We are Al Noor Trading and Orders above 75,000 need my approval.")
    assert "You also wrote 75,000." in reply and "Should I set the approval limit for sales orders to 75,000?" in c.say("yes")


def test_one_passcode_holder_cannot_fill_the_demo_for_the_others(make):
    """H1: sign-in without the cookie opens a space each time, so one address may open only its share of the day."""
    app = make(Provider())
    share = app.store.limits.source_spaces_per_day
    assert share * 5 <= app.store.limits.new_spaces_per_day
    got = [Browser(app).call("POST", "/v1/demo/sign-in", {"passcode": PASS}) for _ in range(share + 5)]
    assert [r.status for r in got] == [200] * share + [503] * 5
    assert got[-1].json == {"error": {"code": "full_here"}}
    app = make(Provider())  # a restart does not reset the share
    assert Browser(app).call("POST", "/v1/demo/sign-in", {"passcode": PASS}).status == 503
    assert Browser(app, ip="203.0.113.10").sign_in().call("GET", "/v1/demo/session").json["signedIn"]


def test_wrong_passcodes_never_lock_out_a_judge_with_the_right_one(make):
    """H2: visitors behind one address (or a host header we cannot read) share a count of wrong tries."""
    app = make(Provider())
    bad = [Browser(app).call("POST", "/v1/demo/sign-in", {"passcode": "x" * 20}).status for _ in range(12)]
    assert bad == [403] * 10 + [429] * 2
    Browser(app).sign_in()


@pytest.mark.parametrize("raw,source", [
    ("198.51.100.7", "198.51.100.7"), ("6.6.6.6, 198.51.100.7", "198.51.100.7"), (" 6.6.6.6 ,198.51.100.7 ", "198.51.100.7"),
    ("2001:db8:1:2::3", "2001:db8:1::/48"), ("2001:db8:1:ffff::3", "2001:db8:1::/48"), ("2001:db8:2::3", "2001:db8:2::/48"),
    ("::ffff:198.51.100.7", "198.51.100.7")])
def test_the_client_address_is_the_one_the_hosts_proxy_added(make, raw, source):
    """N6: one IPv6 customer holds a whole /48, and an IPv4 address may be written as IPv6."""
    app = make(Provider())
    app._ip_key = "HTTP_X_CLIENT"
    assert app._source({"HTTP_X_CLIENT": raw, "REMOTE_ADDR": "203.0.113.9"}) == source


@pytest.mark.parametrize("raw", [None, "", "junk", "198.51.100.7, junk", "198.51.100.7:443", "198.51.100.7, 10.0.0.4", "100.64.1.1",
                                 "127.0.0.1", "169.254.1.1", "fd00::1", "fe80::1", "::1", "::ffff:10.0.0.4", "::", "0.0.0.0"])
def test_without_a_visitor_address_nobody_signs_in_and_a_founder_hears(make, capfd, raw):
    """N3: a wrong header setting put all judges in one bucket, unnoticed. An inner address is the host's own proxy."""
    app, told = make(Provider()), []
    app._ip_key, app.notify.limit = "HTTP_X_CLIENT", told.append
    r = Browser(app).call("POST", "/v1/demo/sign-in", {"passcode": PASS}, HTTP_X_CLIENT=raw)
    assert r.status == 503 and r.json == {"error": {"code": "unavailable"}} and "Set-Cookie" not in r.headers
    assert told == ["address"] and '"event": "visitor_address_unreadable"' in capfd.readouterr().err
    good = Browser(app)
    assert good.call("POST", "/v1/demo/sign-in", {"passcode": PASS}, HTTP_X_CLIENT="198.51.100.7").status == 200
    assert good.call("GET", "/v1/demo/session").json["signedIn"]  # only the sign-in needs the address


def test_a_founder_hears_when_one_address_uses_up_its_share(make):
    """N3: a header that names the same outside address for everyone looks like one busy visitor."""
    app, told = make(Provider(), Limits(source_spaces_per_day=1)), []
    app.notify.limit = told.append
    Browser(app).sign_in()
    assert Browser(app).call("POST", "/v1/demo/sign-in", {"passcode": PASS}).status == 503 and told == ["source"]
    app, told = make(Provider(), Limits(source_micro_usd=1), db="s.sqlite"), []
    app.spaces._notify = NS(limit=told.append)
    Browser(app).sign_in().say(STORY)
    assert told == ["source"]


def test_guesses_from_one_address_stop_being_answered(make, monkeypatch):
    """N4: after ten wrong passcodes the right one still answered 200, so every guess was still answered."""
    now = [1_000_000.0]
    app = make(Provider())
    app.tries._clock = lambda: now[0]
    b = Browser(app)
    codes = [b.call("POST", "/v1/demo/sign-in", {"passcode": "x" * 20}).status for _ in range(online.GUESSES)]
    assert codes == [403] * online.TRIES + [429] * (online.GUESSES - online.TRIES)
    assert b.call("POST", "/v1/demo/sign-in", {"passcode": PASS}).status == 429
    Browser(app, ip="203.0.113.10").sign_in()
    now[0] += online.TRY_WINDOW
    b.sign_in()


@pytest.mark.parametrize("name", ["X Client", "X-Client:", "é", "X-Client, Y"])
def test_a_header_setting_that_is_no_header_name_stops_the_host(static, name):
    with pytest.raises(StudioConfigError, match="DEMO_IP_HEADER"):
        online.App(origin=ORIGIN, passcode=PASS, secret=HOST_KEY, end_day=END, store=Store(":memory:"), static=static, ip_header=name)


@pytest.mark.parametrize("passcode", ["a" * 20, "ab" * 10, "passcodepasscodepasscode"])
def test_an_easy_passcode_stops_the_host(static, passcode):
    with pytest.raises(StudioConfigError, match="DEMO_PASSCODE"):
        online.App(origin=ORIGIN, passcode=passcode, secret=HOST_KEY, end_day=END, store=Store(":memory:"), static=static)


def test_a_public_host_must_name_its_client_address_header(monkeypatch, tmp_path, static):
    env = {"DEMO_ORIGIN": ORIGIN, "DEMO_PASSCODE": PASS, "DEMO_SECRET": HOST_KEY, "DEMO_DB": str(tmp_path / "c.sqlite"),
           "DEMO_STATIC": str(static), "DEMO_END_DAY": END}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "DEMO_IP_HEADER"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(StudioConfigError, match="DEMO_IP_HEADER"):
        online.create_app()
    monkeypatch.setenv("DEMO_IP_HEADER", "X-Client")
    online.create_app().store.close()
    monkeypatch.setenv("DEMO_SECRET", "short")
    with pytest.raises(StudioConfigError, match="DEMO_SECRET"):
        online.create_app()


def test_one_visitor_cannot_use_up_the_days_ai_budget(make):
    """M1: a space, and all spaces of one address together, may use only a part of the day."""
    app = make(Provider())
    lim, store = app.store.limits, app.store
    assert lim.space_micro_usd * 4 <= lim.source_micro_usd and lim.source_micro_usd * 3 <= lim.day_micro_usd
    mine = [Browser(app).sign_in() for _ in range(12)]
    other = Browser(app, ip="203.0.113.10").sign_in()
    sid = lambda b: store.space_of(b.cookie.split("=")[1])  # noqa: E731
    held = 0
    for b in mine:
        try:
            store.hold(sid(b), 200_000, "here")
            held += 1
        except online.SpendRefused:
            pass
    assert held * 200_000 <= lim.source_micro_usd
    store.hold(sid(other), 200_000, "there")


@pytest.mark.parametrize("fact", [("q_discount_threshold", "7.5", "Discounts above 7.5 percent need approval"),
                                  ("q_sales_order_threshold", "75000.5", "Orders above 75,000.50 need my approval")])
def test_a_limit_with_decimals_goes_to_a_person_and_the_plan_can_still_be_approved(make, monkeypatch, fact):
    """M2: a float in the plan stopped the review, the decision and Try your plan."""
    monkeypatch.setattr(sys.modules[__name__], "FACTS", [*FACTS[:3], fact])
    b = Browser(make(Provider())).sign_in()
    b.say(f"We're Al Noor Trading in Dubai with 2 branches. {fact[2]}.")
    b.say("yes")
    reply = b.say("usual settings")
    assert "Your plan is ready" in reply
    assert b.approve().status == 200
    rows = {r["id"]: r for r in b.call("GET", "/v1/discovery/draft").json["origins"]}
    assert rows[fact[0]]["status"] == "held" and rows[fact[0]]["quote"] == fact[2]


def test_an_approval_written_into_the_database_by_hand_does_not_count(make):
    """M3: the stored approval is a keyed digest of this space, this plan and this price."""
    app = make(Provider())
    b, other = Browser(app).sign_in(), Browser(app).sign_in()
    b.to_plan()
    other.to_plan()
    assert b.approve().status == 200
    sids = [app.store.space_of(x.cookie.split("=")[1]) for x in (b, other)]
    mark = app.store.load(sids[0])[0]["approved"]
    plan = other.call("GET", "/v1/discovery/draft").json["blueprint"]
    for forged in (mark, online.content_digest(plan), f"{online.content_digest(plan)}.{online.PLANNED_DIGEST}", "\ud800"):
        saved, stamp = app.store.load(sids[1])
        app.store.save(sids[1], {**saved, "approved": forged}, stamp)
        app = other.app = make(Provider())
        assert other.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "awaiting"


def test_a_stalled_request_body_is_cut_off(make, monkeypatch):
    """M4: a visitor who sends half a body holds one thread for seconds, not for ever."""
    monkeypatch.setattr(online, "BODY_SECONDS", 0.05)
    cut = threading.Event()

    class Stalled:
        def read(self, _n):
            assert cut.wait(5)
            return b"{"
    r = Browser(make()).call("POST", "/v1/demo/sign-in", b"", CONTENT_LENGTH="500",
                             **{"wsgi.input": Stalled(), "gunicorn.socket": NS(shutdown=lambda _how: cut.set())})
    assert r.status == 400 and r.json == {"error": {"code": "invalid_request"}}


def test_a_body_larger_than_its_route_needs_is_refused_unread(make):
    b = Browser(make()).sign_in()
    for path, size in (("/v1/demo/sign-in", 2_000), ("/v1/discovery/decision", 20_000), ("/v1/discovery/try", 20_000)):
        assert b.call("POST", path, b"", CONTENT_LENGTH=str(size), **{"wsgi.input": None}).status == 413


def test_a_rename_to_the_engines_name_is_dropped_and_the_space_lives_on(make, monkeypatch):
    """L1: the name was filtered in new facts but not in a change waiting for a yes."""
    b = Browser(make(Provider())).sign_in()
    b.say(STORY)
    b.say("yes")
    name = "Frap" + "pe House"
    monkeypatch.setattr(sys.modules[__name__], "FACTS", [("q_company_name", name, f"Our company is called {name}")])
    r = b.send(f"Our company is called {name}.")
    assert r.status == 200 and name.encode() not in r.raw and b"RUN_ERROR" not in r.raw
    assert online.WORDS["en"]["left_out"][:10].encode() in r.raw
    assert b.app.store.load(b.app._sid({"HTTP_COOKIE": b.cookie}))[0]["session"]["turns"] == 2  # the turn was saved
    assert b.call("GET", "/v1/demo/session").status == 200
    b.app = make(Provider())
    assert b.call("GET", "/v1/demo/session").status == 200 and b.to_plan()


def test_the_engines_name_in_a_first_answer_is_left_out_and_the_question_stays(make, monkeypatch):
    """N2: a new fact with the name is left out and said so; a plain typed answer is asked again."""
    ai = Provider()
    b = Browser(make(ai)).sign_in()
    b.say("hello")
    name = "Frap" + "pe House"
    monkeypatch.setattr(sys.modules[__name__], "FACTS", [("q_company_name", name, f"company called {name}"), FACTS[1]])
    def told(text):
        r = b.send(text)
        assert r.status == 200 and b"RUN_ERROR" not in r.raw and name.encode() not in r.raw
        session = b.app.store.load(b.app._sid({"HTTP_COOKIE": b.cookie}))[0]["session"]
        assert "q_company_name" not in session["answers"] and session["current"] == "q_company_name"
        return r, session

    ai.fail = ProviderNotReached("down")  # a short message is then read by code
    for text in (name, "Frap\u200bpe House"):
        told(text)
    ai.fail = None
    r, session = told(f"We are a company called {name} in Dubai.")
    assert online.WORDS["en"]["left_out"][:10].encode() in r.raw and "q_country" in session["answers"]
    assert b.call("GET", "/v1/discovery/draft").status == 200


def test_start_again_is_not_undone_by_a_request_that_still_holds_the_old_space(make):
    """L2: the old object saved its answers and approval back."""
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    old = next(iter(b.app.spaces._open.values()))
    assert b.call("POST", "/v1/demo/restart", {}).status == 200
    old._save()
    assert b.app.store.load(old.sid) == (None, None)
    with pytest.raises(online.Refused):
        b.app._hold(old)
    assert not old.busy.locked()
    b.say("hello")  # the new space works


def test_a_request_during_start_again_never_brings_the_old_answers_back(make, monkeypatch):
    """N5: a request between "forget the space" and "erase its answers" rebuilt the space from the old answers."""
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    assert b.approve().status == 200
    store, erase, asked = b.app.store, b.app.store.erase, []

    def slow_erase(sid):
        other = Browser(b.app)
        other.cookie = b.cookie
        t = threading.Thread(target=lambda: asked.append(other.call("GET", "/v1/discovery/draft").json))
        t.start()
        t.join(0.3)  # it waits, or it already has its answer
        erase(sid)
        asked.append(t)
    monkeypatch.setattr(store, "erase", slow_erase)
    assert b.call("POST", "/v1/demo/restart", {}).status == 200
    next(x for x in asked if isinstance(x, threading.Thread)).join(10)
    assert b.call("GET", "/v1/discovery/draft").json == {"status": "incomplete"} and {"status": "incomplete"} in asked
    assert b.call("POST", "/v1/discovery/try", {"amount": "80000"}).status == 409


def test_a_phone_or_email_typed_as_an_answer_is_hidden_and_the_plan_stays_the_same(make, monkeypatch):
    """N7: the notice says phone numbers and emails are hidden; only the words beside an answer were. The value is hidden
    at once, not only in the database, so the plan and its approval are the same after a restart."""
    name, both = "Mona 0501234567", "Mona 0501234567 mona@example.test"
    monkeypatch.setattr(sys.modules[__name__], "FACTS", FACTS[1:])
    ai = Provider()
    b = Browser(make(ai)).sign_in()
    b.say("hello")
    ai.fail = ProviderNotReached("down")
    b.say(name)  # read by code, without the AI
    ai.fail = None
    b.say("We are in Dubai with 2 branches. Orders above 75,000 need my approval.")
    b.say("yes")
    b.say("usual settings")
    space = next(iter(b.app.spaces._open.values()))
    next(iter(space._sessions.values()))[0].pending["q_company_name"] = {"name_en": both, "name_ar": both}
    space._save()
    stored = json.dumps(b.app.store.load(space.sid)[0])
    assert "Mona" in stored and "1234567" not in stored and "mona@example.test" not in stored
    del next(iter(space._sessions.values()))[0].pending["q_company_name"]
    space._save()
    before = b.call("GET", "/v1/discovery/draft").json["blueprint"]
    assert "1234567" not in json.dumps(before) and b.approve().status == 200
    b.app = make(Provider())
    assert b.call("GET", "/v1/discovery/draft").json["blueprint"] == before
    assert b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "approved"


def test_an_open_question_about_an_amount_is_stored_with_phones_hidden_and_comes_back(make):
    b = Browser(make(Provider())).sign_in()
    b.say(STORY)
    space = next(iter(b.app.spaces._open.values()))
    limit, phone = "q_sales_order_threshold", "+971 50 123 4567"
    next(iter(space._sessions.values()))[0].offers[limit] = {"typed": [phone, "90,000"], "values": [90000], "quote": "90,000 or " + phone, "around": ["", ""]}
    next(iter(space._sessions.values()))[0].doubts[limit] = ["90,000", phone]
    space._save()
    row = b.app.store.load(space.sid)[0]["session"]
    kept = row["offers"][limit]
    assert row["doubts"][limit][0] == "90,000" and "123 4567" not in json.dumps(row)
    assert "123 4567" not in json.dumps(kept) and kept["typed"][1] == "90,000" and kept["values"] == [90000]
    b.app = make(Provider())
    b.answers()  # the saved chat opens again
    assert next(iter(next(iter(b.app.spaces._open.values()))._sessions.values()))[0].offers[limit]["values"] == [90000]


@pytest.mark.parametrize("text", [*PRIVATE, *PRIVATE_GROUPED, *SAID_PRIVATE])
def test_a_private_number_beside_a_limit_is_in_no_reply_and_in_nothing_that_is_saved(make, tmp_path, text):
    """End to end: typed beside the list, below the question which amount holds and after the yes, then looked for in the database file, however it is grouped."""
    language, digits = ("ar" if any("\u0600" < c < "\u06ff" for c in text) else "en"), "".join(str(int(c)) for c in text if c.isdigit())
    b, replies = Browser(make(stand_in)).sign_in(), []

    def say(words):
        replies.append("".join(json.loads(x[6:]).get("delta", "") for x in b.send(words, HTTP_ACCEPT_LANGUAGE=language).raw.decode().splitlines() if x.startswith("data: ")))
    for words in (SAMPLE[language], text, "I'd be happier with 90,000", text, "keep it", "yes", text):
        say(words)
    space = next(iter(b.app.spaces._open.values()))
    saved = json.dumps(b.app.store.load(space.sid), ensure_ascii=False, default=str) + "".join(replies)
    saved += "".join(f.read_bytes().decode("utf-8", "ignore") for f in tmp_path.glob("d.sqlite*"))
    plain = re.sub(r"(?<=\d)[,. \u066c\u00a0_\u2010-\u2015-]{1,3}(?=\d)", "", saved.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")))
    assert "75,000" in saved and digits not in plain and f"{int(digits):,}" not in saved
    assert b.answers()["q_sales_order_threshold"]["values"] == {"q_sales_order_threshold": 75000}


def test_registration_numbers_are_answers_and_stay_as_typed(make):
    b = Browser(make(Provider())).sign_in()
    b.say(STORY)
    space = next(iter(b.app.spaces._open.values()))
    session = next(iter(space._sessions.values()))[0]
    session.answers["q_vat_number"] = {"values": {"vat_number": "300000000000003"}, "source": "owner", "status": "confirmed"}
    space._save()
    assert b.app.store.load(space.sid)[0]["session"]["answers"]["q_vat_number"]["values"] == {"vat_number": "300000000000003"}


def test_a_new_passcode_ends_every_session(make):
    """L3"""
    b = Browser(make()).sign_in()
    app = make()
    assert Browser(app).call("GET", "/v1/demo/session", HTTP_COOKIE=b.cookie).json["signedIn"] is True
    app = online.App(origin=ORIGIN, passcode=PASS + "-new", secret=HOST_KEY, end_day=END, store=app.store, static=app.static)
    assert Browser(app).call("GET", "/v1/demo/session", HTTP_COOKIE=b.cookie).json == {"signedIn": False}


def test_phones_and_addresses_in_the_owners_words_are_not_stored(make):
    """L5: the AI never sees them; an answer read without the AI, a request for a person and the conversation could hold them."""
    b = Browser(make(Provider())).sign_in()
    b.say(STORY)
    space = next(iter(b.app.spaces._open.values()))
    session = next(iter(space._sessions.values()))[0]
    words = "in Dubai, call +971 50 123 4567 or mona@example.test"
    session.answers["q_country"]["quote"] = words
    session.flag("outside_request", None, words)
    space._keep(("owner", words))
    space._save()
    stored = json.dumps(b.app.store.load(space.sid)[0])
    assert stored.count("in Dubai, call") == 3 and "123 4567" not in stored and "mona@example.test" not in stored
    assert session.answers["q_country"]["quote"] == words  # only the stored copy
    b.app = make(Provider())  # and it still reads back
    shown = b.conversation()["turns"][-1]["text"]
    assert "in Dubai, call" in shown and "123 4567" not in shown and "mona@example.test" not in shown
    b.say("yes")
    assert "Your plan is ready" in b.say("usual settings")


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_the_notice_says_when_answers_are_deleted_and_what_is_hidden(lang):
    """L4: the notice and the setting cannot drift."""
    notice = json.loads((online.P.REPO / "web/app/messages" / f"{lang}.json").read_text(encoding="utf-8"))["demo"]["notice"]["keep"]["text"]
    days = str(Limits().keep_days)
    said = {"en": [f"Deleted {days} days after your last visit, or at once with Start again or Sign out.", "Backups keep them for 7 more days.",
                   f"address until {days} days after your last visit, even after Start again or Sign out."],
            "ar": [f"نحذفها بعد {days} يومًا من آخر زيارة لك، أو فورًا", "وتبقى في النسخ الاحتياطية 7 أيام أخرى.", f"حتى مرور {days} يومًا على آخر زيارة لك"]}
    assert all(line in notice for line in said[lang])


def test_the_words_go_at_once_and_the_scrambled_address_goes_with_the_row(make):
    """What the notice and ADR-0141 item 6 say: Start again and Sign out delete the words at once; the digest of the address
    stays with the row, because its AI cost counts for the address, and goes 30 days after the last visit."""
    app = make(Provider())
    last = app.store._now()
    app.store._clock = lambda: last
    one, two = Browser(app).sign_in(), Browser(app).sign_in()
    one.say(STORY), two.say(STORY)
    rows = lambda: app.store._db.execute("SELECT answers IS NOT NULL, practice IS NOT NULL, stamp IS NOT NULL, length(source) FROM spaces").fetchall()  # noqa: E731
    assert [r[0] for r in rows()] == [1, 1]
    assert one.call("POST", "/v1/demo/restart", {}).status == 200 and two.call("POST", "/v1/demo/sign-out", {}).status == 200
    assert rows() == [(0, 0, 0, 64)] * 2 and "127.0.0.1" not in "".join(app.store._db.iterdump())
    app.store._clock, app._purged = lambda: last + Limits().keep_days * 86_400 - 1, 0
    assert one.call("GET", "/healthz").status == 200 and len(rows()) == 2
    app.store._clock, app._purged = lambda: last + Limits().keep_days * 86_400, 0
    assert one.call("GET", "/healthz").status == 200 and rows() == []


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_the_screen_says_how_many_messages_come_back(lang):
    """The words and the setting cannot drift."""
    chat = json.loads((online.P.REPO / "web/app/messages" / f"{lang}.json").read_text(encoding="utf-8"))["demo"]["chat"]
    assert str(online.MAX_TURNS) in chat["older"]


def test_the_ai_connection_of_a_space_serves_this_hosts_made_up_companies_and_no_other(make):
    b = Browser(app := make(Provider()))
    b.sign_in()
    sid = app.store.space_of(b.cookie.partition("=")[2])
    online.SpaceAI(None, f"tnt_demo_{sid}", "usr", 1)
    for other in ("tnt_real", "tnt_demo_synthetic", f"tnt_demo_{sid}x", f"xtnt_demo_{sid}", f"tnt_demo_{sid}\n", "tnt_demo_"):
        with pytest.raises(ValueError):
            online.SpaceAI(None, other, "usr", 1)


@pytest.mark.parametrize("around,kept", [
    (["We are Al Noor, call 0501234567, ", " with 2 branches"], ["We are Al Noor, call [pd:number], ", " with 2 branches"]),
    (["We are Al Noor, mail a", "@example.com please"], None)])
def test_the_rest_of_the_owners_sentence_is_stored_with_phones_and_mails_hidden(around, kept):
    words = {"quote": "b" if kept is None else "in Dubai", "around": list(around)}
    online._mask_words(words)
    assert words.get("around") == kept and "0501234567" not in json.dumps(words)


def test_the_marks_of_the_owners_own_words_stay_out_of_the_conversation(make):
    """`talk.py` marks the owner's words for the stream check; the stored conversation is the text the judge saw."""
    b = Browser(make(Provider()))
    b.sign_in()
    b.say("hello")
    reply = b.say(STORY)
    turns = b.conversation()["turns"]
    assert "Al Noor Trading" in reply and turns[-1]["text"] == reply and "\ufdd0" not in json.dumps(turns, ensure_ascii=False)


SECOND = "import sqlite3, sys; sqlite3.connect(sys.argv[1], timeout=0).execute('BEGIN EXCLUSIVE'); print('taken')"


def test_nothing_in_the_service_opens_the_database_file_a_second_time(make, tmp_path):
    """The lock is the process's own: the system drops it when any code here opens and closes the file, and a second process
    would get in. So after every route has answered, the file still cannot be taken."""
    def second():
        r = subprocess.run([sys.executable, "-c", SECOND, str(tmp_path / "d.sqlite")], capture_output=True, text=True)
        return r.stdout.strip() or r.stderr.strip().splitlines()[-1]
    app, called = make(Provider()), set()
    b = Browser(app)
    plain = b.call

    def call(method, path, *more, **env):
        called.add((method, path))
        return plain(method, path, *more, **env)
    b.call = call
    b.sign_in()
    b.to_plan()
    b.next(), b.conversation()
    assert b.call("GET", "/v1/discovery/draft").status == b.approve().status == 200
    made = b.call("GET", "/v1/demo/practice").json
    assert b.call("POST", "/v1/demo/practice/release", {"ids": [made["held"][0]["id"]], "planDigest": made["planDigest"]}).status == 200
    for path in ("/healthz", "/demo/", "/v1/demo/session", "/v1/demo/records", "/v1/demo/figures", "/v1/demo/reminders", "/v1/demo/tools", "/v1/demo/accountant",
                 "/v1/demo/company"):
        assert b.call("GET", path).status == 200, path
    for path, body in (("/v1/demo/ask", {"text": "who owes us money", "lang": "en"}), ("/v1/demo/search", {"role": "owner", "text": "trading"}), ("/v1/discovery/try", {"kind": "sales_order", "amount": "80,000"}),
                       ("/v1/demo/restart", {}), ("/v1/demo/sign-out", {})):
        assert b.call("POST", path, body).status == 200, path
    app._purged = 0
    assert b.call("GET", "/healthz").status == 200  # it deletes old spaces too
    source = (P.REPO / "services/studio/online.py").read_text(encoding="utf-8")
    routes = set(re.findall(r'\("(GET|POST)", "(/v1/[a-z/-]+)"\): ', source)) | {("GET", f"/v1/demo/{p}") for p in online.online_practice.PARTS}
    assert len(routes) >= 17 and routes <= called, routes - called
    assert second() == "sqlite3.OperationalError: database is locked"
    (tmp_path / "d.sqlite").read_bytes()
    assert second() == "taken"  # this is what one such line would do
