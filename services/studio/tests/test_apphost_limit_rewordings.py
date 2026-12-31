"""WEB-062: an amount beside a list of limits that nothing placed holds the yes, whatever the sentence, with every kind of AI and with none. The sentences
are in `limit_rewordings.py`; those of the first tables were written before the rule."""
from __future__ import annotations

import json
import threading

import pytest

from services.studio import apphost
from test_apphost import TOKEN, say
from test_apphost_free_text import ScriptedAI, at, session
from test_apphost_limit_corrections import GIVEN, NONE, OLD, ONE, TWO, begin, lang_of, listed, stored
from test_apphost_limits import DISCOUNT, NEEDED, ORDERS, SALES
from limit_rewordings import HARMLESS, LATER, LATER_HARMLESS, NEEDLESS, NO_FIGURE, REVIEW, REVIEW_HARMLESS, REVIEW_NO_FIGURE, REWORDED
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
    assert len(NEEDLESS) == 20 and NEEDLESS <= set(INNOCENT) and len(INNOCENT) == 170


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
        for key, more in (("limit_wrote", {"amounts": "90,000"}), ("limit_keep", {"old": "AED\u00a075,000", "reply": w["limit_keep_reply"]}), ("limit_take", {"example": w[f"limit_example_{SALES}"]}), ("say_no", {})):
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


@pytest.mark.parametrize("text", ["I'd be happier with 90,000 " * 150, "90,000 " * 570, "in 2019 " * 500, "10% " * 1000, "our rent " * 440, "أبغاها ٩٠ ألف " * 280, "9/9 " * 1000, "open " * 800, "for sales and 90,000 " * 190, "90,000 for sales orders and " * 140 + "x", "yes " * 900 + "90,000", "sales orders 90,000 " * 200])
def test_a_long_message_is_looked_through_in_a_moment(text):
    import time
    began = time.perf_counter()
    left_over(text, {75000}, {SALES: 75000, ORDERS: 20000, DISCOUNT: 10})
    limits_in(text, {SALES: 75000}, None, (SALES, ORDERS), (SALES, ORDERS))
    assert time.perf_counter() - began < 1.5
