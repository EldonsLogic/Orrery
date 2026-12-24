"""WEB-062, ADR-0141 item 7: payment reminders and typed questions in the online judge demo. Each rule has a test that fails
without it. What a draft or an answer says: test_practice_reminders.py and test_practice_ask.py."""
from __future__ import annotations

import json
import threading
import time

import pytest

from services.datasets.plan_month import sample_month
from services.gateway.router import ProviderResponse
from services.studio import online, online_answers, online_practice
from services.studio.demo_ai import MODEL
from services.studio.online_store import Limits
from services.studio.practice import ask as practice_ask
from services.studio.practice.reminders import reminders
from test_online import ORIGIN, Browser, Provider, make, static  # noqa: F401  (fixtures)
from test_online_approvals import kept, release, waiting
from test_online_practice import PATH, RECORDS, approved, refused, sid

REMINDERS, ASK = "/v1/demo/reminders", "/v1/demo/ask"
OPEN = "is business good"  # words the code can't place, so the AI may choose


class Chooser(Provider):
    """The interview's AI, which also picks `says` for a question. `picked` are the requests for a pick."""

    def __init__(self, says='{"id": "sales_month"}'):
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


def count(b):
    return b.app.store._db.execute("SELECT messages FROM spaces WHERE id = ?", (sid(b),)).fetchone()[0]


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
    out = asks(b, f"{OPEN} for Al Khaima, call 0501234567?").json
    assert out["by"] == "ai" and out["question"] == "sales_month" and out["figure"]["amount"] == "0.00"
    assert count(b) == was + 2 and b.app.store.spent(sid(b)) > spent  # the company, and this one
    request, = ai.picked
    assert set(json.loads(request.payload["user"])) == {"question", "ids"} and request.max_output_tokens == 1000
    sent = json.dumps(request.payload, ensure_ascii=False)
    assert not any(x in sent for x in ("Khaima", "0501234567", "Al Noor", "0.00"))


@pytest.mark.parametrize("says", ['{"id": "none"}', '{"id": "delete_everything"}', "not json", '{"id": "sales_month", "x": 1}', None, RuntimeError("down")])
def test_whatever_the_ai_says_the_answer_is_one_of_ours(make, says):
    b = approved(make(Chooser(says)))
    out = asks(b, OPEN)
    assert out.status == 200 and out.json["kind"] == "unsure" and len(out.json["near"]) == 3


def test_without_the_ai_and_after_the_days_messages_the_visitor_chooses(make):
    b = approved(make(Provider()))
    b.app = make()  # the same visitor, on a host without the AI
    assert asks(b, OPEN).json["kind"] == "unsure"
    b = approved(make(ai := Chooser(), Limits(messages_per_day=4), db="two.sqlite"))  # three for the plan, one for the company
    assert b.call("GET", PATH).status == 200
    out = asks(b, OPEN)
    assert out.status == 200 and out.json["kind"] == "unsure" and ai.picked == []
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
    assert ai.inside.wait(60)
    assert b.app.pace._inside["messages"] == 1 and not b.app.pace._inside["all"] and not b.app._line._turn.locked()
    assert b.call("GET", PATH).status == b.call("GET", "/v1/discovery/draft").status == 200  # this judge's pages open too
    assert refused(asks(b, OPEN), 429, "busy") and refused(b.send("hello"), 429, "busy") and b.call("POST", "/v1/demo/restart", {}).status == 429
    ai.gate.set()
    t.join(60)
    assert out == [200] and not b.app.pace._inside


def test_both_are_worked_out_one_at_a_time_and_say_so_when_the_line_is_full(make, monkeypatch):
    b = approved(make(Provider()))
    assert b.call("GET", PATH).status == 200
    with b.app._line.place(), b.app._line.place(), b.app._line.place(), b.app._line.place():
        assert all(refused(r, 429, "busy") for r in both(b))
    assert [r.status for r in both(b)] == [200, 200]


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
