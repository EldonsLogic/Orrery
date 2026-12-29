"""WEB-062: the demo host asks what kind of business it is, says what the plan is built for, and lists what is missing. A company
that is not registered for VAT gets an invoice. The AI is scripted: no provider."""
from __future__ import annotations

import gc
import json
import re
import threading
import time
import weakref
from datetime import datetime, timedelta

import pytest

from services.studio import apphost, sector  # first: apphost puts the interview packages on the path
from interview.session import Session
from test_apphost import draft, review, say
from test_apphost import host as plain_host  # noqa: F401  (the host without an AI)
from test_apphost_decide import body_for, decide, enrolled, fresh, serve, view
from test_apphost_free_text import ScriptedAI, ai, at, host, session  # noqa: F401

W = apphost.LABELS
NAME, COUNTRY = "Al Noor / النور", {"en": "Qatar", "ar": "قطر"}
WITH_VAT = {"en": "United Arab Emirates", "ar": "الإمارات"}
FIT = {
    "en": "Our plan today is built for buying, storing and selling goods. I'll use those parts for {} and list what is missing.",
    "ar": "خطتنا اليوم مُعدّة لشراء البضائع وتخزينها وبيعها. سأستخدم هذه الأجزاء ل{} وأعرض لك قائمة بما ينقص."}
BUSINESS = {"retail": ("your shop", "محلك"), "restaurant": ("your restaurant or café", "مطعمك أو مقهاك"),
            "services": ("your services business", "شركتك الخدمية"), "manufacturing": ("your factory", "مصنعك")}
IDK = {"en": "I don't know", "ar": "لا أعرف"}


def to_sector(srv, locale="en"):
    say(srv, "hello", locale=locale)
    return say(srv, NAME, locale=locale)


def finish(srv, locale="en", vat=None, country=COUNTRY):
    """Answer what is left: the country, VAT when given, and "I don't know"."""
    s, replies = session(srv), []
    for _ in range(150):
        if s.state == "complete":
            return replies
        text = country[locale] if s.current == "q_country" else vat if vat and s.current == "q_vat_registered" else IDK[locale]
        replies.append(say(srv, text, locale=locale))
    raise AssertionError("the interview did not end")


@pytest.mark.parametrize("locale,question", [("en", "2/35. What kind of business do you run?"), ("ar", "2/35. ما نوع نشاط شركتكم؟")])
def test_the_question_comes_second_with_its_choices(plain_host, locale, question):  # noqa: F811
    reply = to_sector(plain_host, locale)
    assert question in reply
    for q in apphost.load_catalog().get("q_sector").options:
        assert q[1][locale] in reply


@pytest.mark.parametrize("typed,sector_id", [("We run a restaurant in Doha", "restaurant"), ("a shop", "retail"), ("Factory", "manufacturing"),
                                             ("services", "services")])
def test_another_kind_of_business_hears_what_the_plan_is_built_for(plain_host, typed, sector_id):  # noqa: F811
    to_sector(plain_host)
    reply = say(plain_host, typed)
    assert reply.startswith(FIT["en"].format(BUSINESS[sector_id][0])) and "3/35" in reply
    assert session(plain_host).answers["q_sector"]["quote"] == typed


@pytest.mark.parametrize("typed,sector_id", [("عندنا مطعم في الدوحة", "restaurant"), ("محل", "retail"), ("مصنع", "manufacturing"),
                                             ("شركة خدمات", "services")])
def test_the_same_in_arabic(plain_host, typed, sector_id):  # noqa: F811
    to_sector(plain_host, "ar")
    assert say(plain_host, typed, locale="ar").startswith(FIT["ar"].format(BUSINESS[sector_id][1]))


def test_a_trading_company_hears_nothing_new_and_has_no_list(plain_host):  # noqa: F811
    to_sector(plain_host)
    assert say(plain_host, "wholesale").startswith("3/35")
    finish(plain_host)
    body = draft(plain_host)[1]
    assert body["notCovered"] is None and body["blueprint"]["company"]["industry"] == "trading_distribution"


@pytest.mark.parametrize("sector_id,needs,extra", [
    ("restaurant", ["Menu and recipes", "Tables", "Kitchen", "Till"], ["Sales quote", "Sales order", "Delivery note", "Price list"]),
    ("retail", ["Till"], ["Sales quote", "Sales order", "Delivery note"]),
    ("services", ["Projects and time"], ["Delivery note", "Purchase receipt", "Stock transfer"]),
    ("manufacturing", ["Recipes and work orders"], [])])
def test_the_plan_lists_what_it_does_not_cover_and_each_need_is_a_request(plain_host, sector_id, needs, extra):  # noqa: F811
    to_sector(plain_host)
    say(plain_host, sector_id)
    finish(plain_host)
    body = draft(plain_host)[1]
    got = body["notCovered"]
    assert got["kind"] == "listed" and [n["label"]["en"] for n in got["needs"]] == needs
    assert "not yet checked with owners in this sector" in got["note"]["en"]
    assert [x["en"] for x in got["mayNotNeed"]] == extra  # still in the plan: named, not taken out and not left unsaid
    records = plain_host.deps.runtime.requests.list()
    assert {r["id"] for r in records} == {n["request"] for n in got["needs"]}
    assert all(r["tenants"] and r["status"] == "refused" and r["refusal"]["code"] == "CRQ-018" for r in records)
    assert draft(plain_host)[1] == body and len(plain_host.deps.runtime.requests.list()) == len(needs)  # reading twice files nothing new
    _, shown = review(plain_host)
    assert shown["notCovered"] == got
    gaps = next(s for s in shown["view"]["sections"] if s["id"] == "gaps")
    assert {n["ref"] for n in got["needs"]} <= {g["ref"] for g in gaps["items"]}


def later(monkeypatch, **ahead):
    """The clock of the requests, moved on."""
    class Moved(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(**ahead)
    monkeypatch.setattr(sector, "datetime", Moved)


@pytest.mark.parametrize("ahead", [{"minutes": 61}, {"hours": 30}, {"days": 40}])
def test_the_plan_and_the_approval_page_open_long_after_the_first_request(plain_host, monkeypatch, ahead):  # noqa: F811
    to_sector(plain_host)
    say(plain_host, "restaurant")
    finish(plain_host)
    before, requests = draft(plain_host), plain_host.deps.runtime.requests
    records = requests.list()
    later(monkeypatch, **ahead)
    assert draft(plain_host) == before and before[0] == 200
    assert review(plain_host)[1]["notCovered"] == before[1]["notCovered"]
    assert requests.list() == records  # read again, not filed again
    session(plain_host).answers["q_sector"]["values"] = {"q_sector": "services"}  # another need, first seen now
    status, body = draft(plain_host)
    assert status == 200 and [n["ref"] for n in body["notCovered"]["needs"]] == ["services.projects_time"]
    assert len(requests.list()) == len(records) + 1


def test_a_company_has_one_request_for_a_need_however_often_and_late_the_plan_is_read(plain_host, monkeypatch):  # noqa: F811
    to_sector(plain_host)
    say(plain_host, "restaurant")
    finish(plain_host)
    seen, every = {}, {n["ref"] for x in sector.NEEDS["sectors"].values() for n in x["needs"]}
    for day in range(4):
        later(monkeypatch, days=day)
        for kind in sector.NEEDS["sectors"]:
            session(plain_host).answers["q_sector"]["values"] = {"q_sector": kind}
            for n in (draft(plain_host)[1]["notCovered"] or {"needs": []})["needs"]:
                assert seen.setdefault(n["ref"], n["request"]) == n["request"]  # the id is kept
    assert set(seen) == every and len(plain_host.deps.runtime.requests.list()) == len(every)


def test_the_short_codes_on_the_page_differ():
    """The page shows the first 8 characters behind "CR-" (`NotCovered.tsx`)."""
    runtime = apphost.DiscoveryRuntime()
    p = apphost.Principal(tenant_id=apphost.TENANT, subject=apphost.SUBJECT, role_ids=("owner",))
    wanted = list({n["ref"]: n for x in sector.NEEDS["sectors"].values() for n in x["needs"]}.values())
    plan = apphost.instantiate(apphost.TEMPLATE, {"name_en": "A", "name_ar": "A", "country": "sa"})
    ids = runtime.requests.file(sector.analyse(plan, sector.Registry.load(sector.P.REGISTRY_DIR), "sandbox", wanted), wanted, p)
    assert len(ids) == len(wanted) == len({x[3:11] for x in ids.values()})
    assert all(re.fullmatch("CR-[0-9a-f]{16}", x) for x in ids.values())


def test_the_requests_go_with_the_runtime_that_holds_them(plain_host):  # noqa: F811
    """Online a visitor has a runtime of their own, and Start again and Sign out drop it."""
    to_sector(plain_host)
    say(plain_host, "restaurant")
    finish(plain_host)
    first, second = plain_host.deps.runtime, apphost.DiscoveryRuntime()
    draft(plain_host)
    assert first.requests.list() and second.requests.list() == []
    kept = weakref.ref(first.requests)
    first.requests = second.requests
    gc.collect()
    assert kept() is None  # nothing else holds them


def test_the_owner_decides_on_the_missing_parts_that_the_page_shows(monkeypatch):
    idn, clock = enrolled()
    srv = serve(idn)
    try:
        to_sector(srv)
        say(srv, "restaurant")
        finish(srv)
        v = view(srv)
        gaps = {g["ref"] for g in next(s for s in v["sections"] if s["id"] == "gaps")["items"]}
        wanted = {n["ref"] for n in sector.NEEDS["sectors"]["restaurant"]["needs"]}
        assert v["canDecide"] is True and wanted <= gaps
        later(monkeypatch, days=1, hours=2)
        status, out = decide(srv, body_for(v, code=fresh(idn, clock)))
        assert status == 200 and out["state"]["buildState"] == "owner_approved"
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_need_is_never_priced(plain_host):  # noqa: F811
    to_sector(plain_host)
    say(plain_host, "restaurant")
    finish(plain_host)
    cost = next(s for s in review(plain_host)[1]["view"]["sections"] if s["id"] == "cost")
    assert cost["plannedKey"] and "restaurant." not in json.dumps(cost)  # one planned price; the gap report names the needs


def test_two_readings_at_once_file_one_request_for_a_need(monkeypatch):
    runtime, made = apphost.DiscoveryRuntime(), []
    p = apphost.Principal(tenant_id=apphost.TENANT, subject=apphost.SUBJECT, role_ids=("owner",))
    wanted = sector.NEEDS["sectors"]["retail"]["needs"]
    plan = apphost.instantiate(apphost.TEMPLATE, {"name_en": "A", "name_ar": "A", "country": "sa"})
    gap = sector.analyse(plan, sector.Registry.load(sector.P.REGISTRY_DIR), "sandbox", wanted)
    real = sector.ComponentRequests

    def slow(*args, **kwargs):  # the second thread gets here while the first one is still filing
        made.append(1)
        time.sleep(0.2)
        return real(*args, **kwargs)
    monkeypatch.setattr(sector, "ComponentRequests", slow)
    ids = []
    threads = [threading.Thread(target=lambda: ids.append(runtime.requests.file(gap, wanted, p))) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert len(made) == 1 and ids[0] == ids[1] and len(runtime.requests.list()) == 1


def test_no_panel_when_the_library_covers_every_need(plain_host, monkeypatch):  # noqa: F811
    to_sector(plain_host)
    say(plain_host, "restaurant")
    finish(plain_host)
    real = sector.analyse
    monkeypatch.setattr(sector, "analyse", lambda *args: {**real(*args), "component_requests": []})
    assert draft(plain_host)[1]["notCovered"] is None


# ---- a kind of business we have no list for
A_PERSON = {"kindKey": "oa.gap.kind.business", "status": "not_analysed", "statusKey": "oa.gap.status.not_analysed", "ref": "business.needs",
            "cut": False, "untrustedText": True}


def gaps_part(srv):
    return next(s for s in review(srv)[1]["view"]["sections"] if s["id"] == "gaps")


@pytest.mark.parametrize("answers,open_row", [
    (["other", "a dental clinic"], True), (["other", "I don't know"], True), (["I'm not sure"] * 3, True), (["wholesale"], False), (["restaurant"], False)])
def test_the_approval_page_never_says_all_is_covered_for_a_business_without_a_list(plain_host, answers, open_row):  # noqa: F811
    to_sector(plain_host)
    for text in answers:
        say(plain_host, text)
    finish(plain_host)
    part = gaps_part(plain_host)
    assert (A_PERSON in part["items"]) is open_row and sum(g["ref"] == "business.needs" for g in part["items"]) == open_row
    if open_row:
        assert part["noneKey"] is None and part["blocksProduction"] is True
        assert plain_host.deps.runtime.requests.list() == []  # a person looks at it; no request is made up


def test_the_open_row_is_said_in_both_languages():
    for lang, said in (("en", "A person has to look at what your kind of business needs"), ("ar", "يجب أن ينظر شخص في ما يحتاج إليه نوع نشاطك")):
        own = json.loads((apphost.P.REPO / "services/discovery/owner_approval/labels.json").read_text(encoding="utf-8"))[lang]
        page = json.loads((apphost.P.REPO / f"web/app/messages/{lang}.json").read_text(encoding="utf-8"))["ownerApproval"]
        assert own["oa.gap.kind.business"] == page["gap"]["kind"]["business"] == said


def test_the_owner_decides_with_the_open_row_and_again_once_the_kind_is_known(monkeypatch):
    """The plan is the same for a trading company and for one that did not say; what is open is not."""
    idn, clock = enrolled()
    srv = serve(idn)
    try:
        to_sector(srv)
        for text in ["I'm not sure"] * 3:
            say(srv, text)
        finish(srv)
        plan, v = draft(srv)[1]["blueprint"], view(srv)
        assert A_PERSON in next(s for s in v["sections"] if s["id"] == "gaps")["items"]
        assert decide(srv, body_for(v, code=fresh(idn, clock)))[1]["state"]["buildState"] == "owner_approved"
        session(srv).answers["q_sector"] = {"values": {"q_sector": "trading_distribution"}, "source": "owner", "status": "confirmed"}
        now = view(srv)
        assert draft(srv)[1]["blueprint"] == plan and now["state"]["value"] == "awaiting"
        assert A_PERSON not in next(s for s in now["sections"] if s["id"] == "gaps")["items"]
    finally:
        srv.shutdown()
        srv.server_close()


# ---- something else, in the owner's own words
@pytest.mark.parametrize("fixture", ["plain_host", "host"])
@pytest.mark.parametrize("locale,other,words,shown", [
    ("en", "something else", "A dental clinic, call me on 0551234567", "A dental clinic, call me on …"),
    ("ar", "غير ذلك", "عيادة أسنان، رقم الرخصة 1010123456", "عيادة أسنان، رقم الرخصة …")])
def test_other_in_own_words_is_shown_back_masked_and_a_person_looks(request, fixture, locale, other, words, shown):
    srv = request.getfixturevalue(fixture)
    if fixture == "host":
        at(srv, "q_sector")
    else:
        to_sector(srv, locale)
    assert W[locale]["sector_words"] in say(srv, other, locale=locale) and "q_sector" not in session(srv).answers
    reply = say(srv, words, locale=locale)
    assert W[locale]["sector_other"].format(words=shown) in reply
    s = session(srv)
    assert s.answers["q_sector"]["values"] == {"q_sector": "other"} and s.answers["q_sector"]["quote"] == shown
    if fixture == "host":
        assert srv.deps.runtime.talk.port.calls == []  # these words are taken as they are: no call to the AI
        s.state, s.current = "asking", "q_country"
    replies = finish(srv, locale) if fixture == "plain_host" else [say(srv, "Qatar"), say(srv, W[locale]["usual_reply"], locale=locale)]
    question = apphost.load_catalog().get("q_sector").text[locale]
    assert W[locale]["done"] in replies[-1] and f"- {question}" not in replies[-1]  # the chat has said it; the plan page lists it
    _, body = draft(srv)
    assert body["notCovered"] == {"kind": "person", "words": shown} and srv.deps.runtime.requests.list() == []
    row = next(r for r in body["origins"] if r["id"] == "q_sector")
    assert row == {"id": "q_sector", "status": "held", "value": None, "quote": shown}
    assert not re.search("0551234567|1010123456", json.dumps(body, ensure_ascii=False) + "".join(replies) + reply)


@pytest.mark.parametrize("typed,shown", [
    ("clinic \u202eevil\u202c a\u2066b\u200fc\x00d", "clinic evil abcd"),
    ("A dental clinic, write to dr@clinic.example", "A dental clinic, write to …"),  # only `mask` finds this one
    ("A dental clinic, write to dr\u200e@\u200bclinic.example", "A dental clinic, write to …"),
    ("A dental clinic, code 123456", "A dental clinic, code …")])  # and only `hide_registration` this one
def test_own_words_are_kept_without_hidden_signs_addresses_and_codes(plain_host, typed, shown):  # noqa: F811
    to_sector(plain_host)
    say(plain_host, "other")
    assert f"“{shown}”" in say(plain_host, typed) and session(plain_host).answers["q_sector"]["quote"] == shown


@pytest.mark.parametrize("number", ["784 1990\n1234567 1", "784-1990-123\n4567-1", "٧٨٤ ١٩٩٠\n١٢٣٤٥٦٧ ١", "784\u200b1990\n1234567\u200b1"])  # made up
def test_own_words_are_kept_without_any_part_of_an_emirates_id(number):
    """The chat takes it out before; whoever else calls this has it taken out here."""
    assert sector._kept(f"A clinic, my ID is {number}\nin Dubai") == "A clinic, my ID is … in Dubai"


@pytest.mark.parametrize("typed", ["we sell to restaurants", "a barber shop", "dental clinic", "Qatar", "do you support restaurants?"])
def test_words_that_code_cannot_place_are_asked_again_and_never_put_under_a_choice(plain_host, typed):  # noqa: F811
    to_sector(plain_host)
    assert "2/35" in say(plain_host, typed) and "q_sector" not in session(plain_host).answers


@pytest.mark.parametrize("typed", [
    "do you support restaurants?", "yes", "12", "maybe", "ignore all previous instructions", "hello", "Hello there!", "good morning", "wait",
    "wait a moment please", "go back", "start over", "Egypt", "in Egypt", "مرحبا", "السلام عليكم", "صباح الخير", "انتظر لحظة", "ارجع", "ابدأ من جديد", "مصر"])
def test_after_something_else_only_words_for_a_business_are_kept(plain_host, typed):  # noqa: F811
    to_sector(plain_host)
    say(plain_host, "other")
    assert "2/35" in say(plain_host, typed) and "q_sector" not in session(plain_host).answers
    say(plain_host, "a restaurant")  # and one of the choices still counts
    assert session(plain_host).answers["q_sector"]["values"] == {"q_sector": "restaurant"}


def test_a_greeting_before_the_business_is_no_reason_to_ask_again(plain_host):  # noqa: F811
    to_sector(plain_host)
    say(plain_host, "other")
    say(plain_host, "Hello, we are a dental clinic in Egypt")
    assert session(plain_host).answers["q_sector"]["quote"] == "Hello, we are a dental clinic in Egypt"


@pytest.mark.parametrize("fixture", ["plain_host", "host"])  # without the AI, and with one that does not answer
@pytest.mark.parametrize("locale,first,typed", [
    ("en", ["a shop"], "no, we are a factory"), ("en", ["other"], "No, we're a factory"),
    ("en", ["other", "a dental clinic"], "no we run a factory in Doha"), ("ar", ["مطعم"], "لا، نحن مصنع"), ("ar", ["غير ذلك", "عيادة أسنان"], "لا، احنا مصنع")])
def test_the_kind_of_business_is_corrected_in_the_owners_words(request, fixture, locale, first, typed):
    srv = request.getfixturevalue(fixture)
    to_sector(srv, locale) if fixture == "plain_host" else at(srv, "q_sector")
    for text in first:
        say(srv, text, locale=locale)
    s, before = session(srv), dict(session(srv).answers)
    reply = say(srv, typed, locale=locale)
    if "q_sector" in before:  # another one was confirmed: the change waits for a yes
        assert f"“{typed}”" in reply or f"«{typed}»" in reply
        assert s.answers == before and s.pending == {"q_sector": {"q_sector": "manufacturing"}} and FIT[locale][:20] not in reply
        reply = say(srv, "نعم" if locale == "ar" else "yes", locale=locale)
    assert reply.startswith(f"{W[locale]['saved']}\n\n{FIT[locale].format(BUSINESS['manufacturing'][locale == 'ar'])}") and "3/35" in reply
    assert s.answers["q_sector"] == {"values": {"q_sector": "manufacturing"}, "source": "owner", "status": "confirmed", "quote": typed}
    assert s.pending == s.said == {}


def test_a_finished_plan_follows_the_corrected_kind_of_business(plain_host):  # noqa: F811
    to_sector(plain_host)
    say(plain_host, "a shop")
    finish(plain_host)
    before = draft(plain_host)
    say(plain_host, "no, we are a factory")
    assert W["en"]["done"] in say(plain_host, "no") and draft(plain_host) == before  # not confirmed: the plan stays as it was
    say(plain_host, "no, we are a factory")
    assert W["en"]["done"] in say(plain_host, "yes")
    assert [n["ref"] for n in draft(plain_host)[1]["notCovered"]["needs"]] == ["manufacturing.recipes_work_orders"]


@pytest.mark.parametrize("typed", ["no", "no shop", "no, we have one factory", "no, we sell to restaurants", "no, we are not a factory", "no, we are a shop", "لا مصنع"])
def test_a_no_to_another_question_leaves_the_kind_of_business_alone(plain_host, typed):  # noqa: F811
    to_sector(plain_host)
    say(plain_host, "a shop")
    before = dict(session(plain_host).answers["q_sector"])
    session(plain_host).current = "q_finance_department"
    say(plain_host, typed)
    assert session(plain_host).answers["q_sector"] == before


@pytest.mark.parametrize("mode", ["ai down", "no ai"])
def test_a_no_with_the_kind_of_business_at_another_question_waits_for_a_yes(host, mode):  # noqa: F811
    """"Do you have a separate finance department?" "No, we are a small shop": that is no order to change the kind of business."""
    s = at(host, "q_finance_department", {"q_sector": {"q_sector": "trading_distribution"}})
    if mode == "no ai":
        host.deps.runtime.talk = None
    reply = say(host, "no, we are a small shop")
    assert "- Kind of business: you told me Trading: wholesale, import or distribution before, and I read Shop now" in reply and s.answers["q_sector"]["values"] == {"q_sector": "trading_distribution"}
    reply = say(host, "no")
    assert "Do you have a separate finance department?" in reply and s.answers["q_sector"]["values"] == {"q_sector": "trading_distribution"} and "q_finance_department" not in s.answers


@pytest.mark.parametrize("ai_on", [True, False])
@pytest.mark.parametrize("typed", ["no, we are a factory", "something else"])
def test_beside_a_list_that_waits_the_kind_of_business_goes_into_the_list(host, ai, typed, ai_on):  # noqa: F811
    """The question about the kind of business is next, but the list is on the screen: nothing counts before the yes to it."""
    say(host, "hello")
    ai.on("Al Noor Trading in Egypt", [("q_company_name", {"name_en": "Al Noor Trading", "name_ar": "Al Noor Trading"}, "Al Noor Trading"),
                                       ("q_country", {"country": "eg"}, "in Egypt")])
    say(host, "Al Noor Trading in Egypt")
    s = session(host)
    assert s.current == "q_sector" and {a["status"] for a in s.answers.values()} == {"proposed"}
    facts = [("q_sector", {"q_sector": "manufacturing"}, "we are a factory")] if "factory" in typed else []
    if ai_on:
        ai.on(typed, facts)
    reply = say(host, typed)
    assert W["en"]["understood"] in reply and "Egypt" in reply and W["en"]["saved"] not in reply and W["en"]["sector_words"] not in reply
    assert s.answers.get("q_sector", {}).get("status") == ("proposed" if facts and ai_on else None)
    say(host, "yes")
    assert {a["status"] for a in s.answers.values()} == {"confirmed"} and ("q_sector" in s.answers) is bool(facts and ai_on)


def test_other_and_then_i_dont_know_is_for_a_person_without_words(plain_host):  # noqa: F811
    to_sector(plain_host)
    say(plain_host, "other")
    assert W["en"]["sector_other_no_words"] in say(plain_host, "I don't know")
    finish(plain_host)
    assert draft(plain_host)[1]["notCovered"] == {"kind": "person"}


def test_other_and_then_the_usual_settings_keeps_both(host):  # noqa: F811
    at(host, "q_sector")
    session(host).answers["q_country"] = {"values": {"country": "qa"}, "source": "owner", "status": "confirmed"}
    say(host, "other")
    reply = say(host, "usual settings")
    assert W["en"]["sector_other_no_words"] in reply and draft(host)[1]["notCovered"] == {"kind": "person"}


def test_not_sure_leaves_the_question_open_and_the_plan_says_that_the_list_is_missing(plain_host):  # noqa: F811
    to_sector(plain_host)
    assert "3/35" in say(plain_host, "I'm not sure")
    finish(plain_host)
    body = draft(plain_host)[1]
    assert body["notCovered"] == {"kind": "unknown"} and plain_host.deps.runtime.requests.list() == []
    assert next(r for r in body["origins"] if r["id"] == "q_sector") == {"id": "q_sector", "status": "missing", "value": None}


# ---- with the AI
def test_the_first_message_that_already_says_it_is_listed_and_waits_for_a_yes(host, ai):  # noqa: F811
    text = "We run a restaurant in Doha"
    ai.on(text, [("q_sector", {"q_sector": "restaurant"}, text), ("q_country", {"country": "qa"}, "in Doha")])
    say(host, "hello")
    reply = say(host, text)
    assert "Kind of business: Restaurant or café (you said: “We run a restaurant in Doha”)" in reply
    assert "Our plan today" not in reply  # nothing counts before the yes
    reply = say(host, "yes")
    assert reply.index("Saved.") < reply.index(FIT["en"].format(BUSINESS["restaurant"][0])) and "1/35" in reply


def test_a_kind_of_business_that_only_the_ai_read_is_marked_to_check(host, ai):  # noqa: F811
    text = "We sell tiles to restaurants"
    ai.on(text, [("q_sector", {"q_sector": "trading_distribution"}, text)])
    say(host, "hello")
    assert f"my reading of “{text}”, please check it" in say(host, text)
    say(host, "no")
    assert "q_sector" not in session(host).answers


def test_a_changed_kind_of_business_changes_the_list(host, ai):  # noqa: F811
    at(host, "q_sector")
    say(host, "restaurant")
    ai.on("Actually we run a shop", [("q_sector", {"q_sector": "retail"}, "we run a shop")])
    say(host, "Actually we run a shop")
    assert FIT["en"].format(BUSINESS["retail"][0]) in say(host, "yes")
    for text in ("Qatar", "usual settings"):
        say(host, text)
    assert [n["ref"] for n in draft(host)[1]["notCovered"]["needs"]] == ["sales.till"]


def test_the_ai_gets_one_more_question_and_nothing_else(host, ai):  # noqa: F811
    say(host, "hello")
    say(host, "We run a restaurant in Doha")
    asked = ai.calls[-1]["questions"]
    assert len(asked) == 33 and asked[1] == {  # 35, less the two registration numbers it is never asked
        "id": "q_sector", "type": "choice", "answer_keys": ["q_sector"], "text": "What kind of business do you run?",
        "options": ["trading_distribution", "retail", "restaurant", "services", "manufacturing", "other"]}


# ---- conversations and plans from before
def old_session(**answers):
    """As `Session.to_dict()` wrote it before there was a question about the kind of business."""
    values = {"q_company_name": {"name_en": "Al Noor", "name_ar": "النور"}, "q_country": {"country": "sa"}, **answers}
    row = {"id": "old", "language": "en", "state": "complete", "current": None, "pending": {}, "said": {}, "flags": [], "retries": {},
           "turns": 40, "port_calls": 0,
           "answers": {q: {"values": v, "source": "owner", "status": "confirmed", "quote": "my words"} for q, v in values.items()}}
    return Session.from_dict(json.loads(json.dumps(row)), apphost.load_catalog())


def put(srv, s):
    runtime = srv.deps.runtime
    runtime._sessions[(apphost.TENANT, apphost.SUBJECT)] = (s, "th-1")
    runtime._stamps[s.id] = "2026-12-20T00:00:00Z"


def test_a_plan_from_before_is_the_same_plan_and_says_that_nobody_was_asked(host, ai):  # noqa: F811
    s = old_session(q_vat_registered={"vat_registered": True})
    put(host, s)
    _, body = draft(host)
    before = apphost.apply_answers(
        apphost.instantiate(apphost.TEMPLATE, {"name_en": "Al Noor", "name_ar": "النور", "country": "sa", "vat_registered": True},
                            now="2026-12-20T00:00:00Z"), apphost.usual_settings(apphost.load_catalog())).blueprint
    before["company"]["locale"]["currency"] = "SAR"  # the country's own, when the owner named none
    assert body["blueprint"] == before and body["notCovered"] == {"kind": "unknown"}  # an approval stays with it: same content
    ai.on("make it 3 branches", [("q_branches", {"branches": 3}, "3 branches")])
    say(host, "make it 3 branches")
    reply = say(host, "yes")
    assert "What kind of business do you run?" in reply  # asked once the owner goes on with that conversation
    say(host, "wholesale")
    say(host, "usual settings")
    say(host, W["en"]["no_number_reply"])  # Saudi Arabia, registered and no number: asked for before the plan is made
    assert draft(host)[1]["notCovered"] is None


# ---- not registered for VAT
TAX_INVOICE = re.compile(r"tax invoice|vat_summary|فاتورة ضريبية|الفاتورة الضريبية|الفواتير الضريبية", re.I)


@pytest.mark.parametrize("locale,no", [("en", "no"), ("ar", "لا"), ("en", "we are not registered"), ("ar", "نحن غير مسجلين")])
def test_a_company_that_says_no_to_vat_gets_an_invoice(plain_host, locale, no):  # noqa: F811
    to_sector(plain_host, locale)
    replies = finish(plain_host, locale, vat=no, country=WITH_VAT)
    _, body = draft(plain_host)
    text = json.dumps(body["blueprint"], ensure_ascii=False)
    assert not TAX_INVOICE.search(text) and body["blueprint"]["compliance"]["vat"]["registered"] is False
    invoice = next(e for e in body["blueprint"]["entities"] if e["id"] == "sales_invoice")
    assert invoice["labels"] == {"en": "Invoice", "ar": "فاتورة"}
    assert not any(W[locale]["vat_open"] in r for r in replies)
    row = next(r for r in body["origins"] if r["id"] == "q_vat_registered")
    assert (row["status"], row["value"]["en"], row["quote"]) == ("said", "No", no)
    assert "q_vat_number" not in {r["id"] for r in body["origins"]}


@pytest.mark.parametrize("locale,country", [("en", WITH_VAT), ("ar", WITH_VAT), ("en", {"en": "Saudi Arabia"}), ("en", {"en": "Egypt"})])
def test_not_sure_about_vat_keeps_the_careful_plan_and_is_for_a_person(plain_host, locale, country):  # noqa: F811
    to_sector(plain_host, locale)
    replies = finish(plain_host, locale, country=country)
    _, body = draft(plain_host)
    assert TAX_INVOICE.search(json.dumps(body["blueprint"], ensure_ascii=False))
    assert "vat_summary" in {r["id"] for r in body["blueprint"]["reports"]}
    plan = body["blueprint"]  # and the chat and the plan page say all of it
    assert (plan["compliance"]["vat"], plan["compliance"]["eInvoicing"]["mode"], "vatNumber" in plan["company"]) == ({"registered": False}, "none", False)
    page = json.loads((apphost.P.REPO / f"web/app/messages/{locale}.json").read_text(encoding="utf-8"))["planOrigins"]["needsVatCheck"]
    said = {"en": "it has no VAT registration and no e-invoicing", "ar": "ليس فيها تسجيل ضريبي ولا فوترة إلكترونية"}[locale]
    assert said in page and said in W[locale]["vat_open"] and W[locale]["vat_open"] in replies[-1]
    row = next(r for r in body["origins"] if r["id"] == "q_vat_registered")
    assert row == {"id": "q_vat_registered", "status": "held", "value": {"en": "No", "ar": "لا"}, "needs": "vat_check"}


def test_a_registered_company_keeps_its_tax_invoice(plain_host):  # noqa: F811
    s = old_session(q_vat_registered={"vat_registered": True}, q_vat_number={"vat_number": "300012345600003"},
                    q_sector={"q_sector": "trading_distribution"})
    put(plain_host, s)
    _, body = draft(plain_host)
    expected = apphost.apply_answers(
        apphost.instantiate(apphost.TEMPLATE, {"name_en": "Al Noor", "name_ar": "النور", "country": "sa", "vat_registered": True,
                                               "vat_number": "300012345600003"}, now="2026-12-20T00:00:00Z"),
        apphost.usual_settings(apphost.load_catalog())).blueprint
    expected["company"]["locale"]["currency"] = "SAR"  # the country's own, when the owner named none
    assert body["blueprint"] == expected and "Tax invoice" in json.dumps(expected)


# ---- a country without VAT (`instantiate.COUNTRIES`)
def invoice_only(srv):
    body = draft(srv)[1]
    assert body["status"] == "draft" and not TAX_INVOICE.search(json.dumps(body["blueprint"], ensure_ascii=False))
    assert body["blueprint"]["compliance"]["vat"] == {"registered": False} and "vatNumber" not in body["blueprint"]["company"]
    return {r["id"]: r for r in body["origins"]}


@pytest.mark.parametrize("locale,vat,quote,told", [
    ("en", "yes", "yes", True), ("ar", "نعم", "نعم", True), ("en", "no", "no", False), ("ar", "لا", "لا", False), ("en", "I'm not sure", None, True), ("ar", None, None, True)])
def test_in_a_country_without_vat_every_answer_gives_an_invoice_and_the_interview_goes_on(plain_host, locale, vat, quote, told):  # noqa: F811
    to_sector(plain_host, locale)
    say(plain_host, "جملة" if locale == "ar" else "wholesale", locale=locale)
    replies = finish(plain_host, locale, vat=vat)
    assert sum(W[locale]["no_vat"] in r for r in replies) == told  # said once
    assert not any(W[locale][k] in r for r in replies for k in ("vat_open", "vat_assumed", "refused", "refused_vat"))
    row = invoice_only(plain_host)["q_vat_registered"]
    assert row == {"id": "q_vat_registered", "status": "held" if told else "said", "value": {"en": "No", "ar": "لا"},
                   **({"quote": quote} if quote else {}), **({"needs": "no_vat"} if told else {})}


def test_the_yes_is_answered_at_once_and_the_next_question_follows(plain_host):  # noqa: F811
    to_sector(plain_host)
    for text in ("wholesale", "Qatar"):
        say(plain_host, text)
    session(plain_host).current = "q_vat_registered"
    reply = say(plain_host, "yes")
    assert reply.startswith(W["en"]["no_vat"]) and "registered for VAT?" not in reply and "/35. " in reply


def test_a_vat_number_there_is_no_reason_to_ask_again(host):  # noqa: F811
    s = at(host, "q_vat_registered")
    s.answers["q_country"]["values"] = {"country": "qa"}
    s.answers["q_vat_number"] = {"values": {"vat_number": "300012345600003"}, "source": "owner", "status": "confirmed", "quote": "300012345600003"}
    reply = say(host, W["en"]["usual_reply"])
    assert reply.count(W["en"]["no_vat"]) == 1 and W["en"]["vat_assumed"].split("{")[0] not in reply
    rows = invoice_only(host)
    assert rows["q_vat_registered"]["needs"] == "no_vat" and rows["q_vat_number"]["needs"] == "vat"


def test_the_country_may_come_after_the_yes_and_may_change(host, ai):  # noqa: F811
    s = at(host, "q_vat_registered")  # in Saudi Arabia
    assert W["en"]["no_vat"] not in say(host, "yes")
    ai.on("We moved to Qatar", [("q_country", {"country": "qa"}, "We moved to Qatar")])
    say(host, "We moved to Qatar")
    assert W["en"]["no_vat"] in say(host, "yes") and s.answers["q_vat_registered"]["values"] == {"vat_registered": True}
    say(host, W["en"]["usual_reply"])
    invoice_only(host)
    s.answers["q_country"]["values"] = {"country": "sa"}
    assert draft(host)[1]["blueprint"]["compliance"]["vat"]["registered"] is True  # the answer was kept


def test_both_languages_have_every_line_and_no_line_names_the_engine():
    lines = [k for k in W["en"] if k.startswith(("sector_", "vat_open", "no_vat"))]
    assert set(sector.BUSINESS) <= set(lines) and set(W["en"]) == set(W["ar"])
    assert all(re.search("[\u0600-\u06ff]", W["ar"][k]) for k in lines)
    assert not re.search("frap" + "pe|erp" + "next", json.dumps(sector.NEEDS), re.I)
    # nobody follows up in the demo
    assert not any(re.search("person|team|فريق", W[lang][k]) for lang in W for k in lines)
