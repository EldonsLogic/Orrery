"""WEB-062, ADR-0141 item 7: payment reminders and typed questions in the online judge demo. Each rule has a test that fails
without it. What a draft or an answer says: test_practice_reminders.py and test_practice_ask.py."""
from __future__ import annotations

import json
import threading
import time

import pytest

from services.datasets.plan_month import sample_month
from services.gateway.router import ProviderResponse
from services.studio import online, online_answers, online_practice, pace
from services.studio.demo_ai import MODEL
from services.studio.online_store import Limits
from services.studio.practice import ask as practice_ask
from services.studio.practice.reminders import reminders
from test_online import ORIGIN, STORY, Browser, Provider, make, static  # noqa: F401  (fixtures)
from test_online_approvals import kept, release, waiting
from test_online_limits import still
from test_online_practice import PATH, RECORDS, approved, full, refused, sid, until

REMINDERS, ASK = "/v1/demo/reminders", "/v1/demo/ask"
OPEN = "how much money do we make"  # the code has each of these words and still finds no question, so the AI may choose
MORE = ("now", "currently", "altogether", "overall", "monthly", "please")  # words that change nothing, for questions that are not the same


class Chooser(Provider):
    """The interview's AI, which also picks `says` for a question. `picked` are the requests for a pick. A pick that is about customers or
    suppliers alone is a button (practice/sides.py), so the example is the VAT, which has both."""

    def __init__(self, says='{"id": "vat_month"}'):
        super().__init__()
        self.says, self.picked = says, []

    def __call__(self, route, request, ctx):
        if request.payload["system"] != practice_ask.CHOOSE:
            return super().__call__(route, request, ctx)
        self.picked.append(request)
        self.inside.set()
        if self.gate:
            assert self.gate.wait(60)
        if isinstance(self.says, Exception):
            raise self.says
        return ProviderResponse(output=self.says, model_id=MODEL, input_tokens=600, output_tokens=60)


def asks(b, text=None, lang="en", **more):
    env = {k: more.pop(k) for k in list(more) if k.startswith("HTTP_") or k.startswith("CONTENT_")}
    return b.call("POST", ASK, {**({"text": text} if text is not None else {}), "lang": lang, **more}, **env)


def count(b, what="messages"):
    return b.app.store._db.execute(f"SELECT {what} FROM spaces WHERE id = ?", (sid(b),)).fetchone()[0]


def plan_of(b):
    return b.app.spaces.get(sid(b)).approved_plan()


# ---- reminders
def test_the_drafts_are_those_of_the_practice_company_as_it_is_now(make):
    b = approved(make(Provider()))
    plan, month = plan_of(b), sample_month(plan_of(b))
    given = {"approved_digest": online.content_digest(plan)}
    first = b.call("GET", REMINDERS)
    assert first.status == 200 and first.json == reminders(plan, month, [], **given) and first.json["empty"]["reason"] == "none_entered"
    assert first.headers["Cache-Control"] == "no-store"
    invoices = [i for i in waiting(b) if i.startswith("INV-")]
    assert release(b, *invoices).status == 200
    now = b.call("GET", REMINDERS).json
    assert now == reminders(plan, month, invoices, **given) and now["ahead"]
    then = b.call("GET", REMINDERS, QUERY_STRING=f"on={now['ahead']}").json
    assert then == reminders(plan, month, invoices, now["ahead"], **given) and then["lookAhead"] is True and then["drafts"]
    rows = {r["id"]: r for r in b.call("GET", RECORDS).json["rows"]["sales_invoice"]}
    assert all(d["amount"] == rows[d["invoice"]]["outstanding_amount"]["value"] for d in then["drafts"])


@pytest.mark.parametrize("query", ["on=", "on", "on=2026-13-01", "on=2020-01-01", "on=2026-11-05%20", "on=%ff", "on=tomorrow"])
def test_a_day_that_cannot_be_shown_is_refused_in_words_and_never_read_as_no_day(make, query):
    b = approved(make(Provider()))
    r = b.call("GET", REMINDERS, QUERY_STRING=query)
    assert refused(r, 409, "PRACTICE-DATE") and "practice month ends" in r.json["error"]["message"]["en"]


@pytest.mark.parametrize("query", ["on=2026-11-05&on=2026-11-06", "off=1", "on=2026-11-05&x=1", "&".join("on=1" for _ in range(50))])
def test_another_question_than_one_day_is_refused(make, query):
    b = approved(make(Provider()))
    assert b.call("GET", REMINDERS, QUERY_STRING=query).status == 400


# ---- questions
def test_an_answer_shows_the_figures_of_the_pages_and_follows_an_approval(make):
    b = approved(make(ai := Chooser()))
    was = count(b)
    before = asks(b, "sales this month").json
    assert before["kind"] == "answer" and before["by"] == "code" and before["figure"]["amount"] == "0.00"
    assert release(b, *waiting(b)).status == 200
    now, home = asks(b, "sales this month"), b.call("GET", "/v1/demo/figures").json["home"]
    assert now.json["figure"] == next(k["value"] for k in home["kpis"] if k["id"] == "sales_month") and now.headers["Cache-Control"] == "no-store"
    assert asks(b, question="sales_month").json == now.json and asks(b, question="receivables", lang="ar").json["title"] != ""
    assert ai.picked == [] and count(b) == was + 2  # the first company and the approval; no question of these


def test_the_ai_only_names_a_question_and_reads_no_name_or_figure_of_the_company(make):
    b = approved(make(ai := Chooser()))
    was, spent = count(b), b.app.store.spent(sid(b))
    b.call("GET", PATH)
    month = sample_month(plan_of(b))
    ours = [r["name"]["en"].split(" LLC")[0] for r in (month["suppliers"][0], month["items"][1])]
    out = asks(b, f"{OPEN} INV-0003x, call 0501234567 or mail ahmed.saleh@example.com, IBAN AE070331234567890123456?").json
    assert out["kind"] == "unsure" and "figure" not in out and out["near"][0] == {"question": "vat_month"}  # words that nobody has: the pick is the first button
    assert asks(b, f"{OPEN} for Al Khaima?").json["title"] == practice_ask.WORDS["en"]["cannot.one"]  # one customer: no figure of the company
    assert asks(b, f"{OPEN} for {ours[0]} and {ours[1]}").json["kind"] == "cannot"  # a supplier, an item: the AI isn't asked
    assert count(b) == was + 1 and count(b, "picks") == 2 and b.app.store.spent(sid(b)) > spent  # the company; the two questions the AI read
    request, named = ai.picked
    assert "customer" in named.payload["user"] and "khaima" not in named.payload["user"].casefold()
    assert set(json.loads(request.payload["user"])) == {"question", "ids"} and request.max_output_tokens == 1000
    sent = json.dumps(request.payload, ensure_ascii=False)
    assert not any(x.casefold() in sent.casefold() for x in ("Khaima", "0501234567", "ahmed", "saleh", "example.com", "0331234567890123456", "AE07", "Al Noor", "0.00", *ours))


@pytest.mark.parametrize("says", ['{"id": "none"}', '{"id": "delete_everything"}', "not json", '{"id": "vat_month", "x": 1}', None, RuntimeError("down")])
def test_whatever_the_ai_says_the_answer_is_one_of_ours(make, says):
    b = approved(make(Chooser(says)))
    out = asks(b, OPEN)
    assert out.status == 200 and out.json["kind"] == "unsure" and len(out.json["near"]) == 3


def test_what_the_ai_names_is_the_first_button_also_for_words_that_say_nothing_and_a_joke_costs_no_pick(make):
    b = approved(make(ai := Chooser('{"id": "best_item"}')))
    assert [n["question"] for n in asks(b, "What was that again?").json["near"]] == ["best_item", "sales_month", "waiting"] and count(b, "picks") == 1
    out = asks(b, "Tell me a joke").json
    assert (out["kind"], out["text"]) == ("cannot", practice_ask.WORDS["en"]["cannot.outside"]) and count(b, "picks") == len(ai.picked) == 1


def test_without_the_ai_and_after_the_days_messages_the_visitor_chooses(make):
    b = approved(make(Provider()))
    b.app = make()  # the same visitor, on a host without the AI
    assert asks(b, OPEN).json["kind"] == "unsure"
    b = approved(make(ai := Chooser(), Limits(messages_per_day=4), db="two.sqlite"))  # three for the plan, one for the company
    assert b.call("GET", PATH).status == 200
    out = asks(b, OPEN)
    assert out.status == 200 and out.json["kind"] == "unsure" and out.json["aiLimit"] is True and ai.picked == []
    assert asks(b, "sales this month").json["kind"] == "answer"  # code goes on answering


@pytest.mark.parametrize("body", [{}, {"text": "sales"}, {"text": "", "lang": "en"}, {"text": "x" * 301, "lang": "en"}, {"text": "sales", "lang": "fr"},
                                  {"text": "sales", "lang": "en", "question": "overdue"}, {"question": "delete", "lang": "en"},
                                  {"question": "overdue", "lang": "en", "about": "../x"}, {"question": "overdue", "lang": "en", "released": []}, [], b"{"])
def test_anything_but_one_question_is_refused(make, body):
    b = approved(make(ai := Chooser()))
    assert b.call("POST", ASK, body).status == 400 and ai.picked == []


def test_a_question_is_short(make):
    b = approved(make(Provider()))
    assert b.call("POST", ASK, {"text": "x" * online_answers.ASK_BYTES, "lang": "en"}).status == 413
    assert asks(b, "\U0001f600" * 300).status == 200  # the longest one that is allowed still fits


# ---- one question is one pick, and picks have a day's share of their own
@pytest.mark.parametrize("says", ['{"id": "vat_month"}', '{"id": "sales_month"}', '{"id": "none"}', RuntimeError("down")])
def test_a_question_sent_again_after_busy_is_read_by_the_ai_once(make, says):
    b = approved(app := make(ai := Chooser(says)))
    assert b.call("GET", PATH).status == 200
    done = full(app._reads)
    assert [refused(asks(b, OPEN), 429, "busy") for _ in range(4)] == [True] * 4
    done()
    out = asks(b, OPEN).json
    assert len(ai.picked) == 1 and count(b, "picks") == 1 and (out["kind"], out.get("by")) == (("answer", "ai") if "vat" in str(says) else ("unsure", None))
    asks(b, f"{OPEN} today or what")  # other words are another question
    assert len(ai.picked) == 2 and count(b, "picks") == 2


def test_a_pick_is_remembered_for_a_short_time_by_one_judge_and_without_the_words(make):
    app = make(ai := Chooser())
    a, b, clock = approved(app), approved(app, ip="203.0.113.10"), app._clock
    asks(a, f"{OPEN} zebra"), asks(a, f"{OPEN} zebra")
    assert len(ai.picked) == 1 and "zebra" not in repr(vars(app.spaces.get(sid(a))))
    asks(b, f"{OPEN} zebra")
    assert len(ai.picked) == 2  # another judge's question is their own
    app._clock = lambda: clock() + online_answers.PICK_KEPT + 1
    asks(a, f"{OPEN} zebra")
    assert len(ai.picked) == 3


def test_after_the_days_picks_the_ready_questions_go_on_and_the_answer_says_so(make):
    b = approved(make(ai := Chooser(), Limits(picks_per_day=2)))
    assert b.call("GET", PATH).status == 200
    assert [asks(b, f"{OPEN} {w}").json["kind"] for w in MORE[:2]] == ["answer"] * 2
    out = asks(b, f"{OPEN} {MORE[2]}").json
    assert out["kind"] == "unsure" and out["aiLimit"] is True and len(out["near"]) == 3 and len(ai.picked) == 2
    assert "aiLimit" not in asks(b, question="sales_month").json and asks(b, "sales this month").json["kind"] == "answer"
    assert b.call("POST", "/v1/demo/restart", {}).status == 200 and count(b, "picks") == 2  # starting again gives no new ones


def test_questions_never_take_the_days_room_of_an_approval(make):
    """Eight messages a day: three went to the plan and one to the company, so four approvals are left whatever is asked."""
    b = approved(make(ai := Chooser(), Limits(messages_per_day=8)))
    assert b.call("GET", PATH).status == 200 and count(b) == 4
    kinds = [asks(b, f"{OPEN} {w}").json["kind"] for w in MORE]
    assert kinds == ["answer"] * 4 + ["unsure"] * 2 and len(ai.picked) == 4  # messages and picks stay under the day's messages together
    assert refused(b.send("hello"), 429, "daily_limit")  # the chat shares them
    ids = waiting(b)
    assert [release(b, i).status for i in [i for i in ids if i.startswith("INV-")][:4]] == [200] * 4 and count(b) == 8
    assert refused(release(b, waiting(b)[0]), 429, "daily_limit")  # its own limit still holds


def test_an_approval_works_while_the_ai_reads_a_question_of_the_same_judge(make):
    b = approved(make(ai := Chooser('{"id": "waiting"}')))
    assert b.call("GET", PATH).status == 200
    first = [i for i in waiting(b) if i.startswith("INV-")][0]
    before = asks(b, question="waiting").json["figure"]
    ai.inside.clear()
    ai.gate, out = threading.Event(), []
    t = threading.Thread(target=lambda: out.append(asks(b, OPEN)))
    t.start()
    assert ai.inside.wait(60)
    assert release(b, first).status == 200 and b.call("GET", REMINDERS).status == 200 and asks(b, question="overdue").status in (200, 429)
    ai.gate.set()
    t.join(60)
    assert out[0].status == 200 and out[0].json["by"] == "ai"
    assert out[0].json["figure"] == asks(b, question="waiting").json["figure"] != before  # the answer counts the approval made meanwhile


def test_a_judge_is_not_put_away_while_the_ai_reads_their_question(make, monkeypatch):
    app = make(ai := Chooser())
    a, b = approved(app), approved(app, ip="203.0.113.10")
    assert a.call("GET", PATH).status == b.call("GET", PATH).status == 200
    ai.inside.clear()
    ai.gate, out = threading.Event(), []
    t = threading.Thread(target=lambda: out.append(asks(a, OPEN).status))
    t.start()
    assert ai.inside.wait(60)
    monkeypatch.setattr(online, "MAX_RUNTIMES", 1)
    space = app.spaces._open[sid(a)]
    app.spaces.get(sid(b))
    assert app.spaces._open.get(sid(a)) is space and not space.closed
    ai.gate.set()
    t.join(60)
    app.spaces.get(sid(b))
    assert out == [200] and space.closed and sid(a) not in app.spaces._open


@pytest.mark.parametrize("what", ["message", "approval"])
def test_a_judge_is_not_put_away_while_their_message_or_approval_is_at_work(make, monkeypatch, what):
    """With more spaces open than the service keeps in memory: what is being worked out would be thrown away."""
    app = make(Provider())
    a, b = Browser(app).sign_in(), Browser(app, ip="203.0.113.10").sign_in()
    if what == "approval":
        a.to_plan()
    space, there = app.spaces.get(sid(a)), []
    name = {"message": "stream", "approval": "decision"}[what]
    work = getattr(online.Space, name)

    def another_judge_comes(self, *args):
        done = work(self, *args)
        app.spaces.get(sid(b))
        there.append((app.spaces._open.get(sid(a)) is space, space.closed))
        return done
    monkeypatch.setattr(online, "MAX_RUNTIMES", 1)
    monkeypatch.setattr(online.Space, name, another_judge_comes)
    assert (a.send("hello") if what == "message" else a.approve()).status == 200 and there[-1] == (True, False)
    app.spaces.get(sid(b))
    assert space.closed and sid(a) not in app.spaces._open  # then it may go; its answers are kept


# ---- who may ask, and for what
def both(b, **env):
    return b.call("GET", REMINDERS, **env), asks(b, "sales this month", **env)


def test_they_need_a_session_our_origin_and_our_host(make):
    app = make(Provider())
    b = approved(app)
    assert [r.status for r in both(Browser(app))] == [401, 401]
    assert [r.status for r in both(b, HTTP_ORIGIN="https://evil.test")] == [403, 403]
    assert [r.status for r in both(b, HTTP_SEC_FETCH_SITE="cross-site")] == [403, 403]
    assert [r.status for r in both(b, HTTP_HOST="evil.test")] == [421, 421]
    assert asks(b, "sales", HTTP_ORIGIN=None).status == 403 and asks(b, "sales", CONTENT_TYPE="text/plain").status == 400
    assert b.call("POST", REMINDERS, {}).status == b.call("GET", ASK).status == 404
    assert [r.status for r in both(b, HTTP_ORIGIN=ORIGIN)] == [200, 200]


def test_they_open_only_for_the_plan_this_judge_approved(make):
    b = Browser(make(ai := Chooser())).sign_in()
    assert all(refused(r, 409, "not_approved") for r in both(b))
    b.to_plan()
    assert all(refused(r, 409, "not_approved") for r in both(b)) and refused(asks(b, OPEN), 409, "not_approved") and ai.picked == []
    assert b.approve().status == 200 and [r.status for r in both(b)] == [200, 200]
    b.answers()["q_branches"]["values"] = {"branches": 3}  # another plan
    assert all(refused(r, 409, "not_approved") for r in both(b))


def test_the_package_is_asked_with_the_digest_of_the_approval(make, monkeypatch):
    b, seen = approved(make(Provider())), []
    assert b.call("GET", PATH).status == 200  # the company is built, so only the answers are asked for below
    space = b.app.spaces.get(sid(b))
    given = space.given[-1]
    for name in ("reminders", "answer", "ask"):
        monkeypatch.setattr(online_answers, name, lambda *a, approved_digest, **k: seen.append(approved_digest) or {"kind": "answer"})
    monkeypatch.setattr(space, "_given", lambda plan: "the one of the approval")
    both(b), asks(b, question="overdue")
    assert seen == ["the one of the approval"] * 3 and given == online.content_digest(plan_of(b))


def test_nobody_sees_what_another_judge_approved(make):
    app = make(Provider())
    a, b = approved(app), approved(app, ip="203.0.113.10")
    b.answers()["q_company_name"]["values"] = {"name_en": "Other Company", "name_ar": "شركة أخرى"}
    space = app.spaces.get(sid(b))
    space.identity = online.TestPhone(space.tenant, online.SUBJECT)
    assert b.approve().status == 200
    assert release(a, *waiting(a)).status == 200
    assert asks(a, "sales this month").json["figure"]["amount"] != "0.00" == asks(b, "sales this month").json["figure"]["amount"]
    later = b.call("GET", REMINDERS).json
    assert later["empty"]["reason"] == "none_entered" and kept(a)[2] != kept(b)[2]
    assert release(b, *(i for i in waiting(b) if i.startswith("INV-"))).status == 200
    day = b.call("GET", REMINDERS).json["ahead"]
    for judge, mine, other in ((a, "Al Noor Trading", "Other Company"), (b, "Other Company", "Al Noor Trading")):
        said = judge.call("GET", REMINDERS, QUERY_STRING=f"on={day}").raw.decode()
        assert mine in said and other not in said


def test_the_words_of_a_question_are_neither_logged_nor_stored(make, capsys):
    b = approved(make(Chooser()))
    asks(b, f"{OPEN} zebra?"), asks(b, "sales this month zebra")
    lines = capsys.readouterr().err
    assert '"event": "asked"' in lines and "zebra" not in lines
    assert "zebra" not in "\n".join(b.app.store._db.iterdump())


# ---- limits
def test_a_question_for_the_ai_waits_beside_the_chat_messages_and_keeps_nobody_from_the_pages(make):
    ai = Chooser()
    b = approved(make(ai))
    assert b.call("GET", PATH).status == 200
    ai.inside.clear()
    ai.gate, out = threading.Event(), []
    t = threading.Thread(target=lambda: out.append(asks(b, OPEN).status))
    t.start()
    assert ai.inside.wait(60) and not b.app.spaces.get(sid(b)).busy.locked()
    assert b.app.pace._inside["messages"] == 1 and not b.app.pace._inside["all"] and not b.app._line.turn.locked()
    assert b.call("GET", PATH).status == b.call("GET", "/v1/discovery/draft").status == 200  # this judge's pages open too
    assert refused(asks(b, OPEN), 429, "busy") and refused(b.send("hello"), 429, "busy")
    ai.gate.set()
    t.join(60)
    assert out == [200] and not b.app.pace._inside


def test_no_question_goes_to_the_ai_while_something_else_of_this_judge_is_worked_out(make):
    b = approved(make(ai := Chooser()))
    assert b.call("GET", PATH).status == 200
    with b.app.spaces.get(sid(b)).busy:
        assert refused(asks(b, OPEN), 429, "busy")
    assert ai.picked == [] and count(b, "picks") == 0
    assert asks(b, OPEN).status == 200 and len(ai.picked) == 1


def test_both_are_worked_out_one_at_a_time_and_say_so_when_the_line_is_full(make, monkeypatch):
    b = approved(make(Provider()))
    assert b.call("GET", PATH).status == 200
    with b.app._reads.place(), b.app._reads.place(), b.app._reads.place(), b.app._reads.place():
        assert all(refused(r, 429, "busy") for r in both(b))
    assert [r.status for r in both(b)] == [200, 200]


def test_questions_and_reminders_never_stand_in_the_line_of_approvals(make):
    b, new = approved(app := make(Provider())), approved(app, ip="203.0.113.10")
    assert b.call("GET", PATH).status == 200
    done = full(app._reads)  # a crowd of questions
    assert release(b, waiting(b)[0]).status == new.call("GET", PATH).status == 200
    done()
    done = full(app._line)  # a crowd of new companies
    assert [r.status for r in both(b)] == [200, 200]
    done()


def test_both_lines_full_leave_places_for_the_pages_of_everybody_else(make):
    app = make(Provider())
    new, old = ([approved(app, ip=ip) for _ in range(1 + online_practice.WAITING)] for ip in ("203.0.113.77", "203.0.113.78"))
    for b in old:
        assert b.call("GET", PATH).status == 200
    for b in new:
        app.store.keep_practice(sid(b))  # nothing made yet
    said = []
    threads = [threading.Thread(target=lambda b=b, path=path: said.append(b.call("GET", path).status)) for judges, path in ((new, PATH), (old, REMINDERS)) for b in judges]
    with app._line.turn, app._reads.turn:
        for t in threads:
            t.start()
        until(lambda: app.pace._inside["all"] == len(threads))
        assert len(threads) == 8 <= pace.ALL_AT_ONCE - 4
        beside = Browser(app, "203.0.113.79").sign_in()
        assert beside.call("GET", "/v1/demo/next").status == beside.call("GET", "/v1/discovery/draft").status == 200
    for t in threads:
        t.join(60)
    assert said == [200] * 8


def test_a_room_full_of_questions_leaves_places_for_messages_and_approvals(make):
    app = make(Provider())
    b = approved(app)
    assert b.call("GET", PATH).status == 200
    app.pace._inside["questions"] = pace.QUESTIONS_AT_ONCE  # of other judges
    assert refused(asks(b, f"{OPEN} zebra"), 429, "busy")
    assert b.send("hello").status == 200
    app.pace._inside["questions"] -= 1
    assert asks(b, f"{OPEN} zebra").status == 200


def test_a_question_before_the_company_is_made_makes_it_in_the_line_of_companies(make):
    b = approved(app := make(Provider()))
    done = full(app._line)
    assert all(refused(r, 429, "busy") for r in both(b))
    done()
    done = full(app._reads)
    assert asks(b, "sales this month").status == 200 and kept(b)[0]
    done()


def test_four_visitors_who_never_stop_asking_keep_no_other_judge_from_approving(make):
    app = make(Provider())
    crowd, judge = [approved(app, ip="203.0.113.66") for _ in range(4)], approved(app)
    for b in (*crowd, judge):
        assert b.call("GET", PATH).status == 200
    stop, asked = threading.Event(), []

    def go_on(b):
        while not stop.is_set():
            asked.append(asks(b, question="best_item").status)
    threads = [threading.Thread(target=go_on, args=(b,)) for b in crowd]
    for t in threads:
        t.start()
    try:
        assert [release(judge, i).status for i in [i for i in waiting(judge) if i.startswith("INV-")][:3]] == [200] * 3
    finally:
        stop.set()
        for t in threads:
            t.join(60)
    assert asked.count(200) >= 1 and set(asked) <= {200, 429}


def test_one_visitor_and_one_address_have_a_measured_share_of_questions(make, monkeypatch):
    app = still(make(Provider()))
    a, b = approved(app), approved(app)  # at one address
    app.now += 1000
    monkeypatch.setattr(online_answers.Answers, "_worked_out", lambda self, space, make: (200, {"kind": "answer"}))
    most, each = pace.WORK_SPACE[0], 1 / pace.WORK_SPACE[1]
    assert [r.status for _ in range(most // 2) for r in both(a)] == [200] * most  # both count
    assert all(refused(r, 429, "busy") for r in both(a)) and a.call("GET", PATH).status == 200
    assert [r.status for r in both(b)] == [200, 200]  # the judge beside them
    app.now += each
    assert [r.status for r in both(a)] == [200, 429]
    monkeypatch.setattr(pace, "WORK_ADDRESS", (3, 0.0))
    app.pace = pace.Pace(lambda: app.now)
    c = approved(app, ip="203.0.113.10")
    assert [r.status for judge in (a, b) for r in both(judge)] == [200, 200, 200, 429] and [r.status for r in both(c)] == [200, 200]


# ---- signing out and starting again, while a question or a message waits for the AI
@pytest.mark.parametrize("path", ["/v1/demo/sign-out", "/v1/demo/restart"])
@pytest.mark.parametrize("waits", ["question", "message"])
def test_leaving_works_at_once_and_what_the_ai_says_later_is_thrown_away(make, path, waits):
    app = make(ai := Chooser())
    b = approved(app)
    assert b.call("GET", PATH).status == 200
    was, space = b.cookie, sid(b)
    ai.inside.clear()
    ai.gate, out = threading.Event(), []
    t = threading.Thread(target=lambda: out.append(asks(b, f"{OPEN} zebra") if waits == "question" else b.send("We sell zebra shoes in Dubai")))
    t.start()
    assert ai.inside.wait(60)
    began = time.monotonic()
    r = b.call("POST", path, {})
    assert r.status == 200 and time.monotonic() - began < 2 and app.store.practice(space) == (None,) * 4
    b.cookie = was
    signed_in = path.endswith("restart")
    assert b.call("GET", "/v1/demo/session").json == {"signedIn": signed_in} and b.call("GET", "/v1/demo/conversation").status == (200 if signed_in else 401)
    ai.gate.set()
    t.join(60)
    assert app.store.load(space) == (None, None) and app.store.practice(space) == (None,) * 4
    assert "zebra" not in "\n".join(app.store._db.iterdump()) and not app.pace._inside
    if signed_in:
        assert b.conversation()["turns"] == [] and b.say("hello")
    else:
        assert out[0].status == (401 if waits == "message" else 429) and b"zebra" not in out[0].raw  # a 429 asks again, and hears 401


@pytest.mark.parametrize("path", ["/v1/demo/sign-out", "/v1/demo/restart"])
def test_what_the_ai_says_late_about_the_kind_of_business_is_thrown_away_too(make, path):
    """The same rule in the interview itself, at its question about the business, which the judge answers in their own words."""
    app = make(ai := Chooser())
    b = Browser(app).sign_in()
    b.say(STORY)
    assert "What kind of business do you run?" in b.say("yes")
    space, ai.gate, before = sid(b), threading.Event(), len(ai.calls)
    ai.inside.clear()
    t = threading.Thread(target=lambda: b.send("We repair zebra bikes"))
    t.start()
    assert ai.inside.wait(60) and len(ai.calls) > before and b.call("POST", path, {}).status == 200
    ai.gate.set()
    t.join(60)
    assert app.store.load(space) == (None, None) and "zebra" not in "\n".join(app.store._db.iterdump())


def test_no_limit_holds_up_signing_out(make, monkeypatch):
    app = still(make())
    b = Browser(app).sign_in()
    while b.call("GET", "/v1/demo/next").status == 200:
        pass
    assert b.call("POST", "/v1/demo/restart", {}).status == 429
    assert b.call("POST", "/v1/demo/sign-out", {}).status == 200 and b.call("GET", "/v1/demo/session").json == {"signedIn": False}


def test_a_request_that_was_let_in_just_before_signing_out_opens_no_new_space(make, monkeypatch):
    app = make(Provider())
    b = Browser(app).sign_in()
    b.say("hello")
    space, get, was = sid(b), app.spaces.get, b.cookie

    def late(ident):  # the visitor signs out between the check of the cookie and this line
        monkeypatch.setattr(app.spaces, "get", get)
        assert Browser.call(b, "POST", "/v1/demo/sign-out", {}).status == 200
        b.cookie = was
        return get(ident)
    monkeypatch.setattr(app.spaces, "get", late)
    assert b.send("We are Zebra Trading").status == 401
    assert app.store.load(space) == (None, None) and space not in app.spaces._open


def test_nothing_is_written_between_the_end_of_a_visit_and_its_deletion(make, monkeypatch):
    app = make(Provider())
    b = Browser(app).sign_in()
    b.say("hello")
    space, save, left = sid(b), app.store.save, []

    def slow(*a):  # the visitor leaves while the answers are being written
        t = threading.Thread(target=lambda: left.append(b.call("POST", "/v1/demo/sign-out", {}).status))
        t.start()
        time.sleep(0.1)
        save(*a)
        left.append(t)
    monkeypatch.setattr(app.store, "save", slow)
    b.send("We are Zebra Trading")
    next(x for x in left if isinstance(x, threading.Thread)).join(10)
    assert 200 in left and app.store.load(space) == (None, None)


def test_a_company_that_cannot_be_made_says_why(make, monkeypatch):
    def none(plan):
        raise ValueError("no month")
    monkeypatch.setattr(online_practice, "sample_month", none)
    monkeypatch.setattr(online_answers, "sample_month", none)
    b = approved(make(ai := Chooser()))
    assert all(refused(r, 409, "PRACTICE-MONTH") for r in both(b)) and refused(asks(b, OPEN), 409, "PRACTICE-MONTH") and ai.picked == []


def test_the_engines_name_never_leaves(make, monkeypatch):
    b = approved(make(Provider()))
    monkeypatch.setattr(online_answers, "ask", lambda *a, **k: {"kind": "answer", "text": "ERPNext"})
    assert asks(b, "sales this month").status == 500
