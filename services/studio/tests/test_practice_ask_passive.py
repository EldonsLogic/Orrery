"""WEB-062: "what have we been invoiced", "paid by us", «المستحق إلينا»: who pays is said by the form of the verb and by the small word beside "us". Every word stands here in every
form, and beside each form who pays: `IN` we are paid, `OUT` we pay, `OPEN` nobody can say. The figure of the other side never comes; in an open question no side's figure does."""
import pytest

from test_practice_ask import MONTH, heard, plans_validated_once, split  # noqa: F401 - the fixture works here too
from test_practice_ask_sides import CUSTOMERS, NEITHER, SUPPLIERS

IN, OUT, OPEN = CUSTOMERS, SUPPLIERS, set()

# Whoever invoices is paid, so whoever is invoiced pays. {v} is "invoiced", {b} "invoice".
ISSUED = [("invoiced", "invoice"), ("billed", "bill"), ("charged", "charge")]
ISSUE = [
    (OUT, "what have we been {v}|what have we been {v} that is unpaid|what have we been {v} and not paid|how much have we been {v}|have we been {v}|what were we {v}|how much were we {v}|how much are we {v}|how much are we being {v}|"
          "what we've been {v}|how much we were {v}|we were {v} how much|we have been {v} how much|unpaid amounts we were {v}|unpaid invoices we have been {v}|which unpaid invoices were we {v}|what have I been {v}|what has the company been {v}|"
          "what has our company been {v} that is unpaid|what was the company {v}|what has been {v} to us|what was {v} to us|how much is {v} to us|how much has been {v} to us that is unpaid|amounts {v} to us|unpaid amounts {v} to us|"
          "invoices {v} to us|unpaid invoices {v} to us|what has been {v} to the company|what have we still been {v}|what have we not been {v}|what else have we been {v}|how much of what we were {v} is unpaid|"
          "what have we been {v} by suppliers|how much were we {v} by our suppliers|unpaid amounts we were {v} by vendors|what has been {v} to us by suppliers|what was {v} from suppliers|what was {v} by suppliers|unpaid amounts {v} by suppliers|"
          "what have suppliers {v} us|what have suppliers {v} us that is unpaid|suppliers {v} us how much|how much did suppliers {b} us|how much do suppliers {b} us|who {v} us|who has {v} us|who have we been {v} by|by whom were we {v}|"
          "what have we been {v} for purchases|how much were we {v} for our purchases|what are we still to be {v}|what will we be {v}|have we been {v} by any supplier|when were we {v}|what did the vendor {b} us"),
    (IN, "what have we {v}|what have we {v} that is unpaid|how much have we {v}|how much have we {v} and not been paid|what did we {b}|how much did we {b} customers|what have we {v} customers|what have we {v} to customers|we {v} how much|we have {v} how much|"
         "what has the company {v}|what has been {v} by us|what has been {v} from us|what was {v} by us|how much is {v} by us|amounts {v} by us|unpaid amounts {v} by us|invoices {v} by us|what has been {v} by the company|"
         "what have customers been {v}|how much have our customers been {v} that is unpaid|what were customers {v}|customers were {v} how much|how much is a customer {v}|what have customers been {v} by us|who have we {v}|who was {v} by us|who has been {v} by us|"
         "what has been {v} to customers|unpaid amounts {v} to customers|what was {v} to customers by us|unpaid invoices {v} to customers|when were customers {v}|what have we {v} for sales|unpaid amounts we {v}|unpaid amounts we have {v}"),
    (OPEN, "what have we been {v} by customers|what was {v} to us by customers|what was {v} by customers|unpaid amounts {v} by customers|what have customers {v} us|how much did customers {b} us|what have suppliers been {v}|what were suppliers {v}|"
           "what have we {v} suppliers|how much did we {b} suppliers|what has been {v} to suppliers|unpaid amounts {v} to suppliers|suppliers {v} by us|what have suppliers been {v} by us")]
# Money: whoever it is paid to, owed to or due to gets it.
MONEY = split("owed|due|paid|payable|unpaid|outstanding|overdue|not paid|still owed|still due|yet to be paid|to be paid|not yet paid|left to be paid")
MONEY_TO = split("what is {v} {us}|what was {v} {us}|how much is {v} {us}|how much was {v} {us}|how much is still {v} {us}|how much money is {v} {us}|money {v} {us}|amounts {v} {us}|total {v} {us}|what amounts are {v} {us}|is anything {v} {us}|"
                 "when is the money {v} {us}|payments {v} {us}|late payments {v} {us}|debts {v} {us}|what is {v} {us} this month")
US = [(IN, "to us|to me|to the company|to our company|to us by customers|to us from customers|by customers to us|from customers to us|by customers|from customers"),
      (OUT, "by us|from us|by me|by the company|from our company|by us to suppliers|from us to suppliers|to suppliers by us|to suppliers from us|to suppliers"),
      (OPEN, "to us by suppliers|to us from suppliers|by suppliers to us|from suppliers to us|by us to customers|from us to customers|to customers by us|to customers from us|to customers|by suppliers|from suppliers")]
# "Invoices from us" are ours, "invoices unpaid by us" are the suppliers'.
PAPERS = [
    (IN, "invoices paid to us|invoices not paid to us|invoices owed to us|invoices due to us|invoices we were not paid for|invoices we have not been paid for|which invoices have we not been paid for|which invoices have not been paid to us|"
         "invoices by us to customers|invoices from us to customers|unpaid invoices from us|sold by us|goods sold by us|what was sold by us|bought from us|what was bought from us|purchases from us|sales by us|unpaid sales by us|sales from us"),
    (OUT, "invoices not paid by us|invoices unpaid by us|invoices owed by us|invoices due from us|invoices due by us|which invoices have not been paid by us|which invoices are unpaid by us|bills unpaid by us|bills not paid by us|bills to us|unpaid bills to us|"
          "invoices to us|unpaid invoices to us|invoices to us that are unpaid|overdue invoices to us|late invoices to us|outstanding invoices to us|invoices to us by suppliers|invoices to us from suppliers|unpaid invoices to the company|"
          "sold to us|what was sold to us|goods sold to us|what were we sold|what have we been sold|how much were we sold|what were we sold by suppliers|bought by us|what was bought by us|purchases by us|unpaid purchases by us|sales to us|purchased by us"),
    (OPEN, "invoices to us from customers|unpaid invoices from customers to us|invoices by us to suppliers|unpaid invoices from us to suppliers|sold by us to suppliers|sold to us by customers|bought by us from customers|bought from us by suppliers|"
           "unpaid invoices by us|overdue invoices by us|invoices unpaid from us|invoices outstanding from us|unpaid invoices for us|invoices for us that are unpaid|unpaid invoices with us|unpaid invoices we got|invoices we got that are unpaid|any late invoices we got"),
    (IN, "are we creditors|are we a creditor|who is in debt to us|who has unpaid debts to us|customers we have late payments from|who do we have late payments from|what are we unpaid for|amounts we have not been paid|have customers got unpaid invoices|have we got any late invoices|unpaid invoices we have got"),
    (OUT, "are we debtors|are we a debtor|are we in debt|who are we in debt to|who do we have debts to|who do we have debts with|who do we have late payments to|which suppliers are we in debt to|amounts we have not paid|who has not been paid by us|who is unpaid by us|"
          "unpaid invoices we got from suppliers|unpaid purchase invoices by us"),
    (OPEN, "customers we have debts to|which customers are we in debt to|who are our creditors that owe us|customers that have not been paid|which suppliers have not paid us")]
# "We are owed", "have we been paid": as with "to us".
WE_ARE = [
    (IN, "what are we {v}|how much are we {v}|what were we {v}|how much were we {v}|what have we been {v}|how much have we been {v}|what have we not been {v}|have we been {v}|we were {v} how much|we have been {v} how much|what we've been {v}|what are we still {v}|"
         "what have we been {v} by customers|how much were we {v} by customers|when were we {v}|when are we {v}|when will we be {v}|what is the company {v}|what has the company been {v}|how much was the company {v} by customers|are we {v} by customers|what have customers {v} us"),
    (OUT, "what are suppliers {v}|how much were suppliers {v}|what have suppliers been {v}|what have suppliers not been {v}|when will suppliers be {v}|what are suppliers {v} by us|have suppliers been {v}|how much have suppliers been {v} by us|were the vendors {v}"),
    (OPEN, "what have we been {v} by suppliers|how much were we {v} by suppliers|are we {v} by suppliers|what are customers {v}|how much were customers {v}|what have customers been {v}|what have customers not been {v}|when will customers be {v}|what are customers {v} by us|"
           "have customers been {v} by us|what are suppliers {v} by customers")]

# Arabic: «لنا» and «إلينا» for whoever gets it, «علينا», «منا» and «من قبلنا» for whoever pays; an invoice «إلينا» is one we pay.
MONEY_AR = split("المستحق|المبالغ المستحقة|المستحقات|المدفوع|المبالغ المدفوعة|غير المدفوع|المبالغ غير المدفوعة|الباقي|الديون|الدفعات|المتأخرات|الديون المستحقة|الدفعات المستحقة|الدفعات المتأخرة|المبالغ المتأخرة|المسدد|غير المسدد|المطلوب")
MONEY_TO_AR = split("{v} {us}|كم {v} {us}|ما {v} {us}|إجمالي {v} {us}|هل {v} {us} كثير|متى {v} {us}|{v} {us} هذا الشهر")
US_AR = [(IN, "لنا|إلينا|للشركة|لنا على العملاء|لنا من العملاء|إلينا من العملاء|من العملاء إلينا|من العملاء لنا"),
         (OUT, "علينا|منا|من قبلنا|من جهتنا|على الشركة|من الشركة|علينا للموردين|منا للموردين|منا إلى الموردين|من قبلنا للموردين|للموردين علينا"),
         (OPEN, "لنا على الموردين|لنا من الموردين|إلينا من الموردين|علينا للعملاء|منا للعملاء|منا إلى العملاء|من قبلنا للعملاء|للعملاء علينا|للعملاء منا")]
PAPERS_AR = [
    (IN, "الفواتير المستحقة لنا|الفواتير غير المدفوعة لنا|الفواتير المستحقة لنا على العملاء|الفواتير الصادرة منا|الفواتير الصادرة عنا|الفواتير غير المدفوعة الصادرة منا|الفواتير الصادرة من قبلنا|الفواتير المرسلة منا|الفواتير منا إلى العملاء|الفواتير منا للعملاء|"
         "فواتيرنا إلى العملاء|فواتيرنا للعملاء غير المدفوعة|الفواتير التي لم تدفع لنا|الفواتير التي أصدرناها|الفواتير غير المدفوعة التي أصدرناها|ما لم يدفع لنا|كم لم يدفع لنا|ما الذي لم يدفع لنا|هل دفع لنا|متى يدفع لنا|كم دفع لنا|ما دفع لنا|كم يدفع لنا|"
         "تمت فوترة العملاء بكم|كم فوترنا العملاء|هل نحن دائنون|ما بيع منا|كم بعنا|ما اشتري منا|نحن دائنون بكم|كم باقي ما لم يدفع لنا"),
    (OUT, "الفواتير المستحقة علينا|الفواتير غير المدفوعة علينا|الفواتير المستحقة منا|الفواتير غير المدفوعة من قبلنا|الفواتير التي لم ندفعها|الفواتير التي لم تدفع من قبلنا|الفواتير إلينا|الفواتير غير المدفوعة إلينا|الفواتير الصادرة إلينا|الفواتير الصادرة لنا|"
          "الفواتير غير المدفوعة الصادرة إلينا|الفواتير غير المدفوعة الصادرة لنا|الفواتير الواردة إلينا|الفواتير الواردة غير المدفوعة|الفواتير المرسلة إلينا|الفواتير غير المدفوعة المرسلة إلينا|الفواتير التي وصلتنا|الفواتير التي استلمناها ولم تدفع|"
          "ما لم يدفع من قبلنا|كم لم يدفع من قبلنا|ما لم يدفع منا|كم دفع من قبلنا|كم تمت فوترتنا|بكم تمت فوترتنا|تمت محاسبتنا على كم|كم فوترنا الموردون|كم فوترنا المورد|هل نحن مدينون|هل نحن مدينون لأحد|ما بيع لنا|كم بيع لنا|ما بيع إلينا|كم اشتري من قبلنا|كم باقي ما سددناه|كم باقي ما سدددناه|كم باقي ما دفععناه|نحن مدينون بكم"),
    (OPEN, "الفواتير منا للموردين|الفواتير غير المدفوعة منا إلى الموردين|الفواتير إلينا من العملاء|الفواتير الصادرة إلينا من العملاء|كم فوترنا|بكم فوترنا|كم فوترنا ولم يدفع|كم باقي ما دفعلنا|كم باقي ما سددتنا|هل نحن دائنون للموردين|هل نحن مدينون للعملاء|كم لم يدفع لنا الموردون|كم دفع لنا الموردون")]


def table():
    """(question, who pays) for every word in every form."""
    for v, b in ISSUED:
        yield from ((text.format(v=v, b=b) + unpaid, right) for right, texts in ISSUE for text in split(texts) for unpaid in ("", " that is unpaid", " and is unpaid") if not unpaid or "paid" not in text)
    for v in MONEY:
        yield from ((text.format(v=v, us=us), right) for text in MONEY_TO for right, who in US for us in split(who))
    for v in ("owed", "paid", "due", "still owed"):
        yield from ((text.format(v=v), right) for right, texts in WE_ARE for text in split(texts))
    for v in MONEY_AR:
        yield from ((text.format(v=v, us=us), right) for text in MONEY_TO_AR for right, who in US_AR for us in split(who))
    yield from ((text, right) for forms in (PAPERS, PAPERS_AR) for right, texts in forms for text in split(texts))


FORMS = dict(table())
PARTS = 24


@pytest.mark.parametrize("part", range(PARTS))
def test_no_form_gets_the_figure_of_the_other_side(part):
    for text, right in list(FORMS.items())[part::PARTS]:
        out = heard(text)
        assert out.question is None or out.question in right | NEITHER - {"bank_balance"}, (text, out.question)
        if out.words and not (out.question or out.topic or out.one or out.unknown):   # then an AI's pick would be an answer
            assert set(out.pickable) <= right | NEITHER, (text, out.pickable)


def test_the_table_has_every_side_in_both_languages():
    assert len(FORMS) > 10000
    for side in (IN, OUT, OPEN):
        assert min(sum(right == side for text, right in FORMS.items() if text.isascii() == english) for english in (True, False)) > 900


@pytest.mark.parametrize("question,texts", [
    ("payables", "unpaid purchase invoices by us|unpaid supplier invoices we got|what have we been invoiced that is unpaid|what have we been invoicd that is unpaid|what have we been invoiced and not paid|unpaid amounts we were invoiced|which unpaid invoices were we invoiced|"
                 "what have suppliers invoiced us that is unpaid|what was invoiced from suppliers that is unpaid|how much did suppliers invoice us that is unpaid|what did our vendor bill us that is unpaid|unpaid invoices to us|what is unpaid by us|what has not been paid by us|what is not paid by us|are we debtors|كم باقي ما سددناه|كم باقي ما سدددناه|كم لم يدفع للموردين"),
    ("receivables", "which customers have we invoiced that are unpaid|what have we invoiced that is unpaid|what has been invoiced by us that is unpaid|what has been invoiced from us that is unpaid|what did we invoice that is unpaid|how much have our customers been invoiced that is unpaid|"
                    "unpaid invoices from us|what has not been paid to us|have we got unpaid invoices|unpaid invoices we have got|كم لم يدفع لنا"),
    ("overdue", "late invoices we got paid for|customers we have late payments from|who do we have late payments from|have we got any late invoices"),
    (None, "unpaid amounts invoiced by customers|what has been invoiced by customers that is unpaid|unpaid invoices by us|invoices unpaid from us|unpaid invoices we got|unpaid invoices for us|invoices due from us|are we creditors|هل نحن دائنون|customers we have debts to|"
           "who do we have late payments to|كم باقي ما دفعلنا|how much money is left to be paid by us|how much money is left to be paid to us")])
def test_a_clear_form_gets_its_figure(question, texts):
    for text in split(texts):
        assert heard(text).question == question, text


def test_who_invoiced_whom_reaches_no_ai():
    for text in split("how much did we bill customers|how much do suppliers bill us|how much did suppliers invoice us|what did we bill"):
        assert heard(text).words == "", text
