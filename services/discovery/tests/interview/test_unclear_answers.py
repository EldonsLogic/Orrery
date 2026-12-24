"""Answers that code reads without the AI: what is not plain is asked again (WEB-062). Fictional data only."""
import pytest

from interview import Interviewer, load_catalog
from interview.extract import parse_deterministic

CATALOG = load_catalog()


def read(qid, text):
    found = parse_deterministic(CATALOG.get(qid), text)
    return None if found is None else next(iter(found.values()))


@pytest.mark.parametrize("qid,text", [
    *(("q_sales_order_threshold", x) for x in ("50 thousand", "50 Thousand", "50 k", "1.5 million", "2 m", "5 hundred", "3 billion", "50 grand",
                                                "50 ألف", "٥٠ ألف", "50 الف ريال", "5 آلاف", "2 مليون", "2 ونص مليون", "3 ملايين", "5 مية", "5 مئة",
                                                "50000 a month", "50000 في الشهر", "7 and a half", "not 3", "مش 3", "is it 50000", "50000?", "50000؟")),
    *(("q_customer_terms", x) for x in ("2 months", "1 month", "3 weeks", "1 year", "2 شهر", "3 شهور", "3 أشهر", "2 أسبوع", "3 أسابيع", "2 سنة",
                                         "شهر واحد 1", "30 days, end of month")),
    ("q_branches", "2 hundred"), ("q_branches", "do you mean 3"), ("q_branches", "هل هي 3")])
def test_a_number_beside_a_scale_a_period_or_a_question_is_asked_again(qid, text):
    assert read(qid, text) is None
    iv = Interviewer(CATALOG)
    s = iv.start("s1")
    iv.answer(s, text, qid=qid)
    assert qid not in s.answers


@pytest.mark.parametrize("qid,text,value", [
    *(("q_sales_order_threshold", x, 50000) for x in ("50,000", "50000", "٥٠٬٠٠٠", "٥٠٠٠٠", "50,000 SAR", "above 50000 riyals", "50000 ريال", "فوق 50000")),
    *(("q_customer_terms", x, 30) for x in ("30", "30 days", "within 30 days", "٣٠ يوم", "خلال 30 يوم")),
    ("q_branches", "we have 3 branches", 3), ("q_branches", "عندنا ٣ فروع", 3), ("q_discount_threshold", "7.5", 7.5),
    ("q_discount_threshold", "10%", 10), ("q_discount_threshold", "not more than 10 percent", 10), ("q_discount_threshold", "لا يزيد عن 10", 10)])
def test_a_plain_number_is_read_as_before(qid, text, value):
    assert read(qid, text) == value
