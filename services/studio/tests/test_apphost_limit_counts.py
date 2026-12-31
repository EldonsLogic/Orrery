"""WEB-062: a count, a sales figure or an amount beside a document word is never taken for an approval limit. The table in `limit_counts.py` was
written before the reader was changed. Then the sentences of the review of 80d6faff8, on the reader and through the chat."""
from __future__ import annotations

import json

import pytest

from services.studio import apphost
from test_apphost import draft, say
from test_apphost_free_text import ai, at, host, session  # noqa: F401
from test_apphost_limit_certainty import at_question, read, spellings  # noqa: F401
from test_apphost_limits import DISCOUNT, NEEDED, ORDERS, SALES, asked_in, chat, held, value  # noqa: F401
from limit_counts import COUNTS, FIGURES, SAID, TURNED

EN, AR = apphost.LABELS["en"], apphost.LABELS["ar"]
AED = "AED\u00a0"
STATES = {"nothing": {}, "confirmed": {"before": {SALES: 75000}}, "waiting": {"before": {SALES: 75000}, "waiting": (SALES,)}, "question": {"asked": SALES}}
EVERY = pytest.mark.parametrize("state", STATES)


def lang_of(text) -> str:
    return "ar" if any("\u0600" < c < "\u06ff" for c in text) else "en"


def test_the_table_is_large_enough_and_half_of_it_is_arabic():
    rows = [*COUNTS, *FIGURES, *(t for t, _ in SAID), *TURNED]
    assert len(set(rows)) == len(rows) == 96 and sum(lang_of(t) == "ar" for t in rows) == 50 and len(COUNTS) + len(FIGURES) == 57


@EVERY
@pytest.mark.parametrize("text", spellings(*COUNTS, *FIGURES, *TURNED))
def test_nothing_of_it_is_listed(text, state):
    assert not read(text, **STATES[state])[0]


@EVERY
def test_most_counts_get_no_question_either(state):
    alone = sum(read(text, **STATES[state]) == ({}, {}) for text in COUNTS)
    assert alone == (30 if state == "question" else 33)  # of 37; a day of a month is no amount at the question either


@EVERY
def test_a_limit_that_is_said_is_listed_or_asked_about_with_that_amount(state):
    listed = 0
    for text, right in SAID:
        sure, unsure = read(text, **STATES[state])
        assert sure == right and not unsure or not sure and unsure == {q: {v} for q, v in right.items()}, text
        listed += bool(sure)
    assert listed == 11  # of 16


# ---- the review's own: a count of orders is left alone, a figure is asked about
REVIEW = spellings("about 2000 orders", "We are a wholesaler in Dubai. About 2000 orders.", "more than 2000 orders", "maybe 3000 orders", "i think 5000 orders", "around 1500 purchase orders",
                   "about 2000 sales", "about 500,000 sales", "حوالي 5000 طلب", "تقريبا 5000 طلب", "حوالي 3000 مبيعات", "فوق 2000 طلب", "حتى 5000 طلب")


@pytest.mark.parametrize("text", REVIEW)
def test_a_count_beside_a_document_word_is_no_limit_in_the_chat(chat, text):  # noqa: F811
    lang = lang_of(text)
    w, figure = apphost.LABELS[lang], ("sales" in text or "مبيعات" in text) and "2000" not in text  # "2000" alone can be a year
    s = held(chat)
    reply = say(chat, text, locale=lang)
    assert SALES not in s.answers and ORDERS not in s.answers and not s.pending and bool(s.offers) == figure == (w["limit_set"].split("{")[0] in reply)
    s.offers.clear()
    for status in ("confirmed", "proposed"):
        s = held(chat, **{SALES: 75000})
        s.answers[SALES]["status"] = status
        say(chat, text, locale=lang)
        assert value(chat, SALES) == (75000, status) and not s.pending and ORDERS not in s.answers
        s.offers.clear()


@pytest.mark.parametrize("text", ["about 2000 orders", "حوالي ٥٠٠٠ طلب"])
def test_a_count_never_ends_in_the_plan(chat, text):  # noqa: F811
    held(chat)
    say(chat, text)
    say(chat, "yes")
    say(chat, "usual settings")
    assert value(chat, SALES) != (2000, "confirmed") and not {'"value": 2000', '"value": 5000'} & {x for x in ('"value": 2000', '"value": 5000') if x + "," in json.dumps(draft(chat)[1].get("blueprint"))}


@pytest.mark.parametrize("text", spellings("about 2000 orders", "it's about 6000 orders", "sales 2,400,000", "حوالي 5000 طلب", "لا، 1500 طلب", "مبيعات 2,400,000"))
def test_a_count_is_no_answer_at_the_question_itself(at_question, text):  # noqa: F811
    s = at(at_question, SALES, NEEDED)
    say(at_question, text, locale=lang_of(text))
    assert SALES not in s.answers and s.current == SALES


def test_a_count_in_a_plain_sentence_about_the_limit_is_no_amount_either():
    for text in spellings("الحد 2000 طلب", "الحد 2000 أمر شراء"):
        assert read(text) == ({}, {})
    assert read("الحد 90 ألف طلبات البيع") == ({SALES: 90000}, {})  # "the sales orders", not a number of them


def test_with_no_question_open_an_amount_alone_is_asked_about():
    for text in spellings("no, 5000", "actually 5,000", "لا، 5000"):
        assert read(text, {SALES: 75000}) == ({}, {SALES: {5000}})
    assert read("no, the limit is 5,000", {SALES: 75000}) == ({SALES: 5000}, {}) == read("no, 5000", {SALES: 75000}, waiting=(SALES,)) == read("5000", asked=SALES)
    assert read("Sales orders above 90,000 need my approval. About 4,000.") == ({SALES: 90000}, {})


# ---- the owner's reason, and somebody else's approval
@pytest.mark.parametrize("text", spellings("Sales orders above 90,000 need my approval, as I am the owner", "Sales orders above 90,000 need my approval, since I'm the owner", "أي طلب بيع فوق 90,000 يحتاج موافقتي، فأنا المالك",
                                           "أي طلب بيع فوق 90,000 يحتاج موافقتي، لأني المالك", "أي طلب بيع فوق 90,000 يحتاج موافقتي، لأنني المالك", "أي طلب بيع فوق 90,000 يحتاج موافقتي وأنا المالك"))
def test_the_owners_reason_does_not_turn_the_sentence_into_a_question(text):
    assert read(text) == ({SALES: 90000}, {})


@pytest.mark.parametrize("text", ["sales orders above 5,000 need manager approval", "sales orders above 5,000 need management approval"])
def test_a_managers_approval_is_asked_about(text):
    assert read(text) == ({}, {SALES: {5000}})


@pytest.mark.parametrize("more", ["No they don't.", "Not any more.", "Never mind.", "Actually, forget that.", "That was last year.", "It changed.", "They don't!", "Scratch that"])
def test_a_denial_in_the_next_sentence_is_asked_about(more):
    for gap in (" ", "\n", "\n\n- ", " .. "):
        assert read(f"Sales orders above 90,000 need my approval.{gap}{more}") == ({}, {SALES: {90000}}), gap


@pytest.mark.parametrize("more", ["لا ما تحتاج", "هذا كان زمان", "خلاص لا", "مو صحيح", "ولا تحتاج"])
def test_a_denial_in_the_next_arabic_sentence_is_asked_about(more):
    for text in spellings(f"طلبات البيع فوق 90,000 تحتاج موافقتي. {more}"):
        assert read(text) == ({}, {SALES: {90000}})


@pytest.mark.parametrize("more", ["We are not registered for VAT.", "Customers pay within 45 days. No, 30 days.", "That's all.", "That's it, thanks", "Our items are in one warehouse.", "I'm the owner."])
def test_another_next_sentence_takes_nothing_back(more):
    assert read(f"Sales orders above 90,000 need my approval. {more}")[0] == {SALES: 90000}


def test_a_phone_number_does_not_hide_the_amount_before_it(chat):  # noqa: F811
    text = "sales orders above 90,000 or 0501234567 need my approval"
    assert read(text) == ({}, {SALES: {90000}})
    held(chat)
    reply = say(chat, text)
    assert EN["limit_set"].format(limits="sales orders", value=AED + "90,000") in reply and "0501234567" not in reply
    assert read("we sell between 200 and 300 orders a day, I approve them") == ({}, {})  # a count still speaks for the number linked to it


# ---- a change with the word behind the amount
@pytest.mark.parametrize("text,new", [(t, n) for text, n in [
    ("make it 5000 higher", 80000), ("5,000 more please", 80000), ("5,000 dirhams more", 80000), ("make it 5000 lower", 70000), ("5,000 less please", 70000), ("make the sales limit 5,000 higher", 80000),
    ("خليها أعلى بـ 5000", 80000), ("خليها 5000 أكثر", 80000), ("5000 زيادة لو سمحت", 80000), ("خليها أقل 5000", 70000), ("5000 أقل", 70000)] for t in spellings(text)])
def test_a_change_without_by_or_to_is_asked_about_with_the_sum(chat, text, new):  # noqa: F811
    lang = lang_of(text)
    w = apphost.LABELS[lang]
    s = held(chat, **{SALES: 75000})
    reply = say(chat, text, locale=lang)
    assert w["limit_change"].format(limits=w[f"limit_{SALES}"], old=AED + "75,000", value=f"{AED}{new:,}") in reply
    assert value(chat, SALES) == (75000, "confirmed") and not s.pending
    say(chat, "نعم" if lang == "ar" else "yes", locale=lang)
    assert value(chat, SALES) == (new, "confirmed")
    s = held(chat, **{SALES: 75000})
    s.answers[SALES]["status"] = "proposed"  # which amount do they want? No sum
    assert f"{new:,}" not in say(chat, text, locale=lang) and value(chat, SALES) == (75000, "proposed") and not s.pending and not s.offers


def test_words_that_only_look_like_a_change():
    held_ = {SALES: 75000}
    for text in ("sales orders above 90,000 more often need my approval", "sales orders of 90,000 or more need my approval", "no, more than 90,000", "make it 90,000 or more", "لا، أكثر من 90,000"):
        sure, unsure = read(text, held_)
        assert (sure or {q: next(iter(v)) for q, v in unsure.items()}) == {SALES: 90000}, text
    assert read("5,000 more orders", held_) == ({}, {}) and read("change it by 5,000", held_) == ({}, {SALES: {None}})  # up or down?
    assert read("raise it by 5,000 and not lower", held_) == ({}, {SALES: {80000}})


# ---- no, with a thank you
@pytest.mark.parametrize("text", ["no thanks", "No thank you", "no, thank you.", "لا شكرا", "لا، شكرًا"])
def test_a_polite_no_answers_the_question_about_an_amount(chat, text):  # noqa: F811
    lang = lang_of(text)
    s = held(chat, **{SALES: 75000})
    say(chat, "Honestly, sales orders above 90,000 make me nervous", locale=lang)
    assert s.offers and apphost.LABELS[lang]["limit_left"] in say(chat, text, locale=lang)
    assert value(chat, SALES) == (75000, "confirmed") and not s.offers and not s.pending


@pytest.mark.parametrize("text", ["thank you", "thanks", "شكرا", "no thanks to the bank"])
def test_a_thank_you_alone_leaves_it_open(chat, text):  # noqa: F811
    s = held(chat, **{SALES: 75000})
    say(chat, "Honestly, sales orders above 90,000 make me nervous")
    say(chat, text)
    assert s.offers and value(chat, SALES) == (75000, "confirmed")
