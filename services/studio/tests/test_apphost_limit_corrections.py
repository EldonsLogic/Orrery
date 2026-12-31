"""WEB-062: the owner corrects a limit beside a list that waits for a yes. The table and its two rules are in `limit_corrections.py`, written before the
reader was changed. Each row runs in four states, and in each one with a yes, a no, another number and a "hmm" as the next message."""
from __future__ import annotations

import json

import pytest

from services.studio import apphost
from test_apphost import say
from test_apphost_free_text import ai, at, host, session  # noqa: F401
from test_apphost_limit_certainty import read, spellings
from test_apphost_limits import DISCOUNT, ORDERS, SALES, chat, held, value  # noqa: F401
from limit_corrections import GIVEN, NONE, ONE, ROWS, STATES, TWO, Does
from interview.catalog import load_catalog
from interview.session import Session, SessionInvalid

EN, AR = apphost.LABELS["en"], apphost.LABELS["ar"]
OLD = {SALES: 75000, ORDERS: 20000}
LISTED = {ONE: (SALES,), TWO: (SALES, ORDERS), GIVEN: (), NONE: ()}
NAMED = {"en": {SALES: "no, 95,000 for sales orders", ORDERS: "no, 95,000 for purchase orders"}, "ar": {SALES: "لا، 95 ألف لأوامر البيع", ORDERS: "لا، 95 ألف لأوامر الشراء"}}
CASES = [pytest.param(t, state, does or Does(), id=f"{state}-{t}") for text, *all_ in ROWS for state, does in zip(STATES, all_) for t in spellings(text)]


def lang_of(text) -> str:
    return "ar" if any("\u0600" < c < "\u06ff" for c in text) else "en"


def begin(srv, state):
    """A new chat in this state."""
    srv.deps.runtime._sessions.clear()
    s = held(srv, **{q: v for q, v in OLD.items() if state in (TWO, GIVEN) or (state, q) == (ONE, SALES)})
    for q in LISTED[state]:
        s.answers[q]["status"] = "proposed"
    return s


def stored(s) -> dict:
    """The limits that the owner has said yes to."""
    return {q: s.answers[q]["values"][q] for q in (SALES, ORDERS, DISCOUNT) if s.answers.get(q, {}).get("status") == "confirmed"}


def listed(s) -> dict:
    """The limits on the list that waits for a yes, with the amount it shows."""
    return {q: (s.pending.get(q) or s.answers[q]["values"])[q] for q in (SALES, ORDERS, DISCOUNT) if q in s.pending or s.answers.get(q, {}).get("status") == "proposed"}


def test_the_table_is_large_enough_and_has_both_languages():
    texts = [t for t, *_ in ROWS]
    assert len(set(texts)) == len(texts) == 57 and sum(lang_of(t) == "ar" for t in texts) == 25


@pytest.mark.parametrize("text,state,does", CASES)
def test_the_table(chat, text, state, does):  # noqa: F811
    lang = lang_of(text)
    w, before = apphost.LABELS[lang], {q: OLD[q] for q in LISTED[state]}
    given = OLD if state == GIVEN else {}
    new = {**before, **{q: v for q, (v,) in does.shows.items()}}
    one = [q for q in does.offers if does.offers[q] == next(iter(does.offers.values())) and state == NONE] or list(does.offers)[:1]  # what one question is about

    def play(*more):
        s = begin(chat, state)
        replies = [say(chat, x, locale=lang) for x in (text, *more)]
        return s, replies

    yes, no, hmm = ("نعم", "لا", "امم") if lang == "ar" else ("yes", "no", "hmm")

    s, (reply,) = play()  # ---- what is listed, and what is asked
    assert stored(s) == given and listed(s) == new, reply
    assert {q: tuple(o["values"]) for q, o in s.offers.items()} == does.offers
    assert all(f"{v:,}" in reply for v in new.values()) and (w["check"] in reply) == bool(new and not does.asks)
    assert (w["limit_in_list"].split("{limits}")[1].split("{")[0] in reply) == bool(does.asks)

    for more in ((), (hmm,)):
        s, replies = play(*more, yes)  # ---- a yes, also after a "hmm"
        if does.asks:
            assert stored(s) == given and listed(s) == new and w["saved"] not in replies[-1]
            assert reply.split("\n\n")[-1] in replies[-1] and replies[-1] == say(chat, yes, locale=lang) and stored(s) == given  # the same question, each time
        elif new:
            assert stored(s) == {**given, **new} and set(s.offers) == set(does.offers)
        elif does.offers:
            values = does.offers[one[0]]
            assert stored(s) == ({**given, **{q: values[0] for q in one}} if len(values) == 1 else given)
        else:
            assert stored(s) == given

        s, _ = play(*more, no)  # ---- a no
        assert stored(s) == given and not listed(s) and not s.doubts
        if not new:
            assert not set(one) & set(s.offers)

    if does.asks:  # ---- another number: one for each limit that was asked about; until the last one a yes stores nothing
        s, _ = play()
        for i, q in enumerate(does.asks):
            say(chat, yes, locale=lang)
            assert stored(s) == given
            say(chat, NAMED[lang][q], locale=lang)
            assert listed(s)[q] == 95000
        say(chat, yes, locale=lang)
        assert stored(s) == {**given, **new, **dict.fromkeys(does.asks, 95000)}
        if len(does.asks) == 1:
            s, _ = play("95,000", yes)  # the number alone
            assert stored(s) == {**given, **new, does.asks[0]: 95000}
            old = before[does.asks[0]]
            s, _ = play(f"{old:,}", yes)  # the old number, when they write it
            assert stored(s) == {**given, **new}
    elif does.shows:
        for q in does.shows:
            s, _ = play(NAMED[lang][q], yes)
            assert stored(s) == {**given, **new, q: 95000}
    elif does.offers and not new:
        number = 12 if one[0] == DISCOUNT else 95000
        s, _ = play(f"{number:,}", yes)
        assert stored(s) == {**given, **dict.fromkeys(one[:1], number)}


@pytest.mark.parametrize("text,state,does", [c for c in CASES if c.values[1] in LISTED and LISTED[c.values[1]] and (c.values[2].shows or c.values[2].asks)])
def test_an_ai_that_reads_the_number_right_changes_nothing_in_the_table(host, ai, text, state, does):  # noqa: F811
    s, lang = begin(host, state), lang_of(text)
    right = {q: v[0] for q, v in does.shows.items()} or {q: min(v for v in seen if v) for q, seen in read(text, OLD)[1].items() if q in does.asks and any(seen)}
    ai.on(text, [(q, {q: v}, text) for q, v in right.items()])
    before = listed(s)
    say(host, text, locale=lang)
    assert listed(s) == {**before, **{q: v for q, (v,) in does.shows.items()}}
    new = listed(s)
    say(host, "yes", locale=lang)
    assert stored(s) == ({} if does.asks else new)


def test_only_the_number_that_the_ai_sees_is_asked_about_and_a_yes_keeps_nothing(host, ai):  # noqa: F811
    s, text = begin(host, ONE), "I'd be happier with 90,000"  # code has no word for it
    ai.on(text, [(SALES, {SALES: 90000}, "90,000")])
    assert "You wrote 90,000." in say(host, text) and not stored(s)
    assert "You wrote 90,000." in say(host, "yes") and not stored(s) and listed(s) == {SALES: 75000}
    again = "75,000 was fine back then"  # the old number from the AI alone picks nothing
    ai.on(again, [(SALES, {SALES: 75000}, "75,000")])
    say(host, again)
    say(host, "yes")
    assert not stored(s)
    again = "our rent is 75,000"  # and neither does one that code passes over
    ai.on(again, [(SALES, {SALES: 75000}, "75,000")])
    say(host, again)
    say(host, "yes")
    assert not stored(s) and set(s.doubts) == {SALES}
    say(host, "90,000")
    say(host, "yes")
    assert stored(s) == {SALES: 90000}


@pytest.mark.parametrize("text", spellings("keep 75,000", "leave it at 75,000", "no, keep it at 75,000", "75,000 is right", "75,000 for sales orders", "Sales orders above 75,000 need my approval", "خليها 75 ألف", "75 ألف لأوامر البيع"))
def test_the_owner_can_pick_the_number_that_is_on_the_list(chat, text):  # noqa: F811
    s = begin(chat, ONE)
    say(chat, "I'd rather have 90,000 for sales orders")
    say(chat, text)
    assert not s.doubts and listed(s) == {SALES: 75000}
    say(chat, "yes")
    assert stored(s) == {SALES: 75000}


def test_the_old_number_from_the_ai_does_not_push_out_the_new_one(host, ai):  # noqa: F811
    s, text = begin(host, ONE), "Sales orders above 90,000 need my approval. With 75,000 I would sign all day."
    ai.on(text, [(SALES, {SALES: 75000}, "75,000")])
    assert "90,000" in say(host, text)
    say(host, "yes")
    assert not stored(s) and set(s.doubts) == {SALES}


def test_nothing_else_on_the_list_is_stored_either_until_the_number_is_picked(chat):  # noqa: F811
    s = begin(chat, ONE)
    s.answers["q_country"] = {"values": {"country": "ae"}, "source": "owner", "status": "proposed", "quote": "Dubai"}
    first = say(chat, "I'd rather have 90,000 for sales orders")
    for text in ("yes", "ok", "Yes, that's right", "correct", "نعم"):
        say(chat, text)
        assert not stored(s) and s.answers["q_country"]["status"] == "proposed", text
    assert "Which number do you want" in first
    say(chat, "90,000")
    say(chat, "yes")
    assert stored(s) == {SALES: 90000} and s.answers["q_country"]["status"] == "confirmed"


def test_a_change_of_a_confirmed_limit_that_waits_is_held_the_same_way(chat):  # noqa: F811
    s = held(chat, **{SALES: 60000})
    say(chat, "Sales orders above 75,000 need my approval")
    assert s.pending == {SALES: {SALES: 75000}}
    say(chat, "no, don't make it 90,000 for sales orders")
    say(chat, "yes")
    assert stored(s) == {SALES: 60000} and s.pending == {SALES: {SALES: 75000}}
    say(chat, "75,000")
    assert not s.doubts
    say(chat, "raise it by 5,000")
    say(chat, "no")
    assert stored(s) == {SALES: 60000} and not s.pending and not s.doubts
    say(chat, "Sales orders above 75,000 need my approval")
    say(chat, "yes")
    assert stored(s) == {SALES: 75000}


def test_the_yes_is_held_where_it_is_taken_whatever_led_to_it(chat):  # noqa: F811
    s = begin(chat, ONE)
    s.doubts = {SALES: ["90,000"]}
    for _ in range(3):
        chat.deps.runtime.lists._settle(s, True)
        assert not stored(s) and listed(s) == {SALES: 75000}
    chat.deps.runtime.lists._settle(s, False)
    assert not listed(s) and not s.doubts and s.unread == [SALES]


def test_the_open_number_survives_a_restart_and_a_bad_one_is_refused(chat):  # noqa: F811
    s = begin(chat, ONE)
    say(chat, "I'd rather have 90,000 for sales orders")
    row = json.loads(json.dumps(s.to_dict()))
    assert Session.from_dict(row, load_catalog()).doubts == s.doubts == {SALES: ["90,000"]}
    assert Session.from_dict({k: v for k, v in row.items() if k != "doubts"}, load_catalog()).doubts == {}  # a session from before
    for bad in (5, {SALES: 5}, {SALES: [{}]}, {SALES: [["90,000"]]}):
        with pytest.raises(SessionInvalid):
            Session.from_dict({**row, "doubts": bad}, load_catalog())


# ---- «شرا» is «شراء» as people type it
@pytest.mark.parametrize("text,sure,unsure", [(t, a, b) for text, a, b in [
    ("أي شرا فوق 5000 أو خصم فوق 10% لازم أوافق عليه", {}, {ORDERS: {5000}, DISCOUNT: {10}}), ("لو أمر الشرا عدى 10 آلاف لازم أنا اللي أوافق", {}, {ORDERS: {10000}}),
    ("أوامر الشرا فوق 25 ألف تحتاج موافقتي", {ORDERS: 25000}, {}), ("أي أمر شرا فوق 25 ألف يحتاج موافقتي", {ORDERS: 25000}, {}), ("الشرا فوق 25 ألف يحتاج موافقتي", {ORDERS: 25000}, {}),
    ("حد الشرا 30 ألف", {ORDERS: 30000}, {}), ("البيع والشرا فوق 90,000 يحتاج موافقتي", {SALES: 90000, ORDERS: 90000}, {}), ("طلبات الشرا فوق 25 ألف لازم تعدي عليا", {ORDERS: 25000}, {})] for t in spellings(text)])
def test_a_purchase_without_its_last_letter_is_a_purchase(text, sure, unsure):
    for state in ({}, {"before": OLD}, {"before": OLD, "waiting": (SALES, ORDERS)}, {"before": {SALES: 75000}, "waiting": (SALES,)}):
        got = read(text, **state)
        assert got == (sure, unsure) or not sure and SALES not in got[0] and SALES not in got[1] and got[1].keys() == unsure.keys(), text
    assert read(text) == (sure, unsure) == read(text.replace("شرا", "شراء"))


@pytest.mark.parametrize("word", ["الشراكة", "شراب", "الشرائح", "بشراسة", "شراع"])
def test_a_longer_word_that_begins_the_same_is_no_purchase(word):
    assert ORDERS not in read(f"لا، {word} 90,000 لأوامر البيع")[1] and read(f"عندنا {word} فوق 5000") == ({}, {})


# ---- what costs no question, and what costs one
@pytest.mark.parametrize("more", ["It's a family business.", "This is important.", "It is very important to me.", "No VAT for us.", "We are a family company.", "ما عندنا ضريبة", "هذا مهم", "هي شركة عائلية"])
def test_a_harmless_next_sentence_leaves_a_plain_limit_alone(more):
    assert read(f"Sales orders above 90,000 need my approval. {more}") == ({SALES: 90000}, {})
    assert read(f"طلبات البيع فوق 90,000 تحتاج موافقتي. {more}") == ({SALES: 90000}, {})


@pytest.mark.parametrize("more", ["It's not important.", "It's a mistake.", "It's an old company rule.", "It's my brother's company now, not mine.", "This is no longer important.", "No VAT, and no approval either.", "هذا غلط", "هذا مو مهم", "ما عندنا موافقات"])
def test_a_next_sentence_that_may_take_it_back_is_still_asked_about(more):
    assert read(f"Sales orders above 90,000 need my approval. {more}") == ({}, {SALES: {90000}})


@pytest.mark.parametrize("text", spellings("أعلى بـ 5000", "أعلى ب 5000", "أقل بـ 5000", "5000 higher", "higher by 5,000"))
def test_higher_by_an_amount_alone_is_asked_with_the_sum(text):
    assert read(text, {SALES: 75000}) == ({}, {SALES: {70000 if "أقل" in text else 80000}}) and read(text) == ({}, {})
    assert read("المبيعات أعلى بـ 5000 من السنة الماضية", {SALES: 75000}) == ({}, {})


@pytest.mark.parametrize("text", spellings("We give a 10% discount to regular customers", "نعطي خصم 10% للعملاء الدائمين", "we offer 5% discounts in Ramadan", "بنقدم خصم 10% في رمضان"))
def test_a_discount_for_customers_gets_no_question(text):
    for state in ({}, {"before": {SALES: 75000}}, {"asked": SALES}, {"asked": DISCOUNT}, {"before": {SALES: 75000}, "waiting": (SALES,)}, {"before": {DISCOUNT: 15}, "waiting": (DISCOUNT,)}):
        assert read(text, **state) == ({}, {}), state


@pytest.mark.parametrize("text", spellings(
    "Our sales are 2,400,000", "sales were 480,000 last quarter", "We sold for 640,000 this year", "Sales reached 900,000", "We sell a pallet for 1,450", "The forklift costs 85,000", "the price is 1,200 dirhams",
    "Our financial year ends 31 December", "we go live on 15 March", "المبيعات وصلت 480 ألف", "بعنا بـ 640 ألف هالسنة", "سعر الرافعة 85 ألف درهم", "الرافعة كلفتنا 85 ألف", "السنة المالية تنتهي 31 ديسمبر", "نبدأ يوم 15 مارس"))
def test_at_the_question_a_figure_a_price_and_a_date_get_no_question(text):
    assert read(text, asked=SALES) == ({}, {})


@pytest.mark.parametrize("text", spellings("Sales of 90,000 last quarter", "المبيعات وصلت 90,000"))
def test_beside_a_list_with_that_limit_a_figure_is_asked_about(text):
    """It may be the number that the owner wants: a yes must not pass over it."""
    assert read(text, OLD, waiting=(SALES, ORDERS)) == ({}, {SALES: {90000}}) and read(text, {ORDERS: 20000}, waiting=(ORDERS,)) == read(text) == ({}, {})


@pytest.mark.parametrize("text", spellings("we'd like 90,000", "for us 90,000 would do", "I sell a lot, so 90,000", "إحنا يناسبنا 90,000"))
def test_at_the_question_an_answer_in_other_words_is_still_asked_about(text):
    assert read(text, asked=SALES) == ({}, {SALES: {90000}})


@pytest.mark.parametrize("text", ["5,000 dollars less", "50 dollars less", "5,000 دولار أقل"])
def test_an_amount_in_dollars_gets_one_answer(chat, text):  # noqa: F811
    w = apphost.LABELS[lang := lang_of(text)]
    s = held(chat, **OLD, **{DISCOUNT: 10})
    reply = say(chat, text, locale=lang)
    assert w["other_currency"].format(currency="AED") in reply and not s.offers and w["limit_pick"].split("{")[0] not in reply
    assert stored(s) == {**OLD, DISCOUNT: 10}


@pytest.mark.parametrize("text", ["no, 90,000 dollars for sales orders", "لا، 90,000 دولار لأوامر البيع"])
def test_a_correction_in_another_currency_never_stores_the_old_number(chat, text):  # noqa: F811
    s, w = begin(chat, ONE), apphost.LABELS[lang := lang_of(text)]
    assert w["other_currency"].format(currency="AED") in say(chat, text, locale=lang)
    say(chat, "yes", locale=lang)
    assert not stored(s) and s.unread == [SALES]


@pytest.mark.parametrize("text", ["no, 90,000 for sales orders " * 140, "لا، خليها 90 ألف لأوامر البيع " * 120, "It's a family " * 280, "شرا " * 1000, "no, make sales orders " * 180])
def test_a_long_message_is_read_in_a_moment(text):
    import time
    for at_ in ({"waiting": (SALES,)}, {"asked": SALES}):
        began = time.perf_counter()
        read(text, {SALES: 75000}, **at_)
        assert time.perf_counter() - began < 1.5
