"""The form of company.vatNumber follows the company's country (WEB-062, ADR-0170 Proposed). Made-up numbers only.
Run: python3 -m pytest contracts/tests -q (needs jsonschema)."""
import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

C = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((C / "blueprint.schema.json").read_text(encoding="utf-8"))
COUNTRIES = SCHEMA["$defs"]["company"]["properties"]["country"]["enum"]
VALIDATOR = Draft202012Validator({"$ref": "#/$defs/company", "$defs": SCHEMA["$defs"]})
NINE, FIFTEEN = "999001999", "399999000199993"
# None: the country has no such number. Bahrain, Kuwait and Oman are reserved countries and stay as they were.
FORM = {"SA": FIFTEEN, "AE": FIFTEEN, "EG": NINE, "QA": None, "BH": FIFTEEN, "KW": FIFTEEN, "OM": FIFTEEN}


def refused_at(country, number):
    company = {"legalName": {"ar": "شركة", "en": "Co"}, "country": country, "languages": {"primary": "ar"}, "vatNumber": number}
    if country is None:
        del company["country"]
    return {"/".join(map(str, e.absolute_path)) for e in VALIDATOR.iter_errors(company)}


def test_every_country_of_the_contract_has_a_form_here():
    assert set(FORM) == set(COUNTRIES)


@pytest.mark.parametrize("country", FORM)
def test_a_number_fits_its_own_country_and_no_other_form(country):
    for number in (NINE, FIFTEEN):
        assert refused_at(country, number) == (set() if number == FORM[country] else {"vatNumber"}), number


@pytest.mark.parametrize("country", [c for c, n in FORM.items() if n])
def test_nothing_near_the_form_passes(country):
    good = FORM[country]
    for bad in (good[:-1], good + "1", good + "\n", " " + good, good[:4] + "-" + good[4:], good[:-1] + "x", "",
                good.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")), int(good), None, [good]):
        assert "vatNumber" in refused_at(country, bad), repr(bad)


@pytest.mark.parametrize("country", ["XX", "eg", "", None, 5])
def test_an_unknown_country_never_opens_the_short_form(country):
    assert "vatNumber" in refused_at(country, NINE)
    assert refused_at(country, FIFTEEN) == ({"country"} if country is not None else {""})


@pytest.mark.parametrize("country", FORM)
def test_a_company_without_a_number_is_as_valid_as_before(country):
    company = {"legalName": {"ar": "شركة", "en": "Co"}, "country": country, "languages": {"primary": "ar"}}
    assert VALIDATOR.is_valid(company)


def test_the_sample_company_moved_to_egypt_needs_its_egyptian_number():
    doc = json.loads((C / "examples" / "blueprint-trading-minimal.json").read_text(encoding="utf-8"))
    whole, moved = Draft202012Validator(SCHEMA), copy.deepcopy(doc)
    assert doc["company"]["country"] == "SA" and whole.is_valid(doc)
    moved["company"]["country"] = "EG"
    assert ["/".join(map(str, e.absolute_path)) for e in whole.iter_errors(moved)] == ["company/vatNumber"]
    moved["company"]["vatNumber"] = NINE
    assert whole.is_valid(moved)
