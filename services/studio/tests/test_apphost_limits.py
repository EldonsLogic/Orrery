"""WEB-062: an amount that the owner typed for an approval rule is in the plan or is asked for, whatever the AI makes of it: with an AI that
passes over it and with the AI down. It waits for a yes like every other fact."""
from __future__ import annotations

import json

import pytest

from services.studio import apphost
from test_apphost import draft, say
from test_apphost_free_text import ai, at, host, session  # noqa: F401
from interview.limits import limits_in  # after `services.studio`, which puts the interview on the path

W, SALES, DISCOUNT, ORDERS = apphost.LABELS["en"], "q_sales_order_threshold", "q_discount_threshold", "q_po_threshold"
ASKS = ("Should I set the approval limit", "Should I change the approval limit", "Which number should be the approval limit", "Which number do you want as the approval limit")
NEEDED = {"q_sector": {"q_sector": "trading_distribution"}, "q_country": {"country": "ae"}}


@pytest.fixture(params=["silent", "down"])
def chat(request, host, ai):  # noqa: F811
    if request.param == "silent":
        ai.extract = lambda r: ai.calls.append(r) or {"facts": [], "other_requests": []}
    return host


def asked_in(reply) -> bool:
    return any(x in reply for x in ASKS)


def value(srv, qid):
    a = session(srv).answers.get(qid)
    return a and (a["values"][qid], a["status"])


def held(srv, **limits):
    s = at(srv, "q_languages", NEEDED)
    s.answers.update({q: {"values": {q: v}, "source": "owner", "status": "confirmed", "quote": f"above {v:,}"} for q, v in limits.items()})
    return s


@pytest.mark.parametrize("typed", ["90,000", "90000", "90k", "AED 90,000", "90 thousand", "٩٠٬٠٠٠", "٩٠ ألف"])
def test_the_amount_of_the_story_is_in_the_plan_and_not_the_usual_one(chat, ai, typed):  # noqa: F811
    held(chat)
    reply = say(chat, f"We're a wholesale company in Dubai. Any sales order above {typed} needs my approval, I'm the owner. We are registered for VAT.")
    assert "AED\u00a090,000" in reply and value(chat, SALES) == (90000, "proposed") and W["hidden_number"] not in reply
    assert "90000" not in json.dumps([c["untrusted_text"] for c in ai.calls])  # a plain run of five digits is still not sent
    say(chat, "yes")
    say(chat, "usual settings")
    assert value(chat, SALES) == (90000, "confirmed") and value(chat, ORDERS) == (100000, "default")
    assert '"value": 90000' in json.dumps(draft(chat)[1]["blueprint"])


@pytest.mark.parametrize("text,found", [
    ("Sales orders above 90,000 and purchase orders above 30k need my approval", {SALES: 90000, ORDERS: 30000}), ("The approval limit for sales is 90,000", {SALES: 90000}),
    ("Discounts on sales orders above 15% need my approval", {DISCOUNT: 15}),
    ("Orders 90,000 or more need my approval", {SALES: 90000}), ("The approval limit for discounts is 15", {DISCOUNT: 15}),
    ("أي طلب بيع فوق ٩٠ ألف يحتاج موافقتي", {SALES: 90000}), ("أوامر الشراء أكثر من 20,000 ريال تحتاج إلى اعتماد", {ORDERS: 20000}),
    ("الخصم فوق 15% يحتاج موافقتي", {DISCOUNT: 15}),
    *((x, {}) for x in ("Expenses above 5,000 need my approval", "المصاريف فوق 5000 تحتاج موافقتي", "Our sales are 90,000 a month", "In 2025 we approved 1200 orders", "no, 1200 customers", "no, we sell 90,000 a month",
                        "Customers have a credit limit of 90,000", "Sales order 12345 needs approval", "Call me on 0501234567 to approve orders", "الحد الأدنى للمخزون 5000 قطعة",
                        "Not sure, but our VAT number is 1234567", "Expenses above 5,000 and payments above 9,000 need my approval"))])
def test_code_reads_the_limit_and_the_rule_it_is_for(text, found):
    sure, unsure = limits_in(text, {})
    assert {q: v for q, (v, _) in sure.items()} == found and not unsure and all(quote in text for _, quote in sure.values())


@pytest.mark.parametrize("text,asks", [
    ("The approval limit is 90,000", {SALES, ORDERS}), ("كل شيء فوق 90 ألف يحتاج موافقتي", {SALES, ORDERS}), ("Sales orders above 90.000 need my approval", {SALES}),
    ("Sales orders above 90,000 don't need my approval", {SALES}), ("Orders between 50,000 and 90,000 need my approval", {SALES}),
    ("Orders up to 90,000 don't need approval", {SALES}), ("الطلبات حتى 90,000 لا تحتاج موافقة", {SALES}), ("Sales approval limit: 90,000, not 75,000", {SALES}),
    ("Discounts above 10% on orders above 90,000 need my approval", {SALES, DISCOUNT}), ("Discounts above 500 riyals need my approval", {DISCOUNT}),
    ("Do sales orders above 90,000 need approval?", {SALES}),
    ("Sales orders on credit above 90,000 need my approval", {SALES}), ("The approval limit for sales is 500", {SALES}),
    ("We are registered for VAT and the approval limit is 90,000", {SALES, ORDERS}), ("نحن مسجلون في الضريبة وحد الموافقة 90,000", {SALES, ORDERS}),
    ("حد الموافقة 90,000 ورقم الهاتف لاحقا", {SALES, ORDERS})])
def test_an_amount_that_code_cannot_place_is_asked_for_before_the_usual_settings(chat, text, asks):
    held(chat)
    reply = say(chat, text)
    assert ("Please write “90.000”" in reply if "90.000" in text else asked_in(reply)) and not asks & set(session(chat).answers)
    say(chat, "usual settings")
    for _ in asks:
        assert (current := session(chat).current) in asks and value(chat, current) is None
        say(chat, "95,000" if current != DISCOUNT else "12")
        say(chat, "yes")
        assert value(chat, current)[1] == "confirmed" and current not in session(chat).unread


@pytest.mark.parametrize("text", ["no, make it 90,000", "No, 90k", "sorry, 90000 not 75,000", "it should be 90,000 instead of 75,000", "لا، خليها ٩٠ ألف", "غيّرها إلى 90,000", "The approval limit is 90,000", "Change the sales limit from 75,000 to 90,000"])
def test_a_correction_changes_the_limit_that_was_given(chat, text):
    s = held(chat, **{SALES: 75000})
    assert not asked_in(say(chat, "The approval limit is 75,000")) and not s.pending and not s.offers  # the one that we have
    reply = say(chat, text)
    assert W["ai_down"] not in reply or len(text.split()) > 6  # a longer message
    assert value(chat, SALES) == (75000, "confirmed") and "75,000" in reply and "90,000" in reply and (s.pending or asked_in(reply))
    say(chat, "yes")
    assert value(chat, SALES) == (90000, "confirmed")
    s.answers[ORDERS] = {"values": {ORDERS: 20000}, "source": "owner", "status": "confirmed"}
    assert "sales orders from AED\u00a090,000 to AED\u00a095,000" in say(chat, "no, make it 95,000") and not s.pending  # which of the two?
    assert "purchase orders from AED\u00a020,000 to AED\u00a095,000" in say(chat, "no")
    say(chat, "yes")
    assert value(chat, SALES) == (90000, "confirmed") and value(chat, ORDERS) == (95000, "confirmed") and not s.offers


def test_an_amount_that_is_changed_in_the_list_or_taken_back(chat):
    s = held(chat)
    say(chat, "usual settings")
    assert asked_in(say(chat, "The approval limit is 90,000")) and s.state == "complete" and value(chat, SALES) == (50000, "default")  # a finished plan stays until a yes
    say(chat, "Sales orders above 75,000 need my approval")
    say(chat, "our TRN: 300.0000.0000.0003")  # no amount
    say(chat, "90,000")
    assert value(chat, SALES) == (90000, "proposed")
    say(chat, "no")
    assert s.current == SALES and SALES not in s.answers and s.unread == [SALES]  # it was typed, so it is asked for once
    assert type(s).from_dict(s.to_dict(), chat.deps.runtime.interviewer.catalog).unread == [SALES]
    say(chat, "usual settings")
    assert value(chat, SALES) == (50000, "default")  # their own choice, at the question itself


def test_the_reading_of_the_ai_is_asked_about_unless_code_reads_the_same(host, ai):  # noqa: F811
    text, s = "Deals of 90,000 and up are my call", held(host)
    ai.on(text, [(SALES, {SALES: 90000}, "90,000 and up")])  # code sees no limit in it
    assert "Should I set the approval limit for sales orders to AED\u00a090,000?" in say(host, text) and SALES not in s.answers
    say(host, "yes")
    assert value(host, SALES) == (90000, "confirmed")
    ai.on("As I said, 90,000 is where I step in", [(SALES, {SALES: 90000}, "90,000")])
    assert not asked_in(say(host, "As I said, 90,000 is where I step in")) and not s.offers  # the limit that we have
    plain = "Sales orders above 95,000 need my approval"
    ai.on(plain, [(SALES, {SALES: 95000}, "above 95,000")])
    assert not asked_in(say(host, plain)) and s.pending == {SALES: {SALES: 95000}}
    say(host, "yes")
    del s.answers[SALES]
    ai.on("Big deals over 80,000 need my nod", [(SALES, {SALES: 80000}, "over AED 80,000")])  # not the owner's words, so it is refused
    reply = say(host, "Big deals over 80,000 need my nod")
    assert W["left_out"] in reply and "sales orders and purchase orders to AED\u00a080,000" in reply
    say(host, "usual settings")
    assert s.current == SALES and SALES not in s.answers


def test_no_other_number_is_repeated_and_an_amount_in_another_currency_is_asked_for(chat):
    s = held(chat)
    reply = say(chat, "Sales orders above 90,000 need my approval, call me on 0501234567 or see file 1234567")
    assert "90,000" in reply and "1234567" not in reply and "1234567" not in json.dumps(s.answers)
    say(chat, "no")
    s.unread.clear()
    assert W["other_currency"].format(currency="AED") in say(chat, "Sales orders above $90,000 need my approval") and s.unread == [SALES]
