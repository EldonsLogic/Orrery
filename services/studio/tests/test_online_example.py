"""WEB-062: the example story of the online demo, from the web's own texts, to the pages that a judge opens after it."""
from __future__ import annotations

import json

import pytest

import test_online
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
def test_the_company_of_the_example_is_registered_for_vat_everywhere(told):
    b = told
    plan = b.call("GET", "/v1/discovery/draft").json["blueprint"]
    assert plan["compliance"]["vat"]["registered"] is True and b.approve().status == 200
    figures = b.call("GET", "/v1/demo/figures").json
    assert figures["vatRegistered"] is True and "vat_summary" in [r["id"] for r in figures["reports"]["reports"]]
    tax = next(s for s in b.call("GET", "/v1/demo/accountant").json["sections"] if s["title"]["en"] == "Tax and VAT")
    assert tax["rows"][0] == {"label": {"en": "VAT registered", "ar": "مسجّل في ضريبة القيمة المضافة"}, "value": {"en": "Yes", "ar": "نعم"}}
