"""WEB-062: code takes a typed number as an approval limit only when its whole sentence is a plain one. Else what the owner gave before stays, and the
chat asks one question that names the limit and the amount. With an AI that passes over the amount and with the AI down, in English and Arabic."""
from __future__ import annotations

import json
import threading
import time

import pytest

from services.studio import apphost
from test_apphost import TOKEN, draft, say
from test_apphost_free_text import ai, at, host, session  # noqa: F401
from test_apphost_limits import DISCOUNT, NEEDED, ORDERS, SALES, asked_in, chat, held, value  # noqa: F401
from interview.limits import limits_in  # after `services.studio`, which puts the interview on the path

EN, AR = apphost.LABELS["en"], apphost.LABELS["ar"]
INDIC = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def words(text):
    return AR if any("\u0600" < c < "\u06ff" for c in text) else EN


def spellings(*texts):
    """Each text as it stands, and an Arabic one with Arabic-Indic digits too."""
    return [t for text in texts for t in dict.fromkeys((text, text.translate(INDIC) if words(text) is AR else text))]


def read(text, before=None, **more):
    """(the limits that the sentence states, the amounts to ask about); None is an amount that cannot be that limit."""
    sure, unsure = limits_in(text, before or {}, **more)
    return {q: v for q, (v, _) in sure.items()}, {q: set(seen.values()) for q, seen in unsure.items()}


def questions(chat, w, lang, reply) -> str:
    """`reply` and the questions about an amount that follow it, each one answered with a no."""
    out = [reply]
    while session(chat).offers:
        out.append(say(chat, "لا" if lang == "ar" else "no", locale=lang))
        assert w["limit_left"] in out[-1]
    return " ".join(out)


# A number about something else. The first ones are the review's own.
ELSEWHERE = spellings(
    "no, our PO box is 12345", "no, our P.O. Box is 12345", "sorry, the address is building 4500", "actually our capital is 500,000", "I approve orders, warehouse of 2000 sqm",
    "Orders need my approval, we sell from 500 shops", "we sell between 200 and 300 orders a day, I approve them", "no, we are in villa 4500", "sorry, we have 1200 products",
    "Orders need my approval, our capital is AED 500,000", "I approve orders and our turnover is above 5,000,000", "no, our licence is 45678", "I approve sales orders and our rent is 90,000 a year",
    "لا، عنواننا مبنى 4500", "عفوا، صندوق البريد 12345", "لا، رأس مالنا 500,000", "أوافق على الطلبات، والمستودع 2000 متر", "الطلبات تحتاج موافقتي، ونبيع من 500 محل",
    "نبيع بين 200 و300 طلب في اليوم وأنا أوافق عليها", "لا، لدينا 1200 منتج", "آسف، العنوان شارع 4500", "أوافق على أوامر البيع وإيجارنا 90,000 في السنة")


@pytest.mark.parametrize("text", ELSEWHERE)
def test_a_number_about_something_else_is_no_limit(chat, text):  # noqa: F811
    lang = "ar" if words(text) is AR else "en"
    s = held(chat, **{SALES: 75000})
    s.answers[SALES]["status"] = "proposed"  # it waits for a yes
    say(chat, text, locale=lang)
    assert value(chat, SALES) == (75000, "proposed") and not s.pending and ORDERS not in s.answers and not s.unread
    say(chat, "نعم" if lang == "ar" else "yes", locale=lang)
    say(chat, text, locale=lang)
    assert value(chat, SALES) == (75000, "confirmed") and not s.pending
    assert read(text) == ({}, {}) and read(text, {SALES: 75000}) == ({}, {})


# Two numbers that can both be the limit, or one that nobody can place: (text, the limits it may be, the numbers named in the question)
DOUBT = [
    ("Sales orders between 5000 and 6000 need my approval", {SALES}, "5,000 6,000"), ("Sales orders between 500 and 900 need my approval", {SALES}, "500 900"),
    ("Sales orders from 5000 to 6000 need my approval", {SALES}, "5,000 6,000"), ("Sales orders above 5000 or 6000 need my approval", {SALES}, "5,000 6,000"),
    ("Sales orders above 5000-6000 need my approval", {SALES}, "5,000 6,000"), ("Purchase orders above 5000/6000 need my approval", {ORDERS}, "5,000 6,000"),
    ("Sales orders above 50000, or sorry, 90000, need my approval", {SALES}, "50,000 90,000"), ("Sales orders above 50000, sorry 90000 or 95000, need my approval", {SALES}, "50,000 90,000 95,000"),
    ("Sales orders above 50000 no 90000 need my approval", {SALES}, "50,000 90,000"), ("Sales orders above 50000, sorry 90000 for purchases, need my approval", {SALES, ORDERS}, "50,000 90,000"),
    ("Orders worth 90,000 are common but I approve all", {SALES}, "90,000"), ("Sales orders above 90,000 are rare but I approve them all", {SALES}, "90,000"),
    ("I handle sales myself and anything over 30,000 on purchases needs my approval", {ORDERS}, "30,000"), ("Sales above 90,000; purchases above 30,000", {SALES, ORDERS}, "90,000 30,000"),
    ("Sales orders above 10% need my approval", {SALES}, "10%"), ("أدير المبيعات بنفسي وأي شيء فوق 30,000 على المشتريات يحتاج موافقتي", {ORDERS}, "30,000"),
    ("طلبات البيع بقيمة 90,000 كثيرة لكن أوافق على الكل", {SALES}, "90,000"), ("البيع فوق 90,000، الشراء فوق 30,000", {SALES, ORDERS}, "90,000 30,000"), ("طلبات البيع فوق 10% تحتاج موافقتي", {SALES}, "10%"),
    ("Discounts above 10% or 15% need my approval", {DISCOUNT}, "10% 15%"), ("Sales orders above 5000 pallets need my approval", {SALES}, "5,000"),
    ("I approve orders, Marina 4500", {SALES}, "4,500"), ("I approve orders, Marina has above 4500", {SALES}, "4,500"), ("Sales are above 90,000 and I approve every order", {SALES}, "90,000"), ("Sales orders above 90,000 a day need my approval", {SALES}, "90,000"), ("Sales orders above 90,000 need my approval, VIP customers 120,000", {SALES}, "90,000 120,000"), ("Our sales are above 90,000 and I approve every order", {SALES}, "90,000"), ("مبيعاتنا فوق 90,000 وأنا أوافق على كل طلب", {SALES}, "90,000"), ("Sales orders above 90,000 need my approval. Sales orders above 50,000 need my approval.", {SALES}, "90,000 50,000"),
    ("طلبات البيع فوق 5000 أو 6000 تحتاج موافقتي", {SALES}, "5,000 6,000"), ("طلبات البيع بين 5000 و6000 تحتاج موافقتي", {SALES}, "5,000 6,000"),
    ("أوامر الشراء من 5000 إلى 6000 درهم تحتاج موافقتي", {ORDERS}, "5,000 6,000"), ("طلبات البيع فوق 50000 لا 90000 تحتاج موافقتي", {SALES}, "50,000 90,000"),
    ("الخصم فوق 10% أو 15% يحتاج موافقتي", {DISCOUNT}, "10% 15%")]


@pytest.mark.parametrize("text,limits,seen", [(t, q, n) for text, q, n in DOUBT for t in spellings(text)])
def test_code_never_picks_one_of_two_numbers(chat, ai, text, limits, seen):  # noqa: F811
    w, lang = words(text), "ar" if words(text) is AR else "en"
    s = held(chat)
    reply = say(chat, text, locale=lang)
    assert not set(s.answers) & {SALES, ORDERS, DISCOUNT} and set(s.unread) == limits == set(s.offers)
    reply = questions(chat, w, lang, reply)
    assert all(n in reply for n in seen.split()) and all(w[f"limit_{q}"] in reply for q in limits)
    assert not set(s.answers) & {SALES, ORDERS, DISCOUNT} and set(s.unread) == limits  # still asked for before the usual settings
    # and what waits for a yes, or was confirmed, stays as it is
    for status in ("proposed", "confirmed"):
        s = held(chat, **{q: 7 if q == DISCOUNT else 75000 for q in limits})
        for q in limits:
            s.answers[q]["status"] = status
        reply = say(chat, text, locale=lang)
        assert all(value(chat, q) == (7 if q == DISCOUNT else 75000, status) for q in limits) and not s.pending
        assert bool(s.offers) == (status == "confirmed")  # beside a list that has the limit, a yes is about the list
        reply = questions(chat, w, lang, reply)
        assert all(value(chat, q) == (7 if q == DISCOUNT else 75000, status) for q in limits) and not s.pending
        assert ("7%" if DISCOUNT in limits else "75,000") in reply and all(n in reply for n in seen.split())


@pytest.mark.parametrize("text", spellings(
    "no, make it 5,000 or 6,000", "no, between 5000 and 6000", "no, 5000 to 6000", "no, Ahmed wants 90,000", "no, make it 500", "change it from 60,000 to 90,000", "no, we have 1500", "no, this year 4500", "no, our sales are 500,000", "no, make it less than 90,000",
    "لا، خليها 5000 أو 6000", "لا، بين 5000 و6000", "لا، أحمد يريدها 90,000", "لا، خليها 500", "لا، لدينا 1500", "لا، مبيعاتنا 500,000", "لا، خليها أقل من 90,000"))
def test_an_unclear_correction_changes_nothing_and_is_asked_about(chat, text):  # noqa: F811
    w, lang = words(text), "ar" if words(text) is AR else "en"
    for status in ("proposed", "confirmed"):
        s = held(chat, **{SALES: 75000})
        s.answers[SALES]["status"] = status
        reply = say(chat, text, locale=lang)
        assert value(chat, SALES) == (75000, status) and not s.pending
        assert w["limit_q_sales_order_threshold"] in reply and "75,000" in reply
        assert (w["limit_example_q_sales_order_threshold"].format(value="AED\u00a075,000") in reply) == (status == "proposed") == (not s.offers)
        s.offers.clear()


def test_a_range_that_holds_the_limit_we_have_is_no_change():
    for text in spellings("Sales orders between 75000 and 90000 need my approval", "طلبات البيع بين 75000 و90000 تحتاج موافقتي"):
        assert read(text, {SALES: 75000}) == ({}, {SALES: {90000}})  # "from 75,000 to 90,000?"


@pytest.mark.parametrize("text,new", [(t, n) for text, n in [
    ("no, make it 5,000", 5000), ("no, 5000", 5000), ("raise it to 90,000", 90000), ("lower it to 5,000 please", 5000), ("the correct amount is 90,000", 90000), ("sorry, I meant 90k", 90000),
    ("change it from 75,000 to 90,000", 90000), ("no, above 90000", 90000), ("actually 90,000 dirhams", 90000), ("no, the limit is 90,000", 90000), ("ok but make it 90,000", 90000), ("90,000 not 75,000", 90000), ("no, 90,000 for sales orders", 90000),
    ("لا، خليها 5,000", 5000), ("الصحيح 90 ألف", 90000), ("لا، الصحيح 90000", 90000), ("ارفعها إلى 90,000", 90000), ("نزلها إلى 5000", 5000), ("عفواً، أقصد 90 ألف", 90000), ("غيرها من 75,000 إلى 90,000", 90000),
    ("لا، 90000 درهم", 90000), ("90,000 وليس 75,000", 90000), ("نعم لكن 90,000 لأوامر البيع", 90000)] for t in spellings(text)])
def test_a_clear_correction_is_shown_back_and_counts_after_a_yes(chat, text, new):  # noqa: F811
    w, lang = words(text), "ar" if words(text) is AR else "en"
    s = held(chat, **{SALES: 75000})
    reply = say(chat, text, locale=lang)
    assert value(chat, SALES) == (75000, "confirmed") and f"{new:,}" in reply and "75,000" in reply
    assert s.pending == {SALES: {SALES: new}} or w["limit_change"].format(limits=w[f"limit_{SALES}"], old="AED\u00a075,000", value=f"AED\u00a0{new:,}") in reply
    say(chat, "نعم" if lang == "ar" else "yes", locale=lang)
    assert value(chat, SALES) == (new, "confirmed")


@pytest.mark.parametrize("text", spellings(
    "Sales orders above 50000, sorry 90000, need my approval", "Sales orders above 50,000, sorry, 90,000 need my approval", "Sales orders above 50000, no, 90000, need my approval", "No, sales orders above 50000, no, 90000, need my approval",
    "Sales orders above 50k, I mean above 90k, need my approval", "Sales orders above 50,000 need my approval. Sorry, 90,000.", "Sales orders above 50000, sorry, make it 90000, need my approval",
    "طلبات البيع فوق 50000، عفوا 90000، تحتاج موافقتي", "طلبات البيع فوق 50 ألف، قصدي 90 ألف، تحتاج موافقتي", "طلبات البيع فوق 50000 تحتاج موافقتي. عفوا، 90000"))
def test_an_amount_that_the_owner_takes_back_in_the_same_message(chat, text):  # noqa: F811
    s, lang = held(chat), "ar" if words(text) is AR else "en"
    reply = say(chat, text, locale=lang)
    assert "90,000" in reply and (value(chat, SALES) == (90000, "proposed") or SALES not in s.answers and s.offers[SALES]["values"] == [50000, 90000])


# What owners write every day. The plain ones are listed; any other is asked about, with exactly the amount that the owner means.
ORDINARY = [
    ("Sales orders above 90,000 need my approval", {SALES: 90000}), ("Any sales order over AED 90,000 has to be okayed by me", {SALES: 90000}), ("Sales orders above 90000 need me", {SALES: 90000}),
    ("Sales orders need my approval\nabove 90,000", {SALES: 90000}), ("Sales orders need my approval.\n- Over AED 90,000", {SALES: 90000}), ("Sales orders need my approval, above 90,000", {SALES: 90000}),
    ("Sales orders above 90,000 must go through me", {SALES: 90000}), ("Sales orders above 90,000 have to be signed by me", {SALES: 90000}), ("I sign every sales order above 90,000", {SALES: 90000}),
    ("I approve sales orders above 90,000", {SALES: 90000}), ("I want to approve any order above 90,000 myself", {SALES: 90000}), ("Orders from new customers above 90,000 need my approval", {SALES: 90000}),
    ("Ask me before any sales order above 90,000", {SALES: 90000}), ("Sales orders above 90,000 should be checked with me", {SALES: 90000}), ("Sales orders worth more than 90,000 dirhams need approval", {SALES: 90000}),
    ("Sales orders above 90,000 need approval from 2 managers", {SALES: 90000}), ("Sales orders above 90,000 need my approval within 24 hours", {SALES: 90000}), ("Sales orders above 90,000 GM approval", {SALES: 90000}),
    ("We have 1200 products and sales orders above 90,000 need my approval", {SALES: 90000}), ("We are 45 people in 3 branches, and sales orders above 90,000 need my approval", {SALES: 90000}),
    ("Call me on 5551234, we have 2 branches and orders over 90,000 need my approval", {SALES: 90000}), ("We do 1,200 sales orders a month and those above 90,000 need my approval", {SALES: 90000}),
    ("Our order book is with 5551234 and orders above 90,000 need my approval", {SALES: 90000}), ("Order number 300000000000003 needs approval above 90,000", {SALES: 90000}), ("Sales orders of 90,000 or more need my approval", {SALES: 90000}), ("Orders of 90,000 need my approval", {SALES: 90000}),
    ("We opened in 2015 and sales orders above 90,000 need my approval", {SALES: 90000}), ("My approval limit for sales orders is 90,000", {SALES: 90000}), ("Sales limit: 90,000", {SALES: 90000}),
    ("Purchase orders above 30,000 and sales orders above 90,000 need my approval", {SALES: 90000, ORDERS: 30000}), ("Sales and purchase orders above 90,000 need my approval", {SALES: 90000, ORDERS: 90000}),
    ("Orders to suppliers above 30,000 need my approval", {ORDERS: 30000}), ("Purchases over 30k need my okay", {ORDERS: 30000}), ("Discounts over 15% need my approval", {DISCOUNT: 15}),
    ("Any discount of more than 15 percent has to be okayed by me", {DISCOUNT: 15}), ("Sales orders > 90,000 need my approval", {SALES: 90000}), ("Sales that are above 90,000 need my approval", {SALES: 90000}),
    ("Sales orders don't need my approval unless they are above 90,000", {SALES: 90000}), ("طلبات البيع فوق 90,000 لا تتم إلا بموافقتي", {SALES: 90000}), ("طلبات البيع لا تحتاج موافقتي إلا فوق 90,000", {SALES: 90000}),
    ("No sales order above 90,000 goes out without my approval", {SALES: 90000}), ("Our sales orders above 90,000 need my approval, our capital is 500,000", {SALES: 90000}),
    ("Sales orders above 90,000 need my approval, our address is building 4500", {SALES: 90000}), ("Sales orders above 90,000 and discounts above 10% need my approval", {SALES: 90000, DISCOUNT: 10}),
    ("Approval limits: sales 90,000, purchases 30,000, discounts 15%", {SALES: 90000, ORDERS: 30000, DISCOUNT: 15}), ("Limits:\nSales 90,000\nPurchases 30,000", {SALES: 90000, ORDERS: 30000}),
    ("طلبات البيع فوق 90 ألف لازم تمر علي", {SALES: 90000}), ("طلبات البيع فوق 90,000 تحتاج موافقتي", {SALES: 90000}), ("أي طلب بيع أكثر من 90 ألف لازم أوافق عليه", {SALES: 90000}),
    ("طلبات البيع تحتاج موافقتي\nفوق 90,000", {SALES: 90000}), ("أي أمر بيع يتجاوز 90,000 ريال لازم أوقعه", {SALES: 90000}), ("أوامر البيع فوق 90,000 لازم ترجع لي", {SALES: 90000}),
    ("أوامر الشراء فوق 30 ألف لازم تعدي عليا", {ORDERS: 30000}), ("طلبات البيع فوق 90,000 ر.س تحتاج موافقتي", {SALES: 90000}), ("المشتريات فوق 30,000 درهم تحتاج اعتمادي", {ORDERS: 30000}), ("الخصم أكثر من 15% لازم أوافق عليه", {DISCOUNT: 15}),
    ("حد الموافقة على أوامر البيع 90,000", {SALES: 90000}), ("لدينا 1200 منتج وطلبات البيع فوق 90,000 تحتاج موافقتي", {SALES: 90000}), ("أوامر البيع والشراء فوق 90,000 تحتاج موافقتي", {SALES: 90000, ORDERS: 90000}),
    ("أوامر البيع من 90,000 وفوق تحتاج موافقتي", {SALES: 90000}), ("ما في طلب بيع فوق 90,000 يطلع بدون موافقتي", {SALES: 90000}), ("الحد 90 ألف لأوامر البيع", {SALES: 90000}),
    ("حدود الموافقة: البيع 90,000، الشراء 30,000، الخصم 15%", {SALES: 90000, ORDERS: 30000, DISCOUNT: 15}), ("طلبات البيع فوق 90,000 تحتاج موافقتي وعنواننا مبنى 4500", {SALES: 90000}),
    ("طلبات البيع فوق 90,000 والخصومات فوق 10% تحتاج موافقتي", {SALES: 90000, DISCOUNT: 10})]


@pytest.mark.parametrize("text,found", [(t, f) for text, f in ORDINARY for t in spellings(text)])
def test_an_ordinary_wording_is_listed_or_asked_about_with_the_right_amount(text, found):
    sure, unsure = read(text)
    assert sure == found and not unsure or not sure and unsure == {q: {v} for q, v in found.items()}


def test_most_ordinary_wordings_need_no_question():
    assert sum(read(text)[0] == found for text, found in ORDINARY) == LISTED


LISTED = 39  # of 62; a sentence that says more than its limit is asked about


@pytest.mark.parametrize("text,limits", [(t, q) for text, q in [
    ("Anything above 90,000 has to be okayed by me", {SALES, ORDERS}), ("Nothing above 90,000 is sold without my approval", {SALES, ORDERS}), ("Sales orders need my approval\n90,000", {SALES}),
    ("كل شيء فوق 90 ألف لازم يمر علي", {SALES, ORDERS}), ("طلبات البيع تحتاج موافقتي\n90,000", {SALES})] for t in spellings(text)])
def test_an_amount_never_ends_in_the_usual_one_without_a_question(chat, text, limits):  # noqa: F811
    w, lang = words(text), "ar" if words(text) is AR else "en"
    held(chat)
    reply = say(chat, text, locale=lang)
    assert "90,000" in reply and all(w[f"limit_{q}"] in reply for q in limits)  # one question, also for two limits
    say(chat, w["usual_reply"], locale=lang)
    s = session(chat)
    assert s.current in limits and not limits & set(s.answers)


@pytest.mark.parametrize("text,qid,other", [
    ("Discounts above 500 riyals need my approval", DISCOUNT, SALES), ("Purchase orders above 5000 or 6000 need my approval", ORDERS, SALES),
    ("الخصم فوق 500 ريال يحتاج موافقتي", DISCOUNT, SALES), ("أوامر الشراء فوق ٥٠٠٠ أو ٦٠٠٠ تحتاج موافقتي", ORDERS, SALES)])
def test_the_question_names_the_limit_that_was_not_understood(chat, text, qid, other):  # noqa: F811
    w, lang = words(text), "ar" if words(text) is AR else "en"
    held(chat)
    reply = say(chat, text, locale=lang)
    assert w[f"limit_{qid}"] in reply and w[f"limit_{other}"] not in reply
    assert w["limit_just_percent" if qid == DISCOUNT else "limit_just_amount"] in reply


def test_the_words_of_the_question_are_there_in_both_languages_and_its_examples_are_read():
    keys = [k for k in EN if k.startswith(("number_moved", "limit_"))]
    assert len(keys) >= 16 and all(AR[k] and AR[k] != EN[k] for k in keys)
    for w in (EN, AR):
        for q, v, typed in ((SALES, 90000, "AED\u00a090,000"), (ORDERS, 20000, "20,000"), (DISCOUNT, 12, "12%")):
            assert read(w[f"limit_example_{q}"].format(value=typed)) == ({q: v}, {})


def test_the_ai_does_not_pick_one_of_two_numbers_either(host, ai):  # noqa: F811
    s = held(host, **{SALES: 75000})
    for text, picked, quote in (("Sales orders between 5000 and 6000 need my approval", 5000, "between 5000 and 6000"), ("Sales orders above 50,000, sorry 90,000, need my approval", 50000, "above 50,000")):
        ai.on(text, [(SALES, {SALES: picked}, quote)])
        reply = say(host, text)
        assert not s.pending and value(host, SALES) == (75000, "confirmed") and "Which number should be the approval limit for sales orders?" in reply
        say(host, "no")
    text = "Discounts above 10% need my approval, sales orders above 1,234,567 need my approval"
    ai.on(text, [(DISCOUNT, {DISCOUNT: 10}, "above 10%"), (ORDERS, {ORDERS: 1234567}, "above 1,234,567")])
    assert "discounts to 10%?" in say(host, text) and not s.pending and not {ORDERS, DISCOUNT} & set(s.answers)  # two rules in one sentence
    assert "sales orders from AED\u00a075,000 to AED\u00a01,234,567?" in say(host, "yes") and value(host, DISCOUNT) == (10, "confirmed")
    s.offers.clear()
    assert read("Discounts above 10% need my approval. Discounts above 15% need my approval.")[1] == {DISCOUNT: {10, 15}}
    assert limits_in("Sales orders above 1,234,567 need my approval. Sales orders above 1,234,568 need my approval.", {})[1] == {SALES: {"1,234,567": 1234567, "1,234,568": 1234568}}
    text = "Purchase orders above 30,000 need my approval"
    ai.on(text, [(SALES, {SALES: 30000}, text)])  # the right amount, for the wrong rule
    reply = questions(host, EN, "en", say(host, text))
    assert "purchase orders to AED\u00a030,000?" in reply and "sales orders from AED\u00a075,000 to AED\u00a030,000?" in reply and not s.pending and ORDERS not in s.answers


def test_two_values_of_the_ai_for_one_limit_are_asked_about(host, ai):  # noqa: F811
    text = "Big deals over 80,000 are my call, small ones over 20,000 too"
    ai.on(text, [(SALES, {SALES: 80000}, "over 80,000"), (SALES, {SALES: 20000}, "over 20,000")])
    s = held(host)
    assert EN["limit_q_sales_order_threshold"] in say(host, text) and SALES not in s.answers and s.unread == [SALES]
    assert s.offers[SALES]["values"] == [80000, 20000]
    say(host, "usual settings")
    assert s.current == SALES and SALES not in s.answers


def test_a_list_without_a_limit_and_a_question_about_a_limit(chat):  # noqa: F811
    assert read("no, make it 5,000", {SALES: 75000}, waiting=("q_company_name",)) == ({}, {SALES: {5000}})  # about the name, or the old limit?
    assert read("5,000", {SALES: 75000}, waiting=("q_company_name",)) == ({}, {}) and read("it's 5,000", {SALES: 75000}, waiting=("q_company_name",)) == ({}, {})
    assert read("Approval limits: sales 500, discounts 15%") == ({DISCOUNT: 15}, {SALES: {500}})  # 500 may be 500 thousand
    for text in spellings("Anything above 90,000 needs my approval", "كل شيء فوق 90,000 يحتاج موافقتي"):
        assert read(text, {SALES: 75000}) == read(text, {SALES: 75000}, waiting=(SALES,)) == ({}, {SALES: {90000}, ORDERS: {90000}})
    assert read("it's 5,000", {SALES: 75000}, waiting=(SALES,)) == ({SALES: 5000}, {})
    assert read("no, 90,000 for sales orders", {SALES: 75000, ORDERS: 20000}, waiting=(SALES, ORDERS)) == ({SALES: 90000}, {})
    assert read("no, make it 5,000", {SALES: 75000, ORDERS: 20000}, waiting=(SALES,))[0] == {SALES: 5000}  # the one in the list
    assert read("actually 5,000", {ORDERS: 20000}, asked=SALES)[0] == {SALES: 5000}  # the question on the screen
    assert read("actually 5,000", {}, asked=SALES)[0] == {SALES: 5000} and read("sorry, 5,000") == ({}, {})


def test_a_long_number_is_not_repeated_in_the_question(chat):  # noqa: F811
    held(chat, **{SALES: 75000})
    for text in ("no, Ahmed has 12345678", "no, Ahmed has 123456789012345678", "لا، أحمد عنده 12345678"):
        assert "12345678" not in say(chat, text)


def test_a_doubtful_amount_is_never_in_the_plan(chat):  # noqa: F811
    held(chat)
    say(chat, "Sales orders above 50000 or 90000 need my approval")
    say(chat, "usual settings")
    say(chat, "Sales orders above 90000 need my approval")
    say(chat, "yes")
    say(chat, "usual settings")
    text = json.dumps(draft(chat)[1]["blueprint"])
    assert '"value": 90000' in text and '"value": 50000' not in text


@pytest.mark.parametrize("text", ["a" * 4000, "ok" * 2000, "5000 or " * 500, "5000, sorry " * 330, "sorry" + " " * 3990 + "5", "no, " * 1000, "approve " + "-," * 1990, "1;" * 2000, "approve sales " + "90,000 or " * 398, "approve vat 90,000 " * 210, "لا، خليها " * 400, "approve " * 490 + "90,000", "9% " * 1333, "(1) " * 1000])
def test_a_hostile_message_is_read_in_a_moment(text):
    for at in ({"waiting": (SALES,)}, {"asked": SALES}):  # a list with the limit on the screen, and the question about it
        began = time.perf_counter()
        read(text, {SALES: 75000}, **at)
        assert time.perf_counter() - began < 1.5  # about 0.2 s; a loaded machine gets time


@pytest.fixture(params=["silent", "down", "none"])
def at_question(request, ai):  # noqa: F811
    """A chat with the question about a limit on the screen: with an AI that finds nothing, with one that is down, and without one."""
    if request.param == "silent":
        ai.extract = lambda r: {"facts": [], "other_requests": []}
    srv = apphost.make_server(port=0, token=TOKEN, **({} if request.param == "none" else {"ai": ai}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


@pytest.mark.parametrize("qid,text,seen", [(q, t, n) for q, text, n in [
    (SALES, "our building is 4500", ""), (SALES, "we are at building 4500", ""), (SALES, "Marina 4500", "4,500"), (SALES, "5000 or 6000", "5,000 6,000"), (SALES, "between 5000 and 6000", "5,000 6,000"),
    (SALES, "purchases above 5000 need my approval", ""), (DISCOUNT, "10 or 15", "10 15"), (DISCOUNT, "our building is 45", ""),
    (SALES, "عنواننا مبنى 4500", ""), (SALES, "5000 أو 6000", "5,000 6,000"), (SALES, "بين 5000 و6000", "5,000 6,000"), (DISCOUNT, "10 أو 15", "10 15")] for t in spellings(text)])
def test_at_the_question_itself_a_doubtful_number_is_no_answer(at_question, qid, text, seen):
    s, lang, w = at(at_question, qid, NEEDED), "ar" if words(text) is AR else "en", words(text)
    reply = say(at_question, text, locale=lang)
    assert qid not in s.answers and s.current == qid
    assert all(n in reply for n in seen.split()) and asked_in(reply) == bool(seen and w is EN) and bool(session(at_question).offers) == bool(seen)


@pytest.mark.parametrize("qid,text,new", [(q, t, n) for q, text, n in [
    (SALES, "95000", 95000), (SALES, "95,000", 95000), (SALES, "above 5000", 5000), (SALES, "AED 95,000", 95000), (SALES, "95,000 dirhams", 95000), (SALES, "no more than 5000", 5000), (SALES, "it's 95,000", 95000),
    (SALES, "500", 500), (SALES, "anything above 95,000", 95000), (SALES, "I think 95,000", 95000), (SALES, "95,000 please", 95000), (SALES, "orders above 95,000", 95000), (SALES, "maybe above 95,000 dirhams", 95000),
    (SALES, "about 95,000", 95000), (SALES, "0.5", 0.5), (DISCOUNT, "about 7.5", 7.5), (DISCOUNT, "15", 15), (DISCOUNT, "15%", 15), (DISCOUNT, "above 15%", 15), (DISCOUNT, "up to 15 percent", 15), (ORDERS, "30,000 or more", 30000),
    (SALES, "فوق 5000", 5000), (SALES, "95,000 درهم", 95000), (SALES, "95,000 د.إ", 95000), (SALES, "حوالي 95,000", 95000), (SALES, "أي شيء فوق 95,000", 95000), (SALES, "الحد 95,000", 95000), (DISCOUNT, "15 بالمئة", 15), (DISCOUNT, "حتى 15%", 15)] for t in spellings(text)])
def test_at_the_question_itself_an_ordinary_answer_is_taken(at_question, qid, text, new):
    s = at(at_question, qid, NEEDED)
    say(at_question, text, locale="ar" if words(text) is AR else "en")
    assert s.answers[qid]["values"] == {qid: new}
