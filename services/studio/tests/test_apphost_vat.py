"""WEB-062: the VAT answer in the demo interview. Only the owner's own clear No, or a country where we found no VAT, makes the plan say
"Invoice"; a message that says more is asked again; the VAT number is asked only where there is a registration. No provider is called."""
from __future__ import annotations

import json

import pytest

from services.studio import apphost
from services.studio.decide import validate
from test_apphost import draft, say
from test_apphost import host as plain_host  # noqa: F401  (the host without an AI)
from test_apphost_free_text import VAT, ScriptedAI, ai, at, host, session  # noqa: F401
from test_apphost_sector import NAME, TAX_INVOICE

W = apphost.LABELS
STORE = "no, we are a store in Riyadh registered for VAT"
FACTORY = "no, we are a factory in Jeddah, VAT registered"
NUMBER = {"en": "What is your VAT registration number", "ar": "ما الرقم الضريبي"}
REGISTERED = {"en": "Is your company registered for VAT?", "ar": "هل شركتك مسجلة في ضريبة القيمة المضافة؟"}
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
    assert (W["en"]["ai_down"] in reply) is (typed == STORE) and REGISTERED["en"] in reply and "q_vat_registered" not in s.answers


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
    reply = say(plain_host, typed)
    if "factory" in typed:  # the kind of business was confirmed: the change waits for a yes
        reply = say(plain_host, "yes")
    assert W["en"]["done"] in reply and not says_tax_invoice(plain_host)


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
    if answer == "yes":  # they had given a VAT number: the company stays registered, and the number for the new country is asked for once
        assert s.current == "q_vat_number" and draft(host)[1] == {"status": "incomplete"}
        say(host, W["en"]["no_number_reply"])
        assert draft(host)[1]["blueprint"]["compliance"]["vat"]["registered"] is True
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
    if answer == "yes":  # it was confirmed: the No waits for a yes
        assert W["en"]["vat_no"] not in reply and session(plain_host).answers["q_vat_registered"]["values"] == {"vat_registered": True}
        reply = say(plain_host, "yes")
    assert W["en"]["saved" if answer == "yes" else "vat_no"] in reply and "33/35" in reply
    rest(plain_host)
    assert not says_tax_invoice(plain_host)


def test_a_number_beside_an_own_no_is_still_brought_together(host):  # noqa: F811
    at(host, "q_vat_registered")
    say(host, "no")
    say(host, f"Our VAT number is {VAT}")
    say(host, "yes")
    assert W["en"]["refused_vat"] in say(host, W["en"]["usual_reply"])


EGYPT_VAT = "999001999"


@pytest.mark.parametrize("typed", [EGYPT_VAT, "٩٩٩٠٠١٩٩٩", "999-001-999"])
@pytest.mark.parametrize("locale", ["en", "ar"])
def test_an_egyptian_company_gives_its_nine_digits_and_gets_a_valid_plan(host, locale, typed):  # noqa: F811
    at(host, "q_vat_number", {"q_country": {"country": "eg"}, "q_vat_registered": {"vat_registered": True}})
    say(host, typed, locale=locale)
    say(host, "yes" if locale == "en" else "نعم", locale=locale)
    rest(host, locale)
    plan = draft(host)[1]["blueprint"]
    assert (plan["company"]["country"], plan["company"]["vatNumber"]) == ("EG", EGYPT_VAT)
    assert [str(e) for e in validate(plan).errors if e.code == "BP-SCHEMA-001"] == []


@pytest.mark.parametrize("country,number", [("sa", EGYPT_VAT), ("ae", EGYPT_VAT), ("eg", VAT)])
def test_a_number_of_another_country_is_asked_again_and_reaches_no_plan(host, country, number):  # noqa: F811
    at(host, "q_vat_number", {"q_country": {"country": country}, "q_vat_registered": {"vat_registered": True}})
    say(host, number)
    replies = [say(host, "yes"), *rest(host)]
    assert any(NUMBER["en"] in r for r in replies) and not any(number in r for r in replies)
    assert "vatNumber" not in draft(host)[1]["blueprint"]["company"]


@pytest.mark.parametrize("country,number,stays", [("Egypt", VAT, False), ("Saudi Arabia", EGYPT_VAT, False), ("Saudi Arabia", VAT, True),
                                                  ("the UAE", VAT, True), ("Egypt", EGYPT_VAT, True), ("Qatar", VAT, True)])
def test_a_number_from_before_the_country_is_asked_again_where_a_plan_needs_another_length(host, country, number, stays):  # noqa: F811
    s = at(host, "q_country")
    s.answers.update({q: {"values": v, "source": "owner", "status": "confirmed"} for q, v in (("q_vat_registered", {"vat_registered": True}), ("q_vat_number", {"vat_number": number}))})
    say(host, country)
    if s.answers["q_country"]["status"] == "proposed":
        say(host, "yes")
    assert s.answers["q_country"]["status"] == "confirmed" and ("q_vat_number" in s.answers) == stays
    if not stays:
        replies = rest(host)
        assert any(NUMBER["en"] in r for r in replies)
        assert not any("cannot be used in a draft" in r for r in replies) and "vatNumber" not in draft(host)[1]["blueprint"]["company"]


@pytest.mark.parametrize("country,read", [("eg", False), ("sa", True)])
@pytest.mark.parametrize("locale,text", [("en", f"our VAT number is {VAT}"), ("ar", f"رقمنا الضريبي {VAT}")])
def test_fifteen_digits_in_a_sentence_are_an_egyptian_companys_number_at_no_question(host, locale, text, country, read):  # noqa: F811
    s = at(host, "q_branches", {"q_country": {"country": country}})
    assert (VAT in say(host, text, locale=locale)) == read == ("q_vat_number" in s.answers)


# ---- "we are not registered" away from the two questions about VAT, and a confirmed Yes
E_INVOICING = {"en": "Which e-invoicing environment are you in now?", "ar": "ما بيئة الفوترة الإلكترونية الحالية؟"}
CHANGE = {"en": "- Registered for VAT: you told me Yes before, and I read No now (you said: “{}”). Please check it.",
          "ar": "- مسجلة في ضريبة القيمة المضافة: قلت لي سابقًا نعم، وأنا أفهم من كلامك الآن لا (قلت: «{}»). تأكد من ذلك."}
MODES = ["ai", "ai down", "no ai"]
YES = {"vat_registered": True}


def with_a_yes(host, ai, mode, qid="q_einvoice_environment", scripted=()):
    """The owner has said Yes to the VAT question, and `qid` is on the screen."""
    s = at(host, "q_vat_registered")
    assert NUMBER["en"] in say(host, "yes") and s.answers["q_vat_registered"]["status"] == "confirmed"
    at(host, qid, {k: a["values"] for k, a in s.answers.items()})
    if mode == "ai":
        for text in scripted:
            ai.on(text, [("q_vat_registered", {"vat_registered": False}, text)])
    if mode == "no ai":
        host.deps.runtime.talk = None
    return s


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("locale,typed,yes,no", [("en", "we are not registered yet", "yes", "no"), ("ar", "نحن غير مسجلين بعد", "نعم", "لا")])
@pytest.mark.parametrize("answer", ["yes", "no"])
def test_not_registered_at_the_question_about_e_invoicing_waits_for_a_yes(host, ai, mode, locale, typed, yes, no, answer):  # noqa: F811
    s = with_a_yes(host, ai, mode, scripted=[typed])
    reply = say(host, typed, locale=locale)
    assert CHANGE[locale].format(typed) in reply and W[locale]["vat_no"] not in reply and E_INVOICING[locale] not in reply
    assert s.answers["q_vat_registered"]["values"] == YES and s.pending == {"q_vat_registered": {"vat_registered": False}}
    reply = say(host, yes if answer == "yes" else no, locale=locale)
    assert W[locale]["saved" if answer == "yes" else "removed"] in reply and E_INVOICING[locale] in reply and s.pending == {}
    rest(host, locale)
    plan = draft(host)[1]["blueprint"]
    assert says_tax_invoice(host) is plan["compliance"]["vat"]["registered"] is (answer == "no")
    assert plan["compliance"]["eInvoicing"]["mode"] == "none"  # with the Yes too: no number was given


@pytest.mark.parametrize("mode", MODES)
def test_the_finished_plan_is_the_same_when_the_change_is_refused(host, ai, mode):  # noqa: F811
    typed = "we are not registered"
    s = with_a_yes(host, ai, mode, scripted=[typed])
    rest(host)
    before, answers = draft(host), json.dumps(s.answers)
    assert says_tax_invoice(host) and CHANGE["en"].format(typed) in say(host, typed)
    assert json.dumps(s.answers) == answers and draft(host)[1] == {"status": "incomplete"}  # nothing to approve while the change waits
    assert W["en"]["done"] in say(host, "no") and draft(host) == before


def test_at_no_other_question_is_a_confirmed_yes_replaced_at_once(plain_host):  # noqa: F811
    up_to_vat(plain_host)
    say(plain_host, "yes")
    s, asked = session(plain_host), 0
    for q in apphost.load_catalog().questions:
        if q.id in ("q_vat_registered", "q_vat_number", "q_company_name"):
            continue
        kept = s.answers.pop(q.id, None)
        s.retries.update({x: 9 for x in apphost.load_catalog().ids() if x != q.id})
        s.retries.pop(q.id, None)
        s.state, s.current = "asking", q.id
        reply = say(plain_host, "we are not registered")
        assert s.answers["q_vat_registered"]["values"] == YES, q.id
        # at the question for the commercial registration it is not about VAT at all
        assert (CHANGE["en"].format("we are not registered") in reply) is (q.id != "q_cr_number"), q.id
        assert W["en"]["kept"].split("{")[0] not in reply, q.id
        say(plain_host, "no")
        s.pending.clear()
        s.answers.update({q.id: kept} if kept else {})
        asked += 1
    assert asked == 32


def test_not_registered_elsewhere_after_an_open_answer_asks_the_vat_question(plain_host):  # noqa: F811
    """It is an answer at the VAT question and at the one for the number only. Nothing was confirmed, so the question comes back."""
    up_to_vat(plain_host)
    while session(plain_host).current != "q_einvoice_environment":
        say(plain_host, "I don't know")
    reply = say(plain_host, "we are not registered")
    assert W["en"]["vat_again"] in reply and "31/35" in reply and W["en"]["vat_no"] not in reply
    assert W["en"]["vat_no"] in say(plain_host, "we are not registered")
    rest(plain_host)
    assert not says_tax_invoice(plain_host)


# ---- a Yes that the chat took from a VAT number (ADR-0139, P8)
NO_READ = {"en": "- Registered for VAT: No (my reading of “{}”, please check it)",
           "ar": "- مسجلة في ضريبة القيمة المضافة: لا (هكذا فهمت قولك: «{}»، فتأكد من ذلك)"}
NOT_YET = {"en": "we are not registered yet", "ar": "نحن غير مسجلين بعد"}
NO = {"vat_registered": False}


def with_a_taken_yes(host, mode, locale="en"):
    """The owner has a confirmed VAT number and says "I don't know" to the VAT question: the chat takes Yes and offers the reply."""
    s = at(host, "q_vat_registered")
    s.answers["q_vat_number"] = {"values": {"vat_number": VAT}, "source": "owner", "status": "confirmed"}
    if mode == "no ai":
        host.deps.runtime.talk = None
    assert W[locale]["vat_assumed"].format(reply=W[locale]["unregistered_reply"]) in say(host, IDK[locale], locale=locale)
    assert vat_answer(s) == (YES, "default") and s.current == "q_vat_filing"
    return s


def vat_answer(s):
    a = s.answers["q_vat_registered"]
    return a["values"], a["status"]


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("locale,yes,no", [("en", "yes", "no"), ("ar", "نعم", "لا")])
@pytest.mark.parametrize("answer", ["yes", "no"])
def test_a_taken_yes_is_replaced_at_a_later_question_only_after_a_yes(host, ai, mode, locale, yes, no, answer):  # noqa: F811
    """"We are not registered yet" at the question about e-invoicing may be about e-invoicing."""
    s, typed = with_a_taken_yes(host, mode, locale), NOT_YET[locale]
    assert E_INVOICING[locale] in say(host, IDK[locale], locale=locale)
    reply = say(host, typed, locale=locale)
    assert NO_READ[locale].format(typed) in reply and W[locale]["check"] in reply and W[locale]["vat_no"] not in reply
    assert vat_answer(s) == (NO, "proposed") and E_INVOICING[locale] not in reply and ai.calls == []
    reply = say(host, yes if answer == "yes" else no, locale=locale)
    assert s.answers["q_vat_number"]["values"] == {"vat_number": VAT}
    if answer == "yes":
        assert W[locale]["saved"] in reply and E_INVOICING[locale] in reply and vat_answer(s) == (NO, "confirmed")
        assert any(W[locale]["refused_vat"] in x for x in rest(host, locale)) and not says_tax_invoice(host)
    else:  # nobody has answered the question yet, so it is asked
        assert W[locale]["removed"] in reply and REGISTERED[locale] in reply and "q_vat_registered" not in s.answers
        rest(host, locale)
        assert says_tax_invoice(host) and VAT in json.dumps(draft(host)[1]["blueprint"])


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("locale", ["en", "ar"])
def test_after_the_last_question_a_taken_yes_waits_for_a_yes_too(host, ai, mode, locale):  # noqa: F811
    s = with_a_taken_yes(host, mode, locale)
    rest(host, locale)
    assert says_tax_invoice(host)
    assert NO_READ[locale].format(NOT_YET[locale]) in say(host, NOT_YET[locale], locale=locale)
    assert vat_answer(s) == (NO, "proposed") and draft(host)[1] == {"status": "incomplete"}  # no plan while the change waits


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("locale", ["en", "ar"])
@pytest.mark.parametrize("where", ["the offer", "the number"])
def test_the_reply_to_the_offer_and_at_the_number_counts_at_once(host, ai, mode, locale, where):  # noqa: F811
    s = with_a_taken_yes(host, mode, locale)
    if where == "the number":  # its question is open again, some messages later
        say(host, IDK[locale], locale=locale)
        del s.answers["q_vat_number"]
        s.retries.clear()
        s.current = "q_vat_number"
    reply = say(host, W[locale]["unregistered_reply"], locale=locale)
    assert W[locale]["vat_no"] in reply and W[locale]["check"] not in reply and vat_answer(s) == (NO, "confirmed") and ai.calls == []


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("between", ["other words", "a new chat"])
def test_only_the_very_next_message_is_the_reply_to_the_offer(host, ai, mode, between):  # noqa: F811
    s = with_a_taken_yes(host, mode)
    ai.on("what does that mean", ())
    thread = {"thread": "th-2"} if between == "a new chat" else {}
    reply = say(host, "hello" if thread else "what does that mean", **thread)  # the same question again, without the offer
    assert "Do you file VAT returns monthly or quarterly?" in reply and "I took Yes" not in reply
    assert NO_READ["en"].format("we are not registered") in say(host, "we are not registered", **thread) and vat_answer(s) == (NO, "proposed")


@pytest.mark.parametrize("ai_on", [True, False])
def test_a_taken_yes_is_not_replaced_beside_a_list_that_waits(host, ai, ai_on):  # noqa: F811
    s, typed = with_a_taken_yes(host, "ai"), NOT_YET["en"]
    ai.on("we have 3 branches", [("q_branches", {"branches": 3}, "3 branches")])
    say(host, "we have 3 branches")
    if ai_on:
        ai.on(typed, [("q_vat_registered", NO, typed)])
    reply = say(host, typed)
    assert W["en"]["vat_no"] not in reply and "3 branches" in reply and vat_answer(s) == ((NO, "proposed") if ai_on else (YES, "default"))


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("locale", ["en", "ar"])
def test_the_reply_to_the_offer_counts_at_once_beside_a_list_that_waits(host, ai, mode, locale):  # noqa: F811
    """The one exception to the test above. Without the AI only a yes or a no is read while a list waits, so there the Yes stays."""
    s, typed = with_a_taken_yes(host, mode, locale), W[locale]["unregistered_reply"]
    s.answers["q_branches"] = {"values": {"branches": 3}, "source": "owner", "status": "proposed", "quote": "3 branches"}  # by hand
    if mode == "ai":  # the AI could read the reply as well, but then it would wait for a yes
        ai.on(typed, [("q_vat_registered", NO, typed)])
    reply = say(host, typed, locale=locale)
    at_once = mode != "no ai"
    assert vat_answer(s) == ((NO, "confirmed") if at_once else (YES, "default")) and (W[locale]["vat_no"] in reply) is at_once
    assert "3 branches" in reply and s.answers["q_branches"]["status"] == "proposed" and ai.calls == []  # the list still waits


def test_at_no_other_question_is_a_taken_yes_replaced_at_once(plain_host):  # noqa: F811
    s, ids, asked = with_a_taken_yes(plain_host, "no ai"), apphost.load_catalog().ids(), 0
    say(plain_host, "I don't know")  # the message after the offer
    taken, number = s.answers["q_vat_registered"], s.answers["q_vat_number"]
    for qid in ids:
        if qid in ("q_vat_registered", "q_vat_number", "q_company_name"):
            continue
        kept = s.answers.pop(qid, None)
        s.retries.update({x: 9 for x in ids if x != qid})
        s.retries.pop(qid, None)
        s.state, s.current = "asking", qid
        reply = say(plain_host, "we are not registered")
        own = qid == "q_cr_number"  # there it is about the commercial registration
        assert vat_answer(s) == ((YES, "default") if own else (NO, "proposed")) and s.answers["q_vat_number"] == number, qid
        assert (NO_READ["en"].format("we are not registered") in reply) is not own and W["en"]["vat_no"] not in reply, qid
        s.answers.update({"q_vat_registered": taken, **({qid: kept} if kept else {})})
        asked += 1
    assert asked == 32


def test_not_registered_said_again_changes_nothing(plain_host):  # noqa: F811
    up_to_vat(plain_host)
    say(plain_host, "no")
    before = dict(session(plain_host).answers["q_vat_registered"])
    reply = say(plain_host, "we are not registered")  # at the question about the filing period
    assert W["en"]["vat_no"] in reply and "33/35" in reply and session(plain_host).answers["q_vat_registered"] == before


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("locale,typed", [
    ("en", "we are not registered"), ("en", "no longer registered"), ("en", "we are no longer registered for VAT"), ("en", "no, we're not registered anymore"),
    ("en", "we deregistered"), ("en", "we have de-registered from VAT"), ("en", "the company is deregistered"),
    ("ar", "لم نعد مسجلين"), ("ar", "لم تعد الشركة مسجلة"), ("ar", "ما عدنا مسجلين في الضريبة"), ("ar", "ألغينا التسجيل"), ("ar", "ألغينا تسجيلنا في ضريبة القيمة المضافة")])
def test_no_longer_registered_at_the_number_asks_for_a_yes_to_the_change(host, ai, mode, locale, typed):  # noqa: F811
    s = with_a_yes(host, ai, mode, "q_vat_number")
    reply = say(host, typed, locale=locale)
    assert CHANGE[locale].format(typed) in reply and s.answers["q_vat_registered"]["values"] == YES and ai.calls == []
    assert W[locale]["saved"] in say(host, "yes" if locale == "en" else "نعم", locale=locale)
    assert s.answers["q_vat_registered"]["values"] == {"vat_registered": False} and s.current == "q_vat_filing"


@pytest.mark.parametrize("mode", ["ai down", "no ai"])
def test_we_were_not_registered_is_about_another_time(host, ai, mode):  # noqa: F811
    s = at(host, "q_vat_registered")
    if mode == "no ai":
        host.deps.runtime.talk = None
    assert REGISTERED["en"] in say(host, "we were not registered") and "q_vat_registered" not in s.answers
    assert W["en"]["vat_no"] in say(host, "we're not registered")  # "were" without its mark is "we are"


def test_a_change_that_waits_without_the_ai_takes_only_a_yes_or_a_no(host, ai, monkeypatch):  # noqa: F811
    s = with_a_yes(host, ai, "no ai")
    shown = CHANGE["en"].format("we are not registered")
    say(host, "we are not registered")
    for text in ("sandbox", "I don't know", "we are not registered", "no, we are a factory", "usual settings"):
        reply = say(host, text)
        assert shown in reply and W["en"]["say_no"] in reply and "/35" not in reply
        assert set(s.pending) == {"q_vat_registered"} and "q_einvoice_environment" not in s.answers and "q_sector" not in s.answers
    assert shown in say(host, "hello", thread="th-2")  # a new chat shows it again
    say(host, "no", thread="th-2")
    monkeypatch.setattr(apphost, "sanitize", lambda event: None)
    assert say(host, "we are not registered", thread="th-2") == W["en"]["not_shown"]
    assert s.pending == {} and s.answers["q_vat_registered"]["values"] == YES  # a list that was not seen is dropped


@pytest.mark.parametrize("mode", ["ai down", "no ai"])
@pytest.mark.parametrize("finished", [True, False])
@pytest.mark.parametrize("typed", ["the tax authority gave us a portal", "we joined ZATCA last week", "our V.A.T. certificate came today"])
def test_words_about_vat_never_take_a_confirmed_yes_away(host, ai, mode, finished, typed):  # noqa: F811
    s = with_a_yes(host, ai, mode)
    if finished:
        rest(host)
    before, answers = draft(host), json.dumps(s.answers)
    reply = say(host, typed)
    assert W["en"]["kept"].format(question=REGISTERED["en"], value="Yes") in reply and W["en"]["vat_again"] not in reply
    assert (W["en"]["done"] if finished else E_INVOICING["en"]) in reply and json.dumps(s.answers) == answers and draft(host) == before


@pytest.mark.parametrize("mode", ["ai down", "no ai"])
@pytest.mark.parametrize("typed", ["we joined ZATCA last week", "صرنا ندفع القيمة المضافة", "أصبحنا ضمن القيمة المضافة", "دخلنا في القيمه المضافه"])
def test_the_names_of_the_tax_and_its_authority_are_words_about_vat(host, mode, typed):  # noqa: F811
    at(host, "q_vat_registered")
    if mode == "no ai":
        host.deps.runtime.talk = None
    say(host, "no")
    rest(host)
    assert REGISTERED["en"] in say(host, typed)


def test_words_at_the_question_for_the_commercial_registration_are_not_about_vat(host):  # noqa: F811
    s = at(host, "q_vat_registered")
    say(host, "no")
    s.retries.pop("q_cr_number")
    s.state, s.current = "asking", "q_cr_number"
    before = dict(s.answers)
    assert "What is your commercial registration number?" in say(host, "our accountant has the registration") and s.answers == before  # the AI is down


# ---- the VAT number written after "I don't have it at hand", without an AI (#1091, L1)
VAT_NUMBER = "300000000000003"
TYPED = [("en", VAT_NUMBER), ("en", f"our VAT number is {VAT_NUMBER}"), ("ar", "٣٠٠٠٠٠٠٠٠٠٠٠٠٠٣"), ("ar", f"الرقم الضريبي {VAT_NUMBER}")]
ANSWER = {"en": {True: "yes", False: "no"}, "ar": {True: "نعم", False: "لا"}}


def without_a_number(srv, locale, finished=True):
    """A Saudi company, registered for VAT, whose owner has no number at hand; its plan is made, or the next question is on the screen."""
    up_to_vat(srv, locale=locale)
    assert NUMBER[locale] in say(srv, ANSWER[locale][True], locale=locale)
    reply = say(srv, W[locale]["no_number_reply"], locale=locale)
    if finished:
        reply = rest(srv, locale)[-1]
        assert W[locale]["number_missing_einvoicing"] in reply and draft(srv)[1]["blueprint"]["compliance"]["eInvoicing"] == {"mode": "none"}
    return reply


@pytest.mark.parametrize("finished", [True, False], ids=["after the plan", "at another question"])
@pytest.mark.parametrize("yes", [True, False])
@pytest.mark.parametrize("locale,typed", TYPED)
def test_without_the_ai_a_number_given_later_is_read_and_counts_after_a_yes(plain_host, locale, typed, yes, finished):  # noqa: F811
    without_a_number(plain_host, locale, finished)
    before = draft(plain_host)
    reply = say(plain_host, typed, locale=locale)
    assert W[locale]["check"] in reply and VAT_NUMBER in reply and reply.count(W[locale]["say_no"]) == 1 and W[locale]["ai_down"] not in reply
    assert draft(plain_host)[1] == {"status": "incomplete"}  # as with an AI: a change waits
    reply = say(plain_host, ANSWER[locale][yes], locale=locale)
    if not finished:
        rest(plain_host, locale)
    plan = draft(plain_host)[1]
    if yes:
        assert W[locale]["number_missing_einvoicing"] not in reply and plan["blueprint"]["company"]["vatNumber"] == VAT_NUMBER
        assert plan["blueprint"]["compliance"]["eInvoicing"]["mode"] == "zatca_phase2"
    else:
        assert "vatNumber" not in plan["blueprint"]["company"] and (not finished or (W[locale]["number_missing_einvoicing"] in reply and draft(plain_host) == before))


@pytest.mark.parametrize("locale,typed", [("en", "123456789"), ("en", "our VAT number is 123456789"), ("ar", "الرقم الضريبي 123456789")])
def test_without_the_ai_a_number_that_the_plan_cannot_hold_is_answered_too(plain_host, locale, typed):  # noqa: F811
    without_a_number(plain_host, locale)
    before = draft(plain_host)
    reply = say(plain_host, typed, locale=locale)
    assert W[locale]["number_unfit"].format(digits=15) in reply and W[locale]["number_missing_einvoicing"] in reply and draft(plain_host) == before


@pytest.mark.parametrize("locale,typed", [("en", f"our VAT number is {VAT_NUMBER}, we have three branches"), ("ar", f"الرقم الضريبي {VAT_NUMBER} وعندنا ثلاثة فروع")])
def test_without_the_ai_what_stands_beside_the_number_is_said_to_be_unread(plain_host, locale, typed):  # noqa: F811
    without_a_number(plain_host, locale)
    reply = say(plain_host, typed, locale=locale)
    assert W[locale]["ai_down"] in reply and VAT_NUMBER in reply and W[locale]["check"] in reply


@pytest.mark.parametrize("locale,typed", [("en", "why do you need my VAT number?"), ("ar", "سأرسل الرقم الضريبي لاحقًا")])
def test_without_the_ai_words_about_the_number_change_nothing(plain_host, locale, typed):  # noqa: F811
    without_a_number(plain_host, locale)
    before = draft(plain_host)
    assert W[locale]["number_missing_einvoicing"] in say(plain_host, typed, locale=locale) and draft(plain_host) == before
