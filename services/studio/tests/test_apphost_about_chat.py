"""WEB-062: a sentence about the chat itself ("can you ask me questions and I answer") is no request for a person. The provider is a
stub that gives a fixed reply, so these tests hold what we ask of the AI and what we do with its reply. None proves what a real AI answers."""
from __future__ import annotations

import re
import threading

import pytest

from services.studio import apphost, demo_ai
from test_apphost import TOKEN, say
from test_apphost_free_text import STORY, Client, at, connect, session, wire

NOTHING = {"facts": [], "other_requests": []}
ABOUT_CHAT = [("en", "can you ask me questions and I answer"), ("en", "How does this work?"), ("en", "what do you need from me"),
              ("ar", "هل يمكنك أن تسألني وأنا أجيب"), ("ar", "كيف يعمل هذا؟"), ("ar", "هل أكتب بالعربية؟")]
MIXED = [("en", "Can you ask me questions? And send this invoice to my client", "send this invoice to my client"),
         ("ar", "ممكن تسألني أسئلة؟ واحجز لي رحلة إلى دبي", "واحجز لي رحلة إلى دبي")]


@pytest.fixture()
def client():
    return Client(NOTHING)


@pytest.fixture()
def host(client):
    srv = apphost.make_server(port=0, token=TOKEN, ai=connect(client))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def for_a_person(srv):
    return [f["detail"] for f in session(srv).flags if f["kind"] == "outside_request"]


def test_the_ai_is_told_that_the_chat_itself_is_no_other_request(host, client):
    say(host, ABOUT_CHAT[0][1])
    sent = " ".join(client.sent[0]["system"].split())
    rule = sent[sent.index("other_requests:"):]
    assert "about this chat itself is not such a request: leave it out" in rule
    for example in ("ask questions", "begin", "how this works", "what we need", "write in Arabic", "greeting", "thanks"):
        assert example in rule
    assert "filing a tax return or sending an invoice" in rule  # these are still copied
    assert "in the same message is still copied, without the words about the chat" in rule
    assert re.fullmatch(r"web-062-\d+", demo_ai.PROMPT_VERSION) and demo_ai.PROMPT_VERSION != "web-062-3"  # another text, another version


@pytest.mark.parametrize("locale,text", ABOUT_CHAT)
def test_as_the_first_message_it_gets_the_opening_text(host, client, locale, text):
    assert say(host, text, locale=locale) == apphost.LABELS[locale]["tell"]
    assert len(client.sent) == 1 and for_a_person(host) == [] and session(host).answers == {}


@pytest.mark.parametrize("asked,line,locale,text", [
    (asked, line, *said) for asked, line in [("q_company_name", ""), ("q_country", ""), ("q_cr_number", "number_go_on"), ("q_size_band", "unknown_go_on"),
                                             ("q_hijri_display", "unknown_go_on")]
    for said in [*ABOUT_CHAT, ("en", "thank you"), ("ar", "شكرا"), ("en", "okay"), ("ar", "تمام")]
    if asked != "q_hijri_display" or said[1] not in ("okay", "تمام")])  # there it is the answer
def test_later_in_the_chat_it_gets_how_the_chat_goes_on_and_the_question_again(host, client, locale, text, asked, line):
    """"I don't know" is offered only where it goes on to the next question."""
    words = apphost.LABELS[locale]
    s = at(host, asked)
    before = dict(s.answers)
    reply = say(host, text, locale=locale)
    assert reply.startswith(words["how_it_goes"])
    assert [k for k in ("number_go_on", "unknown_go_on") if words[k].format(reply=words["no_number_reply"]) in reply] == ([line] if line else [])
    assert host.deps.runtime.interviewer.catalog.get(asked).text[locale] in reply
    assert words["nothing"] not in reply and words["outside"] not in reply
    assert len(client.sent) == 1 and for_a_person(host) == [] and s.answers == before


@pytest.mark.parametrize("asked", ["q_cr_number", "q_vat_number"])
@pytest.mark.parametrize("locale,said", [("en", ["How does this work?", "thank you", "can you ask me questions", "okay"]),
                                         ("ar", ["كيف يعمل هذا؟", "شكرا", "هل يمكنك أن تسألني", "تمام"])])
def test_it_uses_up_no_try_at_a_registration_number_and_the_number_is_taken_after_it(host, asked, locale, said):
    s = at(host, asked, {"q_vat_registered": {"vat_registered": True}})
    for text in said:
        reply = say(host, text, locale=locale)
        assert s.current == asked and asked not in s.retries and apphost.LABELS[locale]["no_number_reply"] in reply
    say(host, "1010123456" if asked == "q_cr_number" else "300012345600003", locale=locale)
    assert s.answers[asked]["status"] in ("confirmed", "proposed")


@pytest.mark.parametrize("locale,chat,away", [("en", "How does this work?", "our accountant keeps it"), ("ar", "كيف يعمل هذا؟", "الرقم عند المحاسب")])
def test_an_answer_without_the_number_still_leaves_the_question_open_after_three_tries(host, locale, chat, away):
    s = at(host, "q_cr_number")
    for text in (away, chat, away, chat):
        say(host, text, locale=locale)
        assert s.current == "q_cr_number"
    assert apphost.LABELS[locale]["skipped"] in say(host, away, locale=locale) and s.current == "q_size_band"


@pytest.mark.parametrize("locale,text", [("en", "How does this work?"), ("ar", "كيف يعمل هذا؟")])
def test_the_reply_it_offers_there_goes_on_without_the_number(host, locale, text):
    s, words = at(host, "q_cr_number"), apphost.LABELS[locale]
    say(host, text, locale=locale)
    assert words["no_number"] in say(host, words["no_number_reply"], locale=locale) and s.current == "q_size_band"


@pytest.mark.parametrize("locale,text", [("en", "We have 3 big shops, ok?"), ("ar", "عندنا ٣ محلات كبيرة، تمام؟")])
def test_a_question_with_a_figure_that_was_not_read_is_told_so(host, locale, text):
    say(host, "hello", locale=locale)
    assert say(host, text, locale=locale).startswith(apphost.LABELS[locale]["nothing"])


def test_a_list_that_waits_for_a_yes_stays_the_next_step(host, client):
    client.reply = {"facts": [wire("q_branches", "2", "2 branches")], "other_requests": []}
    say(host, STORY)
    client.reply = NOTHING
    reply = say(host, "How does this work?")
    assert apphost.LABELS["en"]["how_it_goes"] not in reply and "Is that right?" in reply


def test_a_statement_with_no_fact_in_it_is_still_told_so(host):
    say(host, "hello")
    reply = say(host, "We sell tiles")
    assert reply.startswith(apphost.LABELS["en"]["nothing"]) and "1/35" in reply


@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("locale,text,real", MIXED)
def test_a_real_request_beside_it_is_noted_alone(host, client, locale, text, real, first):
    words = apphost.LABELS[locale]
    if not first:
        say(host, "hello", locale=locale)
    client.reply = {"facts": [], "other_requests": [real]}
    reply = say(host, text, locale=locale)
    assert reply.startswith(words["outside"]) and "1/35" in reply and words["how_it_goes"] not in reply
    assert for_a_person(host) == [real]
