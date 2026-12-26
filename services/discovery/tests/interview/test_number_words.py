"""WEB-062: an amount in words, in digits with a word, and in Arabic words. The whole amount is found, a part of it never is, and
a wording with two readings gives no amount: the question is asked again."""
from __future__ import annotations

import random
import time

import pytest

from interview import Interviewer
from interview.catalog import load_catalog
from interview.extract import grounded, number_spans, parse_deterministic, stated
from interview.free_text import _places, _word_spans, supported, tell
from interview.number_vocabulary import misspelt
from interview.number_words import day_values, number_values, read

CATALOG = load_catalog()
LIMIT, ORDERS, PERCENT = CATALOG.get("q_sales_order_threshold"), CATALOG.get("q_po_threshold"), CATALOG.get("q_discount_threshold")
BRANCHES, TERMS, BAND = CATALOG.get("q_branches"), CATALOG.get("q_customer_terms"), CATALOG.get("q_size_band")


class Port:
    def __init__(self, *facts):
        self.reply = {"facts": [{"qid": q.id, "values": {q.keys[0]: v}, "quote": w} for q, v, w in facts], "other_requests": []}

    def extract(self, request):
        return self.reply


def times_longer(run, text):
    """How much longer `run(text(4 * n))` takes than `run(text(n))`: about 4 times when the work grows with the text, about 16 when it
    grows with its square. Both are measured in turn on the same machine, so a busy one slows both and the answer stays."""
    best = [float("inf")] * 2
    for _ in range(4):
        for i, size in enumerate((1, 4)):
            for known in (read, number_spans, _word_spans, misspelt):
                known.cache_clear()
            start = time.process_time()
            run(text(size))
            best[i] = min(best[i], time.process_time() - start)
    return best[1] / best[0]


def told(text, q, value, quote):
    iv = Interviewer(CATALOG)
    s = iv.start("s1")
    tell(iv, s, text, Port((q, value, quote)))
    return (s.answers.get(q.id) or {}).get("values", {}).get(q.keys[0])


# (the amount as a judge would type it, what it is, readings of a part of it that must never be listed)
AMOUNTS = [
    ("one hundred and fifty thousand", 150000, {"one hundred": 100, "fifty thousand": 50000, "fifty": 50, "hundred and fifty": 150}),
    ("a hundred and fifty thousand", 150000, {"a hundred": 100, "fifty thousand": 50000}),
    ("one hundred fifty thousand", 150000, {"one hundred": 100, "fifty thousand": 50000}),
    ("One Hundred and Fifty Thousand", 150000, {"Fifty Thousand": 50000}),
    ("one-hundred-and-fifty thousand", 150000, {"fifty thousand": 50000}),
    ("hundred and fifty thousand", 150000, {"fifty thousand": 50000}),
    ("one hundred thousand", 100000, {"one hundred": 100, "hundred thousand": 100000, "one": 1}),
    ("a hundred thousand", 100000, {"a hundred": 100}),
    ("seventy five thousand", 75000, {"five thousand": 5000, "seventy": 70, "seventy five": 75}),
    ("seventy-five thousand", 75000, {"five thousand": 5000, "seventy-five": 75}),
    ("fifty thousand", 50000, {"fifty": 50}),
    ("fifteen thousand", 15000, {"fifteen": 15}),
    ("two hundred and twenty five thousand", 225000, {"twenty five thousand": 25000, "five thousand": 5000, "two hundred": 200}),
    ("one hundred and twenty-five thousand five hundred", 125500, {"five hundred": 500, "one hundred and twenty-five thousand": 125000}),
    ("two thousand five hundred", 2500, {"two thousand": 2000, "five hundred": 500}),
    ("twenty five hundred", 2500, {"five hundred": 500}),
    ("two and a half million", 2500000, {"half million": 500000, "two": 2}),
    ("2 and a half million", 2500000, {"2": 2, "half million": 500000}),
    ("one and a half million", 1500000, {"one": 1, "half million": 500000}),
    ("a million and a half", 1500000, {"a million": 1000000}),
    ("two million and a half", 2500000, {"two million": 2000000}),
    ("half a million", 500000, {"a million": 1000000, "million": 1000000}),
    ("a quarter of a million", 250000, {"a million": 1000000}),
    ("one point five million", 1500000, {"five million": 5000000, "one": 1}),
    ("1.5 million", 1500000, {"1.5": 1.5, "1": 1, "5 million": 5000000}),
    ("1.5m", 1500000, {"1.5": 1.5}),
    ("1 million 200 thousand", 1200000, {"1 million": 1000000, "200 thousand": 200000}),
    ("one million two hundred and fifty thousand", 1250000, {"one million": 1000000, "two hundred and fifty thousand": 250000, "fifty thousand": 50000}),
    ("one million and two hundred thousand", 1200000, {"one million": 1000000, "two hundred thousand": 200000}),
    ("150 thousand", 150000, {"150": 150}), ("150k", 150000, {"150": 150}), ("50 grand", 50000, {"50": 50}), ("2½ million", 2500000, {"2": 2}),
    ("a hundred and 50 thousand", 150000, {"50 thousand": 50000, "a hundred": 100}),
    ("مئة وخمسون ألف", 150000, {"مئة": 100, "خمسون ألف": 50000, "وخمسون ألف": 50000, "مئة وخمسون": 150}),
    ("مية وخمسين ألف", 150000, {"مية": 100, "خمسين ألف": 50000, "وخمسين ألف": 50000}),
    ("مائة وخمسين ألفًا", 150000, {"خمسين ألفًا": 50000}),
    ("مئة و خمسون ألف", 150000, {"خمسون ألف": 50000}),
    ("مية و50 ألف", 150000, {"50 ألف": 50000}),
    ("مئة ألف", 100000, {"مئة": 100}),
    ("مئة وخمسة وعشرين ألف", 125000, {"خمسة وعشرين ألف": 25000, "عشرين ألف": 20000, "مئة وخمسة": 105}),
    ("خمسة وسبعين ألف", 75000, {"سبعين ألف": 70000, "خمسة": 5, "خمسة وسبعين": 75}),
    ("خمسين ألف", 50000, {"خمسين": 50}), ("الخمسين ألف", 50000, {"الخمسين": 50}), ("بمية وخمسين ألف", 150000, {"خمسين ألف": 50000}),
    ("خمسة عشر ألف", 15000, {"عشر ألف": 10000, "خمسة": 5}), ("خمستاشر ألف", 15000, {"خمستاشر": 15}),
    ("مئتي ألف", 200000, {"مئتي": 200}), ("ميتين وخمسين ألف", 250000, {"خمسين ألف": 50000, "ميتين": 200}),
    ("ثلاثمئة ألف", 300000, {"ثلاثمئة": 300}), ("ثلاث مئة ألف", 300000, {"مئة ألف": 100000, "ثلاث": 3}), ("خمسمية ألف", 500000, {"خمسمية": 500}),
    ("مليون ونصف", 1500000, {"مليون": 1000000}), ("مليون ونص", 1500000, {"مليون": 1000000}), ("مليونين ونصف", 2500000, {"مليونين": 2000000}),
    ("نص مليون", 500000, {"مليون": 1000000}), ("ربع مليون", 250000, {"مليون": 1000000}), ("ثلاثة ملايين", 3000000, {"ثلاثة": 3}),
    ("مليون ومئتين ألف", 1200000, {"مليون": 1000000, "مئتين ألف": 200000}), ("ألف وخمسمية", 1500, {"ألف": 1000, "خمسمية": 500}),
    ("١٥٠ ألف", 150000, {"١٥٠": 150}), ("1.5 مليون", 1500000, {"1.5": 1.5}), ("٢ مليون ونص", 2500000, {"٢ مليون": 2000000}),
]
SENTENCES = ["Any sales order above {} needs my approval", "orders over {}, please", "{}"]
ARABIC = ["أي طلب بيع فوق {} يحتاج موافقتي", "الطلبات فوق {}، من فضلك", "{}"]


@pytest.mark.parametrize("typed,value,parts", AMOUNTS)
def test_the_whole_amount_is_taken_and_a_part_of_it_never_is(typed, value, parts):
    assert len(AMOUNTS) >= 40
    assert number_values(typed) == {value}
    for sentence in ARABIC if "\u0621" <= typed.strip("١٢٣٤٥٦٧٨٩٠. 0123456789")[0] <= "\u064a" else SENTENCES:
        text = sentence.format(typed)
        for q in (LIMIT, ORDERS):
            assert told(text, q, value, typed) == told(text, q, value, text) == value, text
            assert grounded(q, {q.keys[0]: value}, text)
            for quote, part in parts.items():
                if part != value:
                    for words in (quote, typed, text):  # the AI points at the part, or at the whole and says the part
                        assert told(text, q, part, words) is None, (text, words, part)
                    assert not grounded(q, {q.keys[0]: part}, text) and not supported(q, {q.keys[0]: part}, typed, text)
            assert parse_deterministic(q, text) is None  # without the AI it is asked again


@pytest.mark.parametrize("typed,never", [
    ("one million five hundred", (1000000, 500, 1000500, 1500000)), ("مليون وخمسمية", (1000000, 500, 1000500, 1500000)), ("one fifty thousand", (1, 50000, 150000)),
    ("two or three hundred thousand", (2, 300000)), ("50 to 60 thousand", (50, 60000)), ("5-10 thousand", (5, 10000)), ("between fifty and one hundred thousand", (50, 100000)),
    ("من خمسين لمية ألف", (50, 100000)), ("one million, two hundred thousand", (1000000, 200000)), ("two thousand, five hundred", (2000, 500)),
    ("one hundred, fifty thousand", (100, 50000)), ("three quarters of a million", (3, 1000000)), ("1/2 million", (1, 2, 2000000)), ("a few thousand", (1000,)), ("كام ألف", (1000,)),
    ("two and half a million", (2, 1000000, 500000, 2500000)), ("a million and half a million", (1000000, 500000, 1500000)),
    ("one hundred and a half million", (100, 500000, 1000000, 100500000)), ("1.5 and a half million", (1.5, 500000, 1000000, 2000000)), ("hundreds thousand", (1000, 100000)),
    ("7,5 million", (7, 5, 75, 5000000, 7500000)), ("hundred thousand and a half", (100000, 100500, 150000))])
def test_a_wording_with_two_readings_gives_no_amount(typed, never):
    for text in (typed, f"orders above {typed} need me"):
        assert not number_values(text) & set(never), text
        for value in never:
            for quote in (typed, *typed.replace(",", "").split(), *typed.split(" and "), " ".join(typed.split()[-2:]), " ".join(typed.split()[-3:])):
                assert told(text, LIMIT, value, quote) is None and not grounded(LIMIT, {LIMIT.id: value}, text), (quote, value)


@pytest.mark.parametrize("typed", ["123456789012345 thousand", "1,234,567,890.12345 million", "999999999999 million", "9999999 billion", "0.123456789012345 hundred thousand and 5 cents",
                                   "123456789012345 ألف"])
def test_a_product_of_more_than_15_digits_is_asked_again(typed):
    assert not [v for v in number_values(typed) if v > 5000]
    value = 123456789012345000
    assert told(f"above {typed}", LIMIT, value, typed) is None and not grounded(LIMIT, {LIMIT.id: value}, typed)


def test_up_to_15_digits_the_product_is_exact():
    for typed, value in (("999,999.99 thousand", 999999990), ("123456789012 thousand", 123456789012000), ("1.23456789 million", 1234567.89), ("999 billion", 999 * 10 ** 9)):
        assert number_values(typed) == {value} and supported(LIMIT, {LIMIT.id: value}, typed, f"above SAR {typed}"), typed


@pytest.mark.parametrize("text,values", [
    ("We have three branches and fifty people", {3, 50}), ("Orders above fifty thousand and ten percent discounts", {50000, 10}),
    ("above 50 thousand and 3 branches", {50000, 3}), ("above 50 thousand and 120 employees", {50000, 120}), ("fifty thousand, ten percent", {50000, 10}),
    ("between fifty thousand and two million", {50000, 2000000}), ("between 500k and 1m", {500000, 1000000}), ("100 thousand, 50 thousand", {100000, 50000}),
    ("in 2025 five hundred orders", {2025, 500}), ("10% and 50 thousand", {10, 50000}), ("one hundred and fifty employees", {150}), ("one or two branches", {1, 2}),
    ("ثلاثة فروع وأربعين موظف", {3, 40}), ("فوق خمسين ألف وعشرة فروع", {50000, 10}), ("بين 50,000 و 100,000", {50000, 100000}), ("خصم فوق عشرة بالمية وطلب فوق خمسين ألف", {10, 50000}),
    ("لست متأكد", set()), ("لستة الأسعار", set()), ("يوم الاثنين", set()), ("a lot of orders", set()), ("thousands of orders", set()),
    ("above 50,000 K.S.A. branches", {50000}), ("fifty thousand\nten branches", {50000, 10}), ("orders above 20,000 to 50 thousand", {20000, 50000})])
def test_two_numbers_in_one_sentence_stay_two(text, values):
    assert number_values(text) == values


@pytest.mark.parametrize("text,q,value,quote", [
    ("Discounts above two and a half percent", PERCENT, 2.5, "two and a half percent"), ("خصم فوق خمسة ونص بالمية", PERCENT, 5.5, "خمسة ونص بالمية"),
    ("We have thirty-five branches", BRANCHES, 35, "thirty-five branches"), ("customers pay in forty five days", TERMS, 45, "forty five days"),
    ("customers pay in one hundred and twenty days", TERMS, 120, "one hundred and twenty days"), ("customers pay in two months", TERMS, 60, "two months"),
    ("يدفع العملاء خلال شهر ونصف", TERMS, 45, "شهر ونصف"), ("a month and a half", TERMS, 45, "a month and a half")])
def test_the_same_reading_for_the_other_number_questions(text, q, value, quote):
    assert told(text, q, value, quote) == value and grounded(q, {q.keys[0]: value}, text)
    for wrong in (30, 2, 20, 5, 50, 100, 1):
        assert wrong == value or told(text, q, wrong, quote) is None and not grounded(q, {q.keys[0]: wrong}, text)


def test_the_size_of_the_staff_is_read_from_the_whole_number():
    assert told("We are one hundred and fifty people", BAND, "50-100", "one hundred and fifty people") is None
    assert day_values("شهر ونصف") == {45} and day_values("half a month") == {15} and day_values("one hundred and twenty days") == {120}


@pytest.mark.parametrize("head,again,tail", [("above 7; 100 ", "000 ", ""), ("above 7; 100 ", "000 ", "-"), ("above 7; ", "7,777,", ""), ("", "100 000 ", ""), ("100 ", "000 ", ""), ("", "1,000 ", ""), ("", "one hundred and ", ""), ("", "وخمسين ", ""),
                                             ("", "million ", ""), ("", "1 or ", ""), ("", "one million ", ""), ("", "-1 ", ""), ("", "5% ", ""), ("100 ", "000 ", "-"), ("", "a ", ""), ("", "half a ", ""), ("", "ل", ""), ("", "1-", ""),
                                             ("", "fifty odd ", ""), ("", "thousnd ", ""), ("", "a million plus ", ""), ("a million", " riyals less", ""), ("", "fifty", ""), ("", ".5 ", ""), ("", "million or two ", "")])
def test_the_time_for_sixty_facts_grows_with_the_message_and_not_with_its_square(head, again, tail):
    """A run like "100 000 000 ..." was read again from each of its groups for every fact: 7.8 s for a message of 4,000 characters."""
    iv = Interviewer(CATALOG)

    def turn(text):
        tell(iv, iv.start("s1"), text, Port(*[(LIMIT, 100, text[:7].strip() or "a")] * 30, *[(ORDERS, 1, text[:290].strip())] * 30))

    assert times_longer(turn, lambda size: head + again * (size * 1000 // len(again)) + tail) < 8


@pytest.mark.parametrize("text,values", [
    ("1. 10K 2. 15% 3. 10 branches", {1, 10000, 2, 15, 3, 10}), ("1) fifty thousand 2) 15%", {1, 50000, 2, 15}),
    ("above 50 thousand 500. Discounts too", {50500}), ("five hundred and 15 percent", {500, 15}), ("five hundred and fifteen percent", {500, 15}),
    ("خمسمية و ٢٠ بالمية", {500, 20}), ("one hundred and ten percent", {110}), ("1. five hundred 2. 15%", {1, 500, 2, 15}), ("five hundred 15", {515}), ("one hundred and two hundred", {100, 200}), ("مئة وثلاث مئة", {100, 300}),
    ("2 hundred and fifty thousand", {250000}), ("fifty thousand, ten", {50000, 10}), ("1500 and 2 million", {1500, 2000000}),
    ("branch 5 50 thousand", {5, 50000}), ("10% and 50 thousand", {10, 50000}), ("ten percent, 50 thousand", {10, 50000}), ("from 500 to 1 thousand", {500, 1000}), ("500-2 thousand", {500, 2000}),
    ("من 500 إلى 2 ألف", {500, 2000}), ("50 to 60 thousand", set()), ("50-60 thousand", set()), ("من 50 إلى 60 ألف", set())])
def test_a_list_number_and_a_range_are_not_part_of_the_amount(text, values):
    assert number_values(text) == values


def test_a_quote_never_starts_or_ends_inside_a_number():
    text = "sales above one hundred and fifty thousand, purchases above fifty thousand"
    found = {quote: [text[a:b] for a, b in _places(quote, text)] for quote in (
        "one hundred and fifty thousand", "sales above", "fifty thousand", "one hundred", "above one hundred and fifty", "hundred and")}
    assert found == {"one hundred and fifty thousand": ["one hundred and fifty thousand"], "sales above": ["sales above"],
                     "fifty thousand": ["fifty thousand"], "one hundred": [], "above one hundred and fifty": [], "hundred and": []}
    assert next(_places("fifty thousand", text))[0] == text.rindex("fifty")


def test_a_code_is_no_amount_and_a_part_is_none_without_the_ai():
    assert not grounded(LIMIT, {LIMIT.id: 2031}, "see INV2031") and grounded(LIMIT, {LIMIT.id: 2031}, "above 2031")
    assert parse_deterministic(LIMIT, "one hundred 5") is None and parse_deterministic(LIMIT, "105") == {LIMIT.id: 105}


# ---- something taken away
@pytest.mark.parametrize("typed,value,whole", [
    ("مليون إلا ربع", 750000, 1000000), ("مليون الا ربع", 750000, 1000000), ("مليون ريال إلا ربع", 750000, 1000000), ("ألف إلا ربع", 750, 1000), ("a million less a quarter", 750000, 1000000),
    ("a million, less a quarter", 750000, 1000000), ("a million but a quarter", 750000, 1000000), ("a million, but a quarter", 750000, 1000000), ("a million (less a quarter)", 750000, 1000000),
    ("one million dirhams, less a quarter", 750000, 1000000), ("a million and less a quarter", 750000, 1000000), ("مليون، إلا ربع", 750000, 1000000), ("مليون ريال، إلا ربع", 750000, 1000000), ("مليون , الا ربع", 750000, 1000000),
    ("مليون، إلا خمسين ألف", None, 1000000), ("مليون، ناقص خمسين ألف", None, 1000000), ("a million, less 50,000", None, 1000000), ("a million but 50 thousand", None, 1000000), ("a million, minus 50,000", None, 1000000),
    ("a million - less 10%", None, 1000000), ("a million but 10%", None, 1000000), ("a million but 10% need me", None, 1000000), ("a million but 10% of that", None, 1000000), ("a million, but less a quarter", 750000, 1000000), ("a million, but a half day later", None, 1000000),
    ("50,000, minus whatever he owes", None, 50000), ("50,000 less whatever he owes", None, 50000), ("a million but 50,000 need me", None, 1000000), ("50,000, minus VAT", None, 50000), ("50,000, less the discount", None, 50000), ("a million, but half the orders", None, 1000000),
    ("مليون إلا ربع ساعة", None, 1000000), ("مليون إلا ربع الطلبات", None, 1000000), ("a million except a third", None, 1000000), ("a million, less a tenth", None, 1000000), ("مليون إلا الربع", None, 1000000), ("مليون، إلا الثلث", None, 1000000),
    ("one million riyals less a quarter", 750000, 1000000), ("مليون إلا ثلث", None, 1000000), ("2 مليون إلا ربع", None, 2000000), ("مليون إلا ربع مليون", None, 1000000),
    ("مليون إلا خمسين ألف", None, 1000000), ("مليون ريال سعودي إلا خمسين ألف", None, 1000000), ("مليون إلا شوية", None, 1000000), ("مليون ناقص خمسين ألف", None, 1000000),
    ("مليون تقريبا إلا ربع", None, 1000000), ("1,000,000 ناقص 50,000", None, 1000000), ("مية ألف إلا خمسة آلاف", None, 100000), ("one million less 50 thousand", None, 1000000),
    ("one million minus 50,000", None, 1000000), ("a million Saudi riyals less 50,000", None, 1000000), ("a million less 10%", None, 1000000), ("a million less a quarter of that", None, 1000000),
    ("50,000 short of a million", None, 1000000), ("just short of a million", None, 1000000), ("just under a million", None, 1000000), ("50,000 less discount", None, 50000), ("50,000 AED minus VAT", None, 50000), ("less a million", None, 1000000), ("50,000 less 3 orders", None, 50000), ("مليون ر.س إلا ربع", 750000, 1000000), ("مليون د.إ إلا ربع", 750000, 1000000), ("a million less a quarter percent", None, 1000000)])
def test_an_amount_with_something_taken_away_is_never_the_full_amount(typed, value, whole):
    for text in (typed, f"orders above {typed}", f"الطلبات فوق {typed}، والباقي للمدير"):
        assert number_values(text) == ({value} if value else set()), text
        for wrong in {whole, 50000, 250000, 5000, 10} - {value}:
            assert told(text, LIMIT, wrong, typed) is None and told(text, LIMIT, wrong, text) is None and not grounded(LIMIT, {LIMIT.id: wrong}, text), (text, wrong)
        assert parse_deterministic(LIMIT, text) is None and (not value or told(text, LIMIT, value, typed) == value)


@pytest.mark.parametrize("text", [
    "less than 50,000", "أقل من 50000", "less than fifty thousand", "أقل من خمسين ألف", "no less than 50,000", "under 50,000", "50,000 or less", "50000 فأقل", "above 50,000 it takes less time",
    "لا أحد يوافق على أكثر من 50000 إلا أنا", "فوق 50000 ريال لا يمر إلا بموافقتي", "كل ما فوق 50000 ريال إلا الخصومات", "nothing above 50,000 passes unless I agree", "orders above 50,000 less than 100,000 go to Sara",
    "above 50,000, but we also sell online", "above 50,000 but a manager signs first", "above 50,000, less is fine", "above 50,000, less goes to Sara", "50,000 and less", "above 50,000. Less a problem than before",
    "above 50,000, but 3 branches ask me first", "above 50,000 but less than a million goes to Sara", "above 50,000, but a million goes to Sara", "above 50,000, but 10% discounts go to Sara", "above 50,000 but one manager of Sara can sign", "above 50,000, but two partners sign for Sara", "above 50,000 but one of us calls Sara", "فوق 50000 إلا 10% discounts of Sara", "above 50,000 except Sara", "فوق 50000، إلا الخصومات", "فوق 50000، إلا أنا", "فوق 50000 ريال توصلني إلا 3 عملاء"])
def test_a_rule_or_an_exception_takes_nothing_away(text):
    assert 50000 in stated(LIMIT, text) and grounded(LIMIT, {LIMIT.id: 50000}, text)
    assert "عملاء" in text or "Sara" in text or "branches" in text or "أنا" in text or "fifty" in text or "خمسين" in text or parse_deterministic(LIMIT, text) == {LIMIT.id: 50000}


# ---- a short word behind the number
@pytest.mark.parametrize("typed", ["1.5 mil", "1.5mil", "1.5 Mil", "1.5 MIL", "1.5 mill", "1.5 م", "1.5م", "1.5 مل", "50 ك", "50 thou", "50 tho", "50 thous", "50 xo", "50,000 xo", "50 هع", "50 thousand xo", "fifty mil", "1.5 mm", "1.5 MM", "1.5 ml", "50 th"])
def test_a_short_word_nobody_knows_behind_a_number_is_asked_again(typed):
    n = {"50 thousand xo": 50000, "fifty mil": 50}.get(typed) or float(typed.split()[0].rstrip("milMILم").replace(",", ""))
    for text in (typed, f"orders above {typed} need me", f"الطلبات فوق {typed}"):
        assert told(text, LIMIT, n, typed) is None and not grounded(LIMIT, {LIMIT.id: n}, text) and parse_deterministic(LIMIT, text) is None, text


@pytest.mark.parametrize("text,value", [
    ("2 mln", 2000000), ("3 mn", 3000000), ("2mln", 2000000), ("500 AED", 500), ("500 aed", 500), ("500 dhs", 500), ("500 or more", 500), ("500 to me", 500), ("500 is my limit", 500), ("500 per order", 500),
    ("500 max", 500), ("50,000 the CEO signs", 50000), ("500 ج", 500), ("500 ر.س", 500), ("500 د.إ", 500), ("500 في الشهر", 500), ("500 من غيري", 500), ("500 بس", 500), ("500 او اكثر", 500),
    ("50,000 م. سالم يوافق", 50000), ("500 LE", 500), ("50,000 inc VAT", 50000), ("50,000 ex VAT", 50000), ("50,000 inc. VAT", 50000), ("50,000 ex. VAT", 50000), ("50,000 incl VAT", 50000), ("50,000 excl. VAT", 50000),
    ("50,000 exc VAT", 50000), ("50 thousand ex VAT", 50000), ("500 Inc. VAT", 500), ("1,000.50 مو من صلاحيته", 1000.5), ("50,000 cad", 50000), ("500 GEL", 500), ("50,000 pkr", 50000), ("500, I sign", 500), ("500. ok", 500), ("500 ريال", 500)])
def test_a_known_word_behind_a_number_is_no_question(text, value):
    assert told(f"above {text}", LIMIT, value, text) == value and grounded(LIMIT, {LIMIT.id: value}, text)


def test_a_percent_written_apart_and_a_word_with_vowel_marks_are_read():
    for text in ("خصم 10 ب المية", "خصم 10 ف المية", "خصم 10 بُالمية"):
        assert grounded(PERCENT, {PERCENT.id: 10}, text), text
    assert grounded(LIMIT, {LIMIT.id: 500}, "فوق 500 مُوافقتي لازمة") and parse_deterministic(LIMIT, "Above 50,000 B2B only") == {LIMIT.id: 50000}
    assert parse_deterministic(LIMIT, "in one run above 50,000") == {LIMIT.id: 50000}


# ---- random amounts, written out by a second piece of code
EN = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
EN10 = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
AR = "_ واحد اثنين ثلاثة أربعة خمسة ستة سبعة ثمانية تسعة عشرة".split()
AR10 = "_ _ عشرين ثلاثين أربعين خمسين ستين سبعين ثمانين تسعين".split()
AR100 = "_ مئة مئتين ثلاثمئة أربعمئة خمسمئة ستمئة سبعمئة ثمانمئة تسعمئة".split()


def english(n, r):
    out = []
    for size, name in ((10 ** 6, "million"), (1000, "thousand"), (1, "")):
        part, n = divmod(n, size)
        if part:
            words, (h, rest) = [], divmod(part, 100)
            if h:
                words.append(f"{EN[h]} hundred")
            if rest:
                words += ["and"] * (bool(h) and r.random() < .6) + [EN[rest] if rest < 20 else EN10[rest // 10] + (r.choice(" -") + EN[rest % 10] if rest % 10 else "")]
            out.append(" ".join([*words, name]).strip())
    return " ".join(out)


def arabic(n, r):
    out = []
    for size, (one, two, few) in ((10 ** 6, ("مليون", "مليونين", "ملايين")), (1000, ("ألف", "ألفين", "آلاف")), (1, ("", "", ""))):
        part, n = divmod(n, size)
        if part and size > 1 and part < 3:
            out.append((one, two)[part - 1])
        elif part:
            h, rest = divmod(part, 100)
            words = [AR100[h]] * bool(h)
            if rest > 19:
                words += [AR[rest % 10]] * bool(rest % 10) + [AR10[rest // 10]]
            elif rest > 10:
                words.append({11: "أحد عشر", 12: "اثني عشر"}.get(rest) or AR[rest - 10] + " عشر")
            elif rest:
                words.append(AR[rest])
            out.append(" و".join(words) + (f" {few if 2 < part < 11 else one}" if size > 1 else ""))
    return " و".join(out)


@pytest.mark.parametrize("write,sentence", [(english, "Any order above {} needs me"), (arabic, "أي طلب فوق {} يحتاج موافقتي")])
def test_random_amounts_are_read_whole_or_asked_and_no_part_can_be_quoted(write, sentence):
    r = random.Random(983)
    for _ in range(400):
        n = r.choice([r.randrange(1, 1000), r.randrange(1, 10 ** 6), r.randrange(1, 1000) * 1000, r.randrange(1, 10 ** 9), r.randrange(1, 10 ** 6) * 1000])
        typed = write(n, r)
        text, words = sentence.format(typed), typed.split()
        two_readings = n > 10 ** 6 and 0 < n % 10 ** 6 < 1000  # "one million five hundred"
        assert number_values(text) == (set() if two_readings else {n}), text
        for a in range(len(words)):
            for b in range(a + 1, len(words) + 1):
                quote = " ".join(words[a:b])
                for part in number_values(quote) - {n}:
                    assert not any(supported(LIMIT, {LIMIT.id: part}, quote, text) for _ in _places(quote, text)), (text, quote, part)


@pytest.mark.parametrize("write,sentence", [
    (english, "Discounts above {0} percent and orders above {1} need me"), (english, "Orders above {1}, discounts above {0}%"), (english, "Orders above {1} and {0} percent discounts"),
    (english, "{0} branches, and orders above {1}"), (english, "between {1} and {2}"), (arabic, "خصم فوق {0} بالمية وطلب فوق {1}"), (arabic, "طلب فوق {1} وخصم فوق {0} في المية"),
    (arabic, "عندنا {0} فروع والطلبات فوق {1}"), (arabic, "بين {1} و{2}")])
def test_two_random_amounts_in_a_sentence_never_run_together(write, sentence):
    r = random.Random(62)
    for _ in range(200):
        small, amount = r.randrange(1, 100), r.randrange(2, 1000) * 1000
        larger = amount + r.randrange(1, 900) * 1000
        text = sentence.format(write(small, r), write(amount, r), write(larger, r))
        assert number_values(text) == ({amount, larger} if "{2}" in sentence else {small, amount}), text
