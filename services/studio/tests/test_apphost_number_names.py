"""WEB-062: a registration number sent with its name in front, "C.R.: 123456789" or «الرقم الضريبي: ١٢٣٤٥٦٧٨٩». One that the plan can hold waits
for a yes; one that it cannot hold gets one sentence about it and no second one. With the AI, with the AI down and without one. No provider is
called, and no run of five digits or more is sent."""
from __future__ import annotations

import json
import re

import pytest

from services.studio import apphost
from interview.free_text import named_number  # after `services.studio`, which puts the interview on the path
from test_apphost import say
from test_apphost import host as plain_host  # noqa: F401  (the host without an AI)
from test_apphost_free_text import VAT, ai, at, host  # noqa: F401
from test_apphost_vat import EGYPT_VAT, rest

W, CR, NUMBER, TEN = apphost.LABELS, "q_cr_number", "q_vat_number", "1010123456"
YES = {"en": "yes", "ar": "نعم"}
NAMES = {CR: {"en": ("CR", "cr", "C.R.", "CRN", "c.r.n"),
              "ar": ("السجل التجاري", "سجل تجاري", "رقم السجل التجاري", "رقم سجل تجاري", "السجل التجارى", "س.ت", "س. ت.", "س ت", "س/ت", "رقم س.ت")},
         NUMBER: {"en": ("VAT", "vat", "V.A.T.", "Tax", "TRN", "T.R.N.", "TIN"),
                  "ar": ("الرقم الضريبي", "رقم ضريبي", "الرقم الضريبى", "رقم التسجيل الضريبي", "رقم تسجيل ضريبي")}}
EASTERN = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
NOTHING_READ = ("ai_down", "nothing", "hidden_number", "number_not_asked", "retry", "needed", "skipped", "number_unfit", "number_bare", "left_out")
BOTH = pytest.mark.parametrize("locale", ["en", "ar"])
QIDS = pytest.mark.parametrize("qid", [CR, NUMBER])


@pytest.fixture(params=["the AI", "the AI is down", "no AI"])
def chat(request, host, plain_host, ai):  # noqa: F811
    """A host, and the list of what was sent to its AI."""
    if request.param == "the AI":
        ai.extract = lambda r: ai.calls.append(r) or {"facts": [], "other_requests": []}
    return (plain_host if request.param == "no AI" else host), ai.calls  # an unscripted message fails like a provider error


def asked(srv, qid, country="sa"):
    if qid not in srv.__dict__.setdefault("ready", {}):
        srv.ready[qid] = at(srv, "q_branches", {"q_country": {"country": country}, "q_vat_registered": {"vat_registered": True}})
    s = srv.ready[qid]
    s.answers["q_country"]["values"] = {"country": country}
    s.answers.pop(CR, None), s.answers.pop(NUMBER, None), s.retries.pop(qid, None)
    s.answers["q_vat_registered"] = {"values": {"vat_registered": True}, "source": "owner", "status": "confirmed"}
    s.current, s.state = qid, "asking"
    return s


def lines_about_it(reply, locale) -> list:
    """The sentences of the reply that say what became of a message, by their names."""
    shape = {k: re.sub(r"\\\{\w+\\\}", ".+?", re.escape(W[locale][k])) for k in NOTHING_READ}
    return [k for part in reply.split("\n\n") for k, v in shape.items() if re.fullmatch(v, part)]


def sends_no_number(calls) -> bool:
    return not re.search(r"\d(?:[ ./_\-]?\d){4}", json.dumps([c["untrusted_text"] for c in calls], ensure_ascii=False))


@BOTH
@QIDS
def test_a_number_of_another_length_behind_its_name_hears_one_sentence(chat, qid, locale):
    srv, calls = chat
    wrong = ("12345678", "123-456-789", "501234567012", "2026 1234567", *(("300012345600003",) if qid == CR else (TEN,)))
    for name in NAMES[qid][locale]:
        for text in (*(f"{name}: {n}" for n in wrong), f"{name} 123456789", f"{name} {'123456789'.translate(EASTERN)}"):
            s = asked(srv, qid)
            reply = say(srv, text, locale=locale)
            assert reply.split("\n\n")[0] == W[locale]["number_unfit"].format(digits=10 if qid == CR else 15), (text, reply)
            assert lines_about_it(reply, locale) == ["number_unfit"] and qid not in s.answers, (text, reply)
    assert calls == []  # there is nothing to read beside the number


@BOTH
@QIDS
def test_one_as_long_as_ours_but_not_written_as_one_is_asked_for_on_its_own(chat, qid, locale):
    """A phone number, or a year and a file number."""
    srv, calls = chat
    for name in NAMES[qid][locale]:
        for number in ("0501234567", "2026 123456") if qid == CR else ("2026 12345", "12 3456789"):
            s = asked(srv, qid, "eg")
            assert lines_about_it(say(srv, f"{name}: {number}", locale=locale), locale) == ["number_bare"] and qid not in s.answers, (name, number)
    assert calls == []


@BOTH
@QIDS
@pytest.mark.parametrize("country", ["sa", "ae", "eg", "qa"])
def test_the_right_number_behind_its_name_waits_for_a_yes(chat, country, qid, locale):
    if (country, qid) == ("qa", NUMBER):
        return  # no VAT there
    srv, calls = chat
    number = TEN if qid == CR else EGYPT_VAT if country == "eg" else VAT
    parts = (f"{number[:4]}-{number[4:7]}-{number[7:]}" if qid == CR else "-".join(re.findall("...", number)))
    for name in NAMES[qid][locale]:
        for text in (f"{name} {number}", f"{name}: {number}", f"{name} : {number}.", f"{name}:{number.translate(EASTERN)}", f"{name} {parts}"):
            s = asked(srv, qid, country)
            reply = say(srv, text, locale=locale)
            assert s.answers[qid]["status"] == "proposed" and list(s.answers[qid]["values"].values()) == [number], (text, reply)
            assert W[locale]["check"] in reply and lines_about_it(reply, locale) == [], (text, reply)
    say(srv, YES[locale], locale=locale)
    assert s.answers[qid]["status"] == "confirmed" and calls == []


REFUSED = {CR: ("الرقم الضريبي 1010123456", "رقم الهوية 1010123456", "هوية: 1010123456", "رقم الهاتف 1010123456", "جوال 0501234567", "السجل التجاري 0501234567", "س.ت 050 123 4567",
                "رقم الرخصة 1010123456", "رقم الحساب: 1010123456", "ست 1010123456", "سجلات 1010123456", "حساب س.ت 1010123456", "سجلنا التجاري 1010123456"),
           NUMBER: ("السجل التجاري 123456789", "س.ت 123456789", "رقم الهاتف 123456789", "هاتف: 123456789", "رقم الفاتورة 123456789", "رقمنا الضريبي 123456789", "الرقم الضريبي 2026 12345",
                    "ضريبي 123456789", "الرقم الضريبي 784-1990-1234567-1", "رقم التسجيل الضريبي: ٧٨٤١٩٩٠١٢٣٤٥٦٧١")}


@QIDS
def test_an_arabic_name_of_another_number_or_other_words_are_not_taken(chat, qid):
    srv, calls = chat
    for text in REFUSED[qid]:
        s = asked(srv, qid, "eg")
        assert say(srv, text, locale="ar").strip() and not {CR, NUMBER} & set(s.answers) and not s.pending, text
    assert sends_no_number(calls)


@pytest.mark.parametrize("qid,locale,text", [(CR, "en", "VAT: 123456789"), (CR, "ar", "الرقم الضريبي 123456789"), (NUMBER, "en", "CR: 12345678"), (NUMBER, "ar", "س.ت 12345678")])
def test_the_other_number_is_not_told_the_length_of_this_one(chat, qid, locale, text):
    srv, calls = chat
    asked(srv, qid)
    assert lines_about_it(say(srv, text, locale=locale), locale) == ["hidden_number"] and calls == []


@pytest.mark.parametrize("name", ["CR", "السجل التجاري", "سجل تجاري", "سجل تجارى", "س.ت", "س ت"])
def test_fifteen_digits_behind_the_name_of_the_commercial_registration_are_no_vat_number(chat, name):
    srv, calls = chat
    s = asked(srv, NUMBER)
    reply = say(srv, f"{name} {VAT}", locale="ar")
    assert NUMBER not in s.answers and len(lines_about_it(reply, "ar")) == 1 and sends_no_number(calls)


@BOTH
def test_once_the_plan_is_made_too(chat, locale):
    """The number that is missing is read behind its name; one that does not fit gets its one sentence; and one that is not asked for is not called a
    longer message."""
    srv, calls = chat
    asked(srv, NUMBER, "eg")
    rest(srv, locale)
    before = len(calls)
    vat, cr = NAMES[NUMBER][locale][0], NAMES[CR][locale][0]
    assert lines_about_it(say(srv, f"{vat}: 12345678", locale=locale), locale) == ["number_unfit"]
    if srv.deps.runtime.talk:
        assert len(lines_about_it(say(srv, f"{cr}: 12345678", locale=locale), locale)) == 1
    assert EGYPT_VAT in say(srv, f"{vat}: {EGYPT_VAT}", locale=locale)
    assert W[locale]["done"] in say(srv, YES[locale], locale=locale) and len(calls) == before
    assert srv.ready[NUMBER].answers[NUMBER] | {"quote": ""} == {"values": {"vat_number": EGYPT_VAT}, "source": "owner", "status": "confirmed", "quote": ""}


def test_what_else_the_message_says_is_still_read(chat):
    srv, calls = chat
    asked(srv, CR)
    say(srv, "CR: 123456789, we have three branches")
    assert not srv.deps.runtime.talk or len(calls) == 1 and "three branches" in calls[0]["untrusted_text"] and sends_no_number(calls)


@pytest.mark.parametrize("text,named", [("CR: 12345", True), ("CR: 1234", False), ("CR", False), ("123456789", False), ("TEL 123456789", False), ("CR 123456789 x", False),
                                        ("س.ت: ١٢٣٤٥", True), ("VAT 123456789, 1010123456", False)])
def test_what_counts_as_one_number_behind_its_name(text, named):
    assert named_number(text) is named
