"""WEB-062: a registration number sent with its name in front, "C.R.: 123456789" or «الرقم الضريبي: ١٢٣٤٥٦٧٨٩». One that the plan can hold waits
for a yes; one that it cannot hold gets one sentence about it and no second one. With the AI, with the AI down and without one. No provider is
called, and no run of five digits or more is sent."""
from __future__ import annotations

import json
import re

import pytest

from services.studio import apphost
from interview.free_text import hide_registration, named_number  # after `services.studio`, which puts the interview on the path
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


# ---- a word for "number" between the name and the number
WORDED = {CR: {"en": ("CR number", "CR No.", "cr no", "C.R. No.", "C.R.No.", "CRN number", "CR #", "CR#", "commercial registration number", "Commercial Registration No.", "commercial registration"),
               "ar": ("السجل التجاري رقم", "سجل تجارى رقم", "س.ت رقم", "س.ت. رقم", "رقم السجل التجاري رقم")},
          NUMBER: {"en": ("VAT number", "VAT No.", "vat no", "V.A.T. No.", "VAT #", "VAT ID", "TRN number", "TRN No.", "T.R.N. no", "Tax number", "tax no.", "Tax ID", "VAT registration number",
                          "Tax registration no.", "TIN No."),
                   "ar": ("الرقم الضريبي رقم", "التسجيل الضريبي رقم", "تسجيل ضريبى رقم", "التسجيل الضريبي")}}


@BOTH
@QIDS
@pytest.mark.parametrize("country", ["sa", "ae", "eg"])
def test_a_word_for_number_may_stand_between_the_name_and_the_number(chat, country, qid, locale):
    srv, calls = chat
    number = TEN if qid == CR else EGYPT_VAT if country == "eg" else VAT
    for name in WORDED[qid][locale]:
        for text in (f"{name} {number}", f"{name}: {number}", f"{name} : {number}.", f"{name}:{number.translate(EASTERN)}"):
            s = asked(srv, qid, country)
            reply = say(srv, text, locale=locale)
            assert s.answers[qid]["status"] == "proposed" and list(s.answers[qid]["values"].values()) == [number], (text, reply)
            assert W[locale]["check"] in reply and lines_about_it(reply, locale) == [], (text, reply)
        s = asked(srv, qid, country)
        reply = say(srv, f"{name}: 12345678", locale=locale)
        assert lines_about_it(reply, locale) == ["number_unfit"] and qid not in s.answers and "12345678" not in reply, (name, reply)
    assert calls == []


@QIDS
@pytest.mark.parametrize("text", ["CR number: 0501234567", "CR No. 966501234567", "السجل التجاري رقم 0501234567", "س.ت رقم 2026 123456", "TRN No. 0501234567", "VAT number 01012345678",
                                  "Tax ID 784-1990-1234567-1", "CR number: SA0380000000608010167519", "VAT number: 4111 1111 1111 1111", "الرقم الضريبي رقم 2026 12345",
                                  "CR phone number 1010123456", "CR order number: 1010123456", "السجل التجاري رقم الهاتف 1010123456", "TRN phone no 123456789", "number: x 1010123456"])
def test_a_phone_a_card_or_another_number_behind_those_words_is_not_taken(chat, qid, text):
    srv, calls = chat
    for country in ("sa", "ae", "eg", "qa"):
        s = asked(srv, qid, country)
        assert say(srv, text).strip() and not {CR, NUMBER} & set(s.answers) and not s.pending, (country, text)
    assert sends_no_number(calls)


# ---- which words beside fifteen digits name another number
@pytest.mark.parametrize("country", ["sa", "ae"])
@pytest.mark.parametrize("text", ["رقمنا الضريبي للنشاط التجارى {}", "رقمنا الضريبي للنشاط التجاري {}", "شركة النور التجارى {}", "مركز النور التجاري {}", "الرقم الضريبي لمحلنا التجاري: {}",
                                  "الاسم التجاري النور {}", "{} لنشاطنا التجاري", "السجل الضريبي {}", "{} سجلنا الضريبي", "سجل رقمنا الضريبي {}", "السجل التجاري لاحقا، والرقم الضريبي {}"])
def test_an_ordinary_commercial_word_refuses_no_vat_number(chat, country, text):
    srv, calls = chat
    for number in (VAT, VAT.translate(EASTERN), "3000 1234 5600 003"):
        s = asked(srv, NUMBER, country)
        reply = say(srv, text.format(number), locale="ar")
        assert s.answers[NUMBER]["values"] == {"vat_number": VAT} and s.answers[NUMBER]["status"] == "proposed", (text, reply)
        assert W["ar"]["check"] in reply
    assert sends_no_number(calls)


@pytest.mark.parametrize("country", ["sa", "ae"])
@pytest.mark.parametrize("name", ["CRN", "CRN:", "crn", "C.R.N.", "C R", "our CRN is", "CR number:", "CR No.", "وس.ت", "بالس.ت", "للس.ت", "والس.ت", "لس.ت", "رقم س.ت", "سجل", "سجل:", "سجل رقم", "وسجل", "للسجل",
                                  "السجلات", "سجلنا", "سجلي التجاري", "السجل التجاري", "سجل تجارى", "سجلنا التجارى", "للسجل التجاري", "سجل الشركة التجاري", "التسجيل التجاري", "رقم القيد التجاري",
                                  "الرقم التجارى", "رقمنا التجاري", "الرقم الضريبي لاحقا وهذا السجل التجاري"])
def test_fifteen_digits_behind_any_name_of_the_registration_are_no_vat_number(chat, country, name):
    srv, calls = chat
    for number in (VAT, VAT.translate(EASTERN), "3000 1234 5600 003"):
        s = asked(srv, NUMBER, country)
        reply = say(srv, f"{name} {number}", locale="ar")
        assert not {CR, NUMBER} & set(s.answers) and not s.pending and number not in reply, (name, reply)
    assert sends_no_number(calls)


@pytest.mark.parametrize("name", ["س.ت", "وس.ت", "بالس.ت", "للس.ت", "والس.ت"])
def test_a_registration_number_in_parts_is_hidden_at_any_question(name):
    assert "[pd:number]" in hide_registration(f"{name} 1010 123 456") and not re.search(r"\d", hide_registration(f"{name} 1010 123 456"))


# ---- the name of the registration as people type it, and «سجل» that asks us to record the number
TYPED = ("السِّجل التجاري", "السّجل التجاري", "السِجل التجاري", "سِجل تجاري", "السـجل التجاري", "السـجـل التجـاري", "السجلّ التجاريّ", "التسجيل  التجاري", "الرقم  التجاري", "رقم  تجاري", "قيد  تجاري",
         "التسجيل\u200c التجاري", "التسجيل\u200cالتجاري", "السجل\u200cالتجاري", "الرقم\u00a0التجاري", "الرقم\u200f التجاري", "رَقْم تِجاري", "الرقم\nالتجاري", "الرقم-التجاري", "القيد التجـارى", "سِجل", "س  .  ت", "سـ.ت")


@pytest.mark.parametrize("country", ["sa", "ae"])
@pytest.mark.parametrize("name", TYPED)
def test_marks_and_spaces_in_the_name_of_the_registration_hide_it_from_nobody(chat, country, name):
    srv, calls = chat
    for number in (VAT, VAT.translate(EASTERN), "3000 1234 5600 003"):
        for text in (f"{name} {number}", f"{name}: {number}", f"{number} {name}"):
            s = asked(srv, NUMBER, country)
            reply = say(srv, text, locale="ar")
            assert not {CR, NUMBER} & set(s.answers) and not s.pending and number not in reply, (text, reply)
            assert len(lines_about_it(reply, "ar")) == 1, (text, reply)
    assert sends_no_number(calls)


@pytest.mark.parametrize("country", ["sa", "ae"])
@pytest.mark.parametrize("text", ["سجله {}", "سجلها {}", "سجّله: {}", "سجل عندك {}", "سجلي عندك {}", "سجله عندك: {}", "سجل الرقم {}", "الرجاء سجل {}", "الرجاء سجله {}", "من فضلك سجلي {}", "لو سمحت، سجلها {}",
                                  "نعم سجله {}", "رقمنا الضريبي سجله {}", "الرقم الضريبي، سجله {}", "الرقم الضريبي: {} سجله", "{} سجله", "{}، سجلها عندك", "{} سجله لو سمحت", "TRN سجله {}"])
def test_a_vat_number_that_we_are_asked_to_record_waits_for_a_yes(chat, country, text):
    srv, calls = chat
    for number in (VAT, VAT.translate(EASTERN), "3000 1234 5600 003"):
        s = asked(srv, NUMBER, country)
        reply = say(srv, text.format(number), locale="ar")
        assert s.answers[NUMBER]["values"] == {"vat_number": VAT} and s.answers[NUMBER]["status"] == "proposed", (text, reply)
        assert W["ar"]["check"] in reply
    assert sends_no_number(calls)


@pytest.mark.parametrize("text", ["سجلي {}", "سجّل {}", "الرقم الضريبي لاحقا، سجلي {}", "الرقم الضريبي، سجل {}", "رقم سجله {}", "سجله التجاري {}", "سجله رقم {}", "شركتنا سجلها {}", "الرجاء سجل الشركة {}", "{} سجلي",
                                  "الرجاء سجل تجاري {}", "الرجاء السجل {}", "السجل التجاري، سجله {}", "السِّجل التجاري سجله عندك {}", "س.ت سجله {}", "CR سجله {}", "الرقم الضريبي وسجله {}", "سجل عندك السجل {}",
                                  "سجل عندك الرقم التجاري {}", "سجل عندك التجاري {}", "سجله عندك {} رقم  تجاري", "رقم الهاتف، سجله {}", "رقم سجل عندك {}", "سجلهم {}"])
def test_a_word_that_may_be_the_register_still_refuses(chat, text):
    srv, calls = chat
    for number in (VAT, VAT.translate(EASTERN)):
        s = asked(srv, NUMBER)
        reply = say(srv, text.format(number), locale="ar")
        assert not {CR, NUMBER} & set(s.answers) and not s.pending and number not in reply, (text, reply)
    assert sends_no_number(calls)


HIDDEN = ("\u200b", "\u200c", "\u200d", "\u00ad", "\u2060", "\u200b\u200c", "\u200f")


@pytest.mark.parametrize("name", ["phone{}number", "IBAN{}number", "card{}number", "my{}phone number", "credit{}card number", "order{}number is", "CR{}number"])
def test_a_character_that_nobody_sees_joins_no_two_words(chat, name):
    srv, calls = chat
    for sign in HIDDEN:
        s = asked(srv, NUMBER)
        reply = say(srv, f"{name.format(sign)} {VAT}")
        assert not {CR, NUMBER} & set(s.answers) and not s.pending and VAT not in reply, (name, sign, reply)
        for text in (f"VAT{sign} number: {VAT}", f"رقمنا الضر{sign}يبي هو {VAT}", f"{sign}{VAT}{sign}", f"TRN {VAT[:4]}{sign}{VAT[4:]}"):
            s = asked(srv, NUMBER)
            say(srv, text)
            assert s.answers[NUMBER]["values"] == {"vat_number": VAT} and s.answers[NUMBER]["status"] == "proposed", text
    assert sends_no_number(calls)
