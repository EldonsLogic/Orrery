"""WEB-062: the VAT answer in the demo interview. Only the owner's own clear No, or a country where we found no VAT, makes the plan say
"Invoice"; a message that says more is asked again; the VAT number is asked only where there is a registration. No provider is called."""
from __future__ import annotations

import json

import pytest

from services.studio import apphost
from test_apphost import draft, say
from test_apphost import host as plain_host  # noqa: F401  (the host without an AI)
from test_apphost_free_text import VAT, ScriptedAI, ai, at, host, session  # noqa: F401
from test_apphost_sector import NAME, TAX_INVOICE

W = apphost.LABELS
STORE = "no, we are a store in Riyadh registered for VAT"
FACTORY = "no, we are a factory in Jeddah, VAT registered"
NUMBER = {"en": "What is your VAT registration number", "ar": "ما الرقم الضريبي"}
REGISTERED = {"en": "Is your company registered for VAT?", "ar": "هل شركتكم مسجلة في ضريبة القيمة المضافة؟"}
FILING = "Do you file VAT returns monthly or quarterly?"
IDK = {"en": "I don't know", "ar": "لا أعرف"}


def up_to_vat(srv, country="Saudi Arabia", locale="en"):
    """A chat that has come to the question about VAT; returns every reply."""
    replies = [say(srv, x, locale=locale) for x in ("hello", NAME, "wholesale" if locale == "en" else "جملة", country)]
    while session(srv).current != "q_vat_registered":
        replies.append(say(srv, IDK[locale], locale=locale))
    return replies


def rest(srv, locale="en"):
    """"I don't know" to everything that is left; returns every reply."""
    replies = []
    while session(srv).state != "complete":
        replies.append(say(srv, IDK[locale], locale=locale))
    return replies


def says_tax_invoice(srv) -> bool:
    body = draft(srv)[1]
    assert body["status"] == "draft"
    return bool(TAX_INVOICE.search(json.dumps(body["blueprint"], ensure_ascii=False)))


# ---- a no that is no No
@pytest.mark.parametrize("locale,typed", [("en", "no, registered"), ("en", "no, we are"), ("en", STORE), ("en", FACTORY), ("ar", "لا، مسجلين"), ("ar", "لا مانع")])
def test_without_the_ai_such_a_no_is_asked_again_and_never_makes_an_invoice(plain_host, locale, typed):  # noqa: F811
    up_to_vat(plain_host, locale=locale)
    reply = say(plain_host, typed, locale=locale)
    assert REGISTERED[locale] in reply and "31/35" in reply and W[locale]["saved"] not in reply
    assert "q_vat_registered" not in session(plain_host).answers
    rest(plain_host, locale)
    assert says_tax_invoice(plain_host)  # nobody has said No


@pytest.mark.parametrize("typed,registered", [("no, registered", True), ("لا، مسجلين", True), ("no, we are", True), ("لا مانع", False)])
def test_with_the_ai_it_reads_the_message_and_the_owner_checks_it(host, ai, typed, registered):  # noqa: F811
    s = at(host, "q_vat_registered")
    ai.on(typed, [("q_vat_registered", {"vat_registered": registered}, typed)])
    assert f"my reading of “{typed}”, please check it" in say(host, typed)
    assert len(ai.calls) == 1 and s.answers["q_vat_registered"]["status"] == "proposed"


@pytest.mark.parametrize("typed", ["no, registered", "لا، مسجلين", "لا مانع", STORE])
def test_with_the_ai_down_it_is_asked_again_too(host, typed):  # noqa: F811
    s = at(host, "q_vat_registered")
    reply = say(host, typed)
    assert W["en"]["ai_down"] in reply and REGISTERED["en"] in reply and "q_vat_registered" not in s.answers


# ---- "No, we are a store ..., registered for VAT" after a No
@pytest.mark.parametrize("mode", ["no ai", "ai down"])
@pytest.mark.parametrize("typed", [STORE, FACTORY, "actually we are registered", "our V.A.T. certificate came today", "لا، نحن متجر في الرياض مسجل في الضريبة",
                                   "نحن مسجلين الآن"])
def test_words_about_vat_after_the_last_question_ask_that_question_again(host, typed, mode):  # noqa: F811
    s = at(host, "q_vat_registered")
    if mode == "no ai":
        host.deps.runtime.talk = None
    say(host, "no")
    rest(host)
    assert not says_tax_invoice(host)
    before = dict(s.answers.get("q_sector") or {})
    reply = say(host, typed)
    assert REGISTERED["en"] in reply and W["en"]["saved"] not in reply and W["en"]["done"] not in reply
    assert draft(host)[1] == {"status": "incomplete"} and dict(s.answers.get("q_sector") or {}) == before
    assert NUMBER["en"] in say(host, "yes")  # and then the number, which the No had left out
    rest(host)
    assert says_tax_invoice(host)


def test_the_same_words_in_the_middle_of_the_interview(plain_host):  # noqa: F811
    up_to_vat(plain_host)
    say(plain_host, "no")
    say(plain_host, "I don't know")
    assert session(plain_host).current == "q_einvoice_environment"
    assert "31/35" in say(plain_host, STORE)
    assert "32/35" in say(plain_host, "yes")


@pytest.mark.parametrize("typed", ["thanks", "is the tax invoice ready?", "no, we are a factory"])
def test_other_words_after_the_last_question_leave_the_answer_alone(plain_host, typed):  # noqa: F811
    up_to_vat(plain_host)
    say(plain_host, "no")
    rest(plain_host)
    assert W["en"]["done"] in say(plain_host, typed) and not says_tax_invoice(plain_host)


def test_words_about_the_number_at_its_own_question_leave_the_yes_alone(plain_host):  # noqa: F811
    up_to_vat(plain_host)
    say(plain_host, "yes")
    assert "32/35" in say(plain_host, "our accountant has the tax number")
    assert session(plain_host).answers["q_vat_registered"]["values"] == {"vat_registered": True}


def test_a_taxi_is_not_about_tax(plain_host):  # noqa: F811
    up_to_vat(plain_host)
    say(plain_host, "yes")
    say(plain_host, W["en"]["usual_reply"])
    assert W["en"]["vat_again"] not in say(plain_host, "our driver takes a taxi") and "q_vat_registered" in session(plain_host).answers


def test_in_a_country_without_vat_there_is_nothing_to_ask_again(plain_host):  # noqa: F811
    up_to_vat(plain_host, "Qatar")
    say(plain_host, "yes")
    rest(plain_host)
    reply = say(plain_host, "we registered the company for VAT")
    assert W["en"]["vat_again"] not in reply and W["en"]["done"] in reply and not says_tax_invoice(plain_host)


def test_the_ai_sees_the_whole_sentence(host, ai):  # noqa: F811
    s = at(host, "q_vat_registered")
    say(host, "no")
    rest(host)
    ai.on(STORE, [("q_sector", {"q_sector": "retail"}, "we are a store in Riyadh"), ("q_vat_registered", {"vat_registered": True}, "registered for VAT")])
    reply = say(host, STORE)
    assert len(ai.calls) == 1 and "Kind of business: Shop" in reply and "you told me No before, and I read Yes now" in reply
    assert NUMBER["en"] in say(host, "yes") and s.answers["q_vat_registered"]["values"] == {"vat_registered": True}


# ---- the first question is the name
@pytest.mark.parametrize("typed", ["no, it's Cafe", "No, it is a store", "لا، هو مطعم"])
def test_a_no_at_the_company_name_is_not_about_the_kind_of_business(plain_host, typed):  # noqa: F811
    say(plain_host, "hello")
    say(plain_host, typed)
    assert "q_sector" not in session(plain_host).answers


@pytest.mark.parametrize("locale,typed", [("en", "hi"), ("en", "Hello there!"), ("en", "good morning"), ("en", "thank you"), ("ar", "مرحبا"), ("ar", "السلام عليكم"),
                                          ("ar", "صباح الخير")])
def test_a_greeting_is_not_the_companys_name(plain_host, locale, typed):  # noqa: F811
    say(plain_host, "hello", locale=locale)
    reply = say(plain_host, typed, locale=locale)
    assert W[locale]["needed"] in reply and "1/35" in reply and session(plain_host).answers == {}


@pytest.mark.parametrize("name", ["Hello Kids Trading", "Good Morning Bakery / مخبز صباح الخير", "One", "مرحبا للتجارة"])
def test_a_name_that_holds_such_words_is_a_name(plain_host, name):  # noqa: F811
    say(plain_host, "hello")
    assert "2/35" in say(plain_host, name) and "q_company_name" in session(plain_host).answers


# ---- another country
def moved(host, ai, country, said="We moved", more=()):  # noqa: F811
    ai.on(said, [("q_country", {"country": country}, said), *more])
    say(host, said)
    return say(host, "yes")


@pytest.mark.parametrize("old,new,answer", [("qa", "sa", "no"), ("qa", "ae", "yes"), ("sa", "ae", "no"), ("ae", "sa", "yes"), ("sa", "eg", "we are not registered")])
@pytest.mark.parametrize("finished", [True, False])
def test_the_vat_answer_for_the_old_country_is_asked_again(host, ai, old, new, answer, finished):  # noqa: F811
    s = at(host, "q_vat_registered", {"q_country": {"country": old}})
    say(host, answer)
    s.answers["q_vat_number"] = {"values": {"vat_number": VAT}, "source": "owner", "status": "confirmed"}
    if answer != "yes":
        del s.answers["q_vat_number"]
    if finished:
        rest(host)
    reply = moved(host, ai, new)
    assert W["en"]["vat_again"] in reply and REGISTERED["en"] in reply
    assert not {"q_vat_registered", "q_vat_number"} & set(s.answers) and draft(host)[1] == {"status": "incomplete"}
    say(host, W["en"]["usual_reply"])
    assert says_tax_invoice(host) and VAT not in json.dumps(draft(host)[1])  # not without an own No for the new country


def test_an_own_no_for_the_new_country_gives_the_invoice_again(host, ai):  # noqa: F811
    at(host, "q_vat_registered", {"q_country": {"country": "qa"}})
    say(host, "no")
    rest(host)
    moved(host, ai, "sa")
    say(host, "no")
    rest(host)
    assert not says_tax_invoice(host)


@pytest.mark.parametrize("before", [None, "no"])
def test_an_answer_given_together_with_the_new_country_is_for_that_country(host, ai, before):  # noqa: F811
    s = at(host, "q_vat_registered", {"q_country": {"country": "qa"}})
    if before:
        say(host, before)
    said = "We moved to Riyadh and are registered for VAT"
    reply = moved(host, ai, "sa", said, [("q_vat_registered", {"vat_registered": True}, said)])
    assert W["en"]["vat_again"] not in reply and NUMBER["en"] in reply
    assert (s.answers["q_vat_registered"]["values"], s.answers["q_vat_registered"]["status"]) == ({"vat_registered": True}, "confirmed")


def test_a_country_without_vat_has_nothing_to_ask_again_until_the_next_move(host, ai):  # noqa: F811
    s = at(host, "q_vat_registered")
    say(host, "yes")
    assert W["en"]["vat_again"] not in moved(host, ai, "qa") and s.answers["q_vat_registered"]["values"] == {"vat_registered": True}
    rest(host)
    assert not says_tax_invoice(host)
    assert W["en"]["vat_again"] in moved(host, ai, "sa", "Back to Riyadh")


# ---- the VAT number
@pytest.mark.parametrize("locale,country,answer", [
    ("en", "Qatar", "yes"), ("en", "Qatar", "no"), ("en", "Qatar", "I don't know"), ("ar", "قطر", "نعم"), ("ar", "قطر", "لا أعرف"),
    ("en", "Saudi Arabia", "no"), ("en", "Egypt", "we are not registered"), ("ar", "الإمارات", "لا")])
def test_without_a_registration_there_is_no_question_about_the_number(plain_host, locale, country, answer):  # noqa: F811
    replies = [*up_to_vat(plain_host, country, locale), say(plain_host, answer, locale=locale), *rest(plain_host, locale)]
    assert not any(NUMBER[locale] in r for r in replies) and not says_tax_invoice(plain_host)
    counters = [f"{n}/35" for n in range(1, 36)]
    seen = [c for r in replies for c in counters if f"{c}. " in r and not any(f"{d}{c}. " in r for d in "123456789")]
    assert list(dict.fromkeys(seen)) == [c for c in counters if c != "32/35"]  # one number is skipped; 35 stays the last


@pytest.mark.parametrize("answer", ["yes", "I don't know"])
def test_a_company_that_is_or_may_be_registered_is_asked_for_it(plain_host, answer):  # noqa: F811
    up_to_vat(plain_host)
    reply = say(plain_host, answer)
    assert "32/35" in reply and NUMBER["en"] in reply


@pytest.mark.parametrize("finished", [True, False])
@pytest.mark.parametrize("way", ["no", "number"])
def test_when_the_no_becomes_a_yes_the_number_is_asked(host, ai, finished, way):  # noqa: F811
    s = at(host, "q_vat_registered")
    if way == "no":
        assert FILING in say(host, "no")
    else:  # the No is said in place of the number
        say(host, "yes")
        say(host, "we are not registered")
        assert FILING in say(host, "yes")
    if finished:
        say(host, W["en"]["usual_reply"])
        assert not says_tax_invoice(host)
    ai.on("We registered last week", [("q_vat_registered", {"vat_registered": True}, "We registered last week")])
    say(host, "We registered last week")
    assert NUMBER["en"] in say(host, "yes") and s.current == "q_vat_number"
    say(host, VAT)
    say(host, "yes")
    rest(host)
    assert says_tax_invoice(host) and VAT in json.dumps(draft(host)[1]["blueprint"])


@pytest.mark.parametrize("answer", ["I don't know", "yes"])
def test_not_registered_in_place_of_the_number_is_the_owners_own_no_without_the_ai_too(plain_host, answer):  # noqa: F811
    up_to_vat(plain_host)
    say(plain_host, answer)
    reply = say(plain_host, "we are not registered")
    assert W["en"]["vat_no"] in reply and "33/35" in reply
    rest(plain_host)
    assert not says_tax_invoice(plain_host)


def test_a_number_beside_an_own_no_is_still_brought_together(host):  # noqa: F811
    at(host, "q_vat_registered")
    say(host, "no")
    say(host, f"Our VAT number is {VAT}")
    say(host, "yes")
    assert W["en"]["refused_vat"] in say(host, W["en"]["usual_reply"])
