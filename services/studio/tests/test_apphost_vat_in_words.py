"""WEB-062: the VAT number in a sentence (walk W4). When the chat has just asked for it, or the plan lacks it, code reads one single run of
exactly 15 digits with plain words around it. It still waits for a yes, and it is never a number that the words beside it call something else.
All numbers are made up."""
from __future__ import annotations

from collections import defaultdict

import pytest

from services.studio import apphost  # puts services/discovery on the path
from test_apphost import draft, say
from test_apphost import host as plain_host  # noqa: F401  (the host without an AI)
from test_apphost_free_text import ai, at, host, session  # noqa: F401
from test_apphost_vat import ANSWER, IDK

vat_number_in = apphost.vat_number_in
W, ASKED = apphost.LABELS, "q_vat_number"
NUMBER, ARABIC = "300000000000003", "٣٠٠٠٠٠٠٠٠٠٠٠٠٠٣"
SAUDI = {"q_sector": {"q_sector": "trading_distribution"}, "q_branches": {"branches": 2}, "q_vat_registered": {"vat_registered": True}}
READ = [("en", NUMBER), ("en", f"it is {NUMBER}"), ("en", f"The number is {NUMBER}."), ("en", f"Here you go: {NUMBER}, thanks"), ("en", "VAT number 300 0000 0000 0003"),
        ("en", "300-0000-0000-0003"), ("en", "it's 300 000 000 000 003"), ("en", f"SA{NUMBER}"), ("en", "SA 300 0000 0000 0003"), ("en", "our TRN: 300.0000.0000.0003"),
        ("ar", ARABIC), ("ar", f"هو {ARABIC}"), ("ar", "الرقم الضريبي ٣٠٠ ٠٠٠٠ ٠٠٠٠ ٠٠٠٣"), ("ar", f"رقمنا هو {NUMBER} شكرا"), ("ar", f"تفضل، {ARABIC}."), ("ar", f"SA{ARABIC}")]
# a word beside it names another number, it opens like a phone number, or it is not one single run of exactly 15 digits
OTHER = [("en", f"my phone is {NUMBER}"), ("en", "call me on 300 0000 0000 0003"), ("en", f"WhatsApp: {NUMBER}"), ("en", f"{NUMBER} is my mobile"), ("en", f"+{NUMBER}"), ("en", f"it is + {NUMBER}"),
         ("en", "it is 009665012345678"), ("en", f"our IBAN ends in {NUMBER}"), ("en", f"account {NUMBER}"), ("en", f"my card is {NUMBER}"), ("en", f"iqama {NUMBER}"),
         ("en", f"order {NUMBER}"), ("en", f"tax invoice {NUMBER}"), ("en", f"commercial registration {NUMBER}"),
         ("ar", f"هاتفي {ARABIC}"), ("ar", f"رقم الجوال {NUMBER}"), ("ar", f"الآيبان {NUMBER}"), ("ar", f"حسابنا في البنك {ARABIC}"), ("ar", f"بطاقتي {NUMBER}"), ("ar", f"رقم الإقامة {ARABIC}"),
         ("ar", f"السجل التجاري {NUMBER}"), ("en", f"it is {NUMBER} or 300000000000011"), ("en", "it is 30000000000003"), ("en", "it is 3000000000000031"),
         ("en", f"it is {NUMBER} 12"), ("ar", f"هو {ARABIC}٤"), ("en", "it is 300,000,000,000,003"), ("en", "it is x300000000000003")]


@pytest.fixture(params=["with the ai", "ai down", "no ai"])
def srv(request, host, plain_host, ai):  # noqa: F811
    if request.param == "with the ai":
        ai.script = defaultdict(lambda: {"facts": [], "other_requests": []})  # it finds nothing: what is read here, code reads
    return plain_host if request.param == "no ai" else host


def lacking(srv, lang, finished):
    """The owner has no number at hand; the plan is made without it, or the next question is on the screen."""
    s = at(srv, ASKED, SAUDI)
    reply = say(srv, W[lang]["no_number_reply"], locale=lang)
    while finished and s.state != "complete":
        reply = say(srv, IDK[lang], locale=lang)
    assert W[lang]["number_missing_einvoicing"] in reply or not finished and s.current == "q_vat_filing"


@pytest.mark.parametrize("lang,typed", READ)
def test_the_number_is_read_when_the_chat_has_just_asked_for_it(srv, ai, lang, typed):  # noqa: F811
    s = at(srv, ASKED, SAUDI)
    reply = say(srv, typed, locale=lang)
    assert s.answers[ASKED]["values"] == {"vat_number": NUMBER} and s.answers[ASKED]["status"] == "proposed"
    assert W[lang]["check"] in reply and NUMBER in reply and not any(W[lang][k] in reply for k in ("ai_down", "hidden_number", "retry", "nothing", "number_personal"))
    assert ai.calls == []  # the message says nothing else
    say(srv, ANSWER[lang][True], locale=lang)
    assert s.answers[ASKED]["status"] == "confirmed" and s.current == "q_vat_filing"


@pytest.mark.parametrize("finished", [True, False], ids=["after the plan", "at another question"])
@pytest.mark.parametrize("lang,typed", READ)
def test_the_number_is_read_when_the_plan_lacks_it(srv, ai, lang, typed, finished):  # noqa: F811
    lacking(srv, lang, finished)
    ai.calls.clear()
    if not finished and "VAT" not in typed and "الضريبي" not in typed and "TRN" not in typed and len(typed.split()) == 1:
        typed = f"VAT {typed}" if lang == "en" else f"الرقم الضريبي {typed}"  # alone it answers the question on the screen
    reply = say(srv, typed, locale=lang)
    assert W[lang]["check"] in reply and NUMBER in reply and ai.calls == []
    reply = say(srv, ANSWER[lang][True], locale=lang)
    if finished:
        assert draft(srv)[1]["blueprint"]["company"]["vatNumber"] == NUMBER and W[lang]["number_missing_einvoicing"] not in reply


@pytest.mark.parametrize("finished", [None, True], ids=["just asked", "after the plan"])
@pytest.mark.parametrize("lang,typed", OTHER)
def test_another_number_is_not_taken(srv, lang, typed, finished):
    if finished:
        lacking(srv, lang, True)
    else:
        at(srv, ASKED, SAUDI)
    reply = say(srv, typed, locale=lang)
    assert W[lang]["check"] not in reply and ASKED not in session(srv).answers


@pytest.mark.parametrize("asked,text,number", [
    (False, f"it is {NUMBER}", ""), (True, f"it is {NUMBER}", NUMBER),  # without a word for it, only the question makes it the VAT number
    (False, "VAT number 300 0000 0000 0003", "300 0000 0000 0003"), (False, f"We are registered for VAT. The number is {NUMBER}", NUMBER),
    (False, f"My phone is 0501234567 and our VAT number is {NUMBER}", NUMBER), (False, f"{NUMBER} is our tax number, not my phone", NUMBER),
    (False, f"Our VAT number is {NUMBER}, call me on 0501234567", NUMBER), (True, f"We have VAT. My phone is {NUMBER}", ""),
    (True, f"We sell phones. VAT: {NUMBER}", NUMBER), (True, f"our accountant says {NUMBER}", NUMBER), (True, f"قال المحاسب {ARABIC}", ARABIC),
    (False, f"نحن مسجلون في الضريبة، والرقم {ARABIC}", ARABIC), (True, f"البطاقة الضريبية {ARABIC}", ARABIC), (True, f"رقم البطاقة {ARABIC}", ""),
    (True, f"VAT ID {NUMBER}", NUMBER), (True, f"it is {NUMBER}, again: 300 0000 0000 0003", NUMBER), (True, "", ""), (True, "٣", ""),
    (False, f"I'm on the phone now. {NUMBER} is our VAT number", NUMBER), (True, f"The VAT question. {NUMBER} is my phone", ""),
    (True, "it is 784199012345671", ""), (True, "VAT 784-1990-1234567-1", "")])
def test_the_word_beside_the_number_decides(asked, text, number):
    assert vat_number_in(text, asked)[0] == number


@pytest.mark.parametrize("lang,typed,fact", [("en", f"it is {NUMBER}, and we have 3 branches", "3 branches"), ("ar", f"هو {ARABIC} وعندنا 3 فروع", "3 فروع")])
def test_what_else_the_message_says_is_read_too(host, ai, lang, typed, fact):  # noqa: F811
    s = at(host, ASKED, SAUDI)
    s.answers.pop("q_branches", None)
    ai.on(typed.replace(NUMBER, "[pd:number]").replace(ARABIC, "[pd:number]"), [("q_branches", {"branches": 3}, fact)])
    assert W[lang]["check"] in say(host, typed, locale=lang)
    assert s.answers[ASKED]["values"] == {"vat_number": NUMBER} and s.answers["q_branches"]["values"] == {"branches": 3} and len(ai.calls) == 1


def test_long_texts_of_digits_are_read_in_no_time():
    import time
    for text in ("1 " * 4000, "3" * 8000, "300 0000 0000 0003 x" * 400, "7 8 4 " * 1300, "VAT, " * 1600, "1-" * 3999 + "a", "SA" * 4000):
        start = time.perf_counter()
        vat_number_in(text, True)
        apphost.without_personal(text)
        assert time.perf_counter() - start < 1
