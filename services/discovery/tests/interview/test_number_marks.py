"""WEB-062: how a typed number is read. A mark that could be a decimal or a thousands mark gives no number, never a guess."""
from __future__ import annotations

import time

import pytest

from interview.catalog import load_catalog
from interview.extract import grounded, numbers, parse_deterministic, unclear_number
from interview.free_text import day_values, number_values, supported

CATALOG = load_catalog()
LIMIT, PERCENT = CATALOG.get("q_sales_order_threshold"), CATALOG.get("q_discount_threshold")
TERMS, BRANCHES = CATALOG.get("q_customer_terms"), CATALOG.get("q_branches")

UNCLEAR = ["7,5", "1000,50", "1,000,50", "1,00", "1,0000", "12,34,567", "0,500", "1,,000", "1.000.000", "1.000,50", "50.000",
           "٧,٥", "٧،٥", "٧٬٥", "١٠٠٠،٥٠", "۷,۵", "7,5%", "SAR 1000,50", "7,5 or 10", "10 or 7,5"]
CLEAR = [("7.5", 7.5), ("1000.50", 1000.5), ("1,000", 1000), ("1,000.50", 1000.5), ("50,000", 50000), ("1,234,567.25", 1234567.25),
         ("٧٫٥", 7.5), ("١٬٠٠٠٫٥٠", 1000.5), ("٥٠،٠٠٠", 50000), ("٥٠٬٠٠٠", 50000), ("۵۰۰۰۰", 50000), ("0.125", 0.125), ("1000.125", 1000.125),
         ("50000,", 50000), ("50,000.", 50000), ("yes,5", 5), ("0", 0), ("SAR 50,000", 50000)]


@pytest.mark.parametrize("text", UNCLEAR)
def test_a_mark_that_can_be_read_two_ways_gives_no_number(text):
    assert unclear_number(text)
    for q in (LIMIT, PERCENT, TERMS, BRANCHES):
        assert parse_deterministic(q, text) is None


@pytest.mark.parametrize("text,value", CLEAR)
def test_a_clear_number_is_read_as_typed(text, value):
    assert not unclear_number(text)
    assert numbers(text) == [value] and number_values(text) == {value}
    assert parse_deterministic(LIMIT, text) == {"q_sales_order_threshold": value}


@pytest.mark.parametrize("said,claimed", [("discounts above 7,5", 75), ("discounts above 7,5", 7), ("discounts above 7,5", 5),
                                          ("discounts above 7,5", 7.5), ("orders above 1000,50", 100050), ("orders above 1000,50", 1000),
                                          ("orders above 50.000", 50), ("orders above ٥٠٠،٥", 500), ("orders above 1,000,50", 100050)])
def test_the_ai_cannot_choose_a_reading_either(said, claimed):
    for q in (LIMIT, PERCENT):
        assert not grounded(q, {q.keys[0]: claimed}, said) and not supported(q, {q.keys[0]: claimed}, said, said)


def test_the_other_numbers_of_a_message_are_still_read():
    text = "3 branches, 2 warehouses, discounts above 7,5 and orders above 75,000"
    assert numbers(text) == [3, 2, 75000] and number_values(text) == {3, 2, 75000} and unclear_number(text)
    assert supported(BRANCHES, {"branches": 3}, "3 branches", text)


def test_a_number_that_touches_letters_is_never_cut_short():
    """"1,000SAR" was read as 1."""
    assert numbers("1,000SAR") == numbers("50,000.5x") == numbers("1000SAR") == []
    assert number_values("50,000SAR") == {50000}


@pytest.mark.parametrize("text", ["1,5 شهر", "1,5 months", "2،5 اسبوع"])
def test_an_unclear_number_of_months_is_no_period(text):
    assert day_values(text) == set() and unclear_number(text)


def test_a_month_without_a_number_is_still_thirty_days():
    assert day_values("شهر") == {30} and day_values("2 months, or 45") == {60, 45}


@pytest.mark.parametrize("text", ["we opened on 1.5.2026", "10, 20", "2, 3", "10،  20", "on 1/5/2026 at 10:30", "no number", "", "call 055.123.4567"])
def test_a_date_a_list_or_a_phone_number_asks_for_nothing(text):
    assert not unclear_number(text)


def test_a_date_is_no_amount():
    assert numbers("since 1.5.2026 we have 3") == [3] and number_values("since 1.5.2026 we have 3") == {3}
    assert parse_deterministic(LIMIT, "1.5.2026") is None


@pytest.mark.parametrize("run", ["1,", "1.", "1,,"])
def test_a_long_run_of_marks_is_read_quickly(run):
    start = time.perf_counter()
    assert numbers(run * 20_000 + "1x") == [] and number_values(run * 20_000 + "1x") == set() and time.perf_counter() - start < 1
