"""WEB-062: a typed number that can be read in two ways is not used, and the chat says how to write it: without the AI, with
it and while it is down, in both languages. A limit with a fraction never leaves a looser one in the plan."""
from __future__ import annotations

import json
import threading

import pytest

from services.studio import apphost
from test_apphost import TOKEN, draft, say
from test_apphost_decide import body_for, decide, enrolled, fresh, serve, view
from test_apphost_free_text import ScriptedAI, session
from test_apphost_try import finish_with, tried

LIMIT, DISCOUNT, ORDERS = "q_sales_order_threshold", "q_discount_threshold", "q_po_threshold"
FORM = {lang: words["number_form"] for lang, words in apphost.LABELS.items()}


def started(ai=None):
    srv = apphost.make_server(port=0, token=TOKEN, **({"ai": ai} if ai else {}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


@pytest.fixture()
def plain():
    srv = started()
    yield srv
    srv.shutdown()
    srv.server_close()


@pytest.fixture()
def ai():
    return ScriptedAI()


@pytest.fixture()
def talking(ai):
    srv = started(ai)
    yield srv
    srv.shutdown()
    srv.server_close()


def at(srv, qid):
    """The chat with `qid` as the last open question."""
    say(srv, "hello")
    s, iv = session(srv), srv.deps.runtime.interviewer
    for q, values in (("q_company_name", {"name_en": "Al Noor", "name_ar": "النور"}), ("q_country", {"country": "ae"})):
        s.answers[q] = {"values": values, "source": "owner", "status": "confirmed", "quote": "typed"}
    iv.use_defaults(s)
    s.answers.pop(qid, None)
    s.retries.pop(qid, None)
    s.state = "asking"
    iv.advance(s)
    assert s.current == qid
    return s


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("qid,typed,shown", [(DISCOUNT, "7,5", "7,5"), (LIMIT, "1000,50", "1000,50"), (ORDERS, "١٠٠٠،٥٠", "1000,50"),
                                             ("q_customer_terms", "1,5", "1,5"), (LIMIT, "50.000", "50.000")])
def test_without_the_ai_the_question_comes_back_with_how_to_write_the_number(plain, lang, qid, typed, shown):
    s = at(plain, qid)
    for _ in range(5):  # as often as it takes: it never falls back to the usual setting
        reply = say(plain, typed, locale=lang)
        assert FORM[lang].format(number=shown) in reply and apphost.LABELS[lang]["retry"] in reply
        assert s.current == qid and qid not in s.answers
    say(plain, "8", locale=lang)
    assert s.answers[qid]["values"] == {qid: 8}


@pytest.mark.parametrize("claimed", [75, 7.5])
def test_with_the_ai_no_reading_of_it_is_taken(talking, ai, claimed):
    text = "We have 3 branches and I approve discounts above 7,5"
    ai.on(text, [("q_branches", {"branches": 3}, "3 branches"), (DISCOUNT, {DISCOUNT: claimed}, "discounts above 7,5")])
    say(talking, "hello")
    reply = say(talking, text)
    assert FORM["en"].format(number="7,5") in reply and apphost.LABELS["en"]["left_out"] in reply
    assert session(talking).answers["q_branches"]["values"] == {"branches": 3} and DISCOUNT not in session(talking).answers


def test_with_the_ai_it_is_said_also_when_the_ai_passes_over_it(talking, ai):
    text = "We have 3 branches and I approve discounts above 7,5"
    ai.on(text, [("q_branches", {"branches": 3}, "3 branches")])
    say(talking, "hello")
    assert FORM["en"].format(number="7,5") in say(talking, text)


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_while_the_ai_is_down_the_question_comes_back_too(talking, lang):
    s = at(talking, DISCOUNT)
    for _ in range(5):
        reply = say(talking, "7,5", locale=lang)
        assert apphost.LABELS[lang]["ai_down"] in reply and FORM[lang].format(number="7,5") in reply
        assert s.current == DISCOUNT and DISCOUNT not in s.answers


def test_a_name_with_such_a_number_is_a_name(plain):
    say(plain, "hello")
    reply = say(plain, "Studio 7,5 / ستوديو 7,5")
    assert session(plain).answers["q_company_name"] and FORM["en"].format(number="7,5") not in reply


def test_a_name_with_such_a_number_is_a_name_for_the_ai_too(talking, ai):
    text = "We are Studio 7,5"
    ai.on(text, [("q_company_name", {"name_en": "Studio 7,5", "name_ar": "Studio 7,5"}, "Studio 7,5")])
    say(talking, "hello")
    reply = say(talking, text)
    assert session(talking).answers["q_company_name"]["values"]["name_en"] == "Studio 7,5" and FORM["en"].format(number="7,5") not in reply


def test_a_clear_number_a_list_or_a_first_greeting_gets_no_such_line(plain):
    assert "1000.50" not in say(plain, "hello 7,5")
    s = at(plain, LIMIT)
    assert "1000.50" not in say(plain, "2, 3") and "1000.50" not in say(plain, "1,000.50") and s.answers[LIMIT]["values"] == {LIMIT: 1000.5}


# ---- a limit with a fraction
@pytest.fixture()
def host():
    idn, clock = enrolled()
    srv = serve(idn)
    yield srv, idn, clock
    srv.shutdown()
    srv.server_close()


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("country,qid,typed,shown,kind,key,at_limit,above", [
    ("Saudi Arabia", LIMIT, "1,000.50", "SAR\u00a01,000", "sales_order", "amount", "1000", "1000.01"),
    ("UAE", LIMIT, "0.5", "AED\u00a00", "sales_order", "amount", None, "0.01"),
    ("Egypt", ORDERS, "2,000.25", "EGP\u00a02,000", "purchase_order", "amount", "2000", "2000.01"),
    ("Qatar", DISCOUNT, "7.5", "7%", "discount", "percent", "7", "7.01"),
    ("Qatar", DISCOUNT, "0.5", "0%", "discount", "percent", "0", "0.01")])
def test_the_plan_takes_the_whole_number_below_and_the_chat_says_both(host, lang, country, qid, typed, shown, kind, key, at_limit, above):
    srv, idn, clock = host
    finish_with(srv, country, qid, typed)
    last = say(srv, "thanks", locale=lang)
    words = apphost.LABELS[lang]
    assert words["held"] in last and words["held_limit"].format(said=typed, plan=shown) in last
    row = next(r for r in draft(srv)[1]["origins"] if r["id"] == qid)
    assert (row["status"], row["value"], row["quote"]) == ("held", {"en": shown, "ar": shown}, typed)
    assert decide(srv, body_for(view(srv), code=fresh(idn, clock)))[0] == 200
    if at_limit is not None:
        assert tried(srv, {"kind": kind, key: at_limit})[1]["steps"] == []
    for number in (above, typed):  # what the owner typed waits for an approval too: the plan is never looser than their words
        status, got = tried(srv, {"kind": kind, key: number})
        assert status == 200 and got["steps"]
