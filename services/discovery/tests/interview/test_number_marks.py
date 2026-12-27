"""WEB-062: how a typed number is read. A mark that could be a decimal or a thousands mark gives no number, never a guess."""
from __future__ import annotations

import pytest

from interview import Interviewer
from interview.catalog import load_catalog
from interview.extract import grounded, numbers, parse_deterministic, unclear_number
from interview.free_text import supported, tell
from interview.number_words import day_values, number_values
from test_number_words import times_longer

CATALOG = load_catalog()
LIMIT, PERCENT = CATALOG.get("q_sales_order_threshold"), CATALOG.get("q_discount_threshold")
TERMS, BRANCHES = CATALOG.get("q_customer_terms"), CATALOG.get("q_branches")

UNCLEAR = ["7,5", "1000,50", "1,000,50", "1,00", "1,0000", "12,34,567", "0,500", "1,,000", "1.000.000", "1.000,50", "50.000",
           "٧,٥", "٧،٥", "٧٬٥", "١٠٠٠،٥٠", "۷,۵", "7,5%", "SAR 1000,50", "7,5 or 10", "10 or 7,5",
           "50 000", "50\u00a0000", "50\u202f000", "50'000", "50\u2019000", "1 000 000", "50 000.50", "٥٠ ٠٠٠", "50 000SAR", "above 50 000 riyals"]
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
                                          ("orders above 50.000", 50), ("orders above ٥٠٠،٥", 500), ("orders above 1,000,50", 100050),
                                          ("orders above 50 000SAR", 50), ("orders above 50 000SAR", 0)])
def test_the_ai_cannot_choose_a_reading_either(said, claimed):
    for q in (LIMIT, PERCENT):
        assert not grounded(q, {q.keys[0]: claimed}, said) and not supported(q, {q.keys[0]: claimed}, said, said)


class Port:
    """The AI, with one fact as its reply."""
    def __init__(self, qid, values, quote):
        self.reply = {"facts": [{"qid": qid, "values": values, "quote": quote}], "other_requests": []}

    def extract(self, request):
        return self.reply


def told(text, q, value, quote):
    iv = Interviewer(CATALOG)
    s = iv.start("s1")
    tell(iv, s, text, Port(q.id, {q.keys[0]: value}, quote))
    return s.answers.get(q.id)


@pytest.mark.parametrize("text,q,value,quote", [
    ("I approve discounts above 2,5", PERCENT, 5, "5"), ("I approve discounts above 7,5", PERCENT, 7, "discounts above 7"),
    ("Sales orders above 50.000 need me", LIMIT, 50, "above 50"), ("Sales orders above 1.000.000 need me", LIMIT, 1, "orders above 1"),
    ("أعتمد الطلبات فوق ١٠٠٠،٥٠", LIMIT, 50, "٥٠"), ("أعتمد الطلبات فوق ١٠٠٠٫٥٠", LIMIT, 50, "50"), ("orders above ５０．０００", LIMIT, 50, "50"),
    ("Sales orders above 75,000 need me", LIMIT, 75, "above 75"), ("orders above 1000.50", LIMIT, 1000, "above 1000"),
    ("orders above 50 000 need me", LIMIT, 50, "above 50"), ("orders above 50 000 need me", LIMIT, 50, "above 50 000"),
    ("orders above 50'000 need me", LIMIT, 50, "above 50"), ("we have 1,5 branches", BRANCHES, 5, "5 branches")])
def test_the_ai_cannot_quote_a_part_of_a_number(text, q, value, quote):
    assert told(text, q, value, quote) is None


@pytest.mark.parametrize("text,q,value,quote", [
    ("I approve discounts above 2.5", PERCENT, 2.5, "2.5"), ("Sales orders above 75,000, and 3 branches", LIMIT, 75000, "above 75,000"),
    ("Sales orders above 75,000, and 3 branches", BRANCHES, 3, "3 branches"), ("orders above 50000.", LIMIT, 50000, "50000"),
    ("أعتمد الطلبات فوق ١٠٠٠٫٥٠", LIMIT, 1000.5, "١٠٠٠٫٥٠"), ("branches: 2, warehouses: 3", BRANCHES, 2, "branches: 2,"),
    ("CR 1010 123 456 and 3 branches", BRANCHES, 3, "3 branches"), ("orders above 1,000SAR need me", LIMIT, 1000, "above 1,000SAR")])
def test_a_whole_number_the_ai_quotes_is_still_taken(text, q, value, quote):
    assert told(text, q, value, quote)["values"] == {q.keys[0]: value}


@pytest.mark.parametrize("text", ["-5", "- 5", "\u22125", "\u20135", "-٥", "minus 5", "Negative 5", "سالب ٥", "ناقص 5", "SAR -5", "-1,000.50", "above -5"])
def test_a_number_below_zero_is_not_read_as_the_number(text):
    for q in (LIMIT, PERCENT, TERMS, BRANCHES):
        assert parse_deterministic(q, text) is None
    value = 1000.5 if "1,000" in text else 5
    assert not grounded(LIMIT, {LIMIT.id: value}, text) and told(text, PERCENT, value, text) is None
    assert text == "- 5" or told(f"I approve discounts {text}", PERCENT, value, text) is None  # there the dash only parts the words


def test_a_dash_that_is_no_minus_takes_nothing_away():
    assert told("- 3 branches\n- 2 warehouses", BRANCHES, 3, "3 branches")["values"] == {"branches": 3}
    assert told("- 5% is the largest discount", PERCENT, 5, "5% is the largest discount")["values"] == {PERCENT.id: 5}
    assert told("-3 branches\n-orders above 5000", LIMIT, 5000, "orders above 5000")["values"] == {LIMIT.id: 5000}
    assert told("In 2020-2025 orders above 2025 needed me", LIMIT, 2025, "above 2025")["values"] == {LIMIT.id: 2025}


@pytest.mark.parametrize("text,found", [("Orders above 75000 100 percent", [75000, 100]), ("75000 100", [75000, 100]), ("فوق ٧٥٠٠٠ ١٠٠", [75000, 100]),
                                        ("1,000 500", [1000, 500]), ("100 75000", [100, 75000]), ("2025 500 orders", [2025, 500])])
def test_a_complete_number_never_joins_the_next_group(text, found):
    assert numbers(text) == found and number_values(text) == set(found)
    assert parse_deterministic(LIMIT, text) is None and parse_deterministic(BRANCHES, text) is None  # two numbers: asked again


@pytest.mark.parametrize("text", ["75000 100 000", "500 100 percent", "1010 123 456", "1010 123 456SAR", "3000 1234 5600 003"])
def test_a_number_that_may_be_one_or_two_is_asked_again(text):
    assert parse_deterministic(LIMIT, text) is None and parse_deterministic(BRANCHES, text) is None


@pytest.mark.parametrize("text,value,quote", [
    ("Orders above 50 thousand need me", 50, "Orders above 50"), ("Orders above 2 million need me", 2, "above 2"), ("above 50k", 50, "above 50"),
    ("above 5 lakh", 5, "above 5"), ("above 5 lakh", 5, "above 5 lakh"), ("above 1 billion", 1, "above 1 billion"),
    ("above 50 thousands", 50, "above 50 thousands"), ("الطلبات فوق 50 ألف", 50, "الطلبات فوق 50"), ("فوق ٥٠ الفا", 50, "فوق ٥٠")])
def test_the_ai_cannot_leave_out_the_thousand_or_the_million(text, value, quote):
    assert told(text, LIMIT, value, quote) is None


def test_a_lakh_and_a_billion_are_read_whole():
    assert told("above 5 lakh", LIMIT, 500000, "above 5 lakh") and told("above 1 billion", LIMIT, 10 ** 9, "above 1 billion")
    assert parse_deterministic(LIMIT, "5 lakh") is None and parse_deterministic(LIMIT, "2 crore") is None


@pytest.mark.parametrize("typed", ["50·000", "50_000", "50 , 000", "50 ,000"])
def test_an_odd_mark_between_the_groups_does_not_let_a_part_through(typed):
    text = f"Orders above {typed} need me"
    assert told(text, LIMIT, 50, "Orders above 50") is None and told(text, LIMIT, 50, "50") is None
    assert parse_deterministic(LIMIT, text) is None


@pytest.mark.parametrize("text,value", [("Limit-5000", 5000), ("limit—5,000", 5000), ("فوق-5000", 5000)])
def test_a_dash_right_after_a_word_is_no_minus(text, value):
    assert parse_deterministic(LIMIT, text) == {LIMIT.id: value} and told(text, LIMIT, value, text)["values"] == {LIMIT.id: value}


def test_two_numbers_with_a_period_between_them_stay_two():
    assert day_values("branch 5 2 months 300") == {5, 60, 300}  # what is left without the period is not "5 300"


@pytest.mark.parametrize("text", ["1010 123 456", "+971 50 123 4567", "050 123 4567", "055 123 456", "3000 1234 5600 003", "we have 3 branches 120 staff",
                                  "300012345600003 120 staff", "in 2025 500 orders", "12 3456"])
def test_a_code_or_a_phone_number_in_groups_is_no_amount_to_write_again(text):
    assert not unclear_number(text)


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
    assert parse_deterministic(LIMIT, "1.5.2026") is None and parse_deterministic(BRANCHES, "since 1.5.2026 we have 3") == {"branches": 3}


@pytest.mark.parametrize("run", ["1,", "1.", "1,,"])
def test_a_long_run_of_marks_is_read_quickly(run):
    def check(text):
        assert numbers(text) == [] and number_values(text) == set()

    assert times_longer(check, lambda size: run * (size * 5_000) + "1x") < 8


# ---- the partner-side read of 2026-12-24T23:23Z
ORDERS = CATALOG.get("q_po_threshold")


class Many(Port):
    """The AI at its limit of 60 facts, all with the same words."""
    def __init__(self, q, value, quote):
        fact = {"qid": q.id, "values": {q.keys[0]: value}, "quote": quote}
        self.reply = {"facts": [fact] * 60, "other_requests": []}


@pytest.mark.parametrize("again,tail,quote", [("1 ", "", "1"), ("1 ", "5 ", "5"), ("1 ", "", "1 " * 99 + "1"), ("ten ", "", "ten"), ("1.5 ", "", "5")])
def test_the_time_for_sixty_quotes_from_a_message_full_of_numbers_grows_with_it(again, tail, quote):
    """The cut places were looked up again for every place of a quote: half a second for one quote, 30 for a turn."""
    iv = Interviewer(CATALOG)
    assert times_longer(lambda text: tell(iv, iv.start("s1"), text, Many(BRANCHES, 1, quote)), lambda size: again * (size * 1000 // len(again)) + tail) < 8


LONG = ["0.99999999999999999", "9999999999999999", "12345678901234567", "1,000,000,000,000,000.5", "1.0000000000000001", "٠٫٩٩٩٩٩٩٩٩٩٩٩٩٩٩٩٩٩", "1000000000000000000"]


@pytest.mark.parametrize("text", LONG)
def test_a_number_of_more_than_15_digits_is_not_rounded_but_asked_again(text):
    assert numbers(text) == [] and number_values(text) == number_values(f"{text} thousand") == set()
    for q in (LIMIT, ORDERS, PERCENT, TERMS, BRANCHES):
        for said in (text, f"above {text}", f"{text} and 5", f"5, not {text}"):  # and the other number is not taken for it
            assert parse_deterministic(q, said) is None, said
    for claimed in (1, 1000, 10 ** 16, 1e18, float("0.99999999999999999")):
        assert not grounded(LIMIT, {LIMIT.id: claimed}, text) and told(f"Orders above {text} need me", LIMIT, claimed, text) is None


@pytest.mark.parametrize("text,value", [("999999999999999", 999999999999999), ("999,999,999,999.999", 999999999999.999), ("0.12345678901234", 0.12345678901234),
                                        ("0.9999999", 0.9999999), ("1000.1234567", 1000.1234567)])
def test_every_digit_up_to_15_is_kept(text, value):
    assert numbers(text) == [value] and number_values(text) == {value} and parse_deterministic(LIMIT, text) == {LIMIT.id: value}
    assert repr(value).rstrip("0").rstrip(".") == text.replace(",", "")
    assert told(f"Orders above SAR {text} need me", LIMIT, round(value) + 1, text) is None


def test_a_number_with_its_multiplier_is_exact():
    assert number_values("1.1 million") == {1100000} and number_values("0.07 thousand") == {70} and number_values("2.3 lakh") == {230000}
    assert number_values("4.35 hundred") == {435} and number_values("1.0000001 million") == {1000000.1}


@pytest.mark.parametrize("text,value", [("5-", 5), ("5000 -", 5000), ("SAR 5,000-", 5000), ("٥٠٠٠-", 5000), ("100%", 100), ("100 %", 100), ("١٠٠٪", 100), ("100 percent", 100),
                                        ("above 100 per cent", 100), ("100 بالمئة", 100), ("100 في المية", 100), ("0551234567", 551234567), ("0500123", 500123),
                                        ("PO 12345", 12345), ("PO: 12345", 12345), ("LPO #12345", 12345), ("invoice 12345", 12345), ("PO 12345.", 12345), ("#12345", 12345)])
def test_a_minus_a_percent_a_phone_number_and_a_document_number_are_no_order_limit(text, value):
    for q in (LIMIT, ORDERS):
        assert parse_deterministic(q, text) is None and told(text, q, value, text) is None
        assert "12345" in text or not grounded(q, {q.id: value}, text)


def test_what_looks_like_one_of_these_is_still_read():
    for text, value in (("0", 0), ("05", 5), ("0.5", 0.5), ("PO above 12345", 12345), ("PO 50,000", 50000), ("above 5000 - always", 5000), ("5000/-", 5000)):
        assert parse_deterministic(ORDERS, text) == {ORDERS.id: value}, text
    for text in ("10%", "10 percent", "10 بالمئة"):
        assert parse_deterministic(PERCENT, text) == {PERCENT.id: 10} and told(text, PERCENT, 10, text)["values"] == {PERCENT.id: 10}
    text = "Discounts above 10% and orders above 5,000 need me"
    assert told(text, LIMIT, 5000, "orders above 5,000")["values"] == {LIMIT.id: 5000} and told(text, LIMIT, 10, "above 10") is None
