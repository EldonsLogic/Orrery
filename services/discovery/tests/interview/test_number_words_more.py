"""WEB-062: the wordings of an amount that the partner-side read of #983 found: a point in front, a sum, a glued or misspelt word,
a count behind the amount. The whole amount is found or the question is asked again, and a part of it is never the answer."""
from __future__ import annotations

import pytest

from interview import number_vocabulary
from interview.extract import grounded, parse_deterministic, stated
from interview.number_words import number_values
from test_number_words import BAND, BRANCHES, CATALOG, LIMIT, PERCENT, told

SENTENCES = ("{}", "orders above {}", "Orders above {} need me", "الطلبات فوق {}، والباقي للمدير")


# (the amount as typed, its value or None for a question, what must never be listed)
@pytest.mark.parametrize("typed,value,never", [
    (".5 million", 500000, (5000000, 5, 1000000)), (".5m", 500000, (5000000, 5)), ("٫5 مليون", 500000, (5000000, 5, 1000000)), ("٫٥ مليون", 500000, (5000000, 5)), (".25 million", 250000, (25000000, 25)),
    ("$.5 million", 500000, (5000000,)), ("AED.5 million", None, (5000000, 500000, 1000000)), (",5 million", None, (5000000, 1000000)), (".5 thousand", 500, (5000,)), (".7,5 million", None, (7500000, 5000000)), (".1,000 million", None, (1000000000, 1000)),
    ("a million take away a quarter", 750000, (1000000, 250000)), ("a million riyals a year less a quarter", None, (1000000,)), ("a million riyals a year, less a quarter", None, (1000000,)),
    ("مليون ريال في السنة إلا ربع", None, (1000000,)), ("a million deduct a quarter", 750000, (1000000,)), ("a million without a quarter", 750000, (1000000,)), ("مليون بدون ربع", 750000, (1000000,)),
    ("مليون ريال سعودي في السنة ناقص خمسين ألف", None, (1000000, 50000)), ("a million riyals in a year minus 50,000", None, (1000000, 50000)), ("مليون ناقصة ربع", 750000, (1000000,)), ("مليون ينقص ربع", 750000, (1000000,)),
    ("a million plus 50 thousand", None, (1000000, 50000, 50)), ("a million + 50k", None, (1000000, 50000)), ("50k+10k", None, (50000, 10000)), ("a million plus a quarter", None, (1000000, 250000)), ("1 million riyals plus 50 thousand", None, (1000000, 50000)),
    ("1,000,000 + 50,000", None, (1000000, 50000)), ("مليون زائد خمسين ألف", None, (1000000, 50000)), ("مليون + ربع", None, (1000000,)), ("a million and another 50 thousand", None, (1000000, 50000)), ("1 thousand plus 500 per order", None, (1000, 500)),
    ("a million or two", None, (1000000, 2)), ("a million or 2", None, (1000000, 2)), ("a million or 7,5", None, (1000000, 5)), ("a million a year from Riyadh plus 200 thousand from Jeddah", None, (1000000, 200000)), ("fifty thousand or sixty", None, (50000, 60)), ("مليون أو اثنين", None, (1000000, 2)), ("مليون ولا اتنين", None, (1000000, 2)), ("خمسين ألف ولا ستين", None, (50000, 60)), ("50 ولا 60 ألف", None, (50, 60000)), ("50 thousand to 60", None, (50000, 60)),
    ("two dozen thousand", 24000, (1000, 2, 2000, 12)), ("a dozen thousand", 12000, (1000, 12)), ("dozens thousand", None, (1000, 12)), ("fivehundred thousand", 500000, (1000, 100000, 500)),
    ("fiftythousand", 50000, (50, 1000)), ("onehundredfifty thousand", 150000, (1000, 50000, 150)), ("one hundred andfifty thousand", 150000, (1000, 100, 50000)),
    ("fifteenthousandsixhundred", 15600, (100, 15000)), ("five hundredseven thousand", 507000, (500, 1000, 7000)),
    ("fivty five thousand", None, (5000, 5)), ("two hundred fiften", None, (200, 215)), ("thrity-five thousand", None, (5000, 5)), ("twnety five thousand", None, (5000,)), ("fiften thousand five hundred", None, (500, 1000)), ("خمسة وعشيرن ألف", None, (5, 1000)), ("خمسمية وعشرن ألف", None, (500, 1000)),
    ("thre hundred thousand", None, (100000, 1000)), ("thre hundred and fifty one", None, (51, 100)), ("fivve hundred and ten thousand", None, (10000, 110000)), ("عرين ألف ومئتين", None, (200, 1000)), ("خمسمييه وعشرين ألف", None, (20000, 1000)),
    ("the fiftieth thousand", None, (1000, 50)), ("fifty thousnd", None, (50,)), ("50 thousnd", None, (50,)), ("50 thousan", None, (50,)), ("50 tousand", None, (50,)), ("1.5 milloin", None, (1.5, 1)), ("2 milon", None, (2,)),
    ("one hundrd fifty thousand", None, (1, 50000)), ("one hundred fivty thousand", None, (1, 100, 1000)), ("fivty thousand", None, (1000,)), ("fifty odd thousand", None, (50, 1000)), ("fifty or so thousand", None, (50, 1000)),
    ("fifty\nthousand", None, (50, 1000)), ("خمسة\nألف", None, (5, 1000)), ("hundrd fifty thousand", None, (50, 50000)), ("a hundred or so thousand", None, (100, 1000)), ("umpteen thousand", None, (1000,)), ("50 thousandish", None, (50,)), ("خمسن ألف", None, (1000,)), ("مية وخمسيين ألف", None, (100, 1000)), ("2 ملوين", None, (2,)), ("خمسين تالاف", None, (50,)), ("خمسين أفل", None, (50,)),
    ("one oh five", None, (1, 5, 105)), ("fifty thousand point five", None, (50000, 5))])
def test_a_part_of_an_odd_wording_is_never_the_amount(typed, value, never):
    for text in (s.format(typed) for s in SENTENCES):
        assert number_values(text) == ({value} if value else set()), text
        for wrong in never:
            for quote in (typed, text, typed.split()[0], " ".join(typed.split()[-2:])):
                assert told(text, LIMIT, wrong, quote) is None and not grounded(LIMIT, {LIMIT.id: wrong}, text), (text, quote, wrong)
        assert parse_deterministic(LIMIT, text) is None and (not value or told(text, LIMIT, value, typed) == value), text


@pytest.mark.parametrize("text,limit,count", [
    ("above 50 thousand 2 managers approve", 50000, 2), ("above 50 thousand and 2 managers approve", 50000, 2), ("over 50k 2 signatures", 50000, 2), ("over 20 thousand 2 times", 20000, 2), ("20 thousand 15 per day", 20000, 15),
    ("10 thousand 15 employees", 10000, 15), ("fifty thousand and ten employees", 50000, 10), ("خمسين الف وعشر موظفين", 50000, 10), ("فوق خمسين ألف و 3 مدراء", 50000, 3), ("فوق 50 ألف توقيعين", 50000, None),
    ("above fifty thousand two managers sign", 50000, 2), ("5 thousand 3 employees sign", 5000, 3), ("over fifty thousand two of us sign", 50000, 2), ("above a million three directors sign", 1000000, 3), ("above five hundred 2 managers sign", 500, 2), ("فوق خمسمية 2 مدراء", 500, 2), ("above 50 thousand 12 approvers", 50000, 12), ("above 50 thousand or 2 managers", 50000, 2),
    ("فوق 50 ألف 2 توقيع", 50000, 2), ("50 thousand plus 2 signatures", 50000, 2), ("50,000 plus 5% VAT", 50000, 5), ("50,000 plus 5%", 50000, 5), ("above 50,000 riyals for my Cairo branch less 5% discount", 50000, None), ("50,000 + VAT", 50000, None), ("a million plus 15% tax", 1000000, 15), ("a million without 15% VAT", 1000000, 15)])
def test_a_count_behind_the_amount_leaves_the_limit_alone(text, limit, count):
    assert number_values(text) == {limit, *([count] if count else [])}
    for q in (LIMIT, CATALOG.get("q_po_threshold")):
        assert told(text, q, limit, text) == limit and grounded(q, {q.id: limit}, text)
        assert parse_deterministic(q, text) in (None, {q.id: limit})  # never the count


@pytest.mark.parametrize("text,values", [
    ("two thousand and ten employees", {2010}), ("2 thousand 500 employees", {2500}), ("2 thousand 50 people", {2050}), ("30 thousand 200 employees", {30200}), ("one hundred thousand five hundred employees", {100500}), ("50 thousand 500", {50500}), ("fifty thousand and ten", {50010}), ("a million and 50 thousand", {1050000}), ("مليون وربع", {1250000}),
    ("one thousand five hundred per order", {1500}), ("above two thousand five hundred managers approve", {2500}), ("above five hundred and fifty managers approve", {550}), ("two thousand and fifty per day", {2050}), ("twelve thousand and fifty per order", {12050}), ("twelve thousand and fifty VAT", {12050}), ("above twelve thousand and fifty managers approve", {12050}),
    ("above fifty thousand five hundred the owner approves", {50500}), ("one thousand five hundred tax", {1500}), ("above one thousand and twenty approvals are slow", {1020}), ("2 thousand 500 per day", {2500}),
    ("above thousand riyals", {1000}), ("limit is million", {1000000}), ("SAR thousand", {1000}), ("(thousand)", {1000}), ("مبلغ مليون", {1000000}), ("قيمته ألف", {1000}), ("الحد مليون", {1000000}), ("حدي مليون ونصف", {1500000}), ("سعره مليون", {1000000}), ("الميزانية تكون مليون", {1000000}), ("50 ألف محليا", {50000}),
    ("oh 50 thousand", {50000}), ("above a million riyals goes to me but half the orders go to Ali", {1000000}), ("I'm 45", {45}), ("above 50,000 call me on +966555123", {50000, 966555123}), ("the sixth 50 thousand", {50000}), ("حد ائتمان خمسين ألف", {50000}), ("the weight 50 thousand", {50000}), ("خمسين ألف بعدين", {50000}), ("كل شهرين 50 ألف", {50000}), ("above 50,000 every time. Subtract 10,000 for the deposit", {50000, 10000}), ("from 500 to a thousand", {500, 1000}), ("10 employees a million riyals", {10, 1000000}), ("after 30 days a thousand riyals", {30, 1000}),
    ("we sell for 5,000 in Riyadh thousand", {5000, 1000}), ("we sell for million", {1000000}), ("the million limit", {1000000}), ("threshold million", {1000000}), ("revenue million", {1000000}), ("roughly thousand", {1000}), ("the first million", {1000000}), ("between 10 thousand and million", {10000, 1000000}), ("we sell for مليون a year", {1000000}), ("a dozen branches", {12}), ("two dozen", {24}),
    ("we often sell for 50 thousand", {50000}), ("5 melons", {5}), ("10 there", {10}), ("50,000.5", {50000.5}), ("no.5 in line", {5}), ("50,000 ,5 branches", {50000, 5}), ("above 50,000. 5 branches", {50000, 5}),
    ("above 50,000 for sales plus 20,000 for purchases", {50000, 20000}), ("50 thousand or more", {50000}), ("a thousand or so", {1000}), ("50 thousand to me", {50000}), ("a million without me", {1000000}),
    ("from 5 thousand to 10 thousand", {5000, 10000}), ("above a million riyals goes to Sara but 50,000 goes to Ali", {1000000, 50000}), ("above 50,000 riyals. Then less than 10 a day", {50000, 10})])
def test_what_reads_right_already_stays(text, values):
    assert number_values(text) == values


def test_a_point_in_front_is_half_and_not_five():
    assert stated(PERCENT, "discounts above .5%") == {0.5} and not grounded(PERCENT, {PERCENT.id: 5}, "discounts above .5%")
    assert told("discounts above .5%", PERCENT, 5, ".5%") is None
    assert not stated(LIMIT, "-.5 million") and told("-.5 million", LIMIT, 500000, "-.5 million") is None  # below zero is no limit


def test_a_typed_answer_with_one_number_in_digits_is_still_the_answer():
    for q in (LIMIT, CATALOG.get("q_po_threshold")):
        assert parse_deterministic(q, "Any order above 75,000 needs my approval, I'm the owner.") == {q.id: 75000}
        assert parse_deterministic(q, "in one run above 50,000") == {q.id: 50000}
        assert parse_deterministic(q, "since 1.5.2026 orders above 3,000 need me") == {q.id: 3000}  # a date is no amount
    assert parse_deterministic(PERCENT, "خصم 10 ب المية") == {PERCENT.id: 10} and not stated(LIMIT, "خصم 10 ب المية")
    assert parse_deterministic(PERCENT, "10% for orders above 50k") == {PERCENT.id: 10} and parse_deterministic(PERCENT, "over 50k 2 managers") is None
    assert parse_deterministic(LIMIT, "fifty thousnd riyals, 2 managers sign") is None
    assert parse_deterministic(BRANCHES, "3 branches, 50k each") == {"branches": 3}  # only a limit is an amount


def test_the_other_questions_do_not_take_a_part_either():
    assert told("we have two dozen branches", BRANCHES, 24, "two dozen") == 24 and told("we have two dozen branches", BRANCHES, 2, "two") is None
    assert told("We are two thousand and ten employees", BAND, "10-50", "ten employees") is None


def test_a_very_long_word_is_not_spelled_out(monkeypatch):
    """Leaving out each letter in turn of a word of 20,000 letters would take 400 MB."""
    monkeypatch.setattr(number_vocabulary, "cuts", lambda *_: pytest.fail("spelled out"))
    assert not number_vocabulary.misspelt("lorem" * 4000)


# ---- the read of fe155f5f by Claude Sonnet 5.6
@pytest.mark.parametrize("text,values", [
    ("Orders above 50,000 need me, plus 20,000 for purchase orders", {50000, 20000}), ("above 50 thousand plus 20 thousand riyals for purchases", {50000, 20000}), ("فوق 50 ألف تحتاجني زائد 20 ألف للمشتريات", {50000, 20000}),
    ("Orders above 50,000 need me and we deduct 500 from commission", {50000, 500}), ("above 50 thousand need me and we deduct 5,000 from commission", {50000, 5000}), ("Orders above 50,000 need me and we subtract 2,000 for returns", {50000, 2000}),
    ("Orders above 50,000 need my approval, then deduct 500 from commission", {50000, 500}),
    ("Orders above 50 thousand until 31 December need me", {50000, 31}), ("above 50 thousand till 30 June", {50000, 30}), ("above 50 thousand until 31st of December", {50000}), ("above 50 thousand until 5 May", {50000, 5}), ("above 50 thousand till 5 may, then all", {50000, 5}),
    ("above 50 thousand or 100 units", {50000, 100}), ("above 50 thousand or 20 cartons", {50000, 20}),
    ("above 50 thousand plus 100 units", {50000, 100}), ("فوق 50 ألف حتى 31 ديسمبر", {50000, 31}), ("فوق 50 ألف إلى 5 رمضان", {50000, 5}), ("فوق 50 ألف او 100 قطعة", {50000, 100}), ("فوق 50 ألف أو 5 طن", {50000, 5}),
    ("bullion 50 thousand, silver 20 thousand", {50000, 20000}), ("pillion 50 thousand", {50000}), ("above 50 thousand riyals bullion", {50000}), ("50 thousand, bullion", {50000}), ("مليان 50 ألف", {50000}),
    ("above 50,000 SAR need me and we deduct 500 from commission", {50000, 500}), ("above 50,000 riyals need me but we subtract 500 for returns", {50000, 500}),
    ("above 50,000 need me unless we deduct 500 from commission", {50000, 500}), ("above 50,000 for all lessons and we deduct 500", {50000, 500}), ("a bullion order above 50 thousand", {50000}),
    ("silver 20 thousand and bullion 50 thousand", {50000, 20000}), ("silver 20 thousand, bullion 50 thousand", {50000, 20000}), ("minion 50 thousand", {50000}), ("above 50,000 need me and deduct 500 from commission", {50000, 500})])
def test_a_second_figure_a_date_and_a_real_word_leave_the_limit_alone(text, values):
    assert stated(LIMIT, text) == values and grounded(LIMIT, {LIMIT.id: 50000}, text)


@pytest.mark.parametrize("text", ["a million or two may need me", "a million or 2 may need me", "50 thousand till 60", "50 ألف حتى 60", "a million a year deduct a quarter", "a million riyals a year deduct a quarter",
                                  "a million deduct 50 thousand", "a million a year subtract 50,000", "a million plus 50 thousand", "a million minus 100 units", "fort thousand",
                                  "20 thousand to 30 may need me", "20 thousand till 40 june", "20 thousand to 30 separate orders", "a million or two december", "above 50,000 and we take away a quarter", "above 50,000 for the Cairo branch deduct a quarter", "above 50,000 for the Cairo branch deduct half"])
def test_the_rules_around_them_still_ask(text):
    assert number_values(text) == set()


# ---- the read of 048a27ce by Claude Sonnet 5.6
@pytest.mark.parametrize("text", ["2 bullion", "two bullion", "2-bullion", "2 pillion", "2 minion", "2 مليان", "above 50 thousand bullion orders", "50 fort", "fort five thousand", "fort 50 thousand",
                                  "50,000 riyals and we deduct 500", "50,000 Saudi riyals and we deduct 500", "50,000$ and we deduct 500", "a million SAR and we subtract 500 from commission",
                                  "a million riyals minus what we deduct 500", "a million riyals less whatever they subtract 500", "a million riyals minus fees and we deduct 500",
                                  "a million riyals take away what we deduct 500", "a million riyals except what we deduct 500", "a million riyals except whatever they subtract 500", "a million riyals from which we will deduct 500"])
def test_a_word_like_billion_behind_a_number_and_something_deducted_are_asked_again(text):
    assert stated(LIMIT, text) == set() and parse_deterministic(LIMIT, text) is None
