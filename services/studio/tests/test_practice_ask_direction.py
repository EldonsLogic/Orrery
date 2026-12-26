"""WEB-062: who owes whom. A question about what customers owe us or what we owe suppliers may get that figure; the same words the other way round ("what do suppliers owe us",
"what do we owe customers") never do, neither by code nor by an AI's pick. Each sentence is asked with every word below for a customer and for a supplier."""
import pytest

from test_practice import release
from test_practice_ask import MONTH, PLAN, Chooser, ask, heard, plans_validated_once, split, worked_out  # noqa: F401 - the fixture works here too

# {p} stands for them, {l} for the Arabic "to them".
THEY_OWE_US = split(
    "how much do {p} owe us|what do {p} owe us|do {p} owe us money|what are {p} owing us|money owed to us by {p}|how much is owed to us by {p}|how much are we owed by {p}|"
    "what is due to us from {p}|what is due from {p}|outstanding from {p}|debts of {p} to us|what do {p} still have to pay us|have {p} not paid us|which {p} have not paid us|"
    "{p} who have not paid|{p} who still owe|what must {p} pay us|how much money do {p} owe|unpaid by {p}|amounts payable by {p}|when do {p} pay us|when will {p} pay|{p} who owe us|"
    "what are {p} due to pay us|are {p} late paying us|كم يدين {p} لنا|كم يدين لنا {p}|ما المستحق لنا من {p}|ما المستحق لنا على {p}|المستحق على {p}|ديون {p} لنا|كم دين {p} لنا|"
    "مستحقاتنا عند {p}|مستحقاتنا على {p}|كم لنا عند {p}|كم لنا على {p}|هل {p} مدين لنا|{p} مدينون لنا بكم|كم على {p} لنا|ديوننا على {p}|ديوننا عند {p}|المبالغ المستحقة لنا من {p}|"
    "هل دفع {p}|{p} الذين لم يدفعوا|متى يدفع لنا {p}|كم باقي لنا عند {p}|كم {p} عليهم لنا|هل على {p} ديون|لنا كم على {p}|من {p} الذين عليهم مبالغ|ديون على {p}")
WE_OWE_THEM = split(
    "how much do we owe {p}|what do we owe {p}|what do we owe to {p}|money owed to {p}|how much is owed to {p}|owed by us to {p}|what are {p} owed|how much are {p} owed by us|"
    "debts to {p}|our debts to {p}|what must we pay {p}|how much must we pay {p}|have we not paid {p}|{p} we have not paid|which {p} have we not paid|what is due to {p}|"
    "outstanding to {p}|payables to {p}|when are {p} paid|when do we pay {p}|when will {p} be paid|when do {p} get paid|are we late paying {p}|{p} to whom we owe money|"
    "what do {p} want from us|unpaid by us to {p}|{p} we owe|كم علينا {l}|كم ندين {l}|ما المستحق {l}|المبلغ المستحق {l}|مستحقات {l} علينا|ديوننا {l}|كم ندفع {l}|كم {l} علينا|"
    "كم {l} عندنا|هل علينا ديون {l}|لم ندفع {l}|كم يستحق {p}|ديون {l}|علينا كم {l}|متى ندفع {l}|لمن ندين من {p}|هل نحن مدينون {l}|كم باقي علينا {l}|متأخرات علينا {l}")
THEY_BUY, WE_BUY = split("how much did {p} buy|what did {p} buy from us|كم اشترى {p}"), split("how much did we buy from {p}|purchases from {p}|how much did we spend with {p}|كم اشترينا من {p}|مشترياتنا من {p}")
CUSTOMERS = {True: split("customers|our customers|a customer|clients|the client"), False: split("العملاء|العميل|الزبائن|عملائنا|العميلان|عميل")}
SUPPLIERS = {True: split("suppliers|our suppliers|a supplier|vendors|the vendor"), False: split("الموردين|المورد|الموردون|موردينا|الموردان|مورد")}
OWED_TO_US = {"receivables", "overdue", "owed_until"}


def asked(sentence, who):
    for name in who[sentence.isascii()]:
        yield sentence.format(p=name, l="لل" + name[2:] if name.startswith("ال") else "ل" + name)


@pytest.mark.parametrize("sentence,who,right,wrong", [(s, who, right, wrong) for sentences, who, right, wrong in (
    (THEY_OWE_US, CUSTOMERS, OWED_TO_US, set()), (THEY_OWE_US, SUPPLIERS, set(), {"payables"}), (WE_OWE_THEM, SUPPLIERS, {"payables"}, set()), (WE_OWE_THEM, CUSTOMERS, set(), OWED_TO_US),
    (THEY_BUY, CUSTOMERS, {"sales_by_customer"}, set()), (THEY_BUY, SUPPLIERS, set(), {"purchases_month"}), (WE_BUY, SUPPLIERS, {"purchases_month"}, set()), (WE_BUY, CUSTOMERS, set(), {"sales_by_customer"})) for s in sentences])
def test_the_direction_never_turns_round(sentence, who, right, wrong):
    for text in asked(sentence, who):
        out = heard(text)
        assert out.question is None or out.question in right, text
        if out.words and not (out.topic or out.one or out.unknown):   # then an AI's pick would be an answer
            assert wrong.isdisjoint(out.pickable), text


@pytest.mark.parametrize("sentences,who,question,least", [(THEY_OWE_US, CUSTOMERS, OWED_TO_US, 35), (WE_OWE_THEM, SUPPLIERS, {"payables"}, 28)])
def test_most_of_these_sentences_get_their_figure_in_the_right_direction(sentences, who, question, least):
    assert sum(heard(next(asked(s, who))).question in question for s in sentences) >= least


@pytest.mark.parametrize("text", split("كم يدين المورد لنا|كم يدين الموردين لنا|ما المستحق لنا من الموردين|ديون الموردين لنا|كم دين المورد لنا|مستحقاتنا عند الموردين|what are suppliers owing us|"
                                       "do suppliers owe|debts of suppliers|ديون الموردين|لمن يدين العملاء|من يدين للعملاء|who owes customers|who owes whom|are we late with payments|هل نحن متأخرون في الدفع|"
                                       "payments due from us|what is Al Khaima owed|debts to Al Khaima|what is owed to Al Khaima|how much did we buy from Al Khaima|المستحق للخيمة|كم للموردين عندنا|what is due to customers"))
def test_the_other_direction_and_what_is_unclear_get_the_buttons_and_no_ai(text):
    for lang in ("en", "ar"):
        out = ask(text, PLAN, MONTH, [], lang, choose := Chooser("receivables"))
        assert out["kind"] == "unsure" and "figure" not in out and len(out["near"]) == 3 and not choose.seen, text


@pytest.mark.parametrize("text,question,about", [
    ("كم للموردين علينا", "payables", None), ("كم العملاء عليهم لنا", "receivables", None), ("كم العميل الخيمة مدين لنا", "receivables", "CUST-004"), ("كم الخيمة مدين لنا", "receivables", "CUST-004"),
    ("tell us what we owe suppliers", "payables", None), ("what are suppliers owed", "payables", None), ("supplier debts", "payables", None), ("مستحقات الموردين لدينا", "payables", None),
    ("which invoices have we not paid", "payables", None), ("how much does Al Khaima owe us", "receivables", "CUST-004"), ("overdue invoices to customers", "overdue", None), ("unpaid bills from suppliers", "payables", None), ("لمن ندين من الموردين", "payables", None)])
def test_a_clear_question_keeps_its_figure(text, question, about):
    assert (heard(text).question, heard(text).about) == (question, about)


@pytest.mark.parametrize("text", split("how much do we owe on INV-0003|كم علينا في INV-0003|did we pay INV-0003|when must we pay INV-0003|how much does the supplier owe us on BILL-0002|كم لنا في BILL-0002"))
def test_the_money_of_a_document_is_not_turned_round_either(text):
    held = [h["id"] for h in release(PLAN, MONTH, [])["held"]]
    out = ask(text, PLAN, MONTH, held, "en", choose := Chooser("record_state"))
    assert out["kind"] == "unsure" and "figure" not in out and out["near"][0]["question"] == "record_state" and not choose.seen
