"""The VAT number in a template's answers has the form of the company's country (WEB-062, ADR-0170 Proposed). Made-up numbers only."""
import json
import re

import pytest

from helpers import ANSWERS, QUESTIONS, TEMPLATE, registry
from instantiate import COUNTRIES, InstantiationError, instantiate, vat_applies, vat_number_digits
from validator import ValidationContext, validate

NINE, FIFTEEN = "999001999", "399999000199993"


def errors(bp):
    return validate(bp, ValidationContext(registry=registry())).errors


def registered(country, number):
    return {**ANSWERS[country], "vat_registered": True, "vat_number": number}


def test_an_egyptian_company_brings_its_nine_digits_into_a_valid_plan():
    bp = instantiate(TEMPLATE, registered("eg", NINE))
    assert bp["company"]["vatNumber"] == NINE and bp["compliance"]["eInvoicing"]["mode"] == "eg_e_invoice"
    assert errors(bp) == []


@pytest.mark.parametrize("country,number,digits", [("sa", NINE, 15), ("ae", NINE, 15), ("eg", FIFTEEN, 9), ("sa", FIFTEEN + "1", 15), ("eg", NINE[1:], 9)])
def test_a_number_of_another_form_is_refused_without_repeating_it(country, number, digits):
    with pytest.raises(InstantiationError) as refused:
        instantiate(TEMPLATE, registered(country, number))
    assert str(refused.value) == f"answer 'vat_number': {digits} digits"


@pytest.mark.parametrize("number", [NINE, FIFTEEN])
def test_a_country_without_vat_takes_no_number(number):
    with pytest.raises(InstantiationError) as refused:
        instantiate(TEMPLATE, registered("qa", number))
    assert str(refused.value) == "answer 'vat_number': a country without VAT has no VAT number"


@pytest.mark.parametrize("country", ["sa", "ae", "eg", "qa"])
def test_the_table_and_the_contract_name_the_same_form(country):
    """Two places hold the form: `COUNTRIES` for the chat, the contract for every plan. They may not drift apart."""
    digits, bp = vat_number_digits(country), instantiate(TEMPLATE, ANSWERS[country])
    for n in range(1, 21):
        bp["company"]["vatNumber"] = "3" * n
        assert ("/company/vatNumber" in {e.path for e in errors(bp)}) is (n != digits), n
    assert (digits is None) is (not vat_applies(country))


def test_the_question_names_every_length_the_table_knows():
    text = next(q["text"] for s in json.loads(QUESTIONS.read_text(encoding="utf-8"))["sections"] for q in s["questions"] if q["id"] == "q_vat_number")
    for lang in ("ar", "en"):
        assert {int(n) for n in re.findall(r"\d+", text[lang])} == {vat_number_digits(c) for c in COUNTRIES} - {None}
