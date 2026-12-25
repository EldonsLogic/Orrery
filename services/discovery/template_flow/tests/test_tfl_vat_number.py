"""The VAT number an owner corrects follows the country of the draft (WEB-062, ADR-0170 Proposed). Made-up numbers only."""
import pytest

import instantiate
from template_flow import TemplateFlow
from test_tfl_flow import AR_NAME, NOW, TEMPLATE, E, code

NINE, FIFTEEN = "999001999", "399999000199993"


def draft_of(country, registered=True):
    return instantiate.instantiate(TEMPLATE, {"country": country, "name_ar": AR_NAME, "name_en": "Al Noor Trading",
                                              "vat_registered": registered}, now="2026-01-01T00:00:00Z")


@pytest.mark.parametrize("country,number,other,length", [("sa", FIFTEEN, NINE, 15), ("ae", FIFTEEN, NINE, 15), ("eg", NINE, FIFTEEN, 9)])
def test_the_vat_number_has_the_length_of_the_drafts_country(country, number, other, length):
    f = TemplateFlow(draft_of(country), clock=lambda: NOW)
    offered = [i for s in f.summary()["sections"] for i in s["items"] if i["key"] == "company.vat_number"]
    assert [(i["value"], i["constraints"]) for i in offered] == [(None, {"length": length})]
    assert code(f, [E("/company/vatNumber", other)]) == "TFL-VALUE-002"
    f.apply([E("/company/vatNumber", number)])
    offered = [i for s in f.summary()["sections"] for i in s["items"] if i["key"] == "company.vat_number"]
    assert [(i["value"], i["constraints"]) for i in offered] == [(number, {"length": length})]


@pytest.mark.parametrize("number", [NINE, FIFTEEN])
def test_a_draft_for_a_country_without_vat_offers_and_takes_no_vat_number(number):
    f = TemplateFlow(draft_of("qa", registered=False), clock=lambda: NOW)
    assert not [i for s in f.summary()["sections"] for i in s["items"] if i["key"] == "company.vat_number"]
    assert code(f, [E("/company/vatNumber", number)]) == "TFL-PATH-002"
