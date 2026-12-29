"""The VAT number an owner corrects follows the country of the draft (WEB-062, ADR-0170 Proposed). Made-up numbers only."""
import json

import pytest
from jsonschema import Draft202012Validator

import instantiate
from template_flow import TemplateFlow, load_registry
from template_flow.summary import build_summary
from test_tfl_flow import AR_NAME, DISC, NOW, TEMPLATE, E, code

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


def vat_items(bp):
    summary = build_summary(bp, load_registry(), [], draft_hash="0" * 64)
    return [i for s in summary["sections"] for i in s["items"] if i["key"] == "company.vat_number"]


@pytest.mark.parametrize("country", ["BH", "KW", "OM"])
def test_a_reserved_country_shows_and_corrects_its_number_as_before(country):
    bp = draft_of("sa")
    bp["company"].update(country=country, vatNumber=FIFTEEN)
    assert [(i["value"], i["editable"], i["constraints"]) for i in vat_items(bp)] == [(FIFTEEN, True, {"length": 15})]


@pytest.mark.parametrize("country", ["QA", "XX", None, ["SA"], {"SA": 1}])
def test_a_stored_number_is_shown_where_none_can_be_typed(country):
    bp = draft_of("qa", registered=False)
    bp["company"].update(country=country, vatNumber=FIFTEEN)
    assert [(i["value"], i["editable"], i["constraints"]) for i in vat_items(bp)] == [(FIFTEEN, False, {})]
    assert [i["removable"] for i in vat_items(bp)] == [country == "QA"]


def qatar_with_a_number():
    bp = draft_of("qa", registered=False)
    bp["company"]["vatNumber"] = FIFTEEN
    return TemplateFlow(bp, clock=lambda: NOW)


def R(pointer, **kw):
    e = {**E(pointer, None), "op": "remove", **kw}
    return e if "value" in kw else {k: v for k, v in e.items() if k != "value"}


def findings(bp):
    from validator import validate  # services/blueprint
    return [(i.code, i.path) for i in validate(bp).errors]


def test_a_stored_number_in_qatar_takes_no_correction():
    f = qatar_with_a_number()
    assert [code(f, [E("/company/vatNumber", n)]) for n in (NINE, FIFTEEN[::-1])] == ["TFL-PATH-002"] * 2


def test_a_stored_number_in_qatar_can_be_removed_and_its_finding_goes_with_it():
    f = qatar_with_a_number()
    before = f.draft
    assert "/company/vatNumber" in [path for _, path in findings(before)]
    rev = f.apply([R("/company/vatNumber", baseHash=f.draft_hash)])
    del before["company"]["vatNumber"]
    assert {**rev.blueprint, "meta": 0} == {**before, "meta": 0}
    assert findings(rev.blueprint) == findings(draft_of("qa", registered=False))
    assert (rev.revision, rev.final, vat_items(rev.blueprint)) == (before["meta"]["revision"] + 1, False, [])
    (h,) = f.history
    assert (h["op"], h["pointer"], h["before"], h["after"]) == ("remove", "/company/vatNumber", FIFTEEN, None)
    TemplateFlow(f.draft, clock=lambda: NOW, history=f.history)
    assert code(f, [R("/company/vatNumber")]) == "TFL-PATH-003"


@pytest.mark.parametrize("country", ["SA", "AE", "EG", "BH", "KW", "OM", "XX", None, ["QA"], {"QA": 1}])
def test_a_number_stays_where_the_country_has_one_or_cannot_be_read(country):
    bp = draft_of("sa")
    bp["company"].update(country=country, vatNumber=FIFTEEN)
    f = TemplateFlow(bp, clock=lambda: NOW)
    assert code(f, [R("/company/vatNumber")]) == "TFL-PATH-002" and f.draft == bp and f.history == []


@pytest.mark.parametrize("pointer", ["/company/crNumber", "/company/legalName/ar", "/company/country", "/company", "/meta/buildState"])
def test_nothing_else_can_be_removed(pointer):
    f = qatar_with_a_number()
    assert code(f, [R(pointer)]) == "TFL-PATH-002" and f.history == []


@pytest.mark.parametrize("edit, want", [(R("/company/vatNumber", value=None), "TFL-EDIT-001"),
                                        (R("/company/vatNumber", value=FIFTEEN), "TFL-EDIT-001"),
                                        ({"id": "edit-no-value", "pointer": "/company/vatNumber"}, "TFL-EDIT-001"),
                                        (R("/company/vatNumber", op="delete"), "TFL-EDIT-001"),
                                        (R("/company/vatNumber", op=["remove"]), "TFL-EDIT-001"),
                                        (R("/company/vatNumber", baseHash="0" * 64), "TFL-STALE-001")])
def test_a_removal_that_is_not_well_formed_changes_nothing(edit, want):
    f = qatar_with_a_number()
    before = f.draft
    assert code(f, [edit]) == want and f.draft == before and f.history == []


def test_a_batch_with_a_second_removal_changes_nothing():
    f = qatar_with_a_number()
    before = f.draft
    assert code(f, [R("/company/vatNumber"), R("/company/vatNumber")]) == "TFL-PATH-003"
    assert f.draft == before and f.history == []


@pytest.mark.parametrize("company", [None, "text", 5, ["SA"]])
def test_a_damaged_draft_still_has_a_summary(company):
    bp = draft_of("sa")
    bp["company"] = company
    assert vat_items(bp) == []
    del bp["company"]
    assert vat_items(bp) == []


def test_the_registry_and_the_contract_name_the_same_length_for_every_country():
    schema = json.loads((DISC.parents[1] / "contracts" / "blueprint.schema.json").read_text(encoding="utf-8"))
    rule = Draft202012Validator({"$ref": "#/$defs/company", "$defs": schema["$defs"]})
    lengths = next(f for f in load_registry() if f["key"] == "company.vat_number")["lengthByCountry"]
    for country in schema["$defs"]["company"]["properties"]["country"]["enum"]:
        for n in range(1, 21):
            refused = any("vatNumber" in e.absolute_path for e in rule.iter_errors({"country": country, "vatNumber": "3" * n}))
            assert refused is (n != lengths[country]), (country, n)
