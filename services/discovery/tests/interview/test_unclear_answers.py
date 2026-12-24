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
    *(("q_discount_threshold", x) for x in ("5 مية", "5 مئة", "5 hundred", "مش 10 بالمية", "10 ونص بالمية", "10 بالمية?")),
    ("q_sales_order_threshold", "10 بالمية"), ("q_po_threshold", "10 في المئة"), ("q_customer_terms", "10 بالمائة"),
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
    *(("q_discount_threshold", x, 10) for x in ("10 بالمية", "10 بالميه", "10 بالمئة", "10 بالمائة", "10 في المية", "١٠ في المية", "10 في المئة", "10 في المائة",
                                                "10 ب المية", "10 ف المية", "خصم 10 بالمئة", "حتى 10 في المية بس", "لا يزيد عن 10 بالمئة", "10٪", "10 per cent")),
    ("q_discount_threshold", "7.5 بالمية", 7.5),
    ("q_branches", "we have 3 branches", 3), ("q_branches", "عندنا ٣ فروع", 3), ("q_discount_threshold", "7.5", 7.5),
    ("q_discount_threshold", "10%", 10), ("q_discount_threshold", "not more than 10 percent", 10), ("q_discount_threshold", "لا يزيد عن 10", 10)])
def test_a_plain_number_is_read_as_before(qid, text, value):
    assert read(qid, text) == value


@pytest.mark.parametrize("qid,text", [
    *(("q_vat_registered", x) for x in ("yes, next year", "yes, soon", "yes, almost", "yes, in progress", "yes we were", "نعم قريبا", "نعم بعدين",
                                         "نعم السنة الجاية", "نعم الشهر القادم", "no, next year")),
    *(("q_country", x) for x in ("we left Egypt", "leaving Egypt", "we moved from Egypt", "all but Egypt", "everywhere except Egypt", "we closed in Egypt",
                                  "outside Egypt", "تركنا مصر", "غادرنا مصر", "خرجنا من مصر", "ما عدا مصر", "خارج مصر")),
    *(("q_sales_approver", x) for x in ("anyone but the owner", "everyone except the accountant", "أي شخص إلا المالك", "الكل ما عدا المحاسب"))])
def test_a_yes_for_later_and_a_name_that_is_left_out_are_asked_again(qid, text):
    assert read(qid, text) is None


@pytest.mark.parametrize("qid,text,value", [
    ("q_vat_registered", "yes", True), ("q_vat_registered", "yes we do", True), ("q_vat_registered", "نعم مسجلين", True), ("q_vat_registered", "no", False),
    ("q_country", "we are in Egypt", "eg"), ("q_country", "we moved to Egypt", "eg"), ("q_country", "لا نحن في مصر", "eg"), ("q_country", "only Egypt", "eg"),
    ("q_country", "we don't sell outside Egypt", "eg"), ("q_country", "لا نبيع إلا في مصر", "eg"), ("q_country", "Egypt, we left Dubai", "eg"),
    ("q_sales_approver", "only the owner", "owner"), ("q_sales_approver", "no one but the owner", "owner")])
def test_a_plain_yes_or_name_is_read_as_before(qid, text, value):
    assert read(qid, text) == value


# ---- a no beside other words. "No, registered" once took the tax invoice out of the plan of a registered company.
NOT_A_NO = (
    "no, registered", "no, we are", "No. We are!", "no we have", "no, we do", "no, we're registered", "no, it is", "no, already", "no, active", "no, monthly",
    "no, since 2020", "no issue", "no issues", "no objection", "no need", "no harm", "no, of course", "no, that's right", "no, that's all",
    "no, don't worry", "no, always", "we are, no", "no longer unregistered", "no, not unregistered", "no, we are a store in Riyadh registered for VAT", "no, we are a factory in Jeddah, VAT registered",
    "لا، مسجلين", "لا مسجلين", "لا، مسجلة", "لا، نحن مسجلين", "لا نحن مسجلين", "مش غير مسجلين", "لا مانع", "لا نمانع", "لا يمنع", "لا اعتراض", "لا داعي", "لا، عندنا", "لا، لدينا", "لا، موجود",
    "لا نزال مسجلين", "لا زلنا مسجلين", "لا، ما زلنا", "لا، نستخدمها", "لا، يوجد", "لا تقلق", "لا، رقمنا موجود", "لا، نحن متجر في الرياض مسجل في الضريبة",
    "no, مسجلين", "لا, registered", "لا we are", "لا VAT registered", "no, احنا مسجلين", "no عندنا")
A_CLEAR_NO = (
    "no", "No.", "nope", "no no", "no thanks", "no, thank you", "no, sorry", "no, not yet", "no, not really", "no, never", "no, not now", "no, we don't",
    "no, we aren't", "no, we're not", "no, we are not", "no, we do not", "no, it is not", "no, we haven't", "no, not registered", "no, unregistered",
    "no longer registered", "no VAT", "not currently, no",
    "لا", "كلا", "لأ", "لاء", "لا لا", "لا شكرا", "لا، لسه", "لا، ليس بعد", "لا، مش بعد", "لا، لم نسجل", "لا، لسنا", "لا، غير مسجل", "لا، غير مسجلة", "لا، ما عندنا",
    "لا يوجد", "لا يوجد تسجيل", "لا نستخدمها", "لا للأسف", "حاليا لا", "مش مسجلين", "احنا مش مسجلين", "مو مسجلين", "مش عندنا",
    "no, مش مسجلين", "لا, not yet", "لا we don't")


@pytest.mark.parametrize("text", NOT_A_NO)
def test_a_no_beside_words_that_do_not_deny_the_vat_registration_is_asked_again(text):
    assert read("q_vat_registered", text) is None
    iv = Interviewer(CATALOG)
    s = iv.start("s1")
    iv.answer(s, text, qid="q_vat_registered")
    assert "q_vat_registered" not in s.answers


@pytest.mark.parametrize("text", A_CLEAR_NO)
def test_a_clear_no_to_the_vat_registration_stays_a_no(text):
    assert read("q_vat_registered", text) is False


YES_NO = [q.id for q in CATALOG.questions if q.type == "boolean"]


@pytest.mark.parametrize("text", [
    "no, we do", "no, we have", "no, we are", "no, it is", "no, always", "no, sometimes", "no, both", "no, of course", "no, that's right", "no issue",
    "no objection", "no, don't worry", "we do, no", "لا، عندنا", "لا، لدينا", "لا، دائما", "لا، أحيانا", "لا مانع", "لا نمانع", "لا نزال", "لا، ما زلنا", "لا، موجود", "لا، يوجد",
    "لا، نستخدمها", "لا، نصدر", "no عندنا", "لا we do"])
def test_no_yes_or_no_question_takes_such_a_message_for_a_no(text):
    assert {q: read(q, text) for q in YES_NO} == dict.fromkeys(YES_NO)


@pytest.mark.parametrize("text", [
    "no", "no thanks", "no, not yet", "no, we don't", "no, we do not", "no, we're not", "no, never", "لا", "لا شكرا", "لا، ليس بعد", "لا، ما عندنا", "مش عندنا", "لا يوجد",
    "لا نستخدمها"])
def test_a_clear_no_is_a_no_at_every_yes_or_no_question(text):
    assert {q: read(q, text) for q in YES_NO} == dict.fromkeys(YES_NO, False)


@pytest.mark.parametrize("qid,text", [
    ("q_quotes", "no quotes"), ("q_quotes", "لا نصدر"), ("q_credit_limits", "no credit limit"), ("q_credit_limits", "no need"), ("q_reorder_levels", "لا داعي"),
    ("q_price_lists", "no price lists"), ("q_stock_transfers", "لا ننقل"),
    ("q_prices_include_vat", "no, not included"), ("q_prices_include_vat", "no, excluding VAT"), ("q_prices_include_vat", "no, without VAT"),
    ("q_prices_include_vat", "لا تشمل"), ("q_prices_include_vat", "لا، غير شاملة"), ("q_prices_include_vat", "لا، بدون ضريبة")])
def test_a_no_that_names_the_thing_is_read_as_before(qid, text):
    assert read(qid, text) is False


@pytest.mark.parametrize("text", [
    "no extra", "no extra VAT", "no extra tax", "no, not extra", "no separate VAT", "no separate tax", "no, not separate", "no, nothing extra", "no plus VAT",
    "no, plus VAT", "no, extra VAT", "no, separate VAT", "no, VAT extra", "no, tax separate"])
def test_a_no_beside_extra_or_separate_is_asked_again_at_both_questions_about_vat(text):
    """"No extra VAT" means that the prices hold it, and "no, plus VAT" that they do not. Neither says that nobody is registered."""
    assert [read(q, text) for q in ("q_prices_include_vat", "q_vat_registered")] == [None, None]


@pytest.mark.parametrize("text", ["no, included", "no, inclusive", "no, with VAT", "no, it's included", "لا، شاملة", "لا، تشمل", "لا، مع الضريبة"])
def test_prices_that_hold_the_vat_are_never_read_as_prices_without_it(text):
    assert read("q_prices_include_vat", text) is None
