"""WEB-062: a sentence about the chat itself ("can you ask me questions and I answer") is no request for a person. The provider is a
stub that gives a fixed reply, so these tests hold what we ask of the AI and what we do with its reply. None proves what a real AI answers."""
from __future__ import annotations

import re
import threading

import pytest

from services.studio import apphost, demo_ai
from test_apphost import TOKEN, say
from test_apphost_free_text import STORY, Client, connect, session, wire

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


@pytest.mark.parametrize("locale,text", [*ABOUT_CHAT, ("en", "thank you"), ("ar", "شكرا")])
def test_later_in_the_chat_it_gets_how_the_chat_goes_on_and_the_question_again(host, client, locale, text):
    words = apphost.LABELS[locale]
    say(host, "hello", locale=locale)
    reply = say(host, text, locale=locale)
    assert reply.startswith(words["resume"]) and "1/35" in reply
    assert words["nothing"] not in reply and words["outside"] not in reply
    assert len(client.sent) == 1 and for_a_person(host) == [] and session(host).answers == {}


def test_a_list_that_waits_for_a_yes_stays_the_next_step(host, client):
    client.reply = {"facts": [wire("q_branches", "2", "2 branches")], "other_requests": []}
    say(host, STORY)
    client.reply = NOTHING
    reply = say(host, "How does this work?")
    assert apphost.LABELS["en"]["resume"] not in reply and "Is that right?" in reply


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
    assert reply.startswith(words["outside"]) and "1/35" in reply and words["resume"] not in reply
    assert for_a_person(host) == [real]
