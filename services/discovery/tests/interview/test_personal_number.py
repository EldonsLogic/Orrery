"""WEB-062: an Emirates ID has as many digits as a VAT number and is personal. No reader takes one as a registration number, and no AI sees
one. The numbers are made up."""
import json
import re
import time
import unicodedata

import pytest

from interview import Interviewer, load_catalog
from interview.catalog import ValueRejected, validate_values, without_personal
from interview.free_text import REGISTRATION, hide_registration, tell

IDS = ["784199012345671", "784-1990-1234567-1", "784 1990 1234567 1", "784.1990.1234567.1", "784/1990/1234567/1", "784_1990_1234567_1", "784 - 1990 - 1234567 - 1",
       "784–1990–1234567–1", "7841990 1234567 1", "٧٨٤١٩٩٠١٢٣٤٥٦٧١", "٧٨٤-١٩٩٠-١٢٣٤٥٦٧-١", "۷۸۴۱۹۹۰۱۲۳۴۵۶۷۱", "784\u200b1990\u200f1234567\u200b1",
       "784,1990,1234567,1", "٧٨٤، ١٩٩٠، ١٢٣٤٥٦٧، ١", "784: 1990: 1234567: 1", "784 (1990) 1234567-1", "784     1990     1234567     1"]
# What a person may type between the groups, copy from a card or a table, or get from a sheet that writes 1,000 for 1000.
BETWEEN = [",", ", ", " , ", "،", "، ", "٬", ":", ": ", ";", "; ", "؛", "|", " | ", "\\", "*", "+", " + ", " +", "=", "~", "'", '"', "•", "·", "ـ", "…", "⁄", "−", "，", "：", ") (", "] [",
           "    ", "\t\t\t\t", "  -  ", " -- ", "\n\n\n\n", " " * 20, " " * 300, "\u00a0" * 6, ",,,,"]
SCRIPTS = ["0123456789", "٠١٢٣٤٥٦٧٨٩", "۰۱۲۳۴۵۶۷۸۹", "０１２３４５６７８９"]
GROUPED = ["784,199012345671", "7841990,1234567-1", "784: 1990 1234567 1", "784, 1990, 123, 4567, 1", "784,1990,1234,5671", "7841,9901,2345,671", "784199012,345671", "784,199,012,345,671",
           "٧٨٤٬١٩٩٬٠١٢٬٣٤٥٬٦٧١", "784،2001،1234567،1", "7,8,4,1,9,9,0,1,2,3,4,5,6,7,1", "7 8 4, 1 9 9 0, 1 2 3 4 5 6 7, 1"]
OTHERS = ["100000000000003", "300000000000003", "178419901234567", "7841990123456712", "78419901234567", "784,000", "784 units in 1990", "2784-1990-1234567-1",
          # amounts, lists of amounts, dates and phone numbers, most with as many digits
          "784,000,000,000,000", "784, 1200, 5000, 1000", "784,1200,5000,1000", "784،١٢٠٠،٥٠٠٠،١٠٠٠", "784, 3,500, 1,200, 5,000", "784, 0501234567, 12", "784, +971501234567",
          "1200, 784, 1990, 45000", "784, 19/05/2024", "784, 1990", "from 1990 to 2024: 784, 1,250 and 36,000", "050 784 1990", "+971 50 784 1990", "75,000", "12/05/2024 10:30", "100000000000003, 784"]


class Port:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def extract(self, request):
        self.calls.append(request)
        return self.reply


def left(text: str) -> str:
    return "".join(str(int(c)) for c in text if c.isdigit())


@pytest.mark.parametrize("number", IDS)
def test_an_emirates_id_is_taken_out_of_a_text_in_every_way_it_is_written(number):
    assert without_personal(f"my card {number}, for 12 people") == "my card …, for 12 people"
    assert without_personal(number) == "…" and left(hide_registration(f"call {number} now")) == ""


@pytest.mark.parametrize("digits", SCRIPTS)
@pytest.mark.parametrize("between", BETWEEN)
def test_whatever_stands_between_its_groups_it_is_taken_out_as_a_whole(between, digits):
    number = between.join(("784", "1990", "1234567", "1")).translate(str.maketrans("0123456789", digits))
    assert without_personal(f"my card {number}, for 12 people") == "my card …, for 12 people"
    assert left(hide_registration(f"my card {number} please")) == ""


@pytest.mark.parametrize("number", GROUPED)
def test_however_its_digits_are_grouped_it_is_taken_out_as_a_whole(number):
    assert without_personal(f"my card {number}, for 12 people") == "my card …, for 12 people" and without_personal(number) == "…"


@pytest.mark.parametrize("before", ["784, ", "784, 12345, ", "784, 1200, 5000, 1000, ", "050 1234567, "])
def test_one_behind_other_numbers_is_found(before):
    assert without_personal(f"{before}784,1990,1234567,1") == f"{before}…"


# Numbers in front that begin like an ID themselves: 15 digits counted from the first 784 end inside the real one.
OVERLAPS = ["784, 1990, 12345, 784, 1990, 1234567, 1", "784-1990-12345, 784: 1990: 1234567: 1", "784-1990-12345 784-1990-1234567-1", "784, 2001, 784, 1990, 1234567, 1",
            "784, 1990, 12, 784, 1990, 12, 784, 1990, 1234567, 1", "784 1990 1 784 2001 22 784 1985 333 784-1990-1234567-1", "784; " * 9 + "784; 1990; 1234567; 1",
            "784-1990-12345 784-1990-1234567-1 784-1991-7654321-2"]


@pytest.mark.parametrize("digits", SCRIPTS)
@pytest.mark.parametrize("numbers", OVERLAPS)
def test_a_number_in_front_that_begins_like_one_does_not_hide_it(numbers, digits):
    numbers = numbers.translate(str.maketrans("0123456789", digits))
    for clean in (without_personal(f"IDs {numbers} thanks"), hide_registration(f"IDs {numbers} thanks")):
        assert not re.search("1234567|7654321", left(clean)) and clean.startswith("IDs ") and clean.endswith(" thanks")
    assert without_personal(f"IDs {numbers} thanks").endswith("… thanks")  # nothing of its end stays


def test_numbers_that_share_digits_leave_one_mark():
    assert without_personal("IDs 784-1990-12345 784-1990-1234567-1 thanks") == "IDs … thanks"


def test_two_in_a_row_leave_two_marks_and_the_words_between():
    assert without_personal("784-1990-1234567-1 and 784-1991-7654321-2, 784, 1992, 1111111, 3.") == "… and …, …."


@pytest.mark.parametrize("text,clean", [("12,784; 20,000; 15,000; 30,000", "12,…,000"), ("1,784, 2000, 1500, 3000", "1,…"), ("5,784,1990,1234567,1", "5,…"), ("1.784-1990-1234567-1", "1.…"),
                                        ("12,784; 19,901; 23,456; 71", "12,…")])
def test_one_behind_a_digit_and_a_sign_is_taken_out_also_when_it_could_be_an_amount(text, clean):
    """12,784 may be an amount, or an ID behind the number 12: code cannot tell, so it does not keep it."""
    assert without_personal(text) == clean


@pytest.mark.parametrize("apart", ["\n", "\r\n", "\r", "\u0085", "\u2028", "\u2029", "\x0b", "\x0c", "\u200b", "\u200f", "\u00ad", "\x00", "\x1f", "\ufe0f", "\u3164"])
def test_what_cleaning_deletes_does_not_glue_a_digit_to_one(apart):
    text = f"Floor 3{apart}784-1990-1234567-1{apart}2, 1\u200b2 desks"
    assert re.fullmatch(r"Floor 3\s*…\s*2, 12 desks", without_personal(text)) and left(hide_registration(text)) == "3212"
    assert without_personal("784\u200b123456789012") == "…"  # one piece to the eye: 784 is enough


@pytest.mark.parametrize("apart", ["\n", "\r\n", "\r", "\u0085", "\u2028", "\u2029", "\x0b", "\x0c"])
def test_a_line_break_of_any_kind_keeps_the_lines_of_a_message_apart(apart):
    iv, port = Interviewer(load_catalog()), Port({"facts": [], "other_requests": []})
    r = tell(iv, iv.start("s"), f"We sell food on floor 3{apart}784-1990-1234567-1{apart}2 branches", port)
    assert port.calls[0]["untrusted_text"].split() == "We sell food on floor 3 [pd:number] 2 branches".split() and r.hidden


@pytest.mark.parametrize("qid", REGISTRATION)
def test_a_line_break_does_not_glue_a_digit_to_one_in_a_registration_number(qid):
    q = load_catalog().get(qid)
    with pytest.raises(ValueRejected):
        validate_values(q, {q.keys[0]: "3\u0085784-1990-1234567-1"})


@pytest.mark.parametrize("text", ["784199012345671784199112345672", "७८४-१९९०-१२३४५६७-१", "784-1990-1234567-a-1", "784-1990-1234567-²-1"])
def test_what_the_readme_says_is_not_found(text):
    """Two in one piece, digits of another script, a letter or a raised digit in between. If code learns one, the README and ADR-0139 change too."""
    assert without_personal(text) is text


def test_every_sign_that_is_neither_letter_nor_number_may_stand_between():
    signs = [c for c in map(chr, range(0x3000)) if unicodedata.category(c)[0] in "PSZM"] + ["\u0640", "\n", "\t"]
    assert len(signs) > 1500 and [c for c in signs if without_personal(f"784{c}1990{c * 5}1234567{c}1") != "…"] == []


@pytest.mark.parametrize("amounts", ["784, 2000, 1500, 3000", "784.20, 1200.75, 3000", "784, +201012345678"])
def test_what_reads_like_one_is_taken_out_too(amounts):
    """784 first, then 19 or 20, and 15 digits in all: code cannot tell, so it does not keep it."""
    assert without_personal(f"we sold {amounts}") == "we sold …"


@pytest.mark.parametrize("text", ["7,8,4,1,9," * 1600, ("7" + " " * 20) * 400, "784" + " " * 8000, "784, 1990, 12" + "," * 8000, "784,199,012,345," * 500, "7 8 4 " * 1300,
                                  *((x * 100_000)[:100_000] for x in ("7", "784", "1", "784 ", "784,", "784-1990-", "784, 1990, 12345, ", "7,8,4,1,9,9,0,", "7" + "," * 50, "7 8 4 1 9" + " " * 500, "٧٨٤، ")),
                                  "784, 1990, 1234567" + "," * 100_000, "7" + " " * 100_000 + "8"])
def test_a_long_text_is_read_in_no_time(text):
    start = time.perf_counter()
    without_personal(text)
    assert time.perf_counter() - start < 1


@pytest.mark.parametrize("text", OTHERS)
def test_another_number_stays(text):
    assert without_personal(text) is text and without_personal(f"we have {text} here") == f"we have {text} here"


@pytest.mark.parametrize("qid", REGISTRATION)
@pytest.mark.parametrize("number", IDS)
def test_no_reader_takes_one_as_a_registration_number(qid, number):
    q = load_catalog().get(qid)
    with pytest.raises(ValueRejected) as refused:
        validate_values(q, {q.keys[0]: number})
    assert not left(str(refused.value))
    for port in (None, Port({"values": {q.keys[0]: number}, "confidence": 1.0})):  # alone as the answer, also when a model says so
        iv = Interviewer(load_catalog(), port)
        s = iv.start("s")
        s.current = qid
        assert iv.answer(s, number).accepted == [] and qid not in s.answers and "199012345671" not in left(json.dumps(vars(s), default=str))
    s, port = iv.start("s"), Port({"facts": [], "other_requests": []})
    s.current = qid
    r = tell(iv, s, number, port)
    assert r.understood == [] and port.calls == [] and qid not in s.answers and "199012345671" not in left(json.dumps(vars(s), default=str))


@pytest.mark.parametrize("number", IDS)
def test_a_message_to_the_ai_holds_none(number):
    iv, port = Interviewer(load_catalog()), Port({"facts": [], "other_requests": []})
    r = tell(iv, iv.start("s"), f"We sell food, my ID is {number}", port)
    assert port.calls[0]["untrusted_text"] == "We sell food, my ID is [pd:number]" and r.hidden
