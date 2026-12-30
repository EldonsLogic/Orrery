"""WEB-062: whoever says the least and takes the usual settings gets a plan they can approve, in every country and every kind of business of the demo.
A company that is registered for VAT and has no number at hand gets one too: no number is made up, and the plan stays closed for going live.
The provider is a fake: no test calls one."""
from __future__ import annotations

import json
import time

import pytest

from services.gateway.router import ProviderResponse
from services.studio import apphost, decide, online
from services.studio.demo_ai import MODEL
from services.studio.talk import NAMES
from test_online import Browser, make, static  # noqa: F401

CATALOG = apphost.load_catalog()
COUNTRY = {"sa": "Saudi Arabia", "ae": "the UAE", "eg": "Egypt", "qa": "Qatar"}
KIND = {v: names["en"] for v, names in CATALOG.get("q_sector").options}
SAID = {"says nothing of VAT": ("", None), "registered": (" We are registered for VAT.", "true"), "not registered": (" We are not registered for VAT.", "false")}
W = online.WORDS
USUAL, NONE = W["en"]["usual_reply"], {lang: W[lang]["no_number_reply"] for lang in ("en", "ar")}
NUMBER = "q_vat_number"
VAT = "300000000000003"
THREE = {"en": "three branches", "ar": "ثلاثة فروع"}


def heard(country: str, sector: str, vat: str):
    """An AI that reads exactly what the least story says."""
    words, registered = SAID[vat]
    facts = [("q_company_name", "Al Noor Trading", "Al Noor Trading"), ("q_country", country, COUNTRY[country]), ("q_sector", sector, KIND[sector]),
             *([("q_vat_registered", registered, words.strip(" ."))] if registered else []), *(("q_branches", "3", w) for w in THREE.values())]

    def send(route, request, ctx):
        said = json.loads(request.payload["user"])["message"]
        found = [{"question": q, "value": v, "value_ar": "", "quote": w} for q, v, w in facts if w in said]
        return ProviderResponse(output=json.dumps({"facts": found, "other_requests": []}), model_id=MODEL, input_tokens=2000, output_tokens=500)
    return send, f"We are Al Noor Trading in {COUNTRY[country]}. Our business: {KIND[sector]}.{words}"


class Judge(Browser):
    def session(self):
        space = self.app.spaces.get(self.app.store.space_of(self.cookie.split("=")[1]))
        return next(iter(space._sessions.values()))[0]

    def plan(self):
        draft = self.call("GET", "/v1/discovery/draft").json
        assert draft["status"] == "draft", self.session().current
        return draft

    def view(self):
        return self.call("GET", "/v1/discovery/review").json["view"]


@pytest.fixture()
def judge(make, monkeypatch):  # noqa: F811
    """`judge(country, sector, vat)` has told the least story, said yes to what was understood and taken the usual settings."""
    monkeypatch.setattr(online.App, "_ahead", lambda *_: None)  # the practice company has its own tests

    def tell(country="sa", sector="trading_distribution", vat="registered", usual=USUAL):
        send, story = heard(country, sector, vat)
        one = Judge(make(send)).sign_in()
        one.say(story)
        assert one.next() == ["confirm"]
        one.say("yes")
        one.reply = one.say(usual)
        return one
    return tell


# every kind of business with the answer that asks most of a plan, and every answer about VAT for one of them
TABLE = [(c, s, "registered") for c in COUNTRY for s in KIND] + [(c, "retail", v) for c in COUNTRY for v in SAID if v != "registered"]


@pytest.mark.parametrize("country,sector,vat", TABLE)
def test_the_least_said_ends_in_an_approved_plan(judge, country, sector, vat):
    one = judge(country, sector, vat)
    assert (one.session().current == NUMBER) is (country == "sa" and vat == "registered")
    if one.session().current:
        one.say(NONE["en"])
    plan = one.plan()["blueprint"]
    assert plan["company"]["country"] == country.upper() and "vatNumber" not in plan["company"]
    answer = one.approve()
    assert (answer.status, answer.json.get("ok")) == (200, True), answer.json
    assert one.view()["history"] and one.next()[0] != "approval"


# ---- the VAT number that Saudi e-invoicing needs
def said(one, text, lang="en"):
    r = one.send(text, HTTP_ACCEPT_LANGUAGE=lang)
    assert r.status == 200, r.raw
    return "".join(json.loads(x[6:]).get("delta", "") for x in r.raw.decode().splitlines() if x.startswith("data: "))


def test_the_usual_settings_do_not_skip_a_number_that_the_plan_needs(judge):
    one = judge()
    assert W["en"]["number_why"].format(reply=NONE["en"]) in one.reply and "What is your VAT registration number" in one.reply
    assert W["en"]["done"] not in one.reply and W["en"]["usual_offer"].format(reply=USUAL) not in one.reply
    assert one.call("GET", "/v1/discovery/draft").json == {"status": "incomplete"} and one.next() == ["no_number", "usual"]
    open_now = {q.id for q in CATALOG.questions} - set(one.session().answers)
    assert open_now == {"q_cr_number", "q_size_band", NUMBER}  # everything else has its usual setting


@pytest.mark.parametrize("lang,none", [("en", x) for x in (NONE["en"], "i dont have it at hand", "I don't have it right now", "I do not have it with me", "not at hand", "no", "I don't know", "later", USUAL)]
                         + [("ar", x) for x in (NONE["ar"], "ليس معي", "ليس لدي الآن", "ما عندي الآن", "مش معايا دلوقتي", "لا", "لا أعرف", "لاحقًا", "الإعدادات المعتادة")])
def test_without_a_number_the_plan_is_made_says_so_and_stays_closed_for_going_live(judge, lang, none):
    one = judge()
    reply = said(one, none, lang)
    assert W[lang]["done"] in reply and W[lang]["number_missing_einvoicing"] in reply
    draft, review = one.plan(), one.call("GET", "/v1/discovery/review").json
    plan = draft["blueprint"]
    assert "vatNumber" not in plan["company"] and plan["compliance"]["vat"]["registered"] is True
    assert plan["compliance"]["eInvoicing"] == {"mode": "none"} and "zatca" not in json.dumps(plan)
    for page in (draft, review):
        assert {"id": NUMBER, "status": "missing", "value": None} in page["origins"]
    gaps = next(x for x in review["view"]["sections"] if x["id"] == "gaps")
    assert gaps["blocksProduction"] and [g["status"] for g in gaps["items"] if g["ref"] == "vat.number"] == ["not_analysed"]


@pytest.mark.parametrize("late", [False, True], ids=["when it is asked", "after the plan was made"])
def test_with_the_number_e_invoicing_is_on(judge, late):
    one = judge()
    if late:
        one.say(NONE["en"])
    assert VAT in one.say(VAT) and one.next() == ["confirm"]
    reply = one.say("yes")
    assert W["en"]["done"] in reply and W["en"]["number_missing_einvoicing"] not in reply
    plan = one.plan()["blueprint"]
    assert plan["company"]["vatNumber"] == VAT and plan["compliance"]["eInvoicing"]["mode"] == "zatca_phase2"
    assert one.approve().status == 200
    assert not [g for x in one.view()["sections"] if x["id"] == "gaps" for g in x["items"] if g["ref"] == "vat.number"]


PRACTICE = ["practice", "try", "plan"]


@pytest.fixture()
def approved(judge):
    """This judge approved the plan without a number."""
    one = judge()
    one.say(NONE["en"])
    assert one.approve().status == 200 and one.next() == PRACTICE
    return one


@pytest.mark.parametrize("lang,text", [("en", x) for x in ("why do you need my VAT number?", "VAT number", "I have the VAT number now", "what is a TRN?", "is the VAT report in the plan?", "thanks")]
                         + [("ar", x) for x in ("لماذا تحتاج إلى الرقم الضريبي؟", "الرقم الضريبي", "معي الرقم الضريبي الآن", "شكرًا")])
def test_words_about_the_number_leave_the_approved_plan_and_its_practice_company(approved, lang, text):
    plan = approved.plan()
    reply = said(approved, text, lang)
    assert W[lang]["number_missing_einvoicing"] in reply and CATALOG.get(NUMBER).text[lang] not in reply
    assert approved.session().state == "complete" and approved.next() == PRACTICE and approved.plan() == plan


@pytest.mark.parametrize("lang,text", [("en", VAT), ("en", f"our VAT number is {VAT}"), ("en", "3000 0000 0000 003"), ("ar", f"الرقم الضريبي {VAT}")])
@pytest.mark.parametrize("answer", ["yes", "no"])
def test_the_number_given_later_makes_another_plan_only_with_a_yes(approved, lang, text, answer):
    plan = approved.plan()
    assert VAT in said(approved, text, lang) and approved.next() == ["confirm"]
    reply = said(approved, answer if lang == "en" else {"yes": "نعم", "no": "لا"}[answer], lang)
    assert approved.session().state == "complete"
    if answer == "yes":
        assert W[lang]["done"] in reply and approved.plan()["blueprint"]["company"]["vatNumber"] == VAT and approved.next() == ["plan", "approval"]
    else:
        assert approved.plan() == plan and approved.next() == PRACTICE


@pytest.fixture()
def at_branches(judge):
    """This judge has no number at hand and is asked for the branches."""
    one = judge()
    one.say(NONE["en"])
    s = one.session()
    s.answers.pop("q_branches"), s.retries.pop("q_branches", None)
    s.current, s.state = "q_branches", "asking"
    return one


def test_before_the_plan_is_made_words_about_the_number_bring_its_question_back(at_branches):
    assert CATALOG.get(NUMBER).text["en"] in at_branches.say("I have the VAT number now") and at_branches.session().current == NUMBER


# ---- a message that names the number and says something else too
BESIDE = {"en": f"tax number later, we have {THREE['en']}", "ar": f"الرقم الضريبي لاحقًا، عندنا {THREE['ar']}"}
YES, NO = {"en": "yes", "ar": "نعم"}, {"en": "no", "ar": "لا"}


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("known", ["confirmed", "default"])
def test_what_else_the_message_says_is_read_and_changes_an_approved_plan_only_with_a_yes(approved, lang, known):
    plan, answer = approved.plan(), approved.session().answers["q_branches"]
    answer["status"] = known
    reply = said(approved, BESIDE[lang], lang)
    assert THREE[lang] in reply and approved.next() == ["confirm"] and approved.session().answers.get(NUMBER) is None
    said(approved, NO[lang], lang)
    if known == "default":  # a usual setting is no answer of the owner: after the no its question is asked
        assert approved.session().current == "q_branches"
        approved.say("I don't know")
    assert approved.plan()["blueprint"] == plan["blueprint"] and approved.next() == PRACTICE
    said(approved, BESIDE[lang], lang)
    assert W[lang]["done"] in said(approved, YES[lang], lang) and approved.next() == ["plan", "approval"]
    assert approved.session().answers["q_branches"]["values"] == {"branches": 3} and approved.plan()["blueprint"] != plan["blueprint"]


@pytest.mark.parametrize("lang,text", [("en", "tax number later, we love the sea"), ("ar", "الرقم الضريبي لاحقًا، ونحن نحب البحر")])
def test_where_nothing_else_is_understood_the_chat_says_so(approved, lang, text):
    plan, reply = approved.plan(), said(approved, text, lang)
    assert W[lang]["nothing"] in reply and W[lang]["number_missing_einvoicing"] in reply
    assert approved.plan() == plan and approved.next() == PRACTICE


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_when_the_ai_cannot_read_it_the_chat_says_so(approved, monkeypatch, lang):
    plan = approved.plan()
    monkeypatch.setattr(apphost.Interviewer, "call_port", lambda *_: None)
    assert W[lang]["ai_down"] in said(approved, BESIDE[lang], lang)
    assert approved.plan() == plan and approved.next() == PRACTICE


@pytest.mark.parametrize("lang,text", [("en", x) for x in ("why do you need my VAT number?", "VAT number", "I have the VAT number now", "I'll send the tax number later", "where do I write the TRN?")]
                         + [("ar", x) for x in ("لماذا تحتاج إلى الرقم الضريبي؟", "الرقم الضريبي", "معي الرقم الضريبي الآن", "سأرسل الرقم الضريبي لاحقًا", "أين أكتب الرقم الضريبي؟")])
def test_a_message_about_the_number_alone_does_not_go_to_the_ai(approved, monkeypatch, lang, text):
    monkeypatch.setattr(apphost.Interviewer, "call_port", lambda *_: pytest.fail("it went to the AI"))
    reply = said(approved, text, lang)
    assert W[lang]["number_missing_einvoicing"] in reply and W[lang]["ai_down"] not in reply


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_before_the_plan_is_made_the_rest_is_read_too_and_the_number_is_asked_for_after_it(at_branches, lang):
    assert THREE[lang] in said(at_branches, BESIDE[lang], lang) and at_branches.next() == ["confirm"]
    assert CATALOG.get(NUMBER).text[lang] in said(at_branches, YES[lang], lang)
    assert at_branches.session().answers["q_branches"]["values"] == {"branches": 3} and at_branches.session().current == NUMBER


# ---- a number that the plan cannot hold yet
def unfit(lang, country="sa"):
    """What the chat says to a VAT number of another length than the country's (ADR-0170)."""
    return W[lang]["number_unfit"].format(digits=9 if country == "eg" else 15)


UNFIT = {lang: unfit(lang) for lang in ("en", "ar")}
OTHER_LENGTH = {"nine": [("en", "123456789"), ("en", "123-456-789"), ("en", "our VAT number is 123456789"), ("ar", "١٢٣٤٥٦٧٨٩"), ("ar", "رقمنا الضريبي 123456789")],
                "fifteen": [("en", VAT), ("en", f"our VAT number is {VAT}"), ("ar", f"رقمنا الضريبي {VAT}")], "seventeen": [("en", "30000000000000034")]}


@pytest.mark.parametrize("country,lang,text", [(c, *t) for c, lengths in (("sa", ("nine", "seventeen")), ("ae", ("nine", "seventeen")), ("eg", ("fifteen", "seventeen")))
                                               for n in lengths for t in OTHER_LENGTH[n]])
def test_a_number_of_another_length_is_not_called_saved_and_the_plan_goes_on_without_it(judge, country, lang, text):
    one = judge(country)
    s = one.session()
    s.retries.pop(NUMBER, None)
    s.current, s.state = NUMBER, "asking"
    reply = said(one, text, lang)
    assert unfit(lang, country) in reply and W[lang]["saved"] not in reply and one.next() != ["confirm"]
    assert (W[lang]["number_why"] if country == "sa" else W[lang]["number_go_on"]).format(reply=NONE[lang]) in reply
    assert NUMBER not in one.session().answers and one.session().current == NUMBER
    assert W[lang]["done"] in said(one, NONE[lang], lang) and one.approve().status == 200


@pytest.mark.parametrize("lang,text", [("en", "our VAT number is 123456789"), ("ar", "رقمنا الضريبي 123456789")])
def test_in_egypt_nine_digits_in_a_sentence_are_asked_for_on_their_own_and_then_read(judge, lang, text):
    one = judge("eg")
    s = one.session()
    s.retries.pop(NUMBER, None)
    s.current, s.state = NUMBER, "asking"
    reply = said(one, text, lang)
    assert W[lang]["hidden_number"] in reply and unfit(lang, "eg") not in reply and NUMBER not in one.session().answers
    assert "123456789" in said(one, "123456789", lang) and one.next() == ["confirm"]
    said(one, YES[lang], lang)
    assert one.plan()["blueprint"]["company"]["vatNumber"] == "123456789" and one.approve().status == 200


def asked_for(one, qid):
    s = one.session()
    s.retries.pop(qid, None)
    s.current, s.state = qid, "asking"
    return s


@pytest.mark.parametrize("country,qid,text,number", [
    ("eg", NUMBER, "TRN 123456789", "123456789"), ("eg", NUMBER, "vat-123-456-789", "123456789"), ("eg", NUMBER, "TIN ١٢٣٤٥٦٧٨٩", "123456789"),
    ("ae", "q_cr_number", "CR 1010123456", "1010123456"), ("ae", "q_cr_number", "CRN 1010-123-456", "1010123456"),
    *(("eg", NUMBER, x, "123456789") for x in ("Trn 123456789", "trn 123456789", "Vat 123456789", "TRN: 123456789", "trn:123456789", "T.R.N. 123456789",
                                               "V.A.T: 123-456-789", "tax 123 456 789.", "Tin: ١٢٣٤٥٦٧٨٩")),
    *((c, "q_cr_number", x, "1010123456") for c in COUNTRY for x in ("Cr 1010123456", "CR: 1010123456", "C.R. 1010123456", "c.r.n: 1010 123456")),
    ("eg", "q_cr_number", "CR 2050 123456", "2050123456")])
def test_a_number_with_only_its_own_name_in_front_is_read_as_one_on_its_own(judge, country, qid, text, number):
    s = asked_for(one := judge(country), qid)
    assert number in one.say(text) and one.next() == ["confirm"]
    one.say(YES["en"])
    assert list(s.answers[qid]["values"].values()) == [number]


@pytest.mark.parametrize("qid,text", [(NUMBER, "CRN 123456789"), (NUMBER, "TRN 12345678"), ("q_cr_number", "TRN 1010123456"), (NUMBER, "trn: 12345678"),
                                      (NUMBER, "Tel: 123456789"), (NUMBER, "cr: 123456789"), ("q_cr_number", "vat: 1010123456"),
                                      # two numbers behind the name, such as a year and a file number, are not one VAT number
                                      *((NUMBER, x) for x in ("TRN 2026 12345", "trn: 2026 12345", "VAT-2024-12345", "Vat 2024/12345", "TRN 12 3456789", "TRN 1234 56789", "tax ٢٠٢٦ ١٢٣٤٥")),
                                      ("q_cr_number", "CR 2026 123456"), ("q_cr_number", "CR 12 34567890")])
def test_the_name_of_another_number_or_another_length_is_not_taken(judge, qid, text):
    s = asked_for(one := judge("eg"), qid)
    assert W["en"]["saved"] not in one.say(text) and qid not in s.answers and one.next() != ["confirm"]


@pytest.mark.parametrize("country,text", [("sa", "123456789"), ("sa", "our VAT number is 123456789"), ("eg", VAT), ("eg", f"our VAT number is {VAT}")])
def test_such_a_number_leaves_an_approved_plan_as_it_is(judge, country, text):
    one = judge(country)
    if one.session().current:
        one.say(NONE["en"])
    assert one.approve().status == 200
    reply = one.say(text)
    assert unfit("en", country) in reply and W["en"]["number_go_on"].format(reply=NONE["en"]) not in reply and W["en"]["saved"] not in reply
    assert one.next() == PRACTICE


@pytest.mark.parametrize("lang,text", [("en", f"VAT number 123456789, we have {THREE['en']}"), ("ar", f"رقمنا الضريبي 123456789 وعندنا {THREE['ar']}")])
def test_what_stands_beside_such_a_number_is_read(approved, monkeypatch, lang, text):
    sent, call = [], apphost.Interviewer.call_port
    monkeypatch.setattr(apphost.Interviewer, "call_port", lambda self, s, port, request: sent.append(request["untrusted_text"]) or call(self, s, port, request))
    plan, reply = approved.plan(), said(approved, text, lang)
    assert len(sent) == 1 and "123456789" not in sent[0] and THREE[lang] in sent[0]
    assert UNFIT[lang] in reply and THREE[lang] in reply and approved.next() == ["confirm"]
    assert W[lang]["hidden_number"] not in reply  # the first line said what became of the number
    assert W[lang]["done"] in said(approved, YES[lang], lang) and NUMBER not in approved.session().answers
    assert approved.session().answers["q_branches"]["values"] == {"branches": 3} and approved.plan()["blueprint"] != plan["blueprint"]


@pytest.mark.parametrize("lang,text", [("en", "VAT number 123456789, we love the sea"), ("ar", "رقمنا الضريبي 123456789 ونحن نحب البحر")])
def test_where_nothing_is_understood_beside_such_a_number_the_chat_says_so(approved, monkeypatch, lang, text):
    reply = said(approved, text, lang)
    assert UNFIT[lang] in reply and W[lang]["nothing"] in reply and approved.next() == PRACTICE
    monkeypatch.setattr(apphost.Interviewer, "call_port", lambda *_: None)
    reply = said(approved, text, lang)
    assert UNFIT[lang] in reply and W[lang]["ai_down"] in reply and approved.next() == PRACTICE


def test_a_commercial_registration_number_of_another_length_is_not_called_saved_either(judge):
    one = judge("eg")
    s = one.session()
    s.retries.pop("q_cr_number", None)
    s.current, s.state = "q_cr_number", "asking"
    for number in ("123456", "1234-CD-56"):
        reply = one.say(number)
        assert W["en"]["number_unfit"].format(digits=10) in reply and "Saved" not in reply and one.next() != ["confirm"]
        assert W["en"]["number_go_on"].format(reply=NONE["en"]) in reply
    assert W["en"]["done"] in one.say(NONE["en"]) and one.approve().status == 200
    s.retries.pop("q_cr_number", None)
    s.current, s.state = "q_cr_number", "asking"
    assert "1010123456" in one.say("1010123456") and one.next() == ["confirm"]


@pytest.mark.parametrize("country", ["ae", "eg"])
def test_a_registered_company_elsewhere_is_told_what_is_missing_and_stays_closed_too(judge, country):
    one = judge(country)
    assert W["en"]["number_missing"] in one.reply
    gaps = next(x for x in one.view()["sections"] if x["id"] == "gaps")
    assert gaps["blocksProduction"] and "vat.number" in [g["ref"] for g in gaps["items"]]


# ---- a plan that the check refuses
def stopped(one):
    """This judge's test phone shows one code from now on: its clock stands still, so the half minute never ends in the middle of a test."""
    space, now = one.app.spaces.get(one.app.store.space_of(one.cookie.split("=")[1])), int(time.time())
    space.identity = online.TestPhone(space.tenant, online.SUBJECT, clock=lambda: now)


@pytest.fixture()
def refused_plan(judge, monkeypatch):
    """The plan as it was made before: e-invoicing on and no number."""
    monkeypatch.setitem(apphost.instantiate.__globals__["COUNTRIES"]["sa"], "number_first", False)
    one = judge()
    if one.session().current:
        one.say(NONE["en"])
    assert decide.plan_errors(one.plan()["blueprint"]) == ["BP-EINV-002"]
    return one


def test_a_plan_the_check_refuses_is_not_approved_and_the_judge_hears_which_answer_is_missing(refused_plan):
    one = refused_plan
    stopped(one)
    code = one.call("GET", "/v1/demo/phone").json["code"]
    r = one.approve(code)
    assert r.status == 409 and r.json["error"]["code"] == "plan_not_ready" and r.json["error"]["question"] == NUMBER
    for lang in ("en", "ar"):
        assert r.json["error"]["message"][lang] == W[lang]["plan_missing"].format(answer=NAMES[lang][NUMBER])
    assert one.view()["history"] == [] and one.next() == ["plan", "approval"]
    assert one.call("GET", "/v1/demo/phone").json["code"] == code  # not used up
    assert VAT in one.say(VAT) and one.next() == ["confirm"] and W["en"]["done"] in one.say("yes")  # where the message leads
    assert one.approve().status == 200


def test_a_refused_plan_can_still_be_sent_back(refused_plan):
    assert refused_plan.approve(decision="request_changes").status == 200


@pytest.mark.parametrize("typed", ["784/1990/1234567/1", "my ID is ٧٨٤.١٩٩٠.١٢٣٤٥٦٧.١"])  # made up, written in ways that the mask of the store does not know
def test_an_emirates_id_is_in_nothing_that_is_kept(judge, typed):
    one = judge("ae")
    assert W["en"]["number_personal"] in one.say(typed)
    kept = json.dumps([one.conversation(), vars(one.session())], default=str, ensure_ascii=False)
    assert one.conversation()["turns"][-2]["text"] in ("…", "my ID is …") and "١٢٣٤٥٦٧" not in kept and "1234567" not in kept


def test_any_other_refusal_of_the_check_says_that_nothing_was_approved(refused_plan, monkeypatch):
    monkeypatch.setattr(decide, "plan_errors", lambda plan: ["BP-REF-001"])
    r = refused_plan.approve()
    assert r.status == 409 and r.json["error"] == {"code": "plan_not_ready", "message": {lang: W[lang]["plan_refused"] for lang in ("en", "ar")}}


def test_a_gate_that_refuses_after_the_decision_was_written_is_not_called_saved(judge, monkeypatch):
    one = judge("ae")
    monkeypatch.setattr(decide.BuildStateMachine, "approve_owner", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    r = one.approve()
    words = json.loads((apphost.P.REPO / "services/discovery/owner_approval/labels.json").read_text(encoding="utf-8"))
    assert r.status == 409 and r.json["error"] == {"code": "no_effect", "message": {lang: W[lang]["decision_no_effect"] for lang in ("en", "ar")}}
    assert all(W[lang]["decision_no_effect"] == words[lang]["oa.error.OA-015"] for lang in ("en", "ar"))  # one sentence, whoever says it
    assert one.next() != ["practice"] and one.call("GET", "/v1/discovery/draft").json.get("buildState") is None


# ---- a decision holds for the content it was given on
def test_a_rejection_stays_with_the_plan_it_was_given_on_and_new_content_asks_for_a_new_decision(judge, make, monkeypatch):  # noqa: F811
    """Newer code can make another plan of the same answers, as when mada left the plans outside Saudi Arabia. The rule of the approval flow: a
    rejection closes that content for good, and other content is another plan with a decision of its own."""
    here = apphost.instantiate.__globals__["COUNTRIES"]["sa"]
    ours = here["own_choices"]
    monkeypatch.setitem(here, "own_choices", ())   # the code before
    one = judge("ae")
    old = one.plan()["blueprint"]
    assert "mada" in json.dumps(old) and one.approve(decision="reject").status == 200
    assert one.view()["state"]["value"] == "rejected"

    def restarted(choices):
        monkeypatch.setitem(here, "own_choices", choices)
        one.app = make(heard("ae", "trading_distribution", "registered")[0])
        return one.view()
    new = restarted(ours)
    assert "mada" not in json.dumps(one.plan()["blueprint"]) and (new["state"]["value"], new["canDecide"]) == ("awaiting", True)
    assert one.approve().status == 200 and one.view()["state"]["value"] == "approved"
    record = one.app.spaces.get(one.app.store.space_of(one.cookie.split("=")[1])).sent_back
    assert len(record["rejected"]) == 1   # still on record beside the new approval
    back = restarted(())
    assert one.plan()["blueprint"] == old and (back["state"]["value"], back["canDecide"]) == ("rejected", False)
    assert one.approve().json == {"error": {"code": "OA-007"}}
