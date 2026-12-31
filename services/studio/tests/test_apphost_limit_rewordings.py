"""WEB-062: an amount beside a list of limits that nothing placed holds the yes, whatever the sentence, with every kind of AI and with none. The sentences
are in `limit_rewordings.py`; those of the first tables were written before the rule."""
from __future__ import annotations

import json
import re
import threading

import pytest

from services.studio import apphost
from test_apphost import TOKEN, say
from test_apphost_free_text import ScriptedAI, at, session
from test_apphost_limit_corrections import GIVEN, NONE, OLD, ONE, TWO, begin, lang_of, listed, stored
from test_apphost_limits import DISCOUNT, NEEDED, ORDERS, SALES
from limit_rewordings import (ATTACHED, BESIDE_A_COUNT, EASED, HARMLESS, IS_WRONG, KEEPS, LATER, LATER_HARMLESS, NEEDLESS, NO_FIGURE, NOT_UNDERSTOOD, OWN_NUMBER, PRIVATE, PRIVATE_GROUPED, REVIEW,
                              REVIEW_HARMLESS, REVIEW_NO_FIGURE, REWORDED, ROUND_8, SAID_PRIVATE, STILL_AMOUNTS, SWAPPED)
from interview.free_text import hide_private, hide_registration
from interview.limits import left_over, limits_in

YES = {"en": "yes", "ar": "نعم"}
FIRST = {"en": "I'd be happier with 90,000", "ar": "أبغاها 90 ألف"}
SENTENCES = [*REWORDED, *REVIEW, *((t, None) for t in LATER)]
INNOCENT = list(dict.fromkeys([*HARMLESS, *REVIEW_HARMLESS, *LATER_HARMLESS]))
MODES = ("silent", "down", "slow", "right", "none")


class Port(ScriptedAI):
    """An AI that finds nothing, fails, is too slow, or reads the amount right."""
    mode, amount = "silent", None

    def extract(self, request):
        self.calls.append(request)
        if self.mode == "down":
            raise RuntimeError("no connection")
        if self.mode == "slow":
            raise TimeoutError("too slow")
        text = request["untrusted_text"]
        return {"facts": [{"qid": SALES, "values": {SALES: self.amount}, "quote": text}] if self.mode == "right" and self.amount else [], "other_requests": []}


@pytest.fixture(scope="module")
def hosts():
    port, servers = Port(), []
    for ai in (port, None):
        servers.append(apphost.make_server(port=0, token=TOKEN, ai=ai))
        threading.Thread(target=servers[-1].serve_forever, daemon=True).start()
    yield port, *servers
    for srv in servers:
        srv.shutdown()
        srv.server_close()


@pytest.fixture()
def start(hosts):
    port, with_ai, without = hosts

    def go(mode, state, amount=None):
        port.mode, port.amount = mode, amount
        if mode != "none":
            return with_ai, begin(with_ai, state)
        without.deps.runtime._sessions.clear()
        say(without, "hello")
        s = session(without)
        s.answers = {q: {"values": dict(v), "source": "owner", "status": "confirmed"} for q, v in NEEDED.items()}
        s.current = "q_languages"
        for q in {ONE: (SALES,), TWO: (SALES, ORDERS), GIVEN: (SALES, ORDERS), NONE: ()}[state]:
            s.answers[q] = {"values": {q: OLD[q]}, "source": "owner", "status": "confirmed" if state == GIVEN else "proposed", "quote": f"above {OLD[q]:,}"}
        return without, s
    return go


def names(reply, value) -> bool:
    return value is None or f"{value:,}" in reply or f"{value // 1000} {value % 1000:03}" in reply


def test_the_tables_are_large_enough_and_have_both_languages():
    for rows, least in ((REWORDED, 65), (REVIEW, 63), (HARMLESS, 40), (LATER, 95)):
        texts = [x if isinstance(x, str) else x[0] for x in rows]
        assert len(set(texts)) == len(texts) >= least and sum(lang_of(t) == "ar" for t in texts) >= 20
    assert len(NEEDLESS) == 17 and NEEDLESS <= set(INNOCENT) and len(INNOCENT) == 170


@pytest.mark.parametrize("text,meant", SENTENCES)
def test_after_another_amount_a_yes_never_stores_the_listed_number(start, text, meant):
    lang = lang_of(text)
    for mode in MODES:
        for state in (ONE, TWO):
            for more in ((), ("امم" if lang == "ar" else "hmm",)):
                srv, s = start(mode, state, meant)
                replies = [say(srv, x, locale=lang) for x in (text, *more)]
                was, held = listed(s), bool(s.doubts)
                assert not stored(s) and (names(replies[0], meant) or not was), (mode, state, replies[0])
                assert held == (apphost.LABELS[lang]["limit_keep_reply"] in replies[-1])
                say(srv, YES[lang], locale=lang)
                if held:
                    assert not stored(s) and listed(s) == was, (mode, state)
                else:  # the list has the new number; an amount in another currency takes the old one off
                    assert stored(s) == was and was.get(SALES) != 75000 and (meant is None or was.get(SALES) in (None, meant)), (mode, state)


@pytest.mark.parametrize("text,meant", SENTENCES)
def test_without_a_list_nothing_is_stored_that_the_chat_has_not_shown(start, text, meant):
    lang = lang_of(text)
    for mode in ("silent", "down", "right"):
        for state in (GIVEN, NONE):
            srv, s = start(mode, state, meant)
            before = stored(s)
            reply = say(srv, text, locale=lang)
            assert stored(s) == before
            say(srv, YES[lang], locale=lang)
            assert all(f"{v:,.10g}" in reply for q, v in stored(s).items() if before.get(q) != v), (mode, state, reply)


@pytest.mark.parametrize("text", [*NO_FIGURE, *REVIEW_NO_FIGURE])
def test_a_change_without_a_number_holds_the_yes_too(start, text):
    lang = lang_of(text)
    for mode in MODES[:3] + MODES[4:]:
        for state in (ONE, TWO):
            srv, s = start(mode, state)
            w, reply = apphost.LABELS[lang], say(srv, text, locale=lang)
            assert w["limit_in_list"].split("{")[0] in reply and w["limit_wrote"].split("{")[0] + text not in reply
            say(srv, YES[lang], locale=lang)
            assert not stored(s)
            say(srv, w["limit_keep_reply"], locale=lang)
            say(srv, YES[lang], locale=lang)
            assert stored(s) == {q: OLD[q] for q in ((SALES,) if state == ONE else (SALES, ORDERS))}


@pytest.mark.parametrize("text", INNOCENT)
def test_a_harmless_number_is_no_limit_and_takes_no_place(start, text):
    lang = lang_of(text)
    for mode in ("silent", "down", "none"):
        for state in (ONE, TWO):
            srv, s = start(mode, state)
            before = listed(s)
            say(srv, text, locale=lang)
            assert bool(s.doubts) == (text in NEEDLESS), (mode, state)
            say(srv, YES[lang], locale=lang)
            assert {q: v for q, v in stored(s).items() if q != DISCOUNT} == ({} if text in NEEDLESS else before)  # "the discount limit is 10%" states another one
            srv, s = start(mode, state)  # and after the question about 90,000
            say(srv, FIRST[lang], locale=lang)
            reply = say(srv, text, locale=lang)
            assert all(words[0] == s.doubts[SALES][0] and (len(words) > 1) == (text in NEEDLESS) for words in s.doubts.values()) and "90,000" in reply
            say(srv, YES[lang], locale=lang)
            assert not stored(s) and {**listed(s), **before} == listed(s)


@pytest.mark.parametrize("text", INNOCENT)
def test_a_harmless_number_does_not_replace_the_one_in_a_question_without_a_list(start, text):
    lang = lang_of(text)
    srv, s = start("silent", GIVEN)
    say(srv, "I'd rather have 90,000 for sales orders")
    say(srv, text, locale=lang)
    assert s.offers[SALES]["values"][0] == 90000 and (len(s.offers[SALES]["values"]) == 1 or text in NEEDLESS)


# ---- the way out: the question says it, and it works with every AI and with none
@pytest.mark.parametrize("answer,holds", [
    ("yes 90,000", 90000), ("make it the 90,000", 90000), ("the 90,000", 90000), ("ok 90k", 90000), ("90,000", 90000), ("نعم 90 ألف", 90000), ("خليها 90 ألف", 90000), ("make it 95,000", 95000),
    ("keep it", 75000), ("Keep it.", 75000), ("yes, keep it", 75000), ("no, leave it as it is", 75000), ("keep the old one", 75000), ("75,000", 75000), ("yes 75,000", 75000), ("keep 75,000", 75000),
    ("خليها كما هي", 75000), ("خليها زي ما هي", 75000), ("كما هي", 75000), ("لا، خليها مثل ما هي", 75000), ("٧٥ ألف", 75000)])
def test_the_question_can_be_answered(start, answer, holds):
    lang = lang_of(answer)
    for mode in MODES[:3] + MODES[4:]:
        srv, s = start(mode, ONE)
        w = apphost.LABELS[lang]
        say(srv, FIRST[lang], locale=lang)
        reply = say(srv, answer, locale=lang)
        assert not s.doubts and not stored(s) and listed(s) == {SALES: holds} and f"{holds:,}" in reply and w["limit_keep_reply"] not in reply, mode
        say(srv, YES[lang], locale=lang)
        assert stored(s) == {SALES: holds}


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_the_question_says_how_to_keep_change_and_drop(start, lang):
    for mode in ("silent", "down", "none"):
        w, (srv, s) = apphost.LABELS[lang], start(mode, ONE)
        reply = say(srv, FIRST[lang], locale=lang)
        for key, more in (("limit_wrote", {"amounts": "90,000"}), ("limit_keep", {"old": "AED\u00a075,000", "reply": w["limit_keep_reply"]}), ("limit_take", {"example": w[f"limit_example_{SALES}"].format(value="AED\u00a075,000")}), ("say_no", {})):
            assert reply.count(w[key].format(**more)) == 1, (mode, key)
        assert w["nothing"] not in reply and w["check"] not in reply
        say(srv, "لا" if lang == "ar" else "no", locale=lang)
        assert not listed(s) and not s.doubts and not stored(s) and s.unread == [SALES]


@pytest.mark.parametrize("answer,sales,orders", [
    ("90,000 for sales and 30,000 for purchase orders", 90000, 30000), ("no, 90,000 for sales orders and 30,000 for purchase orders", 90000, 30000), ("30,000 for purchase orders and 90,000 for sales orders", 90000, 30000),
    ("sales orders 90,000, purchase orders 20,000", 90000, 20000), ("90 ألف للبيع و30 ألف للشراء", 90000, 30000), ("لا، 90 ألف لأوامر البيع و30 ألف لأوامر الشراء", 90000, 30000), ("keep it", 75000, 20000)])
def test_with_two_limits_in_question_one_sentence_answers_both(start, answer, sales, orders):
    lang = lang_of(answer)
    for mode in ("silent", "down", "none"):
        srv, s = start(mode, TWO)
        say(srv, FIRST[lang], locale=lang)
        assert set(s.doubts) == {SALES, ORDERS}
        say(srv, answer, locale=lang)
        assert not s.doubts and listed(s) == {SALES: sales, ORDERS: orders}
        say(srv, YES[lang], locale=lang)
        assert stored(s) == {SALES: sales, ORDERS: orders}


def test_with_two_limits_in_question_one_of_them_is_taken_and_the_other_still_asked(start):
    srv, s = start("silent", TWO)
    say(srv, FIRST["en"])
    say(srv, "90,000 for sales orders")
    assert listed(s) == {SALES: 90000, ORDERS: 20000} and set(s.doubts) == {ORDERS}
    for text in ("yes", "yes 90,000 for sales orders", "90,000 for sales orders and 40,000 for sales orders"):
        say(srv, text)
        assert not stored(s) and ORDERS in s.doubts
    say(srv, "keep it")
    assert listed(s)[ORDERS] == 20000 and ORDERS not in s.doubts


@pytest.mark.parametrize("text", ["I'd be happier with 15%", "15 suits us better", "fifteen percent sounds right", "15% is what we agreed", "أفضل 15%", "١٥٪ أنسب", "خمسة عشر بالمئة أحسن"])
def test_a_discount_on_the_list_is_held_the_same_way(start, text):
    lang = lang_of(text)
    for mode in ("silent", "down", "none"):
        for old, answer, new in ((10, "15%", 15), (10, "keep it", 10)):
            srv, s = start(mode, NONE)
            s.answers[DISCOUNT] = {"values": {DISCOUNT: old}, "source": "owner", "status": "proposed", "quote": "above 10%"}
            say(srv, text, locale=lang)
            say(srv, "yes", locale=lang)
            assert not stored(s) and set(s.doubts) == {DISCOUNT}
            say(srv, answer, locale=lang)
            say(srv, "yes", locale=lang)
            assert stored(s) == {DISCOUNT: new}


def test_a_change_that_waits_for_a_confirmed_limit_is_held_and_can_be_kept(start):
    srv, s = start("silent", GIVEN)
    say(srv, "Sales orders above 85,000 need my approval")
    assert s.pending == {SALES: {SALES: 85000}}
    assert "You wrote 75,000." in say(srv, "my accountant says 75,000")  # the confirmed one is another amount than the listed one
    say(srv, "yes")
    assert stored(s)[SALES] == 75000 and s.pending
    say(srv, "keep it")
    say(srv, "yes")
    assert stored(s)[SALES] == 85000


# ---- where the message itself is not read
def test_a_message_that_opens_a_chat_again_holds_the_yes(start):
    for mode in ("silent", "down", "none"):
        srv, s = start(mode, ONE)
        reply = say(srv, FIRST["en"], thread="th-2")
        assert "You wrote 90,000." in reply
        say(srv, "yes", thread="th-2")
        assert not stored(s)
        say(srv, "90,000", thread="th-2")
        say(srv, "yes", thread="th-2")
        assert stored(s) == {SALES: 90000}


def test_an_amount_beside_an_emirates_id_holds_the_yes_and_the_id_does_not(start):
    for mode in ("silent", "none"):
        srv, s = start(mode, ONE)
        assert "You wrote 90,000." in say(srv, "My ID is 784-1990-1234567-1 and I'd be happier with 90,000")
        say(srv, "yes")
        assert not stored(s) and "1234567" not in json.dumps(s.to_dict())
        srv, s = start(mode, ONE)
        say(srv, "784-1990-1234567-1")
        assert not s.doubts


def test_without_an_ai_code_reads_the_limits_beside_a_list_and_no_vat_number(start):
    for text, held in (("our VAT number is 100123456700003", False), ("our VAT number is 100123456700003 and I'd be happier with 90,000", True)):
        srv, s = start("none", ONE)
        before = set(s.answers)
        say(srv, text)
        assert set(s.answers) == before and not s.pending and bool(s.doubts) == held


# ---- a number that is another fact, or another limit, is placed
def test_a_number_that_the_ai_reads_as_another_fact_asks_nothing(start, hosts):
    srv, s = start("silent", ONE)
    text = "they settle after 45, always"
    plain = hosts[0].extract
    hosts[0].extract = lambda r: {"facts": [{"qid": "q_customer_terms", "values": {"q_customer_terms": 45}, "quote": text}], "other_requests": []}
    try:
        say(srv, text)
    finally:
        hosts[0].extract = plain
    assert ("q_customer_terms" in s.answers) != bool(s.doubts)


def test_another_limit_in_the_same_message_is_placed(start):
    srv, s = start("silent", ONE)
    say(srv, "Purchase orders above 30,000 need my approval")
    assert not s.doubts and listed(s) == {SALES: 75000, ORDERS: 30000}
    say(srv, "Purchase orders above 35,000 need my approval. And I'd be happier with 90,000")
    assert not stored(s) and s.doubts


def test_the_first_amount_stays_in_the_question_however_many_follow(start):
    srv, s = start("silent", ONE)
    say(srv, FIRST["en"])
    for n in range(91, 99):
        say(srv, f"my accountant says {n},000")
    assert s.doubts[SALES][0] == "90,000" and len(s.doubts[SALES]) == 5 and s.doubts[SALES][-1] == "98,000"
    say(srv, "I'd be happier with 98k")
    assert len(s.doubts[SALES]) == 5


def test_the_listed_number_is_no_other_amount(start):
    srv, s = start("silent", ONE)
    for text in ("my accountant says 75,000", "we always had 75 there", "I'd say 75k"):
        say(srv, text)
        assert not s.doubts and listed(s) == {SALES: 75000}, text
    say(srv, "Hmm, 75,000 is too small. 90,000.")
    assert not s.doubts and listed(s) == {SALES: 90000}  # the old number is the one that they took off the list
    say(srv, "my accountant says 75,000")
    assert s.doubts == {SALES: ["75,000"]}


def test_a_plain_number_is_named_and_not_called_left_out(start):
    srv, s = start("silent", ONE)
    reply = say(srv, "I'd be happier with 90000")
    assert "You wrote 90,000." in reply and apphost.LABELS["en"]["hidden_number"] not in reply


def test_the_same_amount_is_named_once(start):
    srv, s = start("silent", ONE)
    for text in (FIRST["en"], "my accountant says 90k", "ninety thousand sounds right"):
        reply = say(srv, text)
        assert s.doubts == {SALES: ["90,000"]} and "You wrote 90,000." in reply


def test_a_new_amount_goes_to_the_limit_in_question_only(start):
    srv, s = start("silent", TWO)
    say(srv, FIRST["en"])
    say(srv, "90,000 for sales orders")
    say(srv, "my accountant says 95,000")
    assert s.doubts == {ORDERS: ["90,000", "95,000"]}


def test_another_amount_goes_into_the_question_without_a_list(start):
    srv, s = start("silent", GIVEN)
    say(srv, "I'd rather have 90,000 for sales orders")
    assert "90,000 and 95,000" in say(srv, "my card says 95,000")
    say(srv, "yes")
    assert stored(s)[SALES] == 75000 and s.offers[SALES]["values"] == [90000, 95000]
    say(srv, "95,000")
    say(srv, "yes")
    assert stored(s)[SALES] == 95000


def test_keep_it_is_an_answer_only_to_our_question(start, hosts):
    srv, _ = start("silent", ONE)
    calls = len(hosts[0].calls)
    say(srv, "keep it")
    assert len(hosts[0].calls) == calls + 1  # read like any message
    say(srv, FIRST["en"])
    calls = len(hosts[0].calls)
    say(srv, "keep it")
    assert len(hosts[0].calls) == calls


def test_an_amount_alone_beside_a_list_without_a_limit_is_asked_about():
    for text in ("make it 90,000", "the limit is 90,000"):
        assert limits_in(text, {SALES: 75000}, None, ("q_country",)) == ({}, {SALES: {"90,000": 90000}})


@pytest.mark.parametrize("text,now,found", [
    ("I'd be happier with 15%", (SALES, DISCOUNT), {DISCOUNT: ["15%"]}), ("I'd be happier with 15%", (SALES,), {}), ("I'd be happier with 12", (DISCOUNT,), {DISCOUNT: ["12"]}), ("I'd be happier with 90,000", (DISCOUNT,), {}),
    ("AED 50 is better", (SALES, DISCOUNT), {SALES: ["AED 50"[4:]]}), ("90,000 or 95,000", (SALES,), {SALES: ["90,000", "95,000"]})])
def test_an_amount_is_asked_about_for_the_limits_it_can_be(text, now, found):
    assert left_over(text, {75000, 10}, dict.fromkeys(now)) == found


@pytest.mark.parametrize("text", ["I'd be happier with 90,000 " * 150, "90,000 " * 570, "in 2019 " * 500, "10% " * 1000, "our rent " * 440, "أبغاها ٩٠ ألف " * 280, "9/9 " * 1000, "open " * 800, "for sales and 90,000 " * 190, "90,000 for sales orders and " * 140 + "x", "yes " * 900 + "90,000", "sales orders 90,000 " * 200, "1 " * 2000, "1-" * 2000, "4111 " * 800])
def test_a_long_message_is_looked_through_in_a_moment(text):
    import time
    began = time.perf_counter()
    left_over(text, {75000}, {SALES: 75000, ORDERS: 20000, DISCOUNT: 10})
    limits_in(text, {SALES: 75000}, None, (SALES, ORDERS), (SALES, ORDERS))
    assert time.perf_counter() - began < 1.5


# ---- round 8: a yes is always an informed yes
def still(s, lang, was=None) -> str:
    """The sentence that names each limit on the list with its number, or each one that is as it `was`."""
    w = apphost.LABELS[lang]
    items = [w.get("limit_above", "{limit}{value}").format(limit=w[f"limit_{q}"], value=f"{v}%" if q == DISCOUNT else f"AED\u00a0{v:,.10g}") for q, v in listed(s).items() if was is None or was.get(q) == v]
    return w.get("limit_still", "{limits}?").format(limits=items[0] if len(items) == 1 else w["limit_and"].format(first=items[0], next=items[1]))


def informed(start, mode, state, text) -> bool:
    """After `text` beside the list: a yes stores nothing while the chat asks which number holds, or else exactly the numbers that its last answer named
    in a sentence. True when it asked."""
    lang = lang_of(text)
    w, (srv, s) = apphost.LABELS[lang], start(mode, state)
    was = listed(s)
    reply = say(srv, text, locale=lang)
    held = bool(s.doubts)
    assert not stored(s) and w["nothing"] not in reply, (mode, state, reply)
    if held:
        assert w["limit_in_list"].split("{")[0] in reply and w["check"] not in reply, (mode, state, reply)
    elif any(listed(s).get(q) == v for q, v in was.items()):
        assert reply.count(still(s, lang, was)) == 1 and w["check"] in reply, (mode, state, reply)
    now = listed(s)
    say(srv, YES[lang], locale=lang)
    assert stored(s) == ({} if held else now), (mode, state)
    return held


def test_the_tables_of_round_8_have_both_languages():
    assert len(set(ROUND_8)) == len(ROUND_8) == 82 and sum(lang_of(t) == "ar" for t in ROUND_8) >= 30


@pytest.mark.parametrize("text", ROUND_8)
def test_a_yes_is_about_the_number_that_the_last_answer_named(start, text):
    asks = dict.fromkeys((ONE, TWO), text in [*SWAPPED, *BESIDE_A_COUNT, "75,000 is wrong"])
    for mode in MODES[:3] + MODES[4:]:
        for state in (ONE, TWO):
            held = informed(start, mode, state, text)
            if not (text in KEEPS and state == TWO or text in OWN_NUMBER and state == ONE):  # "keep 75,000" may be about either of two; with one limit 20,000 is another amount or a new line
                assert held == asks[state], (mode, state)


@pytest.mark.parametrize("text", list(dict.fromkeys([*(t for t, _ in SENTENCES), *NO_FIGURE, *REVIEW_NO_FIGURE, *INNOCENT])))
def test_a_yes_is_informed_after_every_older_sentence_too(start, text):
    for mode in ("silent", "none"):
        for state in (ONE, TWO):
            lang = lang_of(text)
            srv, s = start(mode, state)
            was = listed(s)
            reply = say(srv, text, locale=lang)
            assert s.doubts or not any(listed(s).get(q) == v for q, v in was.items()) or still(s, lang, was) in reply, (mode, state, reply)


@pytest.mark.parametrize("text", SWAPPED)
def test_the_number_of_the_other_limit_is_asked_about_for_this_one_only(start, text):
    lang = lang_of(text)
    for mode in ("silent", "down", "none"):
        srv, s = start(mode, TWO)
        reply = say(srv, text, locale=lang)
        assert set(s.doubts) == {SALES} and "20,000" in reply and apphost.LABELS[lang]["limit_in_list"].split("{old}")[0].format(limits=apphost.LABELS[lang][f"limit_{SALES}"]) in reply
        say(srv, "20,000", locale=lang)
        say(srv, YES[lang], locale=lang)
        assert stored(s) == {SALES: 20000, ORDERS: 20000}


@pytest.mark.parametrize("text", KEEPS)
def test_keep_with_the_number_ends_the_question(start, text):
    lang = lang_of(text)
    for mode in ("silent", "down", "none"):
        srv, s = start(mode, ONE)
        say(srv, FIRST[lang], locale=lang)
        reply = say(srv, text, locale=lang)
        assert not s.doubts and listed(s) == {SALES: 75000} and still(s, lang) in reply
        say(srv, YES[lang], locale=lang)
        assert stored(s) == {SALES: 75000}


@pytest.mark.parametrize("text", [*PRIVATE, *PRIVATE_GROUPED, *SAID_PRIVATE])
def test_a_private_number_is_not_named_back_as_an_amount(start, text):
    digits = "".join(str(int(c)) for c in text if c.isdigit())
    lang = lang_of(text)
    for mode in ("silent", "down", "none"):
        for state in (ONE, TWO, GIVEN, NONE):
            for first in ((), (FIRST[lang],), ("I'd rather have 90,000 for sales orders",)):
                srv, s = start(mode, state)
                for x in first:
                    say(srv, x, locale=lang)
                reply = say(srv, text, locale=lang)
                assert digits[-7:] not in "".join(c for c in reply if c.isdigit()) and digits[:4] not in "".join(c for c in reply if c.isdigit()), (mode, state, reply)
                assert digits[:4] not in json.dumps([s.doubts, s.offers]).replace(",", "")


@pytest.mark.parametrize("lang,text", [("en", "that's wrong"), ("ar", "غلط")])
def test_the_calm_sentence_says_what_stays_and_how_to_change_it(start, lang, text):
    w = apphost.LABELS[lang]
    for state in (ONE, TWO):
        srv, s = start("silent", state)
        reply = say(srv, text, locale=lang)
        last = reply.split("\n")[-1]
        assert last.index(w["limit_same"]) < last.index(still(s, lang)) < last.index(w["check"]) and len(last) < 420, last
        assert (w["limit_new"] in last) == (state == ONE) and (w["limit_new_one"].split("{")[0] in last) == (state == TWO)


def test_a_new_fact_beside_the_same_limits_names_them_too(start, hosts):
    srv, s = start("silent", ONE)
    plain, text = hosts[0].extract, "that's wrong, customers pay after 45 days"
    hosts[0].extract = lambda r: {"facts": [{"qid": "q_customer_terms", "values": {"q_customer_terms": 45}, "quote": "customers pay after 45 days"}], "other_requests": []}
    try:
        reply = say(srv, text)
    finally:
        hosts[0].extract = plain
    assert "q_customer_terms" in s.answers and still(s, "en") in reply and EN_SAME not in reply


def test_a_list_that_is_new_says_nothing_of_what_stays(start):
    srv, s = start("silent", NONE)
    reply = say(srv, "Sales orders above 75,000 need my approval")
    assert listed(s) == {SALES: 75000} and still(s, "en") not in reply and EN_SAME not in reply


EN_SAME = apphost.LABELS["en"].get("limit_same", "\0")


@pytest.mark.parametrize("text,meant", [x for x in REVIEW if x[0] != "Add another 15,000 to that"])
def test_an_amount_that_changes_nothing_names_the_confirmed_limits(start, text, meant):
    """After the yes there is no list: the amount is asked about, or the reply says which numbers stand."""
    lang = lang_of(text)
    w = apphost.LABELS[lang]
    for mode in ("silent", "down", "none"):
        srv, s = start(mode, GIVEN)
        reply = say(srv, text, locale=lang)
        assert stored(s) == OLD and (listed(s) or s.offers or w["other_currency"].split("{")[0] in reply or w["limit_as_before"].split("{")[0] in reply and "75,000" in reply and "20,000" in reply), (mode, reply)


def test_a_count_beside_confirmed_limits_says_nothing_about_them(start):
    for text in ("we have 40 staff", "we open at 9", "عندنا 3 فروع"):
        srv, s = start("silent", GIVEN)
        assert apphost.LABELS[lang_of(text)]["limit_as_before"].split("{")[0] not in say(srv, text, locale=lang_of(text))


def test_a_change_of_one_limit_names_the_other_one_that_stays(start):
    srv, s = start("silent", TWO)
    reply = say(srv, "no, 30,000 for purchase orders")
    assert listed(s) == {SALES: 75000, ORDERS: 30000} and "In this list, sales orders above AED\u00a075,000 still need your approval." in reply and EN_SAME not in reply


@pytest.mark.parametrize("text,holds", [("1250500", 1250500), ("the limit is 1250500", 1250500), ("make it 1000000", 1000000), ("4231500 is my phone", 75000), ("call 4231500", 75000)])
def test_seven_digits_are_an_amount_only_as_the_plain_answer(start, text, holds):
    for mode in ("silent", "none"):
        srv, s = start(mode, ONE)
        reply = say(srv, text)
        assert listed(s) == {SALES: holds} and not s.doubts and "4,231,500" not in reply


def test_a_change_without_a_number_is_held_also_for_the_limit_that_was_settled(start):
    srv, s = start("silent", TWO)
    for text in (FIRST["en"], "90,000 for sales orders", "raise them both"):
        say(srv, text)
    assert set(s.doubts) == {SALES, ORDERS} and s.doubts[ORDERS][0] == "90,000"
    say(srv, "yes")
    assert not stored(s)


@pytest.mark.parametrize("text", ["20,000 for purchases, sales too", "20,000 is right for purchases but not for sales", "٢٠ ألف للمشتريات والبيع مثلها"])
def test_the_number_of_one_limit_said_of_both_is_asked_about_for_the_other(start, text):
    for mode in ("silent", "down", "none"):
        srv, s = start(mode, TWO)
        say(srv, text, locale=lang_of(text))
        assert set(s.doubts) == {SALES}, mode


@pytest.mark.parametrize("text", ["sales and purchase orders above 90,000 must be checked by finance", "المبيعات والمشتريات فوق 90 ألف يعتمدها المدير"])
def test_a_sentence_that_names_both_limits_is_asked_about_for_both(text):
    assert {q: list(seen.values()) for q, seen in limits_in(text, {})[1].items()} == {SALES: [90000], ORDERS: [90000]}


@pytest.mark.parametrize("text", ["our rent is above 90,000", "إيجارنا فوق 90 ألف"])
def test_an_amount_above_something_else_asks_nothing(start, text):
    srv, s = start("silent", ONE)
    assert still(s, lang_of(text)) in say(srv, text, locale=lang_of(text)) and not s.doubts


def test_the_confirmed_limits_are_named_only_when_the_amount_answered_nothing(start):
    line = apphost.LABELS["en"]["limit_as_before"].split("{")[0]
    srv, s = start("silent", GIVEN)
    s.current = "q_customer_terms"
    assert line not in say(srv, "45") and s.answers["q_customer_terms"]["values"] == {"q_customer_terms": 45}
    srv, s = start("silent", GIVEN)
    s.answers[ORDERS]["status"] = "default"  # a usual setting is no limit that the owner gave
    reply = say(srv, FIRST["en"])
    assert line in reply and "75,000" in reply and "20,000" not in reply


# ---- round 9
SIGN = {"ae": "AED", "sa": "SAR", "eg": "EGP", "qa": "QAR"}


@pytest.mark.parametrize("text,country", ATTACHED)
def test_an_amount_against_its_currency_is_on_the_list_or_holds_the_yes(start, text, country):
    lang = lang_of(text)
    for mode in MODES:
        for state in (ONE, TWO):
            srv, s = start(mode, state, 90000)
            s.answers["q_country"]["values"] = {"country": country}
            reply = say(srv, text, locale=lang)
            held, now = bool(s.doubts), listed(s)
            assert "90,000" in reply and (held or now.get(SALES) == 90000 and f"{SIGN[country]}\u00a090,000" in reply), (mode, state, reply)
            assert held == (apphost.LABELS[lang]["limit_in_list"].split("{")[0] in reply)
            say(srv, YES[lang], locale=lang)
            assert stored(s) == ({} if held else now), (mode, state)


@pytest.mark.parametrize("text", ["sales orders above AED90000 need my approval", "make sales orders 90,000AED", "أوامر البيع فوق ٩٠٠٠٠درهم تحتاج موافقتي"])
def test_a_refused_amount_is_asked_about_for_the_limit_that_the_owner_named(start, text):
    lang = lang_of(text)
    for mode in ("silent", "down", "none"):
        srv, s = start(mode, TWO)
        reply = say(srv, text, locale=lang)
        assert set(s.doubts) == {SALES} and apphost.LABELS[lang]["left_out"] not in reply, (mode, reply)
    for mode in ("silent", "down"):  # without a list it is one question; a yes does not answer it
        for state in (NONE, GIVEN):
            srv, s = start(mode, state)
            reply, was = say(srv, text, locale=lang), stored(s)
            assert list(s.offers) == [SALES] and "90,000" in reply and apphost.LABELS[lang]["left_out"] not in reply, (mode, state, reply)
            say(srv, YES[lang], locale=lang)
            assert stored(s) == was
            say(srv, "90,000", locale=lang)
            say(srv, YES[lang], locale=lang)
            assert stored(s) == {**was, SALES: 90000}, (mode, state)


def test_an_amount_that_the_check_refuses_stays_in_the_question_that_it_answers(start):
    """At the question about an amount: a new one that is not kept takes the question away no more."""
    for text, lang in (("sales orders above AED95000 need my approval", "en"), ("أوامر البيع فوق ٩٥٠٠٠درهم تحتاج موافقتي", "ar")):
        for mode in ("silent", "down"):
            srv, s = start(mode, GIVEN)
            say(srv, "I'd rather have 90,000 for sales orders" if lang == "en" else "لا، 90 ألف لأوامر البيع", locale=lang)
            assert s.offers
            reply = say(srv, text, locale=lang)
            assert SALES in s.offers and "95,000" in reply and stored(s) == OLD, (mode, reply)
            say(srv, YES[lang], locale=lang)
            assert stored(s) == OLD  # the question names two numbers, so a yes picks none


def test_a_fact_that_is_taken_off_the_list_again_places_no_amount(start, hosts):
    """The AI reads the amount into another answer, whose words cannot be sent: the answer goes, and the amount holds the yes."""
    srv, s = start("silent", ONE)
    plain, text = hosts[0].extract, "Frappe House 90,000 it is"
    hosts[0].extract = lambda r: {"facts": [{"qid": "q_company_name", "values": {"name_en": "Frappe House 90,000", "name_ar": "Frappe House 90,000"}, "quote": "Frappe House 90,000"}], "other_requests": []}
    try:
        say(srv, text)
    finally:
        hosts[0].extract = plain
    assert "q_company_name" not in s.pending and set(s.doubts) == {SALES}
    say(srv, "yes")
    assert not stored(s)


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("sales,orders", [(90000, 20000), (75000, 30000), (1250500, 5000)])
def test_the_example_has_the_number_of_the_list_and_copying_it_changes_nothing(start, lang, sales, orders):
    w = apphost.LABELS[lang]
    for state in (ONE, TWO):
        for text in ({"en": "that's wrong", "ar": "غلط"}[lang], FIRST[lang].replace("90", "88")):
            for mode in ("silent", "none"):
                srv, s = start(mode, state)
                for q, v in ((SALES, sales), (ORDERS, orders)):
                    if q in s.answers:
                        s.answers[q].update(values={q: v}, quote=f"above {v:,}")
                was = listed(s)
                last = "\n".join(x for x in say(srv, text, locale=lang).split("\n") if not x.startswith("- "))  # what stands around the list
                assert not {f"{v:,}" for v in (75000, 20000, 90000) if v not in was.values()} & set(re.findall(r"[\d,]*\d", last)), last
                examples = [x for x in re.findall("[“«](.*?)[”»]", last) if any(map(str.isdigit, x))]
                assert bool(examples) == (state == TWO or bool(s.doubts)), last
                for x in examples:
                    say(srv, x, locale=lang)
                    assert listed(s) == was
                assert not s.doubts
                say(srv, YES[lang], locale=lang)
                assert stored(s) == was


@pytest.mark.parametrize("text", IS_WRONG)
def test_a_number_called_wrong_is_asked_about_for_the_limit_that_has_it(start, text):
    lang = lang_of(text)
    w = apphost.LABELS[lang]
    for mode in ("silent", "down", "none"):
        for orders, about in ((20000, [SALES]), (75000, [SALES, ORDERS])):
            srv, s = start(mode, TWO)
            s.answers[ORDERS].update(values={ORDERS: orders}, quote=f"above {orders:,}")
            reply = say(srv, text, locale=lang)
            assert list(s.doubts) == about, (mode, orders)
            names_ = w["limit_and"].format(first=w[f"limit_{SALES}"], next=w[f"limit_{ORDERS}"]) if len(about) == 2 else w[f"limit_{SALES}"]
            assert w["limit_in_list"].split("{old}")[0].format(limits=names_) in reply
            say(srv, YES[lang], locale=lang)
            assert not stored(s)
        srv, s = start(mode, TWO)
        for x in (text, "90,000", YES[lang]):
            say(srv, x, locale=lang)
        assert stored(s) == {SALES: 90000, ORDERS: 20000}, mode


@pytest.mark.parametrize("text", [*IS_WRONG, "sales orders above 75,000 is wrong", "أوامر البيع فوق ٧٥ ألف غلط"])
def test_a_yes_does_not_save_the_only_limit_when_its_number_was_called_wrong(start, text):
    lang = lang_of(text)
    w = apphost.LABELS[lang]
    for mode in ("silent", "down", "none"):
        srv, s = start(mode, ONE)
        reply = say(srv, text, locale=lang)
        assert w["limit_in_list"].split("{old}")[0].format(limits=w[f"limit_{SALES}"]) in reply and w["check"] not in reply, (mode, reply)
        for _ in range(2):
            assert w["limit_in_list"].split("{old}")[0].format(limits=w[f"limit_{SALES}"]) in say(srv, YES[lang], locale=lang)
            assert not stored(s), mode
        say(srv, "90,000", locale=lang)
        say(srv, YES[lang], locale=lang)
        assert stored(s) == {SALES: 90000}, mode
        srv, s = start(mode, ONE)  # they come back to it: "keep it" is a clear answer
        for x in (text, w["limit_keep_reply"], YES[lang]):
            say(srv, x, locale=lang)
        assert stored(s) == {SALES: 75000}, mode
        srv, s = start(mode, GIVEN)
        s.answers.pop(ORDERS)
        assert "75,000" in say(srv, text, locale=lang) and stored(s) == {SALES: 75000}, mode  # after the yes nothing changes, and the reply names it


@pytest.mark.parametrize("text", [*STILL_AMOUNTS, "our year ends 31 - 12 - 2026", "from 2026-12-31 on", "2024 - 2025 - 2026", "why not 90,000?",
                                  "our year is 01/01/2026 - 31/12/2026", "from 1 / 1 / 2026 to 31 / 12 / 2026", "2026/12/31", "2026 / 12 / 31", "2024/2025/2026", "31/12/2026 -- 30/06/2027", "سنتنا 01/01/2026 - 31/12/2026",
                                  "customers pay in 30/60/90/120 days", "15/30/45/60 days", "30 / 60 / 90 / 120", "open 24/7", "sizes 1200/800/600", "10-20-30-40 units"])
def test_dates_years_and_amounts_are_not_hidden_as_private(text):
    assert hide_private(text) == text


@pytest.mark.parametrize("text", PRIVATE_GROUPED)
def test_a_grouped_private_number_is_not_sent_to_the_ai(text):
    assert not any(c.isdigit() for c in hide_registration(text)) and not any(c.isdigit() for c in hide_private(text))  # nor in the saved conversation of the demo


@pytest.mark.parametrize("text", ["why not 20,000?", "ليش لا؟ 20 ألف"])
def test_why_not_a_number_is_no_objection_to_it(start, text):
    srv, s = start("silent", TWO)
    say(srv, text, locale=lang_of(text))
    assert set(s.doubts) == {SALES}  # they want it for sales orders; it is the number of purchase orders


@pytest.mark.parametrize("text", ["purchase orders 75,000 is wrong", "أوامر الشراء ٧٥ ألف غلط"])
def test_a_wrong_number_beside_the_name_of_a_limit_is_about_that_limit(start, text):
    """75,000 stands on the sales orders, but the words name the purchase orders."""
    for mode in ("silent", "none"):
        srv, s = start(mode, TWO)
        say(srv, text, locale=lang_of(text))
        assert set(s.doubts) == {ORDERS}, mode


@pytest.mark.parametrize("text", STILL_AMOUNTS)
def test_a_range_and_a_round_number_are_still_amounts(start, text):
    for mode in ("silent", "down", "none"):
        for state in (ONE, TWO):
            srv, s = start(mode, state)
            say(srv, text, locale=lang_of(text))
            assert s.doubts or 5000000 in listed(s).values(), (mode, state)


@pytest.mark.parametrize("text", ["double it", "raise it a bit", "it's too low", "ضاعفها", "ارفعها"])
def test_a_change_without_a_number_after_the_yes_names_the_confirmed_limits(start, text):
    lang = lang_of(text)
    for mode in ("silent", "down", "none"):
        srv, s = start(mode, GIVEN)
        reply = say(srv, text, locale=lang)
        assert stored(s) == OLD and apphost.LABELS[lang]["limit_as_before"].split("{")[0] in reply and "75,000" in reply and "20,000" in reply, (mode, reply)
