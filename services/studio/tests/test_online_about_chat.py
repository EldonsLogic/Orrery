"""WEB-062: a sentence about the chat itself, a greeting or thanks in the online demo, with the words that a visitor reads there: some of the
online service's texts stand in place of the local ones. The provider is a stub, so no test here proves what a real AI answers."""
from __future__ import annotations

import json

import pytest

from services.gateway.router import ProviderNotReached, ProviderResponse
from services.studio import online, pace
from services.studio.apphost import LABELS
from services.studio.demo_ai import MODEL
from services.studio.online_store import Limits
from test_online import Browser, make, static  # noqa: F401

WORDS = online.WORDS
CHAT = {"en": ["How does this work?", "can you ask me questions and I answer", "thank you", "okay"],
        "ar": ["كيف يعمل هذا؟", "هل يمكنك أن تسألني وأنا أجيب", "شكرا", "تمام"]}
FIRST, LAST, NAME = "q_company_name", "q_hijri_display", "Al Noor Trading"
UNKNOWN, YES = {"en": "I don't know", "ar": "لا أعرف"}, {"en": "yes", "ar": "نعم"}
REQUEST = {"en": "Can you send this invoice to my client?", "ar": "هل يمكنك إرسال هذه الفاتورة إلى عميلي؟"}


class Stub:
    """Finds the company's name and no other fact. `requests`: what it copies as a request for a person. `down`: the provider cannot be reached."""

    def __init__(self):
        self.requests, self.down = [], False

    def __call__(self, route, request, ctx):
        if self.down:
            raise ProviderNotReached("down")
        said = json.loads(request.payload["user"])["message"]
        facts = [{"question": FIRST, "value": NAME, "value_ar": "", "quote": NAME}] if NAME in said else []
        return ProviderResponse(output=json.dumps({"facts": facts, "other_requests": [x for x in self.requests if x in said]}), model_id=MODEL,
                                input_tokens=10, output_tokens=10)


class Visitor(Browser):
    def __init__(self, app, lang):
        super().__init__(app)
        self.lang = lang
        self.sign_in()

    def send(self, text, **env):
        return super().send(text, HTTP_ACCEPT_LANGUAGE=self.lang, **env)

    @property
    def space(self):
        return self.app.spaces.get(self.app.store.space_of(self.cookie.split("=")[1]))

    @property
    def session(self):
        return next(iter(self.space._sessions.values()))[0]

    def question(self, qid):
        return self.space.interviewer.catalog.get(qid).text[self.lang]

    def at(self, qid):
        """The chat with `qid` as the open question: of those before it, the ones that decide what is asked are answered."""
        self.say("hello")
        s, iv = self.session, self.space.interviewer
        values = {FIRST: {"name_en": "Al Noor", "name_ar": "النور"}, "q_country": {"country": "sa"}, "q_vat_registered": {"vat_registered": True}}
        for q in iv.catalog.questions[:iv.catalog.ids().index(qid)]:
            if q.id in values:
                s.answers[q.id] = {"values": values[q.id], "source": "owner", "status": "confirmed"}
            else:
                s.retries[q.id] = iv.max_retries + 1
        iv.advance(s)
        assert s.current == qid
        return self


@pytest.fixture()
def stub():
    return Stub()


@pytest.fixture()
def visit(make, stub):  # noqa: F811
    return lambda lang: Visitor(make(send=stub, limits=Limits(messages_per_day=1000)), lang)


def no_other_text(reply, lang):
    """None of the texts that the online service has in place of the local ones, and none that turns the message down."""
    return not any(x in reply for x in (*online.ONLINE_LABELS[lang].values(), *(WORDS[lang][k] for k in ("nothing", "needed", "retry", "outside", "skipped"))))


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("qid,way_on", [(FIRST, ""), ("q_country", ""), ("q_sector", "unknown_go_on"), ("q_cr_number", "number_go_on"),
                                        ("q_customer_terms", "unknown_go_on"), ("q_vat_number", "number_why"), (LAST, "unknown_go_on")])
def test_it_hears_how_the_chat_goes_and_the_open_question_again(visit, lang, qid, way_on):
    b, words = visit(lang).at(qid), WORDS[lang]
    before = json.dumps(b.session.answers)
    for text in CHAT[lang][:3 if qid == LAST else 4]:  # "okay" answers a question for a yes or a no
        parts = b.say(text).split("\n\n")
        assert parts[0] == words["how_it_goes"] and b.question(qid) in parts[1]
        ways = {k: words[k].format(reply=words["no_number_reply"]) for k in ("unknown_go_on", "number_go_on", "number_why")}
        assert [k for k, line in ways.items() if line in parts[2:]] == ([way_on] if way_on else [])
        assert no_other_text("\n\n".join(parts), lang)
        assert b.session.current == qid and qid not in b.session.retries and json.dumps(b.session.answers) == before
    assert not [f for f in b.session.flags if f["kind"] == "outside_request"]


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_every_question_is_reached_with_such_a_sentence_before_each_answer(visit, monkeypatch, lang):
    """Where the reply offers "I don't know", that goes on to the next question, also where there is no usual setting."""
    monkeypatch.setattr(pace, "SPACE_RATE", (1000, 2.0))  # this visitor writes faster than a person can
    b, words = visit(lang), WORDS[lang]
    b.say("hello")
    answers = {FIRST: [NAME, YES[lang]], "q_country": [{"en": "Saudi Arabia", "ar": "السعودية"}[lang]], "q_vat_registered": [YES[lang]],
               "q_cr_number": ["1010123456", YES[lang]], "q_vat_number": ["300012345600003", YES[lang]]}
    seen = []
    while (qid := b.session.current) is not None:
        assert qid not in seen
        seen.append(qid)
        for text in CHAT[lang][:4:2]:  # a question and thanks: the AI reads 100 messages of one interview at most
            reply = b.say(text)
            assert reply.startswith(words["how_it_goes"]) and b.question(qid) in reply and no_other_text(reply, lang)
        assert (words["unknown_go_on"] in reply) == (qid not in answers or qid == "q_vat_registered")
        for text in answers.get(qid, [UNKNOWN[lang]]):
            reply = b.say(text)
    assert seen == b.space.interviewer.catalog.ids() and len(seen) == 35
    assert words["done"] in reply and words["how_it_goes"] not in reply
    assert b.session.answers["q_cr_number"]["values"] == {"cr_number": "1010123456"}


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("qid", ["q_sector", LAST])
def test_only_a_message_from_a_page_that_is_behind_hears_that_it_was_not_taken(visit, lang, qid):
    b, words = visit(lang).at(qid), WORDS[lang]
    old = b.thread
    assert b.say(CHAT[lang][0]).startswith(words["how_it_goes"])
    b.thread = old  # another tab, which shows an older reply
    reply = b.say(CHAT[lang][0])
    assert reply.startswith(words["resume"]) and b.question(qid) in reply and words["how_it_goes"] not in reply
    assert words["resume"] == online.ONLINE_LABELS[lang]["resume"] != LABELS[lang]["resume"]


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_a_first_message_that_holds_no_name_does_not_hear_that_the_chat_went_on(visit, stub, lang):
    for stub.down, text in ((True, CHAT[lang][0]), (True, UNKNOWN[lang]), (False, UNKNOWN[lang])):
        b = visit(lang)
        reply = b.say(text)
        assert reply.startswith(WORDS[lang]["how_it_goes"]) and b.question(FIRST) in reply and no_other_text(reply, lang)


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("qid", [FIRST, "q_sector", "q_cr_number", LAST])
def test_a_request_that_the_ai_finds_is_still_noted_for_a_person(visit, stub, lang, qid):
    b = visit(lang).at(qid)
    stub.requests = [REQUEST[lang]]
    reply = b.say(REQUEST[lang])
    assert reply.startswith(WORDS[lang]["outside"]) and b.question(qid) in reply and WORDS[lang]["how_it_goes"] not in reply
    assert [f["detail"] for f in b.session.flags if f["kind"] == "outside_request"] == [REQUEST[lang]]


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_the_registration_number_is_taken_after_any_number_of_such_sentences(visit, lang):
    b = visit(lang).at("q_cr_number")
    for text in CHAT[lang]:
        b.say(text)
    b.say("1010123456")
    b.say(YES[lang])
    assert b.session.answers["q_cr_number"]["values"] == {"cr_number": "1010123456"} and b.session.current == "q_size_band"
