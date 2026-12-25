"""WEB-062: "Try your plan" on the demo host, the planned price behind an approval, and a limit with a fraction."""
from __future__ import annotations

import json
import re

import pytest

from services.studio import apphost, review as studio_review
from services.studio.decide import Approvals
from services.studio.demo_identity import DemoIdentity
from quote import verify_quote
from test_apphost import TOKEN, call, draft, finish, say
from test_apphost_decide import body_for, decide, enrolled, fresh, serve, view

BOOK = json.loads((apphost.P.STUDIO_DIR / "planned_price.json").read_text(encoding="utf-8"))
BEFORE_VAT = {"en": "before VAT", "ar": "قبل الضريبة"}  # Eldon's answer of 24 December 2026
MARKETS = {"Saudi Arabia": "SAR", "UAE": "AED", "Egypt": "EGP", "Qatar": "QAR"}


@pytest.fixture()
def host():
    idn, clock = enrolled()
    srv = serve(idn)
    yield srv, idn, clock
    srv.shutdown()
    srv.server_close()


def approve(host):
    srv, idn, clock = host
    return decide(srv, body_for(view(srv), code=fresh(idn, clock)))[0]


def tried(srv, body, **headers):
    status, _, raw = call(srv, "POST", "/v1/discovery/try", body if isinstance(body, str) else json.dumps(body), token=headers.pop("token", TOKEN),
                          headers={"Content-Type": "application/json", **headers})
    return status, json.loads(raw)


def session(srv):
    return next(iter(srv.deps.runtime._sessions.values()))[0]


def finish_with(srv, country, qid, answer):
    """The interview with one own answer; the reply to it."""
    for text in ("hello", "Al Noor / النور", "wholesale", country):
        say(srv, text)
    for _ in range(150):
        if draft(srv)[1]["status"] == "draft":
            return reply
        if session(srv).current == qid and qid not in session(srv).answers:
            reply = say(srv, answer)
        else:
            say(srv, "I don't know")
    pytest.fail("the interview did not finish")


# ---- Try your plan
def test_an_order_can_be_tried_only_after_the_approval(host):
    srv, _, _ = host
    order = {"amount": "80000"}
    assert tried(srv, order) == (409, {"error": {"code": "not_approved"}})  # nothing answered yet
    finish(srv)
    assert tried(srv, order) == (409, {"error": {"code": "not_approved"}})  # a plan nobody has decided on
    assert approve(host) == 200
    status, got = tried(srv, order)
    assert status == 200 and [s["role"]["en"] for s in got["steps"]] == ["General manager"]
    assert (got["amount"], got["limit"], got["currency"]) == ("80,000", "50,000", "SAR")
    status, got = tried(srv, {"kind": "purchase_order", "amount": "120,000"})
    assert status == 200 and [s["role"]["en"] for s in got["steps"]] == ["General manager", "Owner"]
    beside = draft(srv)[1]
    assert (got["origins"], got["canCorrect"]) == (beside["origins"], beside["canCorrect"])  # the sources of the lines of this very plan
    assert tried(srv, {"kind": "credit_note", "amount": "5"}) == (400, {"error": {"code": "invalid_request"}})
    assert tried(srv, {"amount": "-5"}) == (400, {"error": {"code": "amount"}})
    assert tried(srv, "[]") == (400, {"error": {"code": "invalid_request"}})


@pytest.mark.parametrize("decision,reason", [("reject", "not_for_us"), ("request_changes", "unclear")])
def test_a_plan_the_owner_did_not_approve_answers_nothing(host, decision, reason):
    srv, idn, clock = host
    finish(srv)
    assert decide(srv, body_for(view(srv), decision=decision, reason=reason, note="please", code=fresh(idn, clock)))[0] == 200
    assert tried(srv, {"amount": "80000"}) == (409, {"error": {"code": "not_approved"}})


def test_a_changed_answer_needs_a_new_approval_first(host):
    srv, _, _ = host
    finish(srv)
    assert approve(host) == 200 and tried(srv, {"amount": "80000"})[0] == 200
    session(srv).answers["q_sales_order_threshold"] = {"values": {"q_sales_order_threshold": 90000}, "source": "owner", "status": "confirmed"}
    assert tried(srv, {"amount": "80000"}) == (409, {"error": {"code": "not_approved"}})
    assert approve(host) == 200
    assert tried(srv, {"amount": "80000"})[1]["steps"] == [] and tried(srv, {"amount": "90000.01"})[1]["steps"]


def test_trying_is_for_the_owner_from_the_app_only(host, monkeypatch):
    srv, _, _ = host
    finish(srv)
    assert approve(host) == 200
    assert tried(srv, {"amount": "80000"}, Origin="http://evil.test")[0] == 403
    assert tried(srv, {"amount": "80000"}, token="wrong" * 8)[0] == 401
    assert call(srv, "GET", "/v1/discovery/try")[0] == 404
    monkeypatch.setattr(apphost.Handler, "_host", lambda self: "127.0.0.1")  # past the check every request has: no origin at all
    assert tried(srv, {"amount": "80000"}, Origin="") == (403, {"error": {"code": "forbidden"}})


def test_a_rule_the_code_cannot_read_is_an_error_on_the_wire(host, monkeypatch):
    srv, _, _ = host
    finish(srv)
    assert approve(host) == 200

    def unreadable(bp, asked):
        raise ValueError("a rule that cannot be read")
    monkeypatch.setattr(apphost, "try_order", unreadable)
    assert tried(srv, {"amount": "80000"}) == (500, {"error": {"code": "internal_error"}})


# ---- the planned price
def test_the_owner_approves_exactly_the_planned_price_and_the_page_says_it(host):
    """The one place is planned_price.json: the sealed quote holds its amount, and the page's words name the same."""
    srv, _, _ = host
    finish(srv)
    shown = view(srv)
    assert approve(host) == 200
    quote = next(iter(srv.deps.runtime._worlds.values())).flow._quotes.load(None, None)
    assert shown["quoteDigest"] == view(srv)["quoteDigest"] == quote["digest"]
    minor, currency = BOOK["currencies"]["AED"]["base_platform_monthly"], "AED"
    amounts = {(m["currency"], m["minor"]) for rows in quote["lines"].values() for r in rows for m in (r["unit"], r["total"])}
    assert (currency, minor) in amounts and amounts <= {(currency, minor), (currency, 0)}
    assert [quote["totals"][k]["total"]["minor"] for k in ("recurring", "one_off")] == [minor, 0]
    for lang, before_vat in BEFORE_VAT.items():
        words = json.loads((apphost.P.REPO / f"web/app/messages/{lang}.json").read_text(encoding="utf-8"))["ownerApproval"]["cost"]["planned"]
        assert re.findall(r"[0-9][0-9,.]*", words) == [f"{minor // 100:,}"] and currency in words and minor % 100 == 0
        assert before_vat in words.split(".")[0]  # in the sentence with the amount
        assert all(before_vat in part["tax"]["labels"][lang] for part in quote["totals"].values())


@pytest.mark.parametrize("country,vat,number", [("sa", False, ""), ("ae", False, ""), ("eg", False, ""), ("qa", False, ""), ("sa", True, ""), ("ae", True, ""), ("eg", True, ""),
                                                ("sa", True, "300000000000003")])
def test_the_planned_price_is_the_same_and_before_vat_in_every_country(country, vat, number):
    """The sealed quote said "No VAT applies", "not complete" and "price by hand" for six reports; nobody had decided or shown that."""
    bp = apphost.instantiate(apphost.TEMPLATE, {"name_en": "A", "name_ar": "ب", "country": country, "vat_registered": vat,
                                                **({"vat_number": number} if number else {})}, now="2026-12-23T00:00:00Z")
    quote = Approvals(bp, DemoIdentity(apphost.TENANT, apphost.SUBJECT)).flow._quotes.load(None, None)
    totals = {k: quote["totals"][k]["total"]["minor"] for k in ("recurring", "one_off")}
    assert quote["currency"] == "AED" and totals == {"recurring": BOOK["currencies"]["AED"]["base_platform_monthly"], "one_off": 0}
    for part in quote["totals"].values():
        assert part["tax"]["labels"] == {lang: words["price_before_vat"] for lang, words in apphost.LABELS.items()}
        assert part["tax"]["label_key"] == "quote.tax.before_vat" and part["tax"]["amount"]["minor"] == 0
    warning = next(w for w in quote["warnings"] if w["key"] == "quote.warning.placeholder_prices")  # the pricing service's own code
    said = {"en": ("planned", "before VAT", "not a final offer"), "ar": ("سعر مخطط له", "قبل الضريبة", "ليس عرضًا نهائيًا")}
    for lang, parts in said.items():
        page = json.loads((apphost.P.REPO / f"web/app/messages/{lang}.json").read_text(encoding="utf-8"))["ownerApproval"]["cost"]["planned"]
        assert all(part in page and part in warning["labels"][lang] for part in parts)
    text = json.dumps(quote, ensure_ascii=False)
    assert "must not be shown" not in text and "لا تصلح للعرض" not in text
    assert "No VAT applies" not in text and "لا تُطبَّق" not in text and "_none" not in text
    assert verify_quote(quote) and quote["complete"] is True and quote["unpriced"] == []
    assert {f"module:reports.{r}" for r in ("sales_overview", "stock_on_hand", "vat_summary")} <= {line["id"] for line in quote["lines"]["recurring"]}


@pytest.mark.parametrize("business", ["wholesale", "shop", "restaurant", "services", "factory", "I don't know"])
def test_what_the_quote_leaves_without_a_price_is_what_the_page_says_the_plan_does_not_have(host, business):
    """The page names these parts and says that they have no price (`notCovered.notPriced`)."""
    srv, _, _ = host
    for text in ("hello", "Al Noor / النور", business):
        say(srv, text)
    for _ in range(150):
        if draft(srv)[1]["status"] == "draft":
            break
        say(srv, "UAE" if session(srv).current == "q_country" else "I don't know")
    view(srv)
    quote = next(iter(srv.deps.runtime._worlds.values())).flow._quotes.load(None, None)
    unpriced, shown = [u["requirement"].removeprefix("component:") for u in quote["unpriced"]], draft(srv)[1]["notCovered"]
    assert quote["complete"] is (shown is None) is (not unpriced)
    if shown and shown["kind"] == "listed":
        assert sorted(n["ref"] for n in shown["needs"]) == sorted(unpriced)
    for lang in ("en", "ar"):
        assert json.loads((apphost.P.REPO / f"web/app/messages/{lang}.json").read_text(encoding="utf-8"))["notCovered"]["notPriced"]


def test_the_page_without_decisions_reads_the_same_price(monkeypatch):
    """The host without an owner identity draws its own quote for reading: also from the planned price."""
    drawn, real = [], studio_review.planned_quote
    monkeypatch.setattr(studio_review, "planned_quote", lambda *a, **k: drawn.append(real(*a, **k)) or drawn[-1])
    srv = serve(None)
    try:
        finish(srv)
        cost = next(s for s in view(srv)["sections"] if s["id"] == "cost")
    finally:
        srv.shutdown()
        srv.server_close()
    assert cost["plannedKey"] == "oa.cost.planned" and set(cost) == {"id", "labelKey", "plannedKey"}
    assert drawn[0]["totals"]["recurring"]["total"]["minor"] == BOOK["currencies"]["AED"]["base_platform_monthly"]
    assert drawn[0]["totals"]["recurring"]["tax"]["label_key"] == "quote.tax.before_vat" and drawn[0]["complete"] is True


def test_the_owners_own_currency_stays(host):
    """Only an owner who named none gets the currency of the country."""
    srv, _, _ = host
    finish(srv, "Qatar")
    assert view(srv)["currency"] == "QAR"
    session(srv).answers["q_currency"] = {"values": {"currency": "USD"}, "source": "owner", "status": "confirmed"}  # only the AI reads one from the chat
    assert view(srv)["currency"] == "USD" and approve(host) == 200
    assert tried(srv, {"amount": "80000"})[1]["currency"] == "USD"


# ---- a limit with a fraction (what the plan takes in its place is in test_apphost_number_marks.py)
@pytest.mark.parametrize("country,currency", MARKETS.items())
def test_a_limit_with_a_fraction_leaves_a_stricter_one_and_the_plan_can_be_approved(host, country, currency):
    """It stopped the review and the decision with an error. The plan holds whole numbers: it takes the one below, says that the
    owner's own is still open, and compares with the limit it holds."""
    srv, _, _ = host
    finish_with(srv, country, "q_sales_order_threshold", "1,000.50")
    assert session(srv).answers["q_sales_order_threshold"]["values"] == {"q_sales_order_threshold": 1000.5}
    last = say(srv, "thanks")
    assert apphost.LABELS["en"]["held"] in last and "Above what order amount does a sales order need approval?" in last
    row = next(r for r in draft(srv)[1]["origins"] if r["id"] == "q_sales_order_threshold")
    assert (row["status"], row["value"]["en"]) == ("held", f"{currency}\u00a01,000")
    assert approve(host) == 200
    for amount, needed in (("999.99", False), ("1000", False), ("1000.01", True), ("1000.50", True), ("1000.51", True), ("50000", True)):
        status, got = tried(srv, {"amount": amount})
        assert (status, bool(got["steps"]), got["limit"], got["currency"]) == (200, needed, "1,000", currency)


def test_a_whole_limit_typed_with_a_fraction_of_zero_is_in_the_plan(host):
    srv, _, _ = host
    finish_with(srv, "Qatar", "q_sales_order_threshold", "1,000.00")
    row = next(r for r in draft(srv)[1]["origins"] if r["id"] == "q_sales_order_threshold")
    assert (row["status"], row["value"]["en"]) == ("said", "QAR\u00a01,000")
    assert approve(host) == 200
    assert not tried(srv, {"amount": "1000"})[1]["steps"] and tried(srv, {"amount": "1000.01"})[1]["steps"]
