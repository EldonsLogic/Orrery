"""WEB-062: the example story of the online demo, from the web's own texts, to the pages that a judge opens after it."""
from __future__ import annotations

import json
import re

import pytest

import test_online
from services.studio import online
from studio_testlib import REPO
from test_online import Browser, Provider, make, static  # noqa: F401  (fixtures)

FACTS = {  # question: the value, and the words of the story that say it, in both languages
    "q_company_name": ("Al Noor Trading", "Al Noor Trading", "النور للتجارة"),
    "q_country": ("ae", "in Dubai", "في دبي"),
    "q_sector": ("trading_distribution", "a wholesale company", "نبيع بالجملة"),
    "q_branches": ("2", "two branches", "لدينا فرعان"),
    "q_vat_registered": ("true", "We are registered for VAT", "نحن مسجلون في ضريبة القيمة المضافة"),
    "q_sales_order_threshold": ("75000", "Any sales order above 75,000 needs my approval", "أي طلب بيع فوق 75,000 يحتاج موافقتي"),
    "q_sales_approver": ("owner", "needs my approval, I'm the owner", "يحتاج موافقتي، فأنا المالك"),
    "q_reorder_levels": ("true", "We keep a minimum stock for each item", "لكل صنف لدينا حد أدنى للمخزون"),
    "q_customer_terms": ("45", "Customers pay within 45 days", "ويدفع العملاء خلال 45 يومًا"),
}
STORY = {lang: json.loads((REPO / f"web/app/messages/{lang}.json").read_text(encoding="utf-8"))["demo"]["chat"]["exampleText"] for lang in ("en", "ar")}


@pytest.fixture()
def told(make, monkeypatch, request):  # noqa: F811
    """A judge who sent the example, checked what was understood and took the usual settings for the rest."""
    lang = request.param
    monkeypatch.setattr(test_online, "FACTS", [(q, v if v != "Al Noor Trading" else w[lang == "ar"], w[lang == "ar"]) for q, (v, *w) in FACTS.items()])
    b = Browser(make(Provider())).sign_in()
    for message in (STORY[lang], *(("yes", "usual settings") if lang == "en" else ("نعم", "الإعدادات المعتادة"))):
        assert b.send(message, HTTP_ACCEPT_LANGUAGE=lang).status == 200
    return b


def test_both_languages_tell_the_same_facts():
    for q, (_, en, ar) in FACTS.items():
        assert en in STORY["en"] and ar in STORY["ar"], q
    assert "40 people" in STORY["en"] and "40 موظفًا" in STORY["ar"]


@pytest.mark.parametrize("told", ["en", "ar"], indirect=True)
def test_each_line_that_was_understood_quotes_its_own_sentence(told):
    """The judge checks one fact at a time, so a line shows the sentence of its fact and no other."""
    story, reply = [t["text"] for t in told.conversation()["turns"][:2]]
    sentences = [s.rstrip(".") for s in re.split(r"(?<=\.)\s+", story)]
    quotes = re.findall(r"[“«](.+?)[”»]", reply)
    assert len(sentences) == 5 and len(quotes) == len(FACTS)
    assert [q for q in quotes if sum(s in q or q.rstrip(".") in s for s in sentences) != 1] == []
    assert [reply.count(s) for s in sentences] == [1] * 5   # once in full; the other facts of a sentence quote their own words
    said = {words for _, *both in FACTS.values() for words in both}
    assert [q for q in quotes if q.rstrip(".") not in sentences and q.removeprefix("و") not in said] == []   # "and" is one letter in front of the word


@pytest.mark.parametrize("told", ["en", "ar"], indirect=True)
def test_the_company_of_the_example_is_registered_for_vat_everywhere(told):
    b = told
    plan = b.call("GET", "/v1/discovery/draft").json["blueprint"]
    assert plan["compliance"]["vat"]["registered"] is True and b.approve().status == 200
    figures = b.call("GET", "/v1/demo/figures").json
    assert figures["vatRegistered"] is True and "vat_summary" in [r["id"] for r in figures["reports"]["reports"]]
    tax = next(s for s in b.call("GET", "/v1/demo/accountant").json["sections"] if s["title"]["en"] == "Tax and VAT")
    assert tax["rows"][0] == {"label": {"en": "VAT registered", "ar": "مسجّل في ضريبة القيمة المضافة"}, "value": {"en": "Yes", "ar": "نعم"}}


@pytest.mark.parametrize("told", ["en", "ar"], indirect=True)
def test_the_example_shows_what_runs_low_until_the_order_to_the_supplier_is_approved(told):
    """Three pages say it with the same numbers: the Inventory page, Ask and, for the order that waits, Approvals."""
    b, lang = told, "en" if "Al Noor Trading" in told.conversation()["turns"][0]["text"] else "ar"
    assert b.approve().status == 200
    low = lambda: [r for t in b.call("GET", "/v1/demo/figures").json["departments"]["tables"].get("inventory", []) for r in t["rows"]]  # noqa: E731
    asked = lambda: b.call("POST", "/v1/demo/ask", {"question": "low_stock", "lang": lang}).json  # noqa: E731
    before, said = low(), asked()
    assert before and said["figure"] == {"count": len(before)} and [r["value"]["count"] for r in said["rows"]] == [r[1] for r in before] and said["page"] == {"id": "inventory"}
    page = b.call("GET", "/v1/demo/practice").json
    assert any(h["id"].startswith("PO-") for h in page["held"])
    assert b.call("POST", "/v1/demo/practice/release", {"ids": [h["id"] for h in page["held"]], "planDigest": page["planDigest"]}).status == 200
    after = asked()
    assert low() == [] and after["figure"] == {"count": 0} and after["rows"] == [] and after["text"] != said["text"]


@pytest.mark.parametrize("told", ["en"], indirect=True)
def test_with_the_owners_own_no_nothing_promises_a_tax_invoice_or_a_vat_report(told):
    b = told
    said = b.say("We are not registered for VAT") + b.say("yes")
    plan = b.call("GET", "/v1/discovery/draft").json["blueprint"]
    assert plan["compliance"]["vat"]["registered"] is False and "vat_summary" not in [r["id"] for r in plan["reports"]]
    read = [json.dumps(b.call("GET", "/v1/discovery/draft").json, ensure_ascii=False), b.call("GET", "/v1/discovery/review").raw.decode()]
    assert b.approve().status == 200
    read += [json.dumps(b.call("GET", f"/v1/demo/{part}").json, ensure_ascii=False) for part in ("practice", "records", "figures", "tools", "accountant", "reminders")]
    read += [json.dumps(b.call("POST", "/v1/demo/ask", {"question": q, "lang": "en"}).json) for q in ("vat_month", "sales_month", "receivables")]
    for text in (*read, said.replace("no VAT report", "")):  # the chat may say that there is none
        found = re.search(r"[^\"]*(?:tax invoice|VAT report|VAT summary|فاتورة ضريبية|الفاتورة الضريبية|تقرير الضريبة)[^\"]*", text, re.I)
        assert found is None, found[0][:300]


@pytest.mark.parametrize("after_a_restart", [False, True])
@pytest.mark.parametrize("told", ["en"], indirect=True)
def test_an_approved_plan_is_found_again_and_its_company_opens(told, after_a_restart):
    b = told
    assert b.call("GET", "/v1/demo/company").status == 409 and b.approve().status == 200
    if after_a_restart:
        b.app.spaces._open.clear()
    assert b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == "approved"
    assert b.call("GET", "/v1/discovery/draft").json["buildState"] == "owner_approved"
    assert b.call("GET", "/v1/demo/next").json["next"][0] == "practice"
    assert b.call("GET", "/v1/demo/practice").status == 200 and b.call("GET", "/v1/demo/company").json["company"]["en"] == "Al Noor Trading"


@pytest.mark.parametrize("after_a_restart", [False, True])
@pytest.mark.parametrize("decision,then", [("approve", "awaiting"), ("reject", "rejected")])
def test_a_yes_holds_for_the_gaps_that_were_shown_and_a_no_for_good(make, decision, then, after_a_restart):  # noqa: F811
    """Telling the kind of business changes what the page lists as not covered, also where the plan itself stays the same."""
    b = Browser(make(Provider())).sign_in()
    b.to_plan()
    before = b.call("GET", "/v1/discovery/draft").json
    assert b.approve(decision=decision).status == 200
    b.answers()["q_sector"] = {**b.answers()["q_branches"], "values": {"q_sector": "trading_distribution"}}
    if after_a_restart:
        next(iter(b.app.spaces._open.values()))._save()
        b.app.spaces._open.clear()
    now = b.call("GET", "/v1/discovery/draft").json
    assert online.content_digest(now["blueprint"]) == online.content_digest(before["blueprint"]) and now["notCovered"] != before["notCovered"]
    assert b.call("GET", "/v1/discovery/review").json["view"]["state"]["value"] == then
    assert b.call("GET", "/v1/demo/practice").status == 409
