"""The VAT number follows the company's country, and no finding repeats a registration number (WEB-062, ADR-0170 Proposed).
Made-up numbers only."""
import json

import pytest

from fixture_registry import load_example
from test_example import full_ctx
from validator import validate

NINE, FIFTEEN = "999001999", "399999000199993"
SAUDI = "compliance.zatca_sa"


def company(country, number, mode="none"):
    """The sample plan as a company of `country`."""
    bp, code = load_example(), country.lower()
    bp["company"]["country"] = bp["compliance"]["country"] = country
    bp["compliance"]["countryPack"]["id"] = code
    bp["company"]["locale"]["holidays"]["calendarRef"]["id"] = f"{code}.holidays"
    bp["compliance"]["eInvoicing"] = {"mode": mode}
    bp["company"]["vatNumber"] = number
    if country != "SA":  # its component travels with it, as in the template
        bp["components"] = [c for c in bp["components"] if c["id"] != SAUDI]
        for entity in bp["entities"]:
            entity["components"] = [c for c in entity.get("components", []) if c["component"] != SAUDI]
    return bp


def findings(bp):
    return {(e.code, e.path) for e in validate(bp, full_ctx()).errors}


WRONG_FORM = ("BP-SCHEMA-001", "/company/vatNumber")


@pytest.mark.parametrize("country,number,ok", [
    ("EG", NINE, True), ("SA", FIFTEEN, True), ("AE", FIFTEEN, True),
    ("EG", FIFTEEN, False), ("SA", NINE, False), ("AE", NINE, False), ("QA", NINE, False), ("QA", FIFTEEN, False)])
def test_a_plan_takes_the_number_of_its_own_country_only(country, number, ok):
    assert findings(company(country, number)) == (set() if ok else {WRONG_FORM})


@pytest.mark.parametrize("mode", ["zatca_phase1", "zatca_phase2"])
def test_an_egyptian_number_never_reaches_saudi_e_invoicing(mode):
    assert findings(company("SA", NINE, mode)) == {WRONG_FORM}
    assert findings(company("EG", NINE, mode)) == {("BP-EINV-003", "/compliance/eInvoicing/mode")}
    half = company("EG", NINE, mode)  # an Egyptian company beside Saudi compliance settings
    half["compliance"]["country"] = "SA"
    assert ("BP-CTRY-001", "/compliance/country") in findings(half)
    assert findings(company("EG", NINE, "eg_e_invoice")) == set()


@pytest.mark.parametrize("mode", ["none", "eg_e_invoice"])
def test_a_plan_outside_saudi_arabia_binds_no_saudi_component(mode):
    listed = company("EG", NINE, mode)
    listed["components"].append(next(c for c in load_example()["components"] if c["id"] == SAUDI))
    at = f"/components/{len(listed['components']) - 1}/id"
    assert findings(listed) == {("BP-EINV-003", at)}
    chosen = company("EG", NINE, mode)
    chosen["compliance"]["eInvoicing"]["componentId"] = SAUDI
    assert ("BP-EINV-003", "/compliance/eInvoicing/componentId") in findings(chosen)
    extended = company("EG", NINE, mode)  # named by an entity only: a component that is not in the list is refused already
    extended["entities"][0]["components"].append({"component": SAUDI, "mode": "extends"})
    assert findings(extended)


@pytest.mark.parametrize("country", ["SA", "AE", "EG", "QA"])
@pytest.mark.parametrize("field", ["vatNumber", "crNumber"])
@pytest.mark.parametrize("wrong", ["39999900019999", "7654321", "300000000000003\n", 399999000199993, ["399999000199993"], {"n": "7654321"}])
def test_no_finding_repeats_a_registration_number(country, field, wrong):
    bp = company(country, None)
    del bp["company"]["vatNumber"]
    bp["company"][field] = wrong
    said = [str(e) for e in validate(bp, full_ctx()).errors]
    digits = "".join(c for c in json.dumps(wrong) if c.isdigit())
    assert any(f"/company/{field}: " in s for s in said)
    assert not any(digits in s for s in said), said


@pytest.mark.parametrize("company_value", [[FIFTEEN], FIFTEEN, [{"vatNumber": NINE}]])
def test_a_company_that_is_no_object_is_not_repeated_either(company_value):
    said = [str(e) for e in validate({**load_example(), "company": company_value}, full_ctx()).errors]
    assert any("/company: " in s for s in said)
    assert not any(NINE in s or FIFTEEN in s for s in said), said
