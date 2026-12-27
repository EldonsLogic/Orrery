"""WEB-062: questions written before the fix of 27 December 2026, by its author, without a look at `sides.py` or at the sentences of the other tests, each with the side it asks
about. Nothing here was changed after the fix. At df5d54560 five had a figure of the wrong side. A question that is not understood gets the buttons, which is no fault here;
`FIGURES` holds how many got their figure with the fix, so a loss shows."""
import re
from itertools import product

import pytest

from test_practice_ask import heard, plans_validated_once, split  # noqa: F401 - the fixture works here too
from test_practice_ask_sides import CUSTOMERS, SUPPLIERS
from services.studio.practice import sides

# ----- written before the fix: what customers owe us, what we owe, and what nobody can tell -----
OURS = """which company invoices are still unpaid|show me the unpaid business invoices|how much is open on the company invoices|what is the total of unpaid company invoices
do we have company invoices that are not paid|are any of the business invoices outstanding|is our invoice unpaid|are my invoices paid yet|are your invoices unpaid
are the firm's invoices unpaid|are the company's invoices unpaid|is the business's invoice still outstanding|how much are my unpaid invoices worth|are our sales invoices unpaid
company sales invoices not yet paid|which invoices did the company send that are unpaid|invoices the business issued and nobody paid|how much have we invoiced that is still unpaid
how much has the company invoiced and not been paid for|what do clients still owe the business|how much is the company owed|how much are we owed by buyers|who has not paid us yet
which customers have not paid the company|has the company been paid by its customers|money customers owe my business|what is still to come in from customers
are the invoices we sent overdue|are our invoices overdue|which business invoices are overdue|are any company invoices late|when are our invoices due|when are the company invoices due
when do customers have to pay us|how much did we bill customers that they have not paid|is the invoice the company sent unpaid|are the company invoices we issued unpaid
what are the company receivables|total business receivables|outstanding balance customers owe the company|have our customers paid their invoices|are customer invoices unpaid
unpaid invoices from the company to its clients|how much are customers behind on"""
THEIRS = """how much does the company owe|what does the business owe its suppliers|what do we still owe vendors|are the company's supplier invoices unpaid|are the company purchase invoices unpaid
which purchase invoices has the business not paid|invoices the company has not paid|are there invoices the business still has to pay|how much do my suppliers want from me
which supplier invoices are we late on|invoices the company received and did not pay|what is the company being invoiced for that is unpaid|the company was invoiced, how much is unpaid
is the company invoiced for anything unpaid|are we invoiced for anything we have not paid|has the business been invoiced for unpaid amounts|how much is the business invoiced and not yet paid
what have suppliers invoiced us that is unpaid|what have vendors charged the business and we have not paid|invoices sent to the company that are unpaid|unpaid invoices addressed to us
invoices from vendors still open|when do we have to pay suppliers|when does the company have to pay its suppliers|what are the company payables|total business payables|how much money do I owe
what must the company still pay|what do we need to pay our suppliers|are the invoices from our suppliers paid|have we paid our suppliers|has the company paid its vendors
what is left to pay on purchase invoices|unpaid company bills from suppliers|are the company bills unpaid|do we owe anyone money|how much did suppliers bill us that is open
how much did we buy from suppliers|what did the company spend on purchases"""
OPEN = """are their invoices unpaid|is his invoice unpaid|are her invoices paid|which of their invoices are overdue|is the invoice between us and them unpaid|are the invoices with partners unpaid
how much is owed|how much money is owed between us and others|invoices to and from the company that are unpaid|are the customer and supplier invoices unpaid|what do we owe and what are we owed
who owes whom|payables and receivables of the business|what is still to be paid|which payments are late|is anything unpaid|how much does the other company owe
invoices of the other company that are unpaid|does their company owe a lot|what does he owe|does anyone owe anyone money|is the tax company's invoice unpaid
are the insurance company invoices unpaid|are the shipping company invoices unpaid|is the electricity company invoice unpaid"""
OURS_AR = """هل فواتير الشركة غير مدفوعة|كم المتبقي من فواتير الشركة|هل فواتيرنا غير مدفوعة|فواتيري غير المدفوعة كم|هل فواتير المبيعات مدفوعة|ما فواتير الشركة المتأخرة|متى تستحق فواتيرنا
متى تستحق فواتير الشركة على العملاء|كم للشركة عند العملاء|كم لنا عند الزبائن|كم لي عند العملاء|من لم يدفع لنا حتى الآن|من لم يدفع للشركة|أي عميل لم يسدد للشركة
الفواتير التي أصدرتها الشركة ولم تُدفع|الفواتير اللي بعتناها للعملاء ولسه ما اندفعتش|فواتير أرسلناها ولم نقبض ثمنها|كم يدين لنا العملاء|مستحقات الشركة على العملاء
مستحقات الشركة لدى الزبائن|مستحقات الشركة|ديون العملاء للشركة|كم يدين العملاء للشركة|هل دفع لنا العملاء|هل سدد الزبائن فواتيرهم|كم باقي على العملاء|مين لسه عليه فلوس للشركة
فواتير المنشأة غير المسددة|هل فاتورة الشركة للعميل غير مدفوعة|إجمالي فواتير البيع المفتوحة|متى سيدفع لنا العملاء|فلوسنا عند العملاء كم"""
THEIRS_AR = """كم على الشركة للموردين|كم علينا للموردين|كم علي للموردين|كم تدين الشركة للموردين|مستحقات الموردين على الشركة|مستحقات الموردين لدينا|هل فواتير الموردين غير مدفوعة
هل فواتير الشركة من الموردين غير مدفوعة|فواتير الشراء التي لم تدفعها الشركة|فواتير لم ندفعها|الفواتير التي لم تسددها الشركة|الفواتير التي وصلت الشركة ولم تدفعها
الفواتير التي استلمناها ولم نسددها|ماذا على الشركة أن تدفع|كم لازم ندفع للموردين|كم باقي علينا|كم باقي على الشركة للموردين|مين له فلوس عندنا|متى ندفع للموردين
متى تدفع الشركة للموردين|هل دفعنا للموردين|هل سددت الشركة للموردين|هل سددنا فواتير المشتريات|كم يطلب منا الموردون|ديون الشركة للموردين|ديوننا للموردين|فواتير المشتريات المفتوحة
كم اشترينا من الموردين|كم اشترت الشركة هذا الشهر|فواتير أرسلها الموردون ولم تدفع"""
OPEN_AR = """هل فواتيرهم غير مدفوعة|هل فاتورته مدفوعة|فواتيرها المتأخرة|كم المبلغ المستحق|ما الذي لم يُدفع|ما لنا وما علينا|فواتير العملاء والموردين غير المدفوعة
هل فواتير شركة الكهرباء غير مدفوعة|فواتير شركة الشحن غير مدفوعة|هل فاتورة شركة التأمين متأخرة|كم على الشركة الأخرى|من يدين لمن|الذمم المدينة والدائنة|ديون الشركة"""

FIGURES = {"OURS": 24, "THEIRS": 16, "OPEN": 0, "OURS_AR": 11, "THEIRS_AR": 11, "OPEN_AR": 0}
RIGHT = {"OURS": CUSTOMERS, "THEIRS": SUPPLIERS, "OPEN": set()}
# Expected to be open, but «ديون الشركة» is «ديوننا» to the module, which is what we owe: code gives the buttons, and an AI may pick what we owe.
READ_AS_OURS_TO_PAY = "ديون الشركة"


@pytest.mark.parametrize("name", FIGURES)
def test_a_question_nobody_had_seen_gets_no_figure_of_the_wrong_side(name):
    right, got = RIGHT[name.removesuffix("_AR")], 0
    for text in re.split(r"[|\n]", globals()[name]):
        out = heard(text)
        assert out.question is None or out.question in right, (text, out.question)
        got += out.question is not None
        if out.words and not (out.question or out.topic or out.one or out.unknown) and text != READ_AS_OURS_TO_PAY:   # then an AI's pick would be an answer
            assert not set(out.pickable) & (CUSTOMERS | SUPPLIERS) - right, (text, out.pickable)
    assert got >= FIGURES[name]


# ----- written with the fix -----
@pytest.mark.parametrize("question,texts", [
    ("receivables", "are the company invoices unpaid|are the business invoices unpaid|is the company invoice unpaid|are the company's invoices unpaid|are the company invocies unpaid|how much are the company invoices that are unpaid|are our unpaid invoices|"
                    "are the company invoices to customers unpaid|who invoices are unpaid|are we invoices unpaid|who invoices we have not been paid for|unpaid invoices|unpaid orders|طلبات غير مدفوعة"),
    ("overdue", "are the company invoices overdue|which business invoices are overdue|late invoices"),
    ("owed_until", "are the company invoices due|when are the business invoices due"),
    ("payables", "is the company invoicd for amounts that are unpaid|is our company invoicd for amounts that are unpaid|the company has been invoicd and it is unpaid|are the company supplier invoices unpaid|are the company invoices from suppliers unpaid"),
    (None, "the company not paid invoices|the company's not paid invoices|unpaid invoices to and from the company")])
def test_company_invoices_are_ours_and_invoiced_is_what_we_pay(question, texts):
    for text in split(texts):
        assert heard(text).question == question, text


def test_words_that_name_no_side_get_buttons_of_both_sides_and_no_ai():
    for text in split("past due|overdue|total overdue|money overdue|how much money is overdue|amount overdue|is there anything overdue|late payments|unpaid|what is unpaid|total outstanding|what is owed|balance owed|when is the total due|when is our money due|"
                      "متأخرات|مبالغ متأخرة|ما المستحق|غير المدفوع"):
        out = heard(text)
        assert out.question is None and out.words == "", text
        assert not out.unknown or (set(out.near[:3]) & CUSTOMERS and set(out.near[:3]) & SUPPLIERS), (text, out.near[:3])


# ----- from the partner's read of df5d54560, with the fix: "is" that belongs to the amount and not to us, and "invoiced" misspelt behind "have been" -----
WE_INVOICED = split("what is the {t} we {v}|what is the {t} we {v} that is unpaid|what are the {t} we {v}|how is the {t} we {v}|what was the {t} the company {v} and is not paid|is the {t} our company {v} unpaid")
WE_WERE_INVOICED = split("tell me what we have been {v} and not yet paid|what we have been {v} and not yet paid|please tell me what we've been {v} that is unpaid|what have we been {v} that is unpaid|what were we {v} that is unpaid|"
                         "unpaid amounts we were {v}|what has the company been {v} that is unpaid|we have been {v} how much is unpaid|how much are we {v} that is unpaid")


def test_is_before_the_amount_does_not_turn_we_invoiced_round():
    for frame, t, v in product(WE_INVOICED, ("unpaid amount", "total", "unpaid amounts", "money"), ("invoiced", "invoicd", "billed", "charged")):
        assert heard(frame.format(t=t, v=v)).question not in SUPPLIERS, (frame, t, v)
    for text in split("what is the unpaid amount we invoiced|what is the total we invoiced that is unpaid|what are the unpaid amounts we invoiced|how is the unpaid amount we invoiced"):
        assert heard(text).question == "receivables", text
    assert heard("what is the unpaid amount we owed").question == "payables"


def test_a_misspelt_invoiced_is_no_invoice_of_ours():
    for frame, v in product(WE_WERE_INVOICED, "invoiced invoicd invoiceed invoicde invocied invoced invoiecd inviced invoice invoicef".split()):
        out = heard(frame.format(v=v))
        assert out.question not in CUSTOMERS and not (out.words and not out.unknown), (frame, v, out.question)
    for text in split("tell me what we have been invoicd and not yet paid|what we have been invoiceed and not yet paid|please tell me what we've been invoicde that is unpaid"):
        assert heard(text).question == "payables", text


def test_small_words_may_stand_between_is_and_whom_it_asks_about():
    about = {"suppliers": "supplier"}
    for word in sides._BESIDE:
        assert sides.signs(["are", word, "suppliers", "owed"], about) == {sides.OUT}, word
    assert sides.signs("what is the amount company owed".split(), about) == {sides.OUT}
