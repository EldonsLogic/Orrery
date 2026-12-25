"""WEB-062: whoever says the least and takes the usual settings gets a plan they can approve, in every country and every kind of business of the demo.
A company that is registered for VAT and has no number at hand gets one too: no number is made up, and the plan stays closed for going live.
The provider is a fake: no test calls one."""
from __future__ import annotations

import json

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


def heard(country: str, sector: str, vat: str):
    """An AI that reads exactly what the least story says."""
    words, registered = SAID[vat]
    facts = [("q_company_name", "Al Noor Trading", "Al Noor Trading"), ("q_country", country, COUNTRY[country]), ("q_sector", sector, KIND[sector]),
             *([("q_vat_registered", registered, words.strip(" ."))] if registered else [])]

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
    assert W[lang]["done"] in reply and W[lang]["number_missing_einvoicing"].format(reply=W[lang]["number_ask"]) in reply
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
    assert W["en"]["done"] in reply and W["en"]["number_ask"] not in reply
    plan = one.plan()["blueprint"]
    assert plan["company"]["vatNumber"] == VAT and plan["compliance"]["eInvoicing"]["mode"] == "zatca_phase2"
    assert one.approve().status == 200
    assert not [g for x in one.view()["sections"] if x["id"] == "gaps" for g in x["items"] if g["ref"] == "vat.number"]


@pytest.mark.parametrize("lang,asks", [("en", x) for x in ("VAT number", f"our VAT number is {VAT}", "I have the VAT number now", "here is our tax number", "why do you need my VAT number?")]
                         + [("ar", x) for x in ("الرقم الضريبي", "معي الرقم الضريبي الآن", "رقم التسجيل الضريبي")])
def test_the_words_the_reply_names_bring_the_question_back(judge, lang, asks):
    one = judge()
    one.say(NONE["en"])
    one.approve()
    reply = said(one, asks, lang)
    if VAT not in asks:
        assert CATALOG.get(NUMBER).text[lang] in reply and one.session().current == NUMBER
        reply = said(one, VAT, lang)
    assert VAT in reply and one.next() == ["confirm"]
    assert W[lang]["done"] in said(one, "yes" if lang == "en" else "نعم", lang) and one.plan()["blueprint"]["company"]["vatNumber"] == VAT
    assert one.next() == ["plan", "approval"]  # another plan, so it needs an approval of its own


def test_other_words_after_the_last_question_do_not_bring_it_back(judge):
    one = judge()
    one.say(NONE["en"])
    for text in ("thanks", "is the VAT report in the plan?", "how many branches do we have"):
        one.say(text)
        assert one.session().state == "complete", text


@pytest.mark.parametrize("country", ["ae", "eg"])
def test_a_registered_company_elsewhere_is_told_what_is_missing_and_stays_closed_too(judge, country):
    one = judge(country)
    assert W["en"]["number_missing"].format(reply=W["en"]["number_ask"]) in one.reply
    gaps = next(x for x in one.view()["sections"] if x["id"] == "gaps")
    assert gaps["blocksProduction"] and "vat.number" in [g["ref"] for g in gaps["items"]]
    assert CATALOG.get(NUMBER).text["en"] in one.say(W["en"]["number_ask"])


# ---- a plan that the check refuses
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
    code = one.call("GET", "/v1/demo/phone").json["code"]
    r = one.approve(code)
    assert r.status == 409 and r.json["error"]["code"] == "plan_not_ready" and r.json["error"]["question"] == NUMBER
    for lang in ("en", "ar"):
        assert r.json["error"]["message"][lang] == W[lang]["plan_missing"].format(answer=NAMES[lang][NUMBER], reply=W[lang]["number_ask"])
    assert one.view()["history"] == [] and one.next() == ["plan", "approval"]
    assert one.call("GET", "/v1/demo/phone").json["code"] == code  # not used up
    assert CATALOG.get(NUMBER).text["en"] in one.say(W["en"]["number_ask"])  # where the message leads


def test_a_refused_plan_can_still_be_sent_back(refused_plan):
    assert refused_plan.approve(decision="request_changes").status == 200


def test_any_other_refusal_of_the_check_says_that_nothing_was_approved(refused_plan, monkeypatch):
    monkeypatch.setattr(decide, "plan_errors", lambda plan: ["BP-REF-001"])
    r = refused_plan.approve()
    assert r.status == 409 and r.json["error"] == {"code": "plan_not_ready", "message": {lang: W[lang]["plan_refused"] for lang in ("en", "ar")}}


def test_a_gate_that_refuses_after_the_decision_was_written_is_not_called_saved(judge, monkeypatch):
    one = judge("ae")
    monkeypatch.setattr(decide.BuildStateMachine, "approve_owner", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    r = one.approve()
    assert r.status == 409 and r.json["error"] == {"code": "no_effect", "message": {lang: W[lang]["decision_no_effect"] for lang in ("en", "ar")}}
    assert one.next() != ["practice"] and one.call("GET", "/v1/discovery/draft").json.get("buildState") is None
