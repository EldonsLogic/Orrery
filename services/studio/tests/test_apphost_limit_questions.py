"""WEB-062: the question about an amount that is not plainly a limit. The table in `limit_sentences.py` was written before the reader; then the
sentences of the review of #1201; then what a yes, a no and another amount do, with an AI that finds nothing, with one that is down and without one."""
from __future__ import annotations

import json

import pytest

from services.studio import apphost
from test_apphost import draft, say
from test_apphost_free_text import ai, at, host, session  # noqa: F401
from test_apphost_limit_certainty import at_question, read, spellings  # noqa: F401
from test_apphost_limits import DISCOUNT, NEEDED, ORDERS, SALES, asked_in, chat, held, value  # noqa: F401
from limit_sentences import DENIES, OTHER, STATES
from interview.catalog import load_catalog
from interview.limits import LIMITS, limits_in
from interview.session import Session, SessionInvalid

EN, AR = apphost.LABELS["en"], apphost.LABELS["ar"]
AED = "AED\u00a0"
BEFORE = pytest.mark.parametrize("before", [{}, {"before": {SALES: 75000}}, {"before": {SALES: 75000}, "waiting": (SALES,)}], ids=["nothing", "confirmed", "waiting"])


def test_the_table_is_large_enough_and_half_of_it_is_arabic():
    rows = [*(t for t, _ in STATES), *DENIES, *OTHER]
    arabic = sum(any("\u0600" < c < "\u06ff" for c in t) for t in rows)
    assert len(set(rows)) == len(rows) == 72 and arabic == 36


@BEFORE
@pytest.mark.parametrize("text", spellings(*DENIES))
def test_an_amount_that_is_denied_exempted_or_somebody_elses_is_asked_about_and_never_listed(text, before):
    sure, unsure = read(text, **before)
    assert not sure and unsure


@BEFORE
def test_what_a_limit_is_said_to_be_is_listed_or_asked_about_with_that_amount(before):
    listed = 0
    for text, right in STATES:
        sure, unsure = read(text, **before)
        assert sure == right and not unsure or not sure and unsure == {q: {v} for q, v in right.items()}, text
        listed += bool(sure)
    assert listed == 10  # of 14


@BEFORE
@pytest.mark.parametrize("text", spellings(*OTHER))
def test_an_amount_about_something_else_is_left_alone(text, before):
    assert read(text, **before) == ({}, {})


# ---- the review's own sentences
@pytest.mark.parametrize("text,new", [(t, n) for text, n in [
    ("raise it by 5,000", 80000), ("increase it by AED 5,000 please", 80000), ("reduce it by 5000", 70000), ("lower it by 10,000", 65000), ("raise the sales limit by 5,000", 80000), ("add 5,000 to the sales limit", 80000),
    ("زود 5000", 80000), ("زودها 5000", 80000), ("نزلها 10,000", 65000), ("ارفع حد البيع بمقدار 5000", 80000)] for t in spellings(text)])
def test_a_change_by_an_amount_is_asked_about_with_the_sum(chat, text, new):  # noqa: F811
    w, lang = (AR, "ar") if any("\u0600" < c < "\u06ff" for c in text) else (EN, "en")
    s = held(chat, **{SALES: 75000})
    reply = say(chat, text, locale=lang)
    assert w["limit_change"].format(limits=w[f"limit_{SALES}"], old=AED + "75,000", value=f"{AED}{new:,}") in reply
    assert value(chat, SALES) == (75000, "confirmed") and not s.pending
    say(chat, "نعم" if lang == "ar" else "yes", locale=lang)
    assert value(chat, SALES) == (new, "confirmed") and not s.offers and s.answers[SALES].get("quote", "") == ""  # the sum is ours, not their words
    assert w["other_currency"].format(currency="AED") not in say(chat, "شكرا" if lang == "ar" else "thanks", locale=lang)
    assert value(chat, SALES) == (new, "confirmed")
    # while the limit still waits: which amount do they want? The list stays as it is
    s = held(chat, **{SALES: 75000})
    s.answers[SALES]["status"] = "proposed"
    reply = say(chat, text, locale=lang)
    assert w["limit_in_list"].split("{")[0] in reply and AED + "75,000" in reply and f"{new:,}" not in reply
    assert value(chat, SALES) == (75000, "proposed") and not s.pending and not s.offers


def test_a_change_by_an_amount_that_gives_no_limit_asks_which_one(chat):  # noqa: F811
    s = held(chat, **{SALES: 75000})
    for text in ("lower it by 80,000", "raise it by 10%"):
        reply = say(chat, text)
        assert "Which number should be the approval limit for sales orders?" in reply and "stays at AED\u00a075,000" in reply, reply
        say(chat, "no")
    assert read("raise the sales limit by 5,000") == ({}, {SALES: {None}}) and value(chat, SALES) == (75000, "confirmed") and not s.offers


@BEFORE
@pytest.mark.parametrize("text", spellings(
    "don't make it 90,000", "no, don't change it to 90,000", "I refuse to approve sales orders above 90,000", "sales orders above 90,000 are exempt from approval", "don't approve sales orders above 90,000",
    "طلبات البيع فوق 90,000 ما تحتاج موافقة", "طلبات البيع فوق 90,000 ما يحتاج لها موافقة", "لم أعد أوافق على طلبات البيع فوق 90,000", "ما ابي اوافق على طلبات البيع فوق 90,000", "ما يحتاج توافق على طلبات البيع فوق 90,000"))
def test_the_denied_amounts_of_the_review(text, before):
    sure, unsure = read(text, **before)
    assert not sure and (unsure == {SALES: {90000}} or not before and "it" in text.split())  # "it" is nothing yet


@pytest.mark.parametrize("text", spellings("90,000 is fine", "let's say 90,000", "I'd say 90,000", "90,000 should be enough", "ok, 90,000 is good", "لنقل 90,000", "90,000 كويس", "90,000 يكفي"))
def test_a_plain_answer_at_the_question_counts_as_one(at_question, text):  # noqa: F811
    s = at(at_question, SALES, NEEDED)
    say(at_question, text, locale="ar" if any("\u0600" < c for c in text) else "en")
    assert s.answers[SALES]["values"] == {SALES: 90000}


@pytest.mark.parametrize("text", ["90,000 dollars", "$90,000 please", "let's say USD 90,000", "90,000 rupees", "90,000 دولار"])
def test_an_amount_in_another_currency_gets_the_currency_message(at_question, text):  # noqa: F811
    s = at(at_question, SALES, NEEDED)
    reply = say(at_question, text)
    assert EN["other_currency"].format(currency="AED") in reply and SALES not in s.answers and not s.offers and s.current == SALES and not asked_in(reply)


@pytest.mark.parametrize("text", spellings("Discounts on orders above 90,000 need my approval", "Any discount on large orders above 90,000 needs my approval", "الخصم على الطلبات فوق 90,000 يحتاج موافقتي"))
def test_a_discount_sentence_is_no_sales_order_limit(text):
    sure, unsure = read(text)
    assert not sure and SALES not in unsure and unsure == {DISCOUNT: {None}}


@pytest.mark.parametrize("text", ["approve orders +971 50 123 4567", "approve orders 00971501234567", "approve orders 050 123 4567", "approve orders 050-123-4567", "approve orders 50 123 4567", "I approve orders, my number is 0501234567",
                                  "أوافق على الطلبات، جوالي 050 123 4567", "أوافق على الطلبات +971 50 123 4567"])
def test_a_phone_number_is_not_quoted_back_as_amounts(chat, text):  # noqa: F811
    s = held(chat, **{SALES: 75000})
    reply = say(chat, text)
    assert not asked_in(reply) and not s.offers and not any(x in reply for x in ("4567", "4,567", "123")) and limits_in(text, {}) == ({}, {})


# ---- yes, no and another amount
ASIDE = "Honestly, sales orders above 90,000 make me nervous"


def yes_no(host, ai, text=ASIDE, **limits):  # noqa: F811
    ai.extract = lambda r: ai.calls.append(r) or {"facts": [], "other_requests": []}
    return held(host, **limits), say(host, text)


def test_yes_sets_the_limit_with_the_owners_words_and_it_is_in_the_plan(chat):  # noqa: F811
    s = held(chat)
    reply = say(chat, ASIDE)
    assert reply.endswith(EN["limit_set"].format(limits="sales orders", value=AED + "90,000")) and SALES not in s.answers and s.unread == [SALES]
    assert not session(chat).pending and "Is that right" not in reply  # nothing is listed
    reply = say(chat, "yes")
    a = s.answers[SALES]
    assert reply.startswith(EN["saved"]) and value(chat, SALES) == (90000, "confirmed") and "".join((a["around"][0], a["quote"], a["around"][1])) == ASIDE and not s.unread
    say(chat, "usual settings")
    assert '"value": 90000' in json.dumps(draft(chat)[1]["blueprint"])


def test_no_keeps_what_was_there_and_the_limit_is_asked_for_before_the_usual_one(chat):  # noqa: F811
    s = held(chat)
    say(chat, ASIDE)
    assert EN["limit_left"] in say(chat, "no") and SALES not in s.answers and not s.offers
    say(chat, "usual settings")
    assert s.current == SALES and SALES not in s.answers


@pytest.mark.parametrize("text", ["no", "I don't know"])
def test_a_confirmed_limit_stays_after_a_no(chat, text):  # noqa: F811
    s = held(chat, **{SALES: 75000})
    say(chat, ASIDE)
    assert EN["limit_left"] in say(chat, text)
    assert value(chat, SALES) == (75000, "confirmed") and not s.offers and not s.pending


@pytest.mark.parametrize("text", ["95,000", "no, 95,000", "make it 95,000", "let's say 95,000"])
def test_another_amount_is_shown_back_and_waits_for_a_yes(chat, text):  # noqa: F811
    s = held(chat, **{SALES: 75000})
    say(chat, ASIDE)
    reply = say(chat, text)
    assert s.pending == {SALES: {SALES: 95000}} and AED + "95,000" in reply and "90,000" not in reply and not s.offers
    say(chat, "yes")
    assert value(chat, SALES) == (95000, "confirmed")


def test_the_usual_settings_do_not_answer_it(chat):  # noqa: F811
    s = held(chat)
    say(chat, ASIDE)
    say(chat, "usual settings")
    assert s.current == SALES and not s.offers and value(chat, SALES) is None and value(chat, ORDERS) == (100000, "default")


def test_anything_else_is_read_and_the_question_comes_back(host, ai):  # noqa: F811
    s, first = yes_no(host, ai)
    ai.extract = lambda r: {"facts": [{"qid": "q_branches", "values": {"branches": 3}, "quote": "3 branches"}], "other_requests": []}
    reply = say(host, "We have 3 branches")
    assert s.answers["q_branches"]["status"] == "proposed" and SALES not in s.answers and EN["limit_next"].format(amounts="90,000") in reply
    reply = say(host, "yes")  # to the list, and only to that
    assert s.answers["q_branches"]["status"] == "confirmed" and SALES not in s.answers and reply.endswith(first)


def test_one_question_at_a_time_and_a_yes_is_for_that_one_only(chat):  # noqa: F811
    s = held(chat)
    reply = say(chat, "Sales above 90,000; purchases above 30,000")
    assert "sales orders to AED\u00a090,000?" in reply and "purchase" not in reply
    reply = say(chat, "yes")
    assert "purchase orders to AED\u00a030,000?" in reply and value(chat, SALES) == (90000, "confirmed") and ORDERS not in s.answers
    say(chat, "no")
    assert ORDERS not in s.answers and s.unread == [ORDERS] and not s.offers


def test_a_yes_does_not_choose_between_two_amounts(chat):  # noqa: F811
    s = held(chat)
    first = say(chat, "Sales orders above 5000 or 6000 need my approval")
    assert first.endswith(say(chat, "yes")) and SALES not in s.answers and s.offers[SALES]["values"] == [5000, 6000]
    say(chat, "6000")
    assert value(chat, SALES) == (6000, "proposed")


def test_nothing_is_stored_before_an_answer_whatever_the_ai_says(host, ai):  # noqa: F811
    s = held(host, **{SALES: 75000})
    for text in DENIES:
        numbers = [x for x in limits_in(text, {SALES: 75000})[1].values()]
        typed = next(iter(numbers[0]))
        amount = float(typed.replace(",", "").rstrip("%"))
        ai.on(text, [(q, {q: amount}, typed) for q in LIMITS if q != DISCOUNT or amount <= 100])
        say(host, text)
        assert value(host, SALES) == (75000, "confirmed") and not s.pending and not {ORDERS, DISCOUNT} & set(s.answers), text
        s.offers.clear()


def test_the_question_survives_a_restart_and_a_bad_one_is_refused(host, ai):  # noqa: F811
    s, _ = yes_no(host, ai)
    row = json.loads(json.dumps(s.to_dict()))
    assert Session.from_dict(row, load_catalog()).offers == s.offers == {SALES: {"typed": ["90,000"], "values": [90000], "quote": "90,000", "around": ["Honestly, sales orders above ", " make me nervous"]}}
    assert Session.from_dict({k: v for k, v in row.items() if k != "offers"}, load_catalog()).offers == {}  # a session from before
    for bad in ({"values": [-5], "typed": []}, {"values": ["x"], "typed": []}, {"values": [5]}, 5, {"typed": [], "values": [], "around": [1]}):
        with pytest.raises(SessionInvalid):
            Session.from_dict({**row, "offers": {SALES: bad}}, load_catalog())


def test_no_other_number_of_the_sentence_is_kept_in_it(host, ai):  # noqa: F811
    s, reply = yes_no(host, ai, "Honestly, sales orders above 90,000 make me nervous, call me on 0501234567")
    assert "90,000" in reply and "0501234567" not in json.dumps(s.offers) + reply


def test_an_amount_of_money_is_not_put_on_the_only_limit_we_have_when_that_is_a_percentage():
    assert read("The approval limit is 90,000", {DISCOUNT: 15}) == read("no, the limit is 90,000", {DISCOUNT: 15}) == ({}, {SALES: {90000}, ORDERS: {90000}})
    assert read("no, make it 12", {DISCOUNT: 15}) == ({}, {DISCOUNT: {12}}) and read("no, make it 12", {DISCOUNT: 15}, waiting=(DISCOUNT,)) == ({DISCOUNT: 12}, {})


@pytest.mark.parametrize("text", ["Sales orders above 10000000 need my approval", "Sales orders above 1234567890 need my approval", "طلبات البيع فوق 10000000 تحتاج موافقتي"])
def test_a_long_amount_without_commas_is_never_passed_over(chat, text):  # noqa: F811
    s = held(chat)
    say(chat, text)
    say(chat, "usual settings")
    assert (s.offers or s.answers.get(SALES, {}).get("status") == "proposed" or s.current == SALES) and s.answers.get(SALES, {}).get("status") != "default"


@pytest.mark.parametrize("text,held,at,want", [
    # still waiting for a yes: which amount they want is asked, without a sum
    ("raise it by 5,000", {SALES: 75000}, {"waiting": (SALES,)}, {SALES: {"5,000": None}}),
    ("زود حد البيع 5000", {SALES: 75000}, {"waiting": (SALES,)}, {SALES: {"5000": None}}),
    # a question of the owner states nothing
    ("sales orders above 90,000 need my approval?", {}, {}, {SALES: {"90,000": 90000}}),
    ("90,000?", {}, {"asked": SALES}, {SALES: {"90,000": 90000}}),
    ("طلبات البيع فوق 90,000 تحتاج موافقتي؟", {}, {}, {SALES: {"90,000": 90000}}),
    # a discount is a percentage
    ("the limit for discounts is 50 SAR", {}, {}, {DISCOUNT: {"50": None}}),
    ("50 riyals", {}, {"asked": DISCOUNT}, {DISCOUNT: {"50": None}}),
    # below zero, and nine digits in one run (a mobile without its zero): no limit
    ("make it -5%", {}, {"asked": DISCOUNT}, {}),
    ("the sales order limit is -90,000", {}, {}, {}),
    ("501234567", {}, {"asked": SALES}, {}),
    ("sales orders above 501234567 need my approval", {}, {}, {SALES: {"501234567": 501234567}}),
])
def test_what_only_looks_like_a_plain_sentence_is_not_listed(text, held, at, want):
    assert limits_in(text, held, **at) == ({}, want)
