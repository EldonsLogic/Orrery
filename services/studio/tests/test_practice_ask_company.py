"""WEB-062: "company", "our" or nothing beside "invoice", "bill" or "order" does not say who pays. The figure comes only when other words say it; everything else gets the buttons
of both sides. The questions of the grid are put together from the company, the document and a part that says who pays, so the side of each follows from its parts."""
from itertools import product

import pytest

from test_practice_ask import heard, plans_validated_once, split  # noqa: F401 - the fixture works here too
from test_practice_ask_sides import CUSTOMERS, SUPPLIERS
from services.studio.practice import ask as A

# ----- the grid: whose document, which, and who has not paid. A bill is a supplier's for this module, so "" says suppliers beside it -----
COMPANY = ["", *split("company|the company's|our|my")]
DOCUMENTS = split("invoice|invoices|bills|orders")
PARTS = {
    "suppliers": split("it has not paid|that it did not pay|it still has to pay|it is late paying|unpaid by it|not paid by it|we have not paid|that we did not pay|we are late paying|we still owe|unpaid by us|the company has not paid|not paid by the company"),
    "customers": split("customers have not paid|that customers did not pay|our customers are late paying|not paid by customers|unpaid by our clients|we have not been paid for|the customer still owes us|overdue from customers"),
    "": ["", *split("unpaid|overdue|late|due|not paid yet|that are unpaid|that are overdue|which are late|that have not been paid|whose payment is late|past due|to be paid|they have not paid|he has not paid|unpaid by them|nobody has paid|"
                    "its owner has not paid|is it late|is it paid|has it been paid|it has not been paid for")]}
FRAMES = split("{x}|which {x}|how much are {x}|do we have {x}")
ASKED = {"suppliers": split("has it paid {d}|which {d} has it not paid|which {d} is it late paying|what {d} must we pay|which {d} has the company not paid"),
         "customers": split("which {d} have customers not paid|are customers late paying {d}|which {d} have we not been paid for"),
         "": split("are {d} unpaid|are {d} overdue|have {d} been paid|when are {d} due|which {d} are unpaid|which {d} are late|do we have {d} not paid|does the company have {d} not paid")}
COMPANY_AR = split("فواتير الشركة|فواتير شركتنا|فواتيرنا|فواتيري|الفواتير|طلبات الشركة|فاتورة الشركة")
PARTS_AR = {"suppliers": split("التي لم تدفعها|لم تدفعها|التي لم تسددها|التي لم تسددها بعد|التي لم ندفعها|المستحقة علينا|غير المدفوعة من قبلنا|التي لم تدفعها الشركة|غير المدفوعة من الشركة"),
            "customers": split("التي لم يدفعها العملاء|التي لم يسددها العميل|غير المدفوعة من العملاء|المستحقة لنا|المستحقة على العملاء"),
            "": ["", *split("غير المدفوعة|غير المسددة|المتأخرة|المستحقة|التي لم تدفع|التي لم يدفعها|التي لم يدفعوها|التي تجاوزت موعدها|التي تأخر دفعها")]}
FRAMES_AR = split("{x}|ما {x}|متى تستحق {x}")
FIGURES = {"customers": CUSTOMERS, "suppliers": SUPPLIERS, "": set()}


def grid():
    for whose, document in product(COMPANY, DOCUMENTS):
        d = f"{whose} {document}".strip()
        for parts, frames in ((PARTS, [f.replace("{x}", "{d} {x}") for f in FRAMES]), (ASKED, None)):
            for side, texts in parts.items():
                right = SUPPLIERS if document == "bills" and not side else FIGURES[side]
                yield from ((" ".join(frame.format(d=d, x=x).split()), right) for x in texts for frame in frames or [x])
    for d, (side, texts) in product(COMPANY_AR, PARTS_AR.items()):
        yield from ((frame.format(x=f"{d} {x}".strip()), FIGURES[side]) for frame, x in product(FRAMES_AR, texts))


GRID, SLICES = dict(grid()), 6


@pytest.mark.parametrize("part", range(SLICES))
def test_no_document_of_the_company_gets_a_figure_of_the_wrong_side(part):
    given = 0
    for text, right in list(GRID.items())[part::SLICES]:
        out = heard(text)
        assert out.question is None or out.question in right, (text, out.question)
        if out.words and not (out.question or out.topic or out.one or out.unknown):   # then an AI's pick would be an answer
            assert not set(out.pickable) & (CUSTOMERS | SUPPLIERS) - right, (text, out.pickable)
        given += out.question is not None
    assert given > len(GRID) / SLICES / 20, "clear questions keep their figure"


# ----- the sentences of the reads, and others like them -----
@pytest.mark.parametrize("text", split(
    "company invoices that nobody paid|show unpaid invoices|which invoices are overdue|are any invoices late|unpaid orders|unpaid invoices|late invoices|are the company invoices unpaid|are the company invoices overdue|when are the company invoices due|"
    "is the company invoice unpaid|which business invoices are overdue|how much are the company invoices that are unpaid|when are the invoices due|the company has unpaid invoices|the company has invoices overdue|do we have payments unpaid|"
    "what is our largest order|the largest order|have we got any late invoices|which company debts are late|which company amounts due that are late|how much are the company's debts unpaid|we have invoice amounts that are unpaid|who invoices are unpaid|who invoices have not been paid|"
    "الفواتير المتأخرة|الفواتير غير المدفوعة|طلبات غير مدفوعة|هل فواتير الشركة غير مدفوعة|ما أكبر طلب لدينا|متى تستحق الفواتير|"
    "فواتير الشركة التي لم تدفعها|فواتير الشركة التي لم تسددها|ما فواتير الشركة التي لم تدفعها؟|فواتير مبيعات الشركة التي لم تدفعها|"
    # "Who did the company invoice" has a verb, "did the company invoice get paid" a noun.
    "who did the company invoice that has not paid|who did the company invoice and is unpaid|whom did the company invoice that is unpaid|who did our company invoice and is still unpaid|who did the business invoice that has not paid|"
    "did the company invoice anybody that is unpaid|which did our business invoice that is unpaid|who did the company bill that has not paid|did the company invoice get paid|does the company invoice include VAT|"
    "sales invoices it has not paid|company sales invoices it has not paid|customer invoices we have not paid|"
    "which customer it has not paid|supplier invoices it has not been paid for|bills it has not been paid for|who has invoices not paid|how much are the company overdue orders|invoices we are unpaid on|invoices we got that are unpaid|how much are the company's amounts due that are unpaid"))
def test_words_that_do_not_say_who_pays_get_the_buttons_of_both_sides(text):
    out = heard(text)
    assert out.question is None and (out.words == "" or out.unknown), text
    assert {A.sides.SIDE[q] for q in out.near[:3]} >= {"customers", "suppliers"} or "vat" in text.lower() or out.unknown != ("other",), (text, out.near[:3])


@pytest.mark.parametrize("question,texts", [
    ("payables", "company invoices it has not paid|company invoices that it did not pay|company invoices it hasn't paid|business invoices it has not paid|our company's invoices that it has not paid yet|the company's invoices it has not paid|"
                 "invoices of the company that it has not paid|company invoices unpaid by it|company invoices we have not paid|the company has invoices it has not paid|supplier invoices it has not paid|الفواتير التي لم تدفعها الشركة|الفواتير التي لم تسددها الشركة|"
                 "what do we owe suppliers?|كم علينا للموردين؟|unpaid supplier invoices"),
    ("receivables", "who owes us money?|how much do customers owe us?|كم لنا عند العملاء؟|who did we invoice that has not paid|who has the company invoiced that has not paid|unpaid customer invoices|unpaid sales invoices|unpaid invoices from us"),
    ("overdue", "which customer invoices are overdue|أي فواتير العملاء متأخرة؟"), ("owed_until", "when do customers have to pay?"),
    ("sales_month", "how much did we sell this month?|كم مبيعات هذا الشهر؟"), ("purchases_month", "how much did we buy this month?|كم اشترينا هذا الشهر؟"),
    ("best_customer", "who is our best customer?|من هو أفضل عميل؟"), ("best_item", "what is our best selling item?"), ("bank_balance", "how much money is in the bank?"),
    ("largest_order", "what is the largest sales order?|ما أكبر طلب بيع لدينا|ما أكبر أمر بيع"), ("vat_month", "how much VAT is there this month?")])
def test_words_that_say_who_pays_keep_their_figure(question, texts):
    for text in split(texts):
        assert heard(text).question == question, text


def test_it_beside_a_document_is_the_document():
    assert heard("how much is left on INV-0003 and when must it be paid").question == "record_state"


@pytest.mark.parametrize("text", split("what company invoices is it late paying|company invoices it is late paying|company invoices it is late with|which company payments it is late with"))
def test_what_the_company_is_late_with_has_no_figure(text):
    out = heard(text)
    assert out.question is None and out.words == "" and A.sides.SIDE[out.near[0]] == "suppliers", (text, out.near[:3])
