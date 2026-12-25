"""WEB-062: what a judge met in the second walk through the demo's chat, in both languages, with the AI, while it is down, and on the
host that has none."""
from __future__ import annotations

import json

import pytest

from services.studio import apphost
from services.studio.talk import SHORT
from test_apphost import host as plain_host, say  # noqa: F401  (the host without an AI)
from test_apphost_free_text import ScriptedAI, ai, at, host, session  # noqa: F401

W = apphost.LABELS
NAME = "q_company_name"
FIRST = {lang: apphost.load_catalog().get(NAME).text[lang] for lang in ("en", "ar")}


def shown(name):
    return {"name_en": name, "name_ar": name}


# ---- the first message (W1)
TOLD = [("en", "Al Noor Trading", [(NAME, shown("Al Noor Trading"), "Al Noor Trading")]),
        ("en", "We sell food in Dubai", [("q_country", {"country": "ae"}, "in Dubai")]),
        ("en", "Hi, we sell food in Dubai", [("q_country", {"country": "ae"}, "in Dubai")]),
        ("ar", "عندي محل في الرياض فيه 12 موظفًا", [("q_country", {"country": "sa"}, "في الرياض"), ("q_size_band", {"q_size_band": "10-24"}, "12 موظفًا")]),
        ("ar", "نحن شركة النور للتجارة في دبي، نبيع بالجملة", [(NAME, shown("شركة النور للتجارة"), "شركة النور للتجارة"), ("q_country", {"country": "ae"}, "في دبي")]),
        ("ar", "مرحبا، نبيع الأغذية في دبي", [("q_country", {"country": "ae"}, "في دبي")])]
GREETINGS = [("en", "hi"), ("en", "Hello there!"), ("en", "good morning"), ("ar", "مرحبا"), ("ar", "السلام عليكم"), ("ar", "صباح الخير")]


@pytest.mark.parametrize("lang,text,facts", TOLD)
def test_a_short_first_message_is_read_once_and_waits_for_a_yes(host, ai, lang, text, facts):  # noqa: F811
    assert len(text.split()) <= SHORT
    ai.on(text, facts)
    reply = say(host, text, locale=lang)
    assert W[lang]["tell"] not in reply and W[lang]["check"] in reply and len(ai.calls) == 1
    assert {q: a["status"] for q, a in session(host).answers.items()} == {q: "proposed" for q, _, _ in facts}
    say(host, "yes" if lang == "en" else "نعم", locale=lang)
    assert {q: a["status"] for q, a in session(host).answers.items()} == {q: "confirmed" for q, _, _ in facts} and len(ai.calls) == 1


@pytest.mark.parametrize("lang,text", GREETINGS)
def test_a_greeting_gets_the_invitation_and_costs_nothing(host, plain_host, ai, lang, text):  # noqa: F811
    assert say(host, text, locale=lang) == W[lang]["tell"] and ai.calls == []
    reply = say(plain_host, text, locale=lang)
    assert reply.startswith(W[lang]["resume"]) and FIRST[lang] in reply and session(plain_host).answers == {}


@pytest.mark.parametrize("lang,text", [("en", "What is this?"), ("en", "start"), ("ar", "ما هذا؟"), ("ar", "ابدأ")])
def test_a_first_message_with_nothing_about_the_business_gets_the_invitation_too(host, ai, lang, text):  # noqa: F811
    ai.on(text)
    assert say(host, text, locale=lang) == W[lang]["tell"] and len(ai.calls) == 1
    ai.on(text)
    assert W[lang]["nothing"] in say(host, text, locale=lang)  # after it, such a message is answered as before


NAMED = [("en", "Al Noor Trading", "Al Noor Trading"), ("ar", "نحن شركة النور للتجارة في دبي، نبيع بالجملة", "شركة النور للتجارة"), ("ar", "النور للتجارة", "النور للتجارة")]
UNNAMED = [("en", "We sell food in Dubai"), ("ar", "عندي محل في الرياض فيه 12 موظفًا"), ("en", "Is this a demo?"), ("en", "I don't know"), ("ar", "لا أعرف")]


@pytest.mark.parametrize("lang,text,name", NAMED)
def test_without_the_ai_the_name_in_a_first_message_is_read_and_waits_for_a_yes(host, plain_host, lang, text, name):  # noqa: F811
    for srv in (host, plain_host):  # the AI fails on a message that no test wrote down
        reply = say(srv, text, locale=lang)
        assert name in reply and W[lang]["check"] in reply and W[lang]["tell"] not in reply and W[lang]["needed"] not in reply
        assert session(srv).answers[NAME]["status"] == "proposed" and session(srv).answers[NAME]["values"][f"name_{lang}"] == name
        say(srv, "yes" if lang == "en" else "نعم", locale=lang)
        assert session(srv).answers[NAME]["status"] == "confirmed" and session(srv).current == "q_sector"


@pytest.mark.parametrize("lang,text", UNNAMED)
def test_without_the_ai_a_first_message_without_a_name_leads_to_the_first_question(host, plain_host, lang, text):  # noqa: F811
    for srv in (host, plain_host):
        reply = say(srv, text, locale=lang)
        assert reply.startswith(W[lang]["resume"]) and FIRST[lang] in reply and session(srv).answers == {}
        assert not any(W[lang][k] in reply for k in ("needed", "retry", "ai_down", "tell"))


def test_without_the_ai_a_long_first_message_is_not_the_name(host, plain_host):  # noqa: F811
    text = "Al Noor Trading of Dubai and its sister companies in the Gulf"
    assert say(plain_host, text).startswith(W["en"]["resume"]) and session(plain_host).answers == {}
    assert say(host, text).startswith(W["en"]["ai_down"]) and session(host).answers == {}


# ---- small wrong answers without the AI (W17, W18)
@pytest.mark.parametrize("lang,question,text", [("en", NAME, "Al Noor Trading"), ("ar", NAME, "النور للتجارة"), ("en", "q_country", "Dubai"), ("ar", "q_country", "دبي")])
def test_a_short_answer_is_not_called_a_longer_message(host, lang, question, text):  # noqa: F811
    at(host, question)
    reply = say(host, text, locale=lang)
    assert W[lang]["ai_down"] not in reply and W[lang]["check" if question == NAME else "needed"] in reply


@pytest.mark.parametrize("lang,text", [("en", "We sell tiles and paint in three cities and want to grow"), ("ar", "نبيع البلاط والدهانات في ثلاث مدن ونريد أن نكبر في الخليج")])
def test_a_longer_message_that_nothing_read_still_hears_why(host, lang, text):  # noqa: F811
    at(host, "q_country")
    assert len(text.split()) > SHORT and W[lang]["ai_down"] in say(host, text, locale=lang)


@pytest.mark.parametrize("lang,text", [("en", "yes"), ("en", "Yes, that's right"), ("en", "no"), ("en", "ok"), ("ar", "نعم"), ("ar", "لا"), ("ar", "تمام")])
def test_a_yes_or_a_no_is_not_the_companys_name(host, plain_host, lang, text):  # noqa: F811
    for srv in (host, plain_host):
        say(srv, "hello", locale=lang)
        reply = say(srv, text, locale=lang)
        assert W[lang]["needed"] in reply and FIRST[lang] in reply and session(srv).answers == {}
