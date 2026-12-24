"""WEB-062: the question about the kind of business, the list of what the plan lacks for it, and the documents of a company
that is not registered for VAT."""
import json
import re

import pytest
from instantiate import COUNTRIES, DEFAULT_TEMPLATE, InstantiationError, instantiate, vat_applies
from interview import Interviewer, load_catalog
from interview.apply_answers import apply_answers, usual_settings
from interview.extract import parse_deterministic, plain_choice
from interview.free_text import read_by_code, supported
from interview.session import Session
from validator import ValidationContext, validate

CATALOG = load_catalog()
Q = CATALOG.get("q_sector")
NEEDS = json.loads((DEFAULT_TEMPLATE.parent / "sector_needs.json").read_text(encoding="utf-8"))
NOW = "2026-12-24T10:00:00Z"
COMPANY = {"name_ar": "شركة اختبار", "name_en": "Sample", "branches": 2}
VAT = {"vat_registered": True, "vat_number": "300000000000003"}


def base(country="sa", **over):
    return instantiate(DEFAULT_TEMPLATE, {**COMPANY, "country": country, **over}, now=NOW)


def read(text):
    return (parse_deterministic(Q, text) or {}).get("q_sector")


def test_it_is_the_second_of_35_questions_and_has_no_usual_setting():
    assert [q.id for q in CATALOG.questions][:3] == ["q_company_name", "q_sector", "q_country"] and len(CATALOG.questions) == 35
    assert Q.default is None and not Q.required and "q_sector" not in usual_settings(CATALOG)


@pytest.mark.parametrize("text,sector", [
    ("restaurant", "restaurant"), ("We run a restaurant in Doha", "restaurant"), ("we're a cafe", "restaurant"),
    ("a coffee shop", "restaurant"), ("Restaurant or café", "restaurant"), ("we have 3 restaurants in Cairo", "restaurant"),
    ("We own a shop with 2 floors", "retail"), ("retail", "retail"), ("I'm a shop owner", "retail"), ("our business is a store", "retail"),
    ("wholesale", "trading_distribution"), ("we are a trading company in Dubai", "trading_distribution"),
    ("wholesale and distribution", "trading_distribution"), ("Trading: wholesale, import or distribution", "trading_distribution"),
    ("we're an agency", "services"), ("a services company", "services"), ("we have a factory in Jeddah", "manufacturing"),
    ("manufacturing", "manufacturing"), ("other", "other"), ("something else", "other"), ("none of these", "other"),
    ("مطعم", "restaurant"), ("عندنا مطعم في الدوحة", "restaurant"), ("ندير مطعمًا في الدوحة", "restaurant"), ("مقهى", "restaurant"),
    ("لدينا محل", "retail"), ("متجر", "retail"), ("تجارة الجملة", "trading_distribution"), ("شركة تجارية", "trading_distribution"),
    ("نحن شركة خدمات", "services"), ("مصنع", "manufacturing"), ("غير ذلك", "other")])
def test_a_plain_name_of_the_business_is_read_by_code(text, sector):
    assert read(text) == sector
    assert supported(Q, {"q_sector": sector}, text, text) and read_by_code(Q, {"q_sector": sector}, text)


@pytest.mark.parametrize("text", [
    "we sell to restaurants", "we supply restaurants in Doha", "a barber shop", "restaurant supplies", "we closed our restaurant",
    "we were a shop", "we don't run a restaurant", "not a shop", "a restaurant and a shop", "we run a factory with a shop",
    "do you support restaurants?", "is it a shop", "a dental clinic", "we import tiles", "food factory equipment",
    "نبيع للمطاعم", "نورد إلى مطعم", "ليس مطعمًا", "عيادة أسنان", "هل تدعمون المطاعم؟", "محل حلاقة"])
def test_what_only_mentions_a_kind_of_business_is_not_read_as_one(text):
    assert read(text) is None and not plain_choice(Q, text)


def test_an_ai_reading_that_goes_against_a_plain_one_is_refused_and_any_other_is_marked_to_check():
    assert not supported(Q, {"q_sector": "retail"}, "We run a restaurant in Doha", "We run a restaurant in Doha")
    text = "we sell tiles to restaurants"
    assert supported(Q, {"q_sector": "trading_distribution"}, text, text)
    assert not read_by_code(Q, {"q_sector": "trading_distribution"}, text)


@pytest.mark.parametrize("country", ["sa", "ae", "eg", "qa"])
@pytest.mark.parametrize("sector", Q.option_values())
def test_the_plan_names_the_sector_and_stays_valid(country, sector):
    before = base(country)
    out = apply_answers(before, {"q_sector": sector})
    assert out.applied == ("q_sector",) and out.blueprint["company"]["industry"] == sector
    assert validate(out.blueprint, ValidationContext()).errors == validate(before, ValidationContext()).errors
    out.blueprint["company"]["industry"] = "trading_distribution"
    assert out.blueprint == before  # nothing else moves: it is the one template we have


def test_i_dont_know_is_asked_again_and_then_left_open():
    iv = Interviewer(CATALOG)
    s = iv.start("s", "en")
    s.answers["q_company_name"] = {"values": {"name_en": "A", "name_ar": "A"}, "source": "owner", "status": "confirmed"}
    iv.advance(s)
    for _ in range(iv.max_retries + 1):
        assert s.current == "q_sector"
        iv.answer(s, "I'm not sure")
    assert s.current == "q_country" and "q_sector" not in s.answers


def test_a_conversation_from_before_the_question_still_loads_and_a_finished_one_stays_finished():
    said = {"q_company_name": {"name_en": "Al Noor", "name_ar": "النور"}, "q_country": {"country": "qa"}, "q_languages": {"languages": ["en", "ar"]}}
    old = {"id": "s", "language": "en", "state": "complete", "current": None, "pending": {}, "said": {}, "flags": [], "retries": {},
           "turns": 9, "port_calls": 0, "answers": {q: {"values": v, "source": "owner", "status": "confirmed"} for q, v in said.items()}}
    s = Session.from_dict(json.loads(json.dumps(old)), CATALOG)
    assert (s.state, s.current) == ("complete", None) and "q_sector" not in Interviewer(CATALOG).draft_input(s)["interview"]
    open_ = Session.from_dict({**old, "state": "asking", "current": "q_currency"}, CATALOG)
    assert open_.current == "q_currency"  # the question on the screen stays; the new one comes when this is answered
    Interviewer(CATALOG).answer(open_, "QAR")
    assert open_.current == "q_sector" and {q: open_.answers[q]["values"] for q in said} == said


def test_the_list_of_needs_is_ours_marked_and_complete():
    assert set(NEEDS["sectors"]) == set(Q.option_values()) - {"other"}
    assert "not yet checked with owners in this sector" in NEEDS["note"]["en"] and "لم نراجعها بعد" in NEEDS["note"]["ar"]
    entities = {e["id"] for e in base()["entities"]}
    assert NEEDS["sectors"]["trading_distribution"] == {"needs": [], "mayNotNeed": []}
    for sector in NEEDS["sectors"].values():
        assert set(sector["mayNotNeed"]) <= entities
        for need in sector["needs"]:
            assert re.fullmatch(r"[a-z][a-z0-9_.]{0,59}", need["ref"]) and need["labels"]["en"].strip()
            assert re.search("[\u0600-\u06ff]", need["labels"]["ar"])
    assert {k: [n["labels"]["en"] for n in v["needs"]] for k, v in NEEDS["sectors"].items()} == {
        "trading_distribution": [], "retail": ["Till"], "restaurant": ["Menu and recipes", "Tables", "Kitchen", "Till"],
        "services": ["Projects and time"], "manufacturing": ["Recipes and work orders"]}


# ---- a company that is not registered for VAT
WORDS = re.compile(r"tax invoice|vat_summary|vat summary|فاتورة ضريبية|الفاتورة الضريبية|الفواتير الضريبية|ملخص ضريبة", re.I)


def by_id(items, ident):
    return next((x for x in items if x["id"] == ident), None)


@pytest.mark.parametrize("country", ["sa", "ae", "eg", "qa"])
def test_a_company_not_registered_for_vat_gets_an_invoice_and_no_vat_report(country):
    before = base(country, vat_registered=False)
    out = apply_answers(before, {"q_vat_registered": False})
    bp = out.blueprint
    assert out.applied == ("q_vat_registered",) and out.held == ()
    assert WORDS.search(json.dumps(before, ensure_ascii=False)) and not WORDS.search(json.dumps(bp, ensure_ascii=False))
    invoice = by_id(bp["entities"], "sales_invoice")
    assert invoice["labels"] == {"ar": "فاتورة", "en": "Invoice"} and invoice["pluralLabels"] == {"ar": "الفواتير", "en": "Invoices"}
    assert bp["i18n"]["labelOverrides"]["sales_invoice.title"] == {"ar": "فاتورة", "en": "Invoice"}
    assert by_id(bp["workflows"], "sales_invoice_flow")["labels"] == {"ar": "مسار الفاتورة", "en": "Invoice flow"}
    assert by_id(by_id(bp["entities"], "payment")["fields"], "sales_invoice")["labels"] == {"ar": "الفاتورة", "en": "Invoice"}
    assert [r["id"] for r in bp["reports"]] == [r["id"] for r in before["reports"] if r["id"] != "vat_summary"]
    assert not any(f.get("required") for e in bp["entities"] for f in e["fields"] if "vat_number" in f["id"])
    assert validate(bp, ValidationContext()).errors == validate(before, ValidationContext()).errors == []


def test_the_tax_rules_and_every_amount_of_that_plan_stay_as_they_were():
    """Names and one report change; no field, rule or function does."""
    before, after = base(vat_registered=False), apply_answers(base(vat_registered=False), {"q_vat_registered": False}).blueprint

    def shape(bp):
        return [(e["id"], [{k: v for k, v in f.items() if k != "labels"} for f in e["fields"]]) for e in bp["entities"]]
    assert shape(after) == shape(before) and after["compliance"] == before["compliance"] == {**before["compliance"]}
    assert after["approvals"] == before["approvals"] and after["locations"] == before["locations"]


def test_a_registered_company_keeps_the_plan_it_has_today():
    before = base(**VAT)
    out = apply_answers(before, {"q_vat_registered": True})
    assert out.blueprint == before and out.applied == ("q_vat_registered",)


def test_qatar_still_refuses_a_registered_company():
    with pytest.raises(InstantiationError):
        base("qa", vat_registered=True)


def test_the_countries_without_vat_are_those_of_the_country_packs():
    packs = DEFAULT_TEMPLATE.parents[4] / "components/compliance/country_pack/packs"
    supported = {c: json.loads((packs / c / "0.1.0/pack.json").read_text(encoding="utf-8"))["tax"]["vatSupported"] for c in COUNTRIES}
    assert {c: vat_applies(c) for c in COUNTRIES} == supported == {"sa": True, "ae": True, "eg": True, "qa": False}
    assert vat_applies("QA") is False and vat_applies(None) is True


@pytest.mark.parametrize("country,registered", [("qa", False), ("sa", True)])
def test_a_yes_and_a_number_reach_the_plan_only_where_there_is_vat(country, registered):
    iv = Interviewer(CATALOG)
    s = iv.start("s", "en")
    for qid, values in {"q_company_name": {"name_en": "A", "name_ar": "A"}, "q_country": {"country": country}, "q_vat_registered": {"vat_registered": True},
                        "q_vat_number": {"vat_number": VAT["vat_number"]}}.items():
        s.answers[qid] = {"values": values, "source": "owner", "status": "confirmed"}
    data = iv.draft_input(s)
    assert data["ready"] and data["answers"]["vat_registered"] is registered and ("vat_number" in data["answers"]) is registered
    assert instantiate(DEFAULT_TEMPLATE, data["answers"], now=NOW)["compliance"]["vat"]["registered"] is registered
    assert s.answers["q_vat_registered"]["values"] == {"vat_registered": True}  # what the owner said is kept
