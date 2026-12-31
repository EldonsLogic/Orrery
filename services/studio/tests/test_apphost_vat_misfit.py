"""WEB-062: a VAT number that the owner gave before we knew the country, and that does not fit it. The company stays registered, the chat says
what is wrong and what is needed, and asks for the number again. No provider is called."""
from __future__ import annotations

import json

import pytest

from services.studio import apphost
from interview.catalog import load_catalog  # after `services.studio`, which puts the interview on the path
from interview.session import Session
from test_apphost import draft, say
from test_apphost import host as plain_host  # noqa: F401  (the host without an AI)
from test_apphost_free_text import VAT, ai, at, host, session  # noqa: F401
from test_apphost_vat import EGYPT_VAT, IDK, NUMBER, REGISTERED, rest
from test_online import make, static  # noqa: F401
from test_online_countries import judge  # noqa: F401

W = apphost.LABELS
YES = {"en": "yes", "ar": "نعم"}
GIVEN = {"en": f"our VAT number is {VAT}", "ar": f"رقمنا الضريبي {VAT}"}
NAMES = {"eg": {"en": "Egypt", "ar": "مصر"}, "sa": {"en": "Saudi Arabia", "ar": "السعودية"}, "ae": {"en": "UAE", "ar": "الإمارات"}, "qa": {"en": "Qatar", "ar": "قطر"}}
CASES = [("eg", VAT), ("sa", EGYPT_VAT), ("ae", EGYPT_VAT)]
BOTH = pytest.mark.parametrize("locale", ["en", "ar"])


def misfit(srv, country, locale) -> str:
    labels = dict(srv.deps.runtime.interviewer.catalog.get("q_country").options)
    return W[locale]["number_misfit"].format(country=labels[country][locale], digits=9 if country == "eg" else 15)


def number_first(srv, number, locale="en"):
    """The country is asked for, and a VAT number has already been confirmed."""
    s = at(srv, "q_country")
    s.answers["q_vat_number"] = {"values": {"vat_number": number}, "source": "owner", "status": "confirmed"}
    return s


def company(srv) -> tuple:
    plan = draft(srv)[1]["blueprint"]
    return plan["compliance"]["vat"]["registered"], plan["company"].get("vatNumber")


@BOTH
@pytest.mark.parametrize("country,number", CASES)
def test_the_owner_hears_that_it_does_not_fit_and_stays_registered(host, country, number, locale):  # noqa: F811
    s = number_first(host, number)
    reply = say(host, NAMES[country][locale], locale=locale)
    if s.answers["q_country"]["status"] == "proposed":
        reply = say(host, YES[locale], locale=locale)
    assert misfit(host, country, locale) in reply and W[locale]["number_ask_again"] in reply and "q_vat_number" not in s.answers
    replies = rest(host, locale)
    assert any(REGISTERED[locale] in r for r in [reply, *replies]) and any(NUMBER[locale] in r for r in replies)
    assert sum(misfit(host, country, locale) in r for r in replies) == 0  # once is enough
    assert company(host) == (True, None) and s.answers["q_vat_registered"]["status"] == "default"
    missing = {W[locale][k] for k in ("number_missing", "number_missing_einvoicing")}
    assert any(m in replies[-1] for m in missing) and W[locale]["vat_open"] not in replies[-1]


@BOTH
@pytest.mark.parametrize("country,number", CASES)
def test_the_usual_settings_do_not_skip_it(host, country, number, locale):  # noqa: F811
    s = number_first(host, number)
    s.answers["q_sector"] = {"values": {"q_sector": "trading_distribution"}, "source": "owner", "status": "confirmed"}
    s.answers["q_country"] = {"values": {"country": country}, "source": "owner", "status": "proposed"}
    say(host, YES[locale], locale=locale)
    reply = say(host, W[locale]["usual_reply"], locale=locale)
    assert NUMBER[locale] in reply and s.current == "q_vat_number"
    assert W[locale]["vat_assumed"].format(reply=W[locale]["unregistered_reply"]) in reply
    assert W[locale]["done"] in say(host, W[locale]["no_number_reply"], locale=locale)
    assert company(host) == (True, None)


@pytest.mark.parametrize("country,number,fits", [("eg", VAT, EGYPT_VAT), ("sa", EGYPT_VAT, VAT), ("ae", EGYPT_VAT, VAT)])
def test_the_right_number_given_then_is_in_the_plan(host, country, number, fits):  # noqa: F811
    s = number_first(host, number)
    s.answers["q_sector"] = {"values": {"q_sector": "trading_distribution"}, "source": "owner", "status": "confirmed"}
    s.answers["q_country"] = {"values": {"country": country}, "source": "owner", "status": "proposed"}
    for text in ("yes", "usual settings", fits, "yes"):
        reply = say(host, text)
    assert W["en"]["done"] in reply and company(host) == (True, fits)


@BOTH
def test_saved_is_not_said_of_a_number_that_the_same_yes_loses(host, ai, locale):  # noqa: F811
    story = f"We are in Cairo, {GIVEN[locale]}"
    ai.on(story.replace(VAT, "[pd:number]"), [("q_country", {"country": "eg"}, "Cairo")])
    say(host, "hello", locale=locale)
    listed = say(host, story, locale=locale)
    assert VAT in listed and NAMES["eg"][locale] in listed
    reply = say(host, YES[locale], locale=locale)
    assert W[locale]["saved_rest"] in reply and W[locale]["saved"] not in reply.split("\n\n")
    assert misfit(host, "eg", locale) in reply and "q_vat_number" not in session(host).answers


@BOTH
@pytest.mark.parametrize("with_ai", [True, False])
def test_before_the_country_is_known_saved_says_that_the_number_is_still_checked(host, plain_host, with_ai, locale):  # noqa: F811
    srv = host if with_ai else plain_host
    say(srv, "hello", locale=locale)
    if not with_ai:
        say(srv, "Al Noor Trading", locale=locale)
        s = session(srv)
        s.answers["q_vat_number"] = {"values": {"vat_number": VAT}, "source": "owner", "status": "proposed", "quote": VAT}
    else:
        say(srv, GIVEN[locale], locale=locale)
    reply = say(srv, YES[locale], locale=locale)
    assert W[locale]["saved_number_later"] in reply and W[locale]["saved"] not in reply.split("\n\n")
    assert session(srv).answers["q_vat_number"]["status"] == "confirmed"


@BOTH
def test_without_the_ai_the_number_is_asked_again_too(plain_host, locale):  # noqa: F811
    number_first(plain_host, VAT)
    reply = say(plain_host, NAMES["eg"][locale], locale=locale)
    assert misfit(plain_host, "eg", locale) in reply
    assert any(NUMBER[locale] in r for r in rest(plain_host, locale)) and company(plain_host) == (True, None)


def test_after_the_owners_own_no_it_is_not_asked_again(host):  # noqa: F811
    s = number_first(host, VAT)
    s.answers["q_vat_registered"] = {"values": {"vat_registered": False}, "source": "owner", "status": "confirmed"}
    s.answers["q_country"] = {"values": {"country": "eg"}, "source": "owner", "status": "proposed"}
    reply = say(host, "yes")
    assert misfit(host, "eg", "en") in reply and W["en"]["number_ask_again"] not in reply
    assert not any(NUMBER["en"] in r for r in rest(host)) and company(host) == (False, None)


CONFLICT = "vat_number given but the company is not VAT registered"


@pytest.mark.parametrize("no_first", [True, False])
def test_a_number_beside_not_registered_is_still_flagged_for_a_person(host, no_first):  # noqa: F811
    """Also when the number does not fit the country, and whichever of the two the owner says first."""
    s = number_first(host, VAT)
    no = {"values": {"vat_registered": False}, "source": "owner", "status": "confirmed"}
    if no_first:
        s.answers["q_vat_registered"] = no
    s.answers["q_country"] = {"values": {"country": "eg"}, "source": "owner", "status": "proposed"}
    say(host, "yes")
    while s.current not in ("q_vat_registered", None):
        say(host, IDK["en"])
    if not no_first:
        say(host, "we are not registered")
    assert s.answers["q_vat_registered"]["values"] == {"vat_registered": False}
    assert [f["qid"] for f in s.flags if f["detail"] == CONFLICT] == ["q_vat_number"]


@pytest.mark.parametrize("country", ["sa", "ae", "eg", "qa"])
@pytest.mark.parametrize("qid", ["q_cr_number", "q_vat_number"])
def test_what_is_not_the_number_asked_for_is_neither_stored_nor_sent(host, plain_host, ai, country, qid):  # noqa: F811
    """At the question itself, with the AI, with the AI down and without one: a phone number or an Emirates ID behind a label, and two
    numbers behind one name. The chat always says something about it."""
    emirates = ("784-1990-1234567-1", "784199012345671", "٧٨٤١٩٩٠١٢٣٤٥٦٧١")
    texts = [f"{name} {n}" for name in ("TRN", "trn:", "T.R.N.", "Vat", "CR", "c.r.", "CRN:") for n in emirates]
    texts += ["CR 0501234567", "cr: 0501234567", "C.R. 050 123 4567", "TRN 0501234567", "trn 966501234567", "TEL 123456789", "Tel: 1010123456", "TEL 0501234567",
              "TRN 2026 12345", "trn 2026 12345", "VAT-2024-12345", "CR 2026 123456", "cr 2026/123456",
              # of another length than any of these numbers, behind the right name
              *(f"{name} {n}" for name in ("C.R.", "cr:", "CRN", "T.R.N.", "tax", "TIN", "our VAT number is") for n in ("12345678", "501234567012", "30001234560000"))]
    ai.extract = lambda request: ai.calls.append(request) or {"facts": [], "other_requests": []}
    for srv in (host, plain_host):
        s = at(srv, "q_branches", {"q_country": {"country": country}})
        for text in texts:
            s.retries.pop(qid, None)
            s.current, s.state = qid, "asking"
            before = len(ai.calls)
            assert say(srv, text).strip() and qid not in s.answers and not s.pending, (text, s.answers.get(qid))
            sent = json.dumps(ai.calls[before:], ensure_ascii=False)
            assert not any(x in sent for x in ("1234567", "١٢٣٤٥٦٧", "501234", "12345", "123456", "300012")), (text, sent[:300])


@pytest.mark.parametrize("text", ["TRN 2026 12345", "TEL 123456789", "CR 1234 56789"])
def test_nine_digits_that_are_not_taken_do_not_hear_that_only_nine_digits_can_be_stored(host, text):  # noqa: F811
    at(host, "q_vat_number", {"q_country": {"country": "eg"}, "q_vat_registered": {"vat_registered": True}})
    reply = say(host, text)
    assert W["en"]["number_bare"] in reply and W["en"]["number_unfit"].format(digits=9) not in reply


@pytest.mark.parametrize("country,number", [("qa", VAT), ("sa", VAT), ("ae", VAT), ("eg", EGYPT_VAT)])
def test_a_number_that_fits_and_one_in_qatar_stay_without_a_word(host, country, number):  # noqa: F811
    s = number_first(host, number)
    s.answers["q_country"] = {"values": {"country": country}, "source": "owner", "status": "proposed"}
    reply = say(host, "yes")
    assert s.answers["q_vat_number"]["status"] == "confirmed" and W["en"]["saved"] in reply.split("\n\n")
    assert not s.misfit and W["en"]["number_ask_again"] not in reply


@BOTH
@pytest.mark.parametrize("country,fits", [("sa", VAT), ("ae", VAT)])
def test_after_a_corrected_country_the_company_stays_registered_and_is_asked_once_more(host, country, fits, locale):  # noqa: F811
    """The number did not fit Egypt. The owner then corrects the country."""
    s = number_first(host, VAT)
    s.answers["q_sector"] = {"values": {"q_sector": "trading_distribution"}, "source": "owner", "status": "confirmed"}
    s.answers["q_country"] = {"values": {"country": "eg"}, "source": "owner", "status": "proposed"}
    assert misfit(host, "eg", locale) in say(host, YES[locale], locale=locale)
    s.pending["q_country"] = {"country": country}
    say(host, YES[locale], locale=locale)
    reply = say(host, W[locale]["usual_reply"], locale=locale)
    assert NUMBER[locale] in reply and s.current == "q_vat_number" and W[locale]["vat_open"] not in reply
    assert W[locale]["vat_assumed"].format(reply=W[locale]["unregistered_reply"]) in reply
    done = say(host, W[locale]["no_number_reply"], locale=locale)
    assert W[locale]["done"] in done and W[locale]["vat_open"] not in done and company(host) == (True, None)
    say(host, fits, locale=locale)
    say(host, YES[locale], locale=locale)
    assert company(host) == (True, fits)


def test_after_a_corrected_country_the_owners_own_no_is_asked_anew(host):  # noqa: F811
    """They said "not registered" beside that number, about the old country. No Yes is taken from the number then."""
    s = number_first(host, VAT)
    s.answers["q_vat_registered"] = {"values": {"vat_registered": False}, "source": "owner", "status": "confirmed"}
    s.answers["q_country"] = {"values": {"country": "eg"}, "source": "owner", "status": "proposed"}
    say(host, "yes")
    s.pending["q_country"] = {"country": "sa"}
    assert W["en"]["vat_again"] in say(host, "yes") and not s.misfit
    assert any(REGISTERED["en"] in r for r in rest(host)) and company(host) == (False, None)


def test_the_marker_is_kept_with_the_session(host):  # noqa: F811
    s = number_first(host, VAT)
    s.answers["q_country"] = {"values": {"country": "eg"}, "source": "owner", "status": "proposed"}
    say(host, "yes")
    kept = Session.from_dict(s.to_dict(), load_catalog())
    assert kept.misfit == s.misfit == "told"
    with pytest.raises(ValueError):
        Session.from_dict({**s.to_dict(), "misfit": "x"}, load_catalog())


# ---- the online demo: the same runtime, with the plan page and the approval page
@BOTH
def test_online_the_number_is_asked_again_and_both_pages_show_it_as_missing(judge, locale):  # noqa: F811
    one = judge("eg", vat="says nothing of VAT")
    s = one.session()
    s.answers.pop("q_vat_registered", None)
    s.answers["q_vat_number"] = {"values": {"vat_number": VAT}, "source": "owner", "status": "confirmed"}
    s.answers["q_country"]["status"] = "proposed"
    for q in ("q_vat_registered", "q_vat_number"):
        s.retries.pop(q, None)
    reply = one.say(YES[locale])
    assert W["en"]["saved_rest"] in reply or W["en"]["number_misfit"][:20] in reply
    one.say(W["en"]["usual_reply"])
    assert one.session().current == "q_vat_number" and "usual" in one.next()
    one.say("I don't have it at hand")
    page = one.plan()
    assert page["blueprint"]["compliance"]["vat"]["registered"] is True and "vatNumber" not in page["blueprint"]["company"]
    rows = {r["id"]: r for r in page["origins"]}
    assert rows["q_vat_number"]["status"] == "missing" and rows["q_vat_registered"]["status"] == "assumed"
    assert one.approve().status == 200


def corrected(srv, old, number, new, locale):
    """The number fitted the first country and was confirmed. Then the owner corrects the country."""
    s = number_first(srv, number)
    s.answers["q_sector"] = {"values": {"q_sector": "trading_distribution"}, "source": "owner", "status": "confirmed"}
    s.answers["q_country"] = {"values": {"country": old}, "source": "owner", "status": "confirmed"}
    s.pending["q_country"] = {"country": new}
    return s, say(srv, YES[locale], locale=locale)


@BOTH
@pytest.mark.parametrize("old,number,new,fits", [("eg", EGYPT_VAT, "sa", VAT), ("eg", EGYPT_VAT, "ae", VAT), ("sa", VAT, "eg", EGYPT_VAT), ("sa", VAT, "ae", "100012345600003"), ("qa", VAT, "sa", VAT)])
def test_a_number_that_fitted_the_first_country_keeps_the_company_registered(host, old, number, new, fits, locale):  # noqa: F811
    s, reply = corrected(host, old, number, new, locale)
    assert "q_vat_number" not in s.answers and s.answers["q_country"]["values"] == {"country": new}
    assert (misfit(host, new, locale) in reply) is (len(number) != len(fits))  # said only when it is true
    assert number not in reply
    reply = say(host, W[locale]["usual_reply"], locale=locale)
    assert NUMBER[locale] in reply and s.current == "q_vat_number" and W[locale]["vat_open"] not in reply
    assert W[locale]["vat_assumed"].format(reply=W[locale]["unregistered_reply"]) in reply
    done = say(host, W[locale]["no_number_reply"], locale=locale)
    assert W[locale]["done"] in done and company(host) == (True, None)
    say(host, fits, locale=locale)
    say(host, YES[locale], locale=locale)
    assert company(host) == (True, fits)


def test_a_new_number_beside_the_corrected_country_is_kept(host):  # noqa: F811
    s = number_first(host, EGYPT_VAT)
    s.answers["q_country"] = {"values": {"country": "eg"}, "source": "owner", "status": "confirmed"}
    s.pending.update(q_country={"country": "sa"}, q_vat_number={"vat_number": VAT})
    reply = say(host, "yes")
    assert s.answers["q_vat_number"]["values"] == {"vat_number": VAT} and not s.misfit and misfit(host, "sa", "en") not in reply


def test_after_a_corrected_country_the_owner_can_still_say_not_registered(host):  # noqa: F811
    s, _ = corrected(host, "eg", EGYPT_VAT, "sa", "en")
    say(host, W["en"]["usual_reply"])
    say(host, W["en"]["unregistered_reply"])
    rest(host)
    assert company(host) == (False, None) and "q_vat_number" not in s.answers


@BOTH
def test_egypt_answers_its_number_behind_the_full_name_in_one_message(host, ai, locale):  # noqa: F811
    s = at(host, "q_vat_number", {"q_country": {"country": "eg"}, "q_vat_registered": {"vat_registered": True}})
    reply = say(host, f"VAT number: {EGYPT_VAT}" if locale == "en" else f"الرقم الضريبي رقم {EGYPT_VAT}", locale=locale)
    assert W[locale]["check"] in reply and s.answers["q_vat_number"]["values"] == {"vat_number": EGYPT_VAT} and ai.calls == []


# ---- the owner corrects the country while a number that they gave for the old one still waits
SORRY = {"ae": {"en": "Sorry, we are in the United Arab Emirates", "ar": "عفوا، نحن في الإمارات العربية المتحدة"}, "eg": {"en": "Sorry, we are in Egypt", "ar": "عفوا، نحن في مصر"},
         "qa": {"en": "Sorry, we are in Qatar", "ar": "عفوا، نحن في قطر"}}
WHERE = {"ae": {"en": "United Arab Emirates", "ar": "الإمارات العربية المتحدة"}, "eg": {"en": "Egypt", "ar": "مصر"}, "qa": {"en": "Qatar", "ar": "قطر"}}


def country_changed(srv, ai, country, locale, first, more="", facts=()):  # noqa: F811
    """The number waits beside Saudi Arabia, which waits too (`first` "waits") or was confirmed; then the owner names another country."""
    at(srv, "q_country", {"q_sector": {"q_sector": "trading_distribution"}})
    story = {"en": "We are in Riyadh", "ar": "نحن في الرياض"}[locale]
    place = {"en": "Riyadh", "ar": "الرياض"}[locale]
    if first == "waits":
        story = f"{story}. {GIVEN[locale]}"
    ai.on(story.replace(VAT, "[pd:number]"), [("q_country", {"country": "sa"}, place)])
    say(srv, story, locale=locale)
    if first == "confirmed":
        say(srv, YES[locale], locale=locale)
        ai.on(GIVEN[locale].replace(VAT, "[pd:number]"))
        say(srv, GIVEN[locale], locale=locale)
    assert session(srv).answers["q_vat_number"]["status"] == "proposed"
    text = SORRY[country][locale] + more
    ai.on(text.replace(VAT[:-1] + "9", "[pd:number]"), [("q_country", {"country": country}, WHERE[country][locale]), *facts])
    return say(srv, text, locale=locale)


@BOTH
@pytest.mark.parametrize("first", ["waits", "confirmed"])
@pytest.mark.parametrize("country", ["ae", "eg", "qa"])
def test_a_waiting_number_does_not_follow_a_corrected_country(host, ai, country, first, locale):  # noqa: F811
    reply, s, iv = country_changed(host, ai, country, locale, first), session(host), host.deps.runtime.interviewer
    assert "q_vat_number" not in s.answers and "q_vat_number" not in s.pending and VAT not in reply.split(W[locale]["understood"])[-1]
    labels = dict(iv.catalog.get("q_country").options)
    assert labels["sa"][locale] in reply  # the country that the number was for
    ask = W[locale]["number_moved_ask"].format(country=labels[country][locale], digits=9 if country == "eg" else 15)
    assert (ask in reply) == (country != "qa")  # no VAT there
    say(host, YES[locale], locale=locale)
    assert iv.country(s) == country and "q_vat_number" not in s.answers
    assert any(NUMBER[locale] in r for r in rest(host, locale)) == (country != "qa")
    assert company(host) == (country != "qa", None)


@BOTH
@pytest.mark.parametrize("first", ["waits", "confirmed"])
def test_a_number_in_the_message_that_corrects_the_country_is_the_new_one(host, ai, first, locale):  # noqa: F811
    new = VAT[:-1] + "9"
    reply = country_changed(host, ai, "ae", locale, first, more={"en": f". Our VAT number is {new}", "ar": f". رقمنا الضريبي {new}"}[locale])
    assert session(host).answers["q_vat_number"]["values"] == {"vat_number": new} and new in reply and VAT not in reply
    say(host, YES[locale], locale=locale)
    assert session(host).answers["q_vat_number"] | {"quote": ""} | {"around": ()} == {"values": {"vat_number": new}, "source": "owner", "status": "confirmed", "quote": "", "around": ()}


def test_a_waiting_commercial_registration_is_asked_for_again_too_and_the_same_country_again_changes_nothing(host, ai):  # noqa: F811
    country_changed(host, ai, "ae", "en", "waits")
    s = session(host)
    s.answers["q_cr_number"] = {"values": {"cr_number": "1010123456"}, "source": "owner", "status": "proposed", "quote": "1010123456"}
    s.answers["q_vat_number"] = {"values": {"vat_number": VAT}, "source": "owner", "status": "proposed", "quote": VAT}
    ai.on("Yes, in the UAE of course", [("q_country", {"country": "ae"}, "in the UAE")])
    say(host, "Yes, in the UAE of course")
    assert {"q_cr_number", "q_vat_number"} <= set(s.answers)
    ai.on("No, we are in Egypt", [("q_country", {"country": "eg"}, "in Egypt")])
    reply = say(host, "No, we are in Egypt")
    assert not {"q_cr_number", "q_vat_number"} & set(s.answers) and "took it off the list" in reply


# ---- a corrected country and the VAT number of the new one in one message
NEW = {"eg": "987654321", "ae": "100012345600003"}
MORE = {"en": ". Our VAT number is {}", "ar": ". رقمنا الضريبي {}"}


def both_in_one(srv, ai, old, new, number, locale, state):  # noqa: F811
    """The company is in `old`, confirmed or waiting for a yes, and the owner writes that it is in `new`, with a VAT number beside it."""
    s = at(srv, "q_vat_number" if state == "at the number" else "q_languages", {"q_sector": {"q_sector": "trading_distribution"}, "q_country": {"country": old}, "q_vat_registered": {"vat_registered": True}})
    s.answers["q_country"]["status"] = "proposed" if state == "waits" else "confirmed"
    text = SORRY[new][locale] + MORE[locale].format(number)
    ai.on(text.replace(number, "[pd:number]"), [("q_country", {"country": new}, WHERE[new][locale])])
    return s, say(srv, text, locale=locale)


@BOTH
@pytest.mark.parametrize("state", ["waits", "confirmed", "at the number"])
@pytest.mark.parametrize("old,new", [("sa", "eg"), ("ae", "eg"), ("eg", "ae")])
def test_a_number_beside_the_corrected_country_is_read_in_its_form(host, ai, old, new, state, locale):  # noqa: F811
    s, reply = both_in_one(host, ai, old, new, NEW[new], locale, state)
    assert s.answers["q_vat_number"]["values"] == {"vat_number": NEW[new]} and NEW[new] in reply and W[locale]["check"] in reply
    assert not any(W[locale][k].split("{")[0] in reply for k in ("hidden_number", "number_unfit", "number_not_asked", "number_misfit", "number_moved_ask"))
    assert NEW[new] not in json.dumps(ai.calls)
    say(host, YES[locale], locale=locale)
    rest(host, locale)
    assert company(host) == (True, NEW[new]) and s.answers["q_country"]["values"] == {"country": new}


@BOTH
@pytest.mark.parametrize("state", ["waits", "confirmed", "at the number"])
def test_one_in_the_form_of_the_old_country_is_not_kept_and_the_owner_hears_why(host, ai, state, locale):  # noqa: F811
    s, reply = both_in_one(host, ai, "sa", "eg", VAT, locale, state)
    assert "q_vat_number" not in s.answers and "q_vat_number" not in s.pending and misfit(host, "eg", locale) in reply
    assert VAT not in json.dumps(ai.calls)
    say(host, YES[locale], locale=locale)
    assert any(NUMBER[locale] in r for r in rest(host, locale)) and company(host) == (True, None)


@pytest.mark.parametrize("text", ["Sorry, we are in Egypt. Call me on 987654321", "Sorry, we are in Egypt. It is 987654321", "Sorry, we are in Egypt. We have VAT, my phone is 987654321",
                                  "Sorry, we are in Egypt. Our VAT number is 98765432", "Sorry, we are in Egypt. VAT 987654321 or VAT 123456789"])
def test_nine_digits_without_the_name_of_the_number_are_not_it(host, ai, text):  # noqa: F811
    s = at(host, "q_languages", {"q_sector": {"q_sector": "trading_distribution"}, "q_country": {"country": "sa"}})
    ai.extract = lambda r: ai.calls.append(r) or {"facts": [{"qid": "q_country", "values": {"country": "eg"}, "quote": "Egypt"}], "other_requests": []}
    say(host, text)
    assert "q_vat_number" not in s.answers and "q_vat_number" not in s.pending and "98765432" not in json.dumps(ai.calls)
