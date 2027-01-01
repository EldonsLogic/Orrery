"""The sentences that get a figure of one side (WEB-062): what customers owe and buy, what we owe and buy. `ANSWERS` has one sentence or more for every form of
`practice.sides`, written by hand with its answer. Everything else about money gets the buttons of both sides."""
import re

import pytest
from test_practice import release
from test_practice_ask import MONTH, PLAN, A, ask, heard, plans_validated_once, split  # noqa: F401 - the fixture works here too

from services.studio.practice import sides

IN, OUT = sides.IN, sides.OUT
ANSWERS = {
    "receivables": "Who owes us money?|who still owes us|Who owes us money, and how much?|which customers owe us money|How much do customers owe us?|how much money do our clients still owe us|how much are we owed|"
                   "what are we owed by customers|how much is owed to us|money owed to us|the total owed to us by customers|what customers owe us|how much the customers still owe us|does anyone owe us money|who owes us the most|who still has to pay us|money owed by customers|receivables|"
                   "accounts receivable|what are our total receivables|what are customers owing us|outstanding from customers|who hasn't paid us yet|who has not paid us|which customers have not paid|which clients haven't paid us yet|"
                   "unpaid customer invoices|show all outstanding sales invoices|which customer invoices are unpaid|which sales invoices are still open|which customer invoices have not been paid yet|do we have any unpaid sales invoices|"
                   "are there unpaid customer invoices|من عليه مبالغ لنا وكم؟|مين عليه فلوس لنا|أي عميل عليه مبالغ لنا|من يدين لنا بالمال؟|من الذي يدين لنا بالمال|من مدين لنا|كم يدين لنا العملاء|كم لنا عند العملاء؟|كم باقي لنا عند الزبائن|"
                   "المبالغ المستحقة على العملاء|كم المستحق لنا على العملاء|كم مستحقاتنا على العملاء|ديون العملاء|هل لنا مبالغ عند العملاء|من لم يدفع لنا بعد|مين ما دفع لنا|فواتير العملاء غير المدفوعة|ما فواتير المبيعات غير المسددة؟|"
                   "أي فواتير العملاء غير مدفوعة|هل لدينا فواتير عملاء غير مدفوعة|فواتير العملاء التي لم تُدفع|فواتير العملاء التي لم يسددها العملاء بعد",
    "overdue": "Which customer invoices are overdue?|which sales invoices are past due|overdue customer invoices|show all late sales invoices|are there any overdue customer invoices|do we have late customer invoices|"
               "are any customer invoices overdue|which customers are late|which clients are late paying us|who is late paying us|overdue customers|our late clients|فواتير العملاء المتأخرة|ما فواتير العملاء المتأخرة؟|"
               "أي فواتير العملاء متأخرة|فواتير المبيعات تجاوزت موعدها|هل لدينا فواتير عملاء متأخرة|العملاء المتأخرين|من العملاء المتأخرون في الدفع|هل عندنا عملاء متأخرون|"
               "Which customers are slow to pay?|which clients pay late|which customers forgot to pay us|which customer is behind on payment|which client pays late|who is slow to pay us|who pays us late|who forgot to pay us|who takes too long to pay us|"
               "أي عميل تأخر في الدفع؟|مين الزباين اللي بيتأخروا في الدفع|من تأخر في السداد لنا",
    "owed_until": "When do customers have to pay?|when must our customers pay us|when will customers pay|when customers have to pay|when are the customer invoices due|when will the sales invoices be paid|customer invoices by due date|"
                  "who owes us and until when|how long do customers have left to pay|receivables aging|accounts receivable aging|متى يدفع لنا العملاء|متى يجب أن يدفع العملاء|متى تستحق فواتير العملاء|متى موعد سداد فواتير العملاء|"
                  "متى موعد سداد العملاء؟|من مدين لنا وحتى متى|أعمار الذمم المدينة",
    "sales_month": "How much did we sell this month?|how much have we sold|What were our sales this month?|how are sales|total sales|sales this month|what is our revenue|turnover for the month|show me the sales figures|"
                   "tell me how much we sold|sales by month|this month's sales|بعنا بكام الشهر ده؟|كم بعنا هالشهر|كم بعنا هذا الشهر؟|كم مبيعاتنا هذا الشهر|إجمالي المبيعات|كم مبيعات هذا الشهر؟|ما هي مبيعات الشهر|إيرادات هذا الشهر|كم إيراداتنا",
    "sales_waiting": "Which sales are waiting for a person?|which sales are on hold|how many sales are pending|sales waiting for approval|are there any sales waiting for approval|pending sales|our unapproved sales|"
                     "أي مبيعات تنتظر قرار شخص؟|المبيعات المعلقة|كم المبيعات التي تنتظر الموافقة|مبيعات بانتظار الاعتماد",
    "sales_by_customer": "Sales by customer|sales per client this month|customer sales|sales to customers|revenue by client|How much did we sell to each customer?|how much did each customer buy|how much did every client spend with us|"
                         "which customers did we sell to|المبيعات حسب العميل|كم مبيعاتنا لكل عميل|مبيعات كل زبون|كم بعنا لكل عميل؟|كم اشترى كل عميل",
    "sales_by_branch": "Sales by branch|branch sales|which branch sells the most|How much did each branch sell?|how much each branch sold|what is our best branch|المبيعات حسب الفرع|مبيعات الفروع|كم باع كل فرع؟|أي فرع باع أكثر",
    "best_customer": "Who is our best customer?|top customers|the biggest client this month|who our best customer is|top 3 customers|which customer buys the most|who bought the most from us|من أفضل عميل لدينا؟|"
                     "من هو أفضل عميل؟|أكبر زبون هذا الشهر|أفضل العملاء|أكثر عميل يشتري",
    "best_item": "What is our best item?|What is our best selling item?|top products|best sellers|which item sells best|what our best item is|what sells the most|what do we sell the most|ما أفضل صنف لدينا؟|أحسن منتج|ما أكثر صنف مبيعا|الصنف الأكثر مبيعًا",
    "largest_order": "What is our largest sales order?|which sales order is the largest|What is the largest sales order?|top sales order this month|biggest order from a customer|ما أكبر طلب بيع لدينا؟|ما أكبر أمر بيع لدينا؟|أضخم طلب مبيعات",
    "customer_orders": "What are the orders of one customer?|orders by customer|customer orders|what are our sales orders|أوامر البيع|ما طلبات البيع|طلبات العملاء|ما طلبات عميل معيّن؟",
    "payables": "What do we owe suppliers?|How much do we owe suppliers?|what do we owe|how much money do we still owe to our suppliers|who do we owe money to|whom do we owe|to whom do we owe money|which suppliers do we owe money|which supplier do we owe the most|"
                "how much must we pay suppliers|how much do we have to pay our vendors|which suppliers do we have to pay|supplier invoices we have not paid|tell me how much we owe suppliers|do we owe anyone money|the money we owe|what is owed to suppliers|what are our payables|accounts payable|"
                "our debts|debts to suppliers|who have we not paid yet|which suppliers have we not paid|unpaid supplier bills|show all unpaid purchase invoices|which supplier invoices are unpaid|"
                "which purchase invoices have we not paid|which supplier bills have not been paid|do we have any unpaid supplier bills|كم علينا للموردين؟|كم علينا|كم علينا أن ندفع للموردين|ماذا علينا للموردين|كم ندين للموردين|"
                "لمن ندين|كم يجب أن ندفع للموردين|المبالغ المستحقة للموردين|ما المبلغ المستحق علينا للموردين|ديوننا للموردين|مستحقات الموردين|كم مستحقات الموردين علينا|فواتير الموردين غير المدفوعة|"
                "ما فواتير المشتريات غير المسددة|أي فواتير الموردين غير مدفوعة|هل لدينا فواتير موردين غير مدفوعة|فواتير الموردين التي لم ندفعها",
    "purchases_month": "How much did we buy this month?|what did we buy from suppliers|how much we bought this month|how much did we spend on purchases|total purchases|what were our purchases this month|كم اشترينا هذا الشهر؟|"
                       "ماذا اشترينا من الموردين|كم صرفنا على المشتريات|كم المشتريات|مشترياتنا هذا الشهر|كم مشتريات الشهر",
    "vat_out": "VAT on sales|how much VAT on our sales this month|الضريبة على المبيعات",
    "vat_in": "VAT on purchases|what is the VAT on supplier invoices|ضريبة القيمة المضافة على المشتريات",
}
# {the customer of the records}, by its English or Arabic name.
OF_CUSTOMER = {
    "receivables": "How much does Al Khaima owe us?|what does Al Khaima still owe|does Al Khaima owe us anything|Al Khaima owes us|how much is owed to us by Al Khaima|outstanding from Al Khaima|receivables from Al Khaima|unpaid invoices of Al Khaima|"
                   "كم يدين لنا الخيمة|كم لنا عند الخيمة|كم على الخيمة لنا|هل على الخيمة مبالغ لنا",
    "customer_orders": "Al Khaima|orders of Al Khaima|show me the orders from Al Khaima|Al Khaima's orders|what did Al Khaima order|what did Al Khaima buy this month|what has Al Khaima ordered|ما طلبات الخيمة؟|طلبات للخيمة|ماذا طلب الخيمة",
}
ALL = [(text, question) for question, texts in ANSWERS.items() for text in split(texts)]
ALL_OF_CUSTOMER = [(text, question) for question, texts in OF_CUSTOMER.items() for text in split(texts)]
HELD = [h["id"] for h in release(PLAN, MONTH, [])["held"]]


def shown(found) -> str:
    """The figure as a name of the lists: one line of the VAT has a side too."""
    return {"out": "vat_out", "in": "vat_in"}.get(found.money, found.question) if found.question == "vat_month" else found.question


def side(found):
    return {"vat_out": IN, "vat_in": OUT}.get(shown(found)) or sides.SIDE.get(found.question)


def buttons_of_both(found) -> bool:
    return {IN, OUT} <= {sides.SIDE[q] for q in found.near[:3]}


@pytest.mark.parametrize("text,question", ALL)
def test_every_form_has_its_answer(text, question):
    found = heard(text)
    assert (shown(found), found.about, found.topic, found.words) == (question, None, None, "")


@pytest.mark.parametrize("text,question", ALL_OF_CUSTOMER)
def test_every_form_about_one_customer_is_about_that_customer(text, question):
    assert (heard(text).question, heard(text).about) == (question, "CUST-004")


@pytest.mark.parametrize("text", split("ماذا طلبت للخيمة|ماذا اشترى للخيمة|كم يدين لنا للخيمة|كم لنا عند للخيمة|how much do we owe Al Khaima|Al Khaima owes us nothing|does Al Khaima owe Al Sahab|orders of Al Khaima and Al Sahab"))
def test_a_word_written_onto_the_name_or_a_second_name_is_another_sentence(text):
    """«للخيمة» is "to" or "for Al Khaima": what we ordered for them is not what they ordered."""
    assert side(heard(text)) is None


def test_no_form_is_without_a_sentence_in_the_tables():
    for forms, table, typed in ((sides.FORMS, ANSWERS, lambda t: t), (sides.OF_CUSTOMER, OF_CUSTOMER, lambda t: re.sub(r"للخيمة", "للعميل", re.sub(r"Al Khaima|(?<!ل)الخيمة", "customer", t)))):
        said = {" ".join(manner_free(typed(text))) for texts in table.values() for text in split(texts)}
        for question, lines in forms.items():
            for form in filter(None, map(str.strip, lines.splitlines())):
                assert not said.isdisjoint(sides.spelled({question: form}, A._plain)), (question, form)


def manner_free(text: str) -> list:
    return A._plain(A._without_manners(text, MONTH))


PARTS = 12
WE_PAY = re.compile(r"\b(?:we (?:still )?(?:owe|bought|have bought)|(?:do|must|should|did) (?:we|i) (?:still )?(?:owe|pay|buy|purchase|spend|(?:have|need) to pay)|have we (?:not paid|bought|purchased|spent)|to suppliers|suppliers?|vendors?|purchases?|payables?|our debts|owed to (?:our )?suppliers)\b"
                    r"|علينا|ندين|ندفع|الموردين|للموردين|موردين|المشتريات|مشترياتنا|مشتريات|اشترينا|شرينا|صرفنا|انفقنا|شرا|نحن مدينون")


def whose(text: str) -> str:
    """The side of a sentence that has a figure, read a second way: the suppliers' when it says "we owe", "bought", "supplier" or the like, the customers' otherwise."""
    return OUT if WE_PAY.search(text.lower()) else IN


@pytest.mark.parametrize("part", range(PARTS))
def test_every_sentence_that_the_forms_spell_out_is_heard(part):
    for text, question in list(A.LISTED.items())[part::PARTS]:
        found = heard(text)
        assert shown(found) == question and side(found) == whose(text), text


def test_the_lists_are_a_few_dozen_forms_in_each_language():
    forms = [re.sub(r"\{.*?\}", "", f) for table in (sides.FORMS, sides.OF_CUSTOMER) for lines in table.values() for f in lines.splitlines() if f.strip()]
    arabic = [f for f in forms if re.search("[\u0600-\u06ff]", f)]
    assert len(forms) - len(arabic) <= 120 and len(arabic) <= 90
    assert set(sides.SIDE) == set(A.IDS) and set(sides.FORMS) == {q for q in A.IDS if sides.SIDE[q]} | {"vat_out", "vat_in"}


@pytest.mark.parametrize("change", ["{}?", "  {}  ", "Good morning, {}", "please {}", "Hi! can you tell me {} please", "{} thanks"])
def test_signs_case_and_polite_words_change_nothing(change):
    for text, question in ALL[::4]:
        if text.isascii() and heard(text).question and re.match(r"(?i)who|what|which|when|how", text):
            assert shown(heard(change.format(text))) == shown(heard(change.format(text).upper())) == question, change.format(text)


def test_the_name_of_the_month_is_this_month():
    for text, question in (("sales in October", "sales_month"), ("how much did we buy in October 2026?", "purchases_month"), ("كم بعنا في أكتوبر؟", "sales_month"), ("مبيعات أكتوبر", "sales_month"), ("sales in September", None), ("sales in October 2025", None)):
        assert heard(text).question == question, text


# ----- everything else --------------------------------------------------------------------------------------------
# Every sentence of the reviews of this module that had, or could have, a figure of the wrong side, as it was reported. The forms leave them all to the buttons.
REPORTED = split(
    "How much does Total Company owe us|Big Money: receivables|what do we owe supplier Bill|What do we owe suppliers in money|what have we been invoiced that is unpaid|unpaid invoices by the company|"
    "which customer did not pay what it owes|company invoices it is waiting to be paid for|who orders from us and has not paid|orders from us we have not paid|Al Khaima stores owes us|"
    "Who owes us? What are our sales?|who owes Al Khaima|does a supplier owe us|what are suppliers owing us|what is still unpaid on our purchases|how much is unpaid on purchases|when are our payments due|"
    "when are purchase invoices due|do we have debts with customers|which creditors haven't paid|outstanding from creditors|what do we owe to the two suppliers|who does not owe us|"
    "what have suppliers invoiced us that is unpaid|were we invoiced|we have been invoiced|we got invoiced how much is unpaid|what is invoiced by us and unpaid|what is the unpaid amount we invoiced|"
    "what is the total we invoiced that is unpaid|what are the unpaid amounts we invoiced|how is the unpaid amount we invoiced|we have invoiced|whats the unpaid amount we invoiced|"
    "tell me what we have been invoicd and not yet paid|what we have been invoiceed and not yet paid|please tell me what we've been invoicde that is unpaid|what have we been invoicd that is unpaid|"
    "what is the unpaid amount we owed|unpaid invoices by us|invoices unpaid from us|unpaid invoices we got|any late invoices we got|invoices by us|are the company invoices unpaid|"
    "are the business invoices unpaid|is the company invoice unpaid|are the company's invoices unpaid|are the company invoices overdue|when are the company invoices due|the company did not pay invoices|"
    "who did the company invoice that has not paid|who did the company invoice and is unpaid|whom did the company invoice that is unpaid|who did our company invoice and is still unpaid|"
    "who did the business invoice that has not paid|did the company invoice anybody that is unpaid|the company invoice|did the company invoice get paid|the company's invoices that it did not pay|"
    "who did the company bill|who did the business bill that has not paid|who did you bill that is unpaid|invoices to be paid|who invoices have not been paid|who invoices still unpaid|who invoices are unpaid|"
    "who is late|is anyone late|who owes the most|who is unpaid|the invoice is unpaid|are the invoices unpaid|the company has unpaid invoices|we have invoice amounts that are unpaid|when is the payment due|"
    "what is our largest order|which invoices are overdue|have we got any late invoices|company invoices unpaid|which company ordered from us and has not paid|who ordered from the company and is unpaid|"
    "anyone who orders from us and has not paid|who has ordered from us and has not paid|who buys from us and has not paid|not paid by the company|invoices from us|how much does it still owe us|"
    "is it late paying us|customer invoices it has not paid|sales invoices it has not paid|which customer invoices has it not paid|sum of overdue supplier invoices|what has it not paid|orders from us|"
    "what did he buy|Overdue purchase invoices|what do we have outstanding|unpaid invoices to suppliers|payments we made that are late|the largest order we made|how much money is left to be paid by us|"
    "are we debtors|who are we in debt to|how many invoices are unpaid|which invoises are overdue|money owed to a customer|what are customers owed|which invoices have we not paid|are we late with payments|"
    "how much did we buy from customers|debts of suppliers|is company invoice unpaid|are we invoices unpaid|who invoices we have not been paid for|are the company invoices due|"
    "are the company invoices to customers unpaid|is the company invoice to Al Khaima unpaid|how much have we been invoiced and not yet paid|company invoices it has not paid|company invoices that it did not pay|"
    "company invoices it hasn't paid|business invoices it has not paid|our company's invoices that it has not paid yet|the company's invoices it has not paid|invoices of the company that it has not paid|"
    "company invoices unpaid by it|company invoices it is late paying|what company invoices is it late paying|company invoices we have not paid|the company has invoices it has not paid|show unpaid invoices|"
    "are any invoices late|invoices we are unpaid on|invoices we are due on|what hasn't been paid|our company invoice customers who are late|invoices unpaid by the company|unpaid orders by the company|"
    "orders by the company not paid|invoices by the company that are unpaid|invoices by us that are unpaid|invoices by the company|who did we invoice and it has not paid|customer invoices it is late paying|"
    "company invoices it has not yet been paid by customers|how much is owed to it by customers|did our company invoice anyone who has not paid|the customer invoice it did not pay|"
    "the company is waiting to be paid on which invoices|company invoices it is waiting on|company invoices that are waiting for it to pay|invoices we issued that remain unpaid|what does the firm owe|"
    "invoices to the company it has not paid|who did we invoice that has not paid|is anything unpaid|which payments are late|invoices to and from the company|invoiced by us|does anyone pay late|still to pay|"
    "which company debts unpaid|invoices it has not been paid for|the total owed that we invoiced")
REPORTED_AR = split(
    "الفواتير غير المسددة من الشركة|كم يدين لنا مورد|كم يدين لنا الموردون|هل يدين لنا أي مورد|من يدين لنا من الموردين|كم يدين المورد لنا|كم يدين الموردين لنا|ما المستحق لنا من الموردين|ديون الموردين لنا|"
    "كم دين المورد لنا|مستحقاتنا عند الموردين|كم للموردين علينا|كم العملاء عليهم لنا|كم العميل الخيمة مدين لنا|المشتريات غير المدفوعة|كم لم يدفع من المشتريات|متى تستحق فواتير الشراء|الذمم المدينة للموردين|"
    "فواتير الشركة التي لم تدفعها|هل فواتير الشركة غير مدفوعة|الفواتير التي لم تسددها الشركة|من لم يدفع|فواتير شركتنا غير المسددة من الشركة|الطلبات غير المسددة من الشركة|فواتير شراء متأخرة|كم عميل عليهم لنا|"
    "فواتير المشتريات المتأخرة|كم عميل يدين لنا|مين ما اشترى|فواتير الشركة التي لم تسددها|ما فواتير الشركة التي لم تدفعها؟|الفواتير التي لم تدفعها الشركة|الفواتير غير المدفوعة|طلبات غير مدفوعة|ما الذي لم يُدفع|"
    "فواتير الشركة التي لم تدفعها العملاء|فواتير وصلتنا ولم نسددها|فواتير الشركة التي لم تقم بدفعها|ما فواتير الشركة غير المسددة من الشركة|هل دفعت الشركة الفواتير")
# Common wordings that say no side, or that no form has: one tap more, on the button that is right.
NOT_LISTED = split(
    "unpaid invoices|which invoices are overdue|late invoices|unpaid orders|what is our largest order|bills|orders|purchase orders|overdue supplier bills|what do we pay|who has not paid|who is late|debts|our invoices|"
    "how much do custmers owe us|recievables|how much do we owe supliers|how much did they sell us|how much did he pay|who owes us and what do we owe|how much do customers owe us and what do we owe suppliers|"
    "الفواتير غير المدفوعة|الفواتير المتأخرة|ما أكبر طلب|الطلبات|من لم يدفع|من تأخر في الدفع|مستحقات العملاء|كم لنا|فواتيرنا|كم للموردين")


@pytest.mark.parametrize("text", [*REPORTED, *REPORTED_AR, *NOT_LISTED])
def test_every_other_question_about_money_gets_the_buttons_of_both_sides(text):
    found = heard(text)
    assert side(found) is None and not found.money, found.question
    assert found.question == "waiting" or found.one or found.topic or buttons_of_both(found), found.near[:3]   # "company invoices it is waiting on" is read as what waits for approval


# Clear questions that no form has, misspelt ones among them. They had a figure while words were read by rules; now it is one tap away.
ONE_TAP = {
    "sales_month": "slaes this month|وش مبيعات الشهر|المبعات هذا الشهر|كم sales هذا الشهر|sales كم|total sales of the company|what is the total of our sales|value of sales|sales amount|sales total|sales for our business|"
                   "business sales|our business revenue|how much money did we make from sales|sales made this month|view sales|sales of the business|What are our sales? The total.|"
                   "sales, total|إجمالي المبيعات كم|كم قيمة مبيعاتنا|قيمة المبيعات كم|slaes to date|how much did we sell in money|sales in value this month|show me-sales this month",
    "sales_waiting": "how much in sales is pending|sales waitnig|pending مبيعات|value of sales waiting for approval|إجمالي المبيعات المعلقة|sales waiting for aproval",
    "receivables": "who owe us|recievables|debtors|who has not paid yet|مين ما دفع|من لم يدفع|مستحقات العملاء|who owes us فلوس|who didn't pay|فواتير عملاء لم تدفع|receivables by customer|receivables for October|"
                   "receivables from all customers|receivables total|total amount owed by customers|how much money is owed by customers|the money customers owe us|outstanding for customers|customers' debts|"
                   "our best customer owes us how much|who owes us the largest amount|biggest debt of a customer|how much may customers owe us|amount of receivables|unpaid invoices by customer|مستحقاتنا من كل العملاء|"
                   "أكبر مدين لنا|كم مجموع ديون العملاء|مستحقات العملاء بدون الضريبة|how much do custmers owe us|receivables from custommers|our recevables|من ما زال مدين لنا|من ما دفع|"
                   "how much do customers owe us in money|receivables in value please|who owes us the most in money|كم مستحقات العملاء من فضلك|كم مستحقات العملاء لو سمحت|مستحقات العملاء لو سمحت|كم مستحقات العملاء بالضبط|"
                   "ممكن تعطيني مستحقات العملاء",
    "payables": "suplier debts|كم owe للموردين|biggest debt to a supplier|payables by supplier|كم علينا من المال|كم علينا فلوس للموردين|how much do we owe supliers|debts to our supliers|what do we owe to vendorrs|"
                "what do we owe suppliers in value|what do we owe suppliers in money|what do we owe suppliers in money please|كم علينا الحين للموردين|كم علينا دلوقتي للموردين|كم علينا هلق للموردين|"
                "كم علينا للموردين هلق|كم بالضبط علينا للموردين|كم تقريبا علينا للموردين",
    "largest_order": "bigegst sales order|اكبر sales order|largest sales order value|highest value sales order|value of the largest sales order|total of the largest sales order|كم قيمة أكبر طلب بيع|"
                     "what is our largesst sales order",
    "best_customer": "who bought the most|best custmer|مين أكثر زبون اشترى|best عميل|best customer by sales|which customer gives us the most business|أفضل عميل حسب المبيعات",
    "best_item": "best prodcut|وش أكثر صنف ينباع|top صنف|top products by sales|أفضل صنف حسب المبيعات|أهم الأصناف",
    "overdue": "who is late|who is late paying|overude customer invoices|من تأخر في الدفع|customer invoices متأخرة|any customer invoice past its due date|فواتير عملاء تجاوزت موعدها|overdue invoices from customers|"
               "late payments from customers|فواتير متأخرة على العملاء|how many sales invoices are overdue|كم فاتورة عملاء متأخرة|can you check if we have overdue customer invoices|"
               "could you tell me whether there are overdue customer invoices|is there any overdue customer invoice|who is late please|is anyone late please|do we have customers who are late|هل في فواتير عملاء متأخرة|"
               "هل لدينا أي فاتورة عملاء متأخرة|هل توجد لدينا فواتير عملاء متأخرة|هل يوجد عندنا فواتير عملاء متأخرة|هل ما زال لدينا فواتير عملاء متأخرة|هل من فواتير عملاء متأخرة|ايه فواتير العملاء المتأخرة",
    "purchases_month": "purchaces|مشتريات October|what do we have to buy|value of goods bought|total bought this month|how much did we spend with suppliers|how much money have we spent|كم من المال صرفنا|"
                       "how much did we purchse",
    "sales_by_customer": "sales حسب العميل|كم مبيعاتنا للعملاء|إجمالي مبيعات كل عميل|sales to custmers",
    "sales_by_branch": "sales كل فرع|sales for every branch|total sales in each branch|إجمالي المبيعات حسب الفرع",
    "owed_until": "who owes us and how long|aging report|كم بقي على موعد سداد العملاء|when is money due from customers|متى يدفع العملاء المبالغ",
    "customer_orders": "طلبات للعملاء|orders الخيمة",
}


@pytest.mark.parametrize("question", list(ONE_TAP))
def test_a_clear_question_without_a_form_has_its_button_among_the_three(question):
    for text in split(ONE_TAP[question]):
        found = heard(text)
        assert found.question is None and question in found.near[:3], (text, found.near[:3])


@pytest.mark.parametrize("pick", [q for q in A.IDS if sides.SIDE[q]])
def test_an_ai_cannot_get_round_the_lists(pick):
    """It names a figure of one side for a question outside the lists: that is a button at most, beside one of the other side."""
    for text in (*REPORTED[::9], *REPORTED_AR[::9], *NOT_LISTED[::4], "who did you bill that is unpaid", "how is our business", "tell me about the orders"):
        found, out = heard(text), ask(text, PLAN, MONTH, HELD, "en", lambda _words, _ids: pick)
        assert pick not in found.pickable and out["kind"] != "answer" and "figure" not in out, text
        assert found.one or found.topic or "business" in text or {IN, OUT} <= {sides.SIDE[n["question"]] for n in out["near"]}, (text, out["near"])


def test_there_is_no_other_way_to_a_figure_of_one_side(monkeypatch):
    """Without the lists no sentence at all gets one."""
    monkeypatch.setattr(A, "LISTED", {})
    monkeypatch.setattr(A, "OF_CUSTOMER", {})
    for text in [t for t, _ in ALL + ALL_OF_CUSTOMER] + REPORTED + REPORTED_AR + NOT_LISTED:
        found = heard(text)
        assert side(found) is None and not any(sides.SIDE[q] for q in found.pickable), text


# ----- one word more, or another one -------------------------------------------------------------------------------
WORDS = {True: split("not|never|who|by|from us|to us|by us|us|we|they|it|customers|suppliers|the company|unpaid|paid|bought|except"),
         False: split("لا|غير|لم|من|من الشركة|منا|لنا|علينا|لهم|عليهم|العملاء|للعملاء|الموردين|للموردين|على|الشركة|ندفع|إلا")}
TURNED = {"we": "they", "us": "them", "our": "their", "owe": "are owed", "owes": "is owed by", "customers": "suppliers", "customer": "supplier", "clients": "vendors", "suppliers": "customers", "supplier": "customer", "purchase": "sales",
          "sales": "purchase", "buy": "sell", "sell": "buy", "bought": "sold", "sold": "bought", "to": "from", "from": "to", "by": "to", "who": "whom", "have": "are",
          "لنا": "علينا", "علينا": "لنا", "العملاء": "الموردين", "الموردين": "العملاء", "للموردين": "للعملاء", "المبيعات": "المشتريات", "المشتريات": "المبيعات", "بعنا": "اشترينا", "اشترينا": "بعنا", "عند": "من", "على": "من", "ندين": "يدين",
          "يدين": "ندين", "من": "لمن", "لمن": "من", "ندفعها": "يدفعها", "عميل": "مورد"}


def changed(text: str) -> set:
    """The sentence with one word more in every place, with one word less, and with one word turned round."""
    words = text.rstrip("?؟").split()
    more = {" ".join([*words[:i], w, *words[i:]]) for i in range(len(words) + 1) for w in WORDS[text.isascii()]}
    return more | {" ".join([*words[:i], *turned, *words[i + 1:]]) for i, word in enumerate(words) for turned in ([TURNED[word.lower()]] if word.lower() in TURNED else [], [])}


# The changed sentences that are of the lists too and ask something else than before. All the others with a figure ask the same question ("who owes us the most", "who owes us").
ASKS_ANOTHER = re.compile(r"\b(?:supplier|purchase|bought|buy|sold|sell|customer|sales)\b|receivables?$|الموردين|المشتريات|اشترينا|العملاء|المبيعات|بعنا")


@pytest.mark.parametrize("part", range(PARTS))
def test_a_word_more_or_another_one_gives_buttons_or_a_figure_that_is_still_right(part):
    for text, question in (ALL + ALL_OF_CUSTOMER)[part::PARTS]:
        for said in changed(text):
            found = heard(said)
            if side(found) is None:
                continue
            assert side(found) == whose(said), (said, text)
            assert shown(found) == question or ASKS_ANOTHER.search(said.lower()), (said, text)
