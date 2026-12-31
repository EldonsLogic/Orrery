"""WEB-062: the question about an amount that is not plainly a limit. The table in `limit_sentences.py` was written before the reader; then the
sentences of the review of #1201; then what a yes, a no and another amount do, with an AI that finds nothing, with one that is down and without one."""
from __future__ import annotations

import copy
import json
import random
import re
from types import SimpleNamespace

import pytest

from services.studio import apphost, currency, online, talk
from test_apphost import draft, say
from test_apphost_free_text import ai, at, host, session  # noqa: F401
from test_apphost_limit_certainty import at_question, read, spellings  # noqa: F401
from test_apphost_limits import DISCOUNT, NEEDED, ORDERS, SALES, asked_in, chat, held, value  # noqa: F401
from limit_sentences import DENIES, OTHER, STATES
from interview.catalog import load_catalog
from interview.limits import LIMITS, limits_in
from interview.number_words import number_values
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


# ---- Round 10: whatever is typed to a question about a limit, no turn ends in an error, and a yes stores only what the last answer named.
YES = {"en": "yes", "ar": "نعم"}
OFFER = {"typed": ["500,000"], "values": [500000], "quote": "500,000", "around": ["about ", " sales"]}
SHARE = {"typed": ["40%"], "values": [40], "quote": "40%", "around": ["about ", " discounts"]}
TWO_AMOUNTS = {"typed": ["500,000", "60,000"], "values": [500000, 60000], "quote": "500,000"}
# Every question of the chat that can save a limit: the limits given before, those on the list, the doubts about it, the question about an amount.
QUESTIONS = {
    "set": ({}, {}, {}, {SALES: OFFER}), "change": ({SALES: 75000}, {}, {}, {SALES: OFFER}), "pick": ({SALES: 75000}, {}, {}, {SALES: TWO_AMOUNTS}),
    "several": ({}, {}, {}, {SALES: OFFER, ORDERS: OFFER, DISCOUNT: SHARE}), "share": ({}, {}, {}, {DISCOUNT: SHARE}), "one": ({}, {SALES: 75000}, {}, {}),
    "two": ({}, {SALES: 75000, ORDERS: 20000}, {}, {}), "share listed": ({}, {DISCOUNT: 15}, {}, {}), "doubted": ({}, {SALES: 75000}, {SALES: ["88,000"]}, {}),
    "sales asked": ({}, {}, {}, {}), "purchases asked": ({SALES: 75000}, {}, {}, {}), "discounts asked": ({SALES: 75000, ORDERS: 20000}, {}, {}, {})}
ASKED = {"sales asked": SALES, "purchases asked": ORDERS, "discounts asked": DISCOUNT}
UNREAD = ["90.000", "make it 90.000", "90.000 ريال", "SR 90.000", "٩٠.٠٠٠", "AED 90,00", "raise it by AED 5.000", "about 90.000.0 sales", "حوالي ٩٠٫٠٠٠٫٠ للمبيعات", "90 000", "90.000,00", "9,0000"]


def number_forms() -> list:
    """Made-up ways to type a number, the same ones on every run: right, wrong and incomplete."""
    rnd, out = random.Random(62), [*UNREAD, ".", ",", "-", "٫", "$", "%", "5-", "-5", "90.", ".90", ",90", "90,", "90..000", "1e5", "½", "٩٠٬", "0", "0.0", "000", "9" * 20, "٩" * 17 + "٫٥"]
    signs, marks = ["", "", "", "-", "+", "\u2212", "~", "("], [".", ",", "\u066b", "\u066c", "\u060c", " ", "'", "\u00a0", "..", ",.", " , ", "-", "/", " - "]
    coins = ["", "", "AED", "SAR", "SR", "Dhs", "$", "€", "USD", "ريال", "درهم", "د.إ", "ر.س", "دولار", "%", "k", "ألف", "million"]
    frames = ["{}", "{}", "{}", "make it {}", "no, {} please", "raise it by {}", "about {} sales", "sales orders above {} need my approval", "{} or 60,000", "discounts above {}",
              "خليها {}", "زودها {}", "حوالي {} للمبيعات", "أوامر الشراء فوق {} تحتاج موافقتي", "لا، {}"]
    while len(out) < 304:
        one = rnd.random() < 0.5  # one mark all the way, or a new one each time
        mark, number = rnd.choice(marks), str(rnd.choice([1, 5, 9, 12, 50, 90, 100, 750, 1000, 90000]))
        for _ in range(rnd.randrange(4)):
            number += (mark if one else rnd.choice(marks)) + "".join(rnd.choice("0005") for _ in range(rnd.choice([0, 1, 2, 3, 3, 3, 4])))
        digits = rnd.choice(["0123456789", "٠١٢٣٤٥٦٧٨٩", "۰۱۲۳۴۵۶۷۸۹"])
        number = rnd.choice(signs) + "".join(digits[int(c)] if c.isdigit() else c for c in number)
        coin, gap = rnd.choice(coins), rnd.choice(["", " "])
        text = rnd.choice(frames).format(rnd.choice([f"{coin}{gap}{number}", f"{number}{gap}{coin}"]).strip())
        if text not in out:
            out.append(text)
    return out


class Chats:
    """The chat without the web server around it. `ai`: None, or what it does: finds nothing, is down, or reads 90,000 into everything."""

    def __init__(self):
        port = SimpleNamespace(model_id="m", prompt_version="1", mask=str, extract=self._extract)
        self.runtimes, self.mode = {True: apphost.DiscoveryRuntime(ai=port), False: apphost.DiscoveryRuntime()}, "none"
        self.owner = apphost.Principal(tenant_id=apphost.TENANT, subject=apphost.SUBJECT, role_ids=("owner",))

    def _extract(self, request):
        if self.mode == "down":
            raise RuntimeError("no connection")
        return {"facts": [{"qid": SALES, "values": {SALES: 90000}, "quote": request["untrusted_text"]}] if self.mode == "guess" else [], "other_requests": []}

    @property
    def runtime(self):
        return self.runtimes[self.mode != "none"]

    @property
    def s(self):
        return self.runtime._sessions[self.owner.tenant_id, self.owner.subject][0]

    def open(self, mode, question):
        self.mode = mode
        given, listed, doubts, offers = copy.deepcopy(QUESTIONS[question])
        s = self.runtime.interviewer.start("s-1", "en")
        s.answers = {"q_company_name": {"values": {"name_en": "Al Noor", "name_ar": "النور"}, "source": "owner", "status": "confirmed", "quote": "typed"},
                     **{q: {"values": dict(v), "source": "owner", "status": "confirmed"} for q, v in NEEDED.items()},
                     **{q: {"values": {q: v}, "source": "owner", "status": status, "quote": f"above {v:,}"} for rows, status in ((given, "confirmed"), (listed, "proposed")) for q, v in rows.items()}}
        s.doubts, s.offers = doubts, offers
        if question in ASKED:
            ids = self.runtime.interviewer.catalog.ids()  # the questions behind it stay open, so no plan is built on every turn
            s.retries = {q: 9 for q in ids[:ids.index(ASKED[question])] if q not in s.answers}
        self.runtime.interviewer.advance(s)
        assert question not in ASKED or s.current == ASKED[question]
        self.runtime._sessions[self.owner.tenant_id, self.owner.subject] = (s, "th-1")

    def say(self, text, lang="en") -> str:
        return "".join(x.get("delta", "") for x in self.runtime.run(SimpleNamespace(principal=self.owner, locale=lang, thread_id="th-1", user_text=text)))

    def stored(self) -> dict:
        return {q: a["values"][q] for q, a in self.s.answers.items() if q in LIMITS and a["status"] == "confirmed"}


@pytest.fixture(scope="module")
def chats():
    return Chats()


def named_in(reply: str) -> set:
    """The amounts of a reply as the chat writes them; "90.000", which it only repeats, is none of them."""
    return {float(x.replace(",", "")) for x in re.findall(r"(?<![\d.,])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\d]|[.,]\d)", reply) if not re.fullmatch(r"\d{1,3}\.\d{3}", x)}


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("question", QUESTIONS)
def test_no_way_to_type_a_number_ends_in_an_error_and_a_yes_stores_only_what_was_named(chats, question, lang):
    forms = number_forms()
    assert len(set(forms)) == len(forms) >= 300
    for i, text in enumerate(forms):
        mode = ("silent", "down", "none", "guess")[i % 4]
        chats.open(mode, question)
        given = chats.stored()
        reply = chats.say(text, lang)
        assert reply and apphost.LABELS[lang]["not_shown"] not in reply, (mode, text)
        typed = chats.stored()
        assert all(q == ASKED.get(question) and v in number_values(text) for q, v in typed.items() if given.get(q) != v), (mode, text, typed)  # a plain answer to its question
        for _ in range(2):
            before, last, reply = chats.stored(), reply, chats.say(YES[lang], lang)
            new = {v for q, v in chats.stored().items() if before.get(q) != v}
            assert new <= named_in(last) and apphost.LABELS[lang]["not_shown"] not in reply, (mode, text, new, last)


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("text", UNREAD)
def test_an_amount_that_cannot_be_read_is_asked_about_by_name(chats, text, lang):
    """And no yes takes the amount of before, which the owner did not want: they write the number first."""
    for mode in ("silent", "down", "none"):
        for question in ("set", "change"):
            chats.open(mode, question)
            given, reply = chats.stored(), chats.say(text, lang)
            number = re.search(r"[\d.,\u066b]*\d(?: 000)?", text)[0].translate(str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789."))
            named = reply.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789."))
            assert number in named, (mode, question, reply)
            for _ in range(2):
                chats.say(YES[lang], lang)
                assert chats.stored() == given, (mode, question)
            if "SR" in text or "ريال" in text:  # the question goes, and the limit is asked for at its turn
                assert apphost.LABELS[lang]["other_currency"].format(currency="AED") in reply and not chats.s.offers
                continue
            chats.say("90,000", lang)
            chats.say(YES[lang], lang)
            assert chats.stored()[SALES] == 90000, (mode, question)


@pytest.mark.parametrize("text", ["make it 900 trillion", "900,000,000,000,000"])
def test_an_amount_that_no_plan_can_hold_is_named_and_no_yes_takes_the_one_before(chats, text):
    for mode in ("silent", "down", "none"):
        chats.open(mode, "set")
        assert "900,000,000,000,000" in chats.say(text) and "Which number" in chats.say("yes") and not chats.stored(), mode


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("question", QUESTIONS)
@pytest.mark.parametrize("where", ["_other_currency", "_build", "summary", "tell"])
def test_an_error_inside_a_turn_leaves_no_question_that_a_blind_yes_answers(chats, monkeypatch, where, question, lang):
    """The rule behind the readers: the owner gets a sentence, nothing of that turn is kept, and the next yes meets no open question."""
    for mode in ("silent", "none"):
        for text in ("90,000", "hello", YES[lang]):
            chats.open(mode, question)
            given, rt, hits = chats.stored(), chats.runtime, []

            def fail(*_a, **_k):
                hits.append(1)
                raise TypeError("a fault of ours")
            with monkeypatch.context() as m:
                m.setattr(*{"_other_currency": (rt, where), "_build": (rt, where), "summary": (rt.lists, where), "tell": (talk, where)}[where], fail)
                reply = chats.say(text, lang)
            if not hits:
                continue
            assert reply == apphost.LABELS[lang]["not_shown"] and chats.stored() == given
            assert not chats.s.offers and not chats.runtime.lists.open(chats.s)
            for _ in range(2):
                chats.say(YES[lang], lang)
                assert chats.stored() == given


@pytest.mark.parametrize("mode", ["silent", "none"])
def test_an_error_in_the_first_message_of_all_leaves_a_chat_that_goes_on(chats, monkeypatch, mode):
    chats.mode = mode
    chats.runtime._sessions.clear()
    with monkeypatch.context() as m:
        m.setattr(chats.runtime, "_other_currency", lambda *a: 1 / 0)
        assert chats.say("about 500,000 sales") == EN["not_shown"]
    assert not chats.s.answers and not chats.s.offers
    assert EN["not_shown"] not in chats.say("hello") and not chats.stored()


def test_an_error_inside_a_turn_is_logged_online_with_its_kind_and_place_and_no_words(chats, monkeypatch, caplog, capsys):
    chats.open("none", "set")
    monkeypatch.setattr(chats.runtime, "_other_currency", lambda *a: float("my secret 90.000"))
    chats.say("my secret 90.000")
    online._TypeAndPlace().emit(caplog.records[-1])
    said = capsys.readouterr().err
    assert '"type": "ValueError"' in said and "test_apphost_limit_questions.py:" in said and "secret" not in said and "90.000" not in said


def test_only_the_owner_still_gets_the_refusal_and_not_the_sentence(chats):
    with pytest.raises(apphost.AuthFailure):
        list(chats.runtime.run(SimpleNamespace(principal=apphost.Principal(tenant_id="t", subject="x", role_ids=("clerk",)), locale="en", thread_id="t", user_text="yes")))


@pytest.mark.parametrize("mode", ["silent", "none"])
def test_a_yes_in_another_window_does_not_answer_a_question_that_window_never_showed(chats, mode):
    """The first message of all brought the question about an amount, so no answer is stored yet."""
    chats.open(mode, "set")
    chats.s.answers.clear()
    chats.runtime._sessions[chats.owner.tenant_id, chats.owner.subject] = (chats.s, "another")
    reply = chats.say("yes")
    assert not chats.stored() and "500,000" in reply
    chats.say("yes")
    assert chats.stored() == {SALES: 500000}


def test_the_currency_check_takes_an_amount_without_a_value():
    assert not currency.another({"quote": "90.000"}, "AED", None, offered=True)
    assert not currency.another({"quote": "AED 90.000"}, "AED", None)
    assert currency.another({"quote": "$90.000"}, "AED", None, offered=True)
