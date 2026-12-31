"""WEB-062: what a judge met in the second walk through the demo's chat, in both languages, with the AI, while it is down, and on the
host that has none."""
from __future__ import annotations

import json
from collections import defaultdict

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


@pytest.mark.parametrize("lang,text,later", [("en", "What is this?", "how_it_goes"), ("en", "start", "nothing"),
                                             ("ar", "ما هذا؟", "how_it_goes"), ("ar", "ابدأ", "nothing")])
def test_a_first_message_with_nothing_about_the_business_gets_the_invitation_too(host, ai, lang, text, later):  # noqa: F811
    ai.on(text)
    assert say(host, text, locale=lang) == W[lang]["tell"] and len(ai.calls) == 1
    ai.on(text)
    assert W[lang][later] in say(host, text, locale=lang)  # after it, a question hears how the chat goes on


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
        assert reply.startswith(W[lang]["how_it_goes" if srv is host else "resume"]) and FIRST[lang] in reply and session(srv).answers == {}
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


# ---- a personal number is never taken (W5)
PERSONAL = ["784199012345671", "784-1990-1234567-1", "784 1990 1234567 1", "784.1990.1234567.1", "784/1990/1234567/1", "784_1990_1234567_1", "٧٨٤١٩٩٠١٢٣٤٥٦٧١", "٧٨٤-١٩٩٠-١٢٣٤٥٦٧-١",
            "7841990 1234567 1", "it is 784199012345671", "my VAT number is 784-1990-1234567-1", "رقمي الضريبي ٧٨٤١٩٩٠١٢٣٤٥٦٧١", "هو 784 1990 1234567 1"]  # made up
REGISTERED = {"q_country": {"country": "ae"}, "q_vat_registered": {"vat_registered": True}}


def digits(value) -> str:
    """Every digit in it, one after the other, in one script."""
    return "".join(str(int(c)) for c in json.dumps(value, ensure_ascii=False, default=vars) if c.isdigit())


def kept_nowhere(srv, ai, reply, caplog):
    twelve = "199012345671"  # made up; without its first three, so that no other place can hide it
    for where in (session(srv), reply, ai.calls, [r.getMessage() for r in caplog.records]):
        assert twelve not in digits(where)


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("asked", ["q_vat_number", "q_cr_number", "q_branches", None])
@pytest.mark.parametrize("typed", PERSONAL)
def test_an_emirates_id_is_no_registration_number_and_is_kept_nowhere(host, plain_host, ai, caplog, lang, asked, typed):  # noqa: F811
    for srv in (host, plain_host):
        s = at(srv, asked or "q_vat_number", REGISTERED)
        if asked is None:
            say(srv, W[lang]["no_number_reply"], locale=lang)
            for q in srv.deps.runtime.interviewer.catalog.questions:
                s.retries[q.id] = 9
            srv.deps.runtime.interviewer.advance(s)
        before = json.dumps([s.answers, s.current], default=vars)
        reply = say(srv, typed, locale=lang)
        assert reply.startswith(W[lang]["number_personal"]) and W[lang]["hidden_number"] not in reply and W[lang]["check"] not in reply
        assert json.dumps([s.answers, s.current], default=vars) == before and ai.calls == []
        kept_nowhere(srv, ai, reply, caplog)


# 12,784 with more digits behind it may be amounts, or an ID behind the number 12: "12," is left of both, and it is no answer. Made up.
CUT = [("en", "12,784 19901234567 1"), ("en", "12,784, 1990, 1234567, 1"), ("en", "12,784: 1990: 1234567: 1"), ("en", "12,784 (1990) 1234567-1"), ("en", "12,784-1990-1234567-1"),
       ("en", "12 784 1990 1234567 1"), ("en", "12.784 1990 1234567 1"), ("en", "12,784; 20,000; 15,000; 30,000"), ("en", "it is 12,784, 2000, 1500, 3000"),
       ("ar", "١٢٬٧٨٤ ١٩٩٠ ١٢٣٤٥٦٧ ١"), ("ar", "١٢،٧٨٤، ١٩٩٠، ١٢٣٤٥٦٧، ١"), ("ar", "١٢٬٧٨٤: ١٩٩٠: ١٢٣٤٥٦٧: ١"), ("ar", "١٢٬٧٨٤ (١٩٩٠) ١٢٣٤٥٦٧-١"), ("ar", "١٢ ٧٨٤ ١٩٩٠ ١٢٣٤٥٦٧ ١")]
BESIDE = [("en", "3 784-1990-1234567-1"), ("en", "My ID is 784-1990-1234567-1 and we have 3 branches"), ("en", "3 branches, my ID is 784199012345671"),
          ("ar", "هويتي 784199012345671 وعندنا 3 فروع"), ("ar", "٣ فروع ٧٨٤-١٩٩٠-١٢٣٤٥٦٧-١")]


@pytest.mark.parametrize("asked,plain,value", [("q_branches", "3", 3), ("q_po_threshold", "12,784", 12784)])
@pytest.mark.parametrize("lang,typed", CUT + BESIDE)
def test_what_is_left_beside_an_emirates_id_is_no_answer_and_the_question_comes_again(host, plain_host, ai, caplog, asked, plain, value, lang, typed):  # noqa: F811
    for srv in (host, plain_host):
        s = at(srv, asked)
        before, calls = json.dumps([s.answers, s.current], default=vars), len(ai.calls)
        reply = say(srv, typed, locale=lang)
        question = srv.deps.runtime.interviewer.catalog.get(asked).text[lang]
        assert reply.startswith(W[lang]["number_personal"]) and W[lang]["retry"] in reply and question in reply  # what was left out, and what is asked again
        assert json.dumps([s.answers, s.current], default=vars) == before and len(ai.calls) == calls
        kept_nowhere(srv, ai, reply, caplog)
        say(srv, plain, locale=lang)  # the answer on its own is read, an amount in full
        assert list(s.answers[asked]["values"].values()) == [value]


@pytest.mark.parametrize("lang,typed", [("en", "yes, and 3 branches, my ID is 784-1990-1234567-1"), ("ar", "نعم، وعندنا 3 فروع، هويتي ٧٨٤-١٩٩٠-١٢٣٤٥٦٧-١")])
def test_a_yes_beside_an_emirates_id_confirms_nothing(host, ai, lang, typed):  # noqa: F811
    ai.on("We sell food in Dubai", [("q_country", {"country": "ae"}, "in Dubai")])
    say(host, "We sell food in Dubai", locale=lang)
    reply = say(host, typed, locale=lang)
    assert W[lang]["rest_unread"] in reply and W[lang]["check"] in reply and session(host).answers["q_country"]["status"] == "proposed"
    assert say(host, "yes" if lang == "en" else "نعم", locale=lang) and session(host).answers["q_country"]["status"] == "confirmed"


@pytest.mark.parametrize("lang,typed", [
    ("en", "yes 784-1990-1234567-1"), ("en", "No, my ID is 784199012345671"), ("en", "784 1990 1234567 1, yes please"),
    ("ar", "نعم ٧٨٤-١٩٩٠-١٢٣٤٥٦٧-١"), ("ar", "لا، هويتي 784199012345671")])
def test_a_yes_or_no_beside_an_emirates_id_is_told_as_not_read(host, plain_host, ai, lang, typed):  # noqa: F811
    for srv in (host, plain_host):
        s = at(srv, "q_credit_notes")
        reply = say(srv, typed, locale=lang)
        assert reply.startswith(W[lang]["number_personal"] + "\n\n" + W[lang]["retry"]) and "q_credit_notes" not in s.answers and s.current == "q_credit_notes"
    ai.on("We sell food in Dubai", [("q_country", {"country": "ae"}, "in Dubai")])
    host.deps.runtime._sessions.clear()
    say(host, "We sell food in Dubai", locale=lang)
    reply = say(host, typed, locale=lang)  # a list waits for the yes
    assert W[lang]["rest_unread"] in reply and W[lang]["check"] in reply and session(host).answers["q_country"]["status"] == "proposed"


@pytest.mark.parametrize("lang,typed", [
    ("en", "We are Al Noor Trading in Dubai, my ID is 784-1990-1234567-1"), ("en", "yes 784-1990-1234567-1"), ("en", "12,784, 1990, 1234567, 1"),
    ("ar", "نحن شركة النور في دبي، هويتي ٧٨٤-١٩٩٠-١٢٣٤٥٦٧-١"), ("ar", "لا، 784199012345671")])
def test_a_first_message_or_a_new_thread_with_an_emirates_id_says_that_the_rest_was_not_read(host, plain_host, ai, caplog, lang, typed):  # noqa: F811
    for srv in (host, plain_host):
        reply = say(srv, typed, locale=lang)
        then = W[lang]["tell" if srv is host else "resume"]
        assert reply.startswith("\n\n".join([W[lang]["number_personal"], W[lang]["rest_unread"], then])) and session(srv).answers == {}
        s = at(srv, "q_branches")
        reply = say(srv, typed, thread="another", locale=lang)
        assert reply.startswith("\n\n".join([W[lang]["number_personal"], W[lang]["rest_unread"], W[lang]["resume"]])) and "q_branches" not in s.answers
        kept_nowhere(srv, ai, reply, caplog)
    assert ai.calls == []


@pytest.mark.parametrize("lang,typed", [("en", "784-1990-1234567-1"), ("en", "Hello, my ID is 784-1990-1234567-1"), ("ar", "٧٨٤١٩٩٠١٢٣٤٥٦٧١"), ("ar", "مرحبا ٧٨٤١٩٩٠١٢٣٤٥٦٧١")])
def test_a_first_message_with_nothing_beside_the_emirates_id_does_not_speak_of_a_rest(host, plain_host, ai, lang, typed):  # noqa: F811
    for srv in (host, plain_host):
        reply = say(srv, typed, locale=lang)
        assert reply.startswith(W[lang]["number_personal"] + "\n\n" + W[lang]["tell" if srv is host else "resume"])


@pytest.mark.parametrize("lang,typed", [("en", "784-1990-1234567-1"), ("ar", "٧٨٤١٩٩٠١٢٣٤٥٦٧١")])
def test_an_emirates_id_is_not_the_companys_name_or_a_first_message(host, plain_host, ai, caplog, lang, typed):  # noqa: F811
    for srv in (host, plain_host):
        for then in (W[lang]["tell"] if srv is host else FIRST[lang], FIRST[lang]):  # the first message, and at the question for the name
            reply = say(srv, typed, locale=lang)
            assert reply.startswith(W[lang]["number_personal"]) and then in reply and session(srv).answers == {}
            kept_nowhere(srv, ai, reply, caplog)


@pytest.mark.parametrize("typed", ["100000000000003", "300000000000003", "178419901234567"])  # made up; the last one only holds the three digits
def test_a_vat_number_is_no_emirates_id(host, typed):  # noqa: F811
    s = at(host, "q_vat_number", REGISTERED)
    assert W["en"]["check"] in say(host, typed) and s.answers["q_vat_number"]["values"] == {"vat_number": typed}


# ---- "I don't know" is an answer wherever the chat offers it (W3)
OFFERS = [q.id for q in apphost.load_catalog().questions if not q.required]


@pytest.mark.parametrize("lang,text", [("en", "I don't know"), ("ar", "لا أعرف")])
@pytest.mark.parametrize("question", OFFERS)
def test_i_dont_know_counts_at_every_question_that_offers_it(host, plain_host, ai, question, lang, text):  # noqa: F811
    for srv in (host, plain_host):
        s = at(srv, question, REGISTERED)
        reply = say(srv, text, locale=lang)
        assert s.current != question and not any(W[lang][k] in reply for k in ("retry", "needed", "ai_down", "nothing")) and ai.calls == []
        assert s.answers.get(question, {}).get("status") in ("default", None)  # the usual setting, or open where there is none


@pytest.mark.parametrize("lang,text", [("en", "I don't know"), ("ar", "لا أعرف")])
def test_a_question_that_the_plan_needs_is_asked_again(host, plain_host, lang, text):  # noqa: F811
    for srv in (host, plain_host):
        for question in (q.id for q in apphost.load_catalog().questions if q.required):
            s = at(srv, question)
            for _ in range(4):
                assert W[lang]["needed"] in say(srv, text, locale=lang) and s.current == question


# ---- a long number that no question will ask for (W19)
@pytest.mark.parametrize("lang,typed", [("en", "1234567890"), ("ar", "١٢٣٤٥٦٧٨٩٠"), ("en", "the number 1234567890")])
def test_a_long_number_is_only_asked_for_where_a_question_for_one_is_still_to_come(host, ai, lang, typed):  # noqa: F811
    ai.script = defaultdict(lambda: {"facts": [], "other_requests": []})
    qatar = {"q_country": {"country": "qa"}, "q_vat_registered": {"vat_registered": False}}
    s = at(host, "q_cr_number", qatar)
    s.current = "q_country"  # as if a question before it were on the screen
    assert W[lang]["hidden_number"] in say(host, f"we have {typed} here", locale=lang)
    for srv_question in ("q_vat_filing", None):  # the commercial registration was left open, and Qatar has no VAT number
        s = at(host, srv_question or "q_vat_filing", qatar)
        if srv_question is None:
            say(host, W[lang]["usual_reply"], locale=lang)
        reply = say(host, typed, locale=lang)
        assert W[lang]["number_not_asked"] in reply and W[lang]["hidden_number"] not in reply


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_where_the_plan_lacks_the_vat_number_a_long_number_still_hears_how_to_send_one(host, ai, lang):  # noqa: F811
    ai.script = defaultdict(lambda: {"facts": [], "other_requests": []})
    at(host, "q_vat_number", REGISTERED)
    say(host, W[lang]["no_number_reply"], locale=lang)
    assert W[lang]["hidden_number"] in say(host, "our code 1234567890", locale=lang)
