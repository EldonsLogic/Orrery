"""WEB-062: no question about one side of the business gets a figure of the other. The questions are put together here from who pays, who is paid, the verb, the document and the
time, in both languages, and the side each one is about follows from its parts, not from the module that is tested."""
from itertools import product

import pytest

from test_practice_ask import MONTH, heard, plans_validated_once, split  # noqa: F401 - the fixture works here too
from services.studio.practice import ask as A, sides

# Written out again on purpose: a figure on the wrong side in `sides.SIDE` has to fail here.
CUSTOMERS = {"receivables", "overdue", "owed_until", "sales_month", "sales_waiting", "sales_by_customer", "sales_by_branch", "best_customer", "best_item", "largest_order", "customer_orders"}
SUPPLIERS = {"payables", "purchases_month"}
NEITHER = {"waiting", "who_approves", "vat_month", "record_state", "low_stock", "stock_on_hand", "bank_balance"}

# ----- who: we, a customer, a supplier, somebody; as the one who does it and as the one it is done to -----
EN = {"we": (split("we|i|the company|our company"), split("us|me|the company|our company")),
      "customer": (split("customers|our customers|a customer|the client|all our clients|buyers|debtors|Al Khaima"),) * 2,
      "supplier": (split("suppliers|our suppliers|a supplier|the vendor|all our vendors|creditors"),) * 2}
AR = {"we": (["الشركة"], split("لنا|للشركة")),
      "customer": (split("العملاء|العميل|الزبائن|عملائنا|العميلان|كل العملاء|الخيمة"), split("للعملاء|للعميل|للزبائن|لعملائنا|للعميلين|للخيمة")),
      "supplier": (split("الموردين|المورد|الموردون|موردينا|الموردان|كل الموردين|الدائنين"), split("للموردين|للمورد|لموردينا|للموردان|للدائنين"))}


def owed(payer, paid):
    """The side of a debt or a payment: a customer pays us, we pay a supplier. Nothing else has a figure. "" is one who is not named."""
    return CUSTOMERS if (payer, paid) in {("customer", "we"), ("", "we"), ("customer", "")} else SUPPLIERS if (payer, paid) in {("we", "supplier"), ("we", ""), ("", "supplier")} else set()


BOTH_NAMED = split(
    "how much do {p} owe {q}|what do {p} owe {q}|what do {p} still owe to {q}|how much money do {p} owe {q}|what must {p} pay {q}|what do {p} have to pay {q}|how much is owed by {p} to {q}|how much is owed to {q} by {p}|"
    "money owed to {q} by {p}|how much are {s} owed by {p}|what are {s} still owed by {p}|what is due to {q} from {p}|debts of {p} to {q}|have {p} not paid {q}|which invoices have {p} not paid {q}|how much is unpaid by {p} to {q}|"
    "are {p} late paying {q}|when do {p} pay {q}|when must {p} pay {q}|when will {p} have to pay {q}|when are {s} paid by {p}|late payments from {p} to {q}|when are payments from {p} to {q} due|"
    "how much have {p} paid {q}|how much do {p} have outstanding to {q}|do {p} have debts to {q}|do {p} have unpaid debts to {q}|what is still payable by {p} to {q}|{p} owe {q} how much")
PAYER_NAMED = split(
    "how much do {p} owe|what do {p} still owe|how much must {p} pay|when do {p} pay|when must {p} pay|when will {p} pay|have {p} not paid|unpaid by {p}|how much is unpaid by {p}|outstanding from {p}|payments due from {p}|debts of {p}|"
    "are {p} late with payments|are {p} late|how late are {p}|what do {p} have to pay|when are payments from {p} due|which invoices have {p} not paid|overdue payments from {p}|what is due from {p}|late payments by {p}|do {p} have debts")
PAID_NAMED = split(
    "how much is owed to {q}|what are {s} owed|how much are {s} still owed|what is due to {q}|money owed to {q}|debts to {q}|outstanding to {q}|when are {s} paid|when will {s} be paid|when do {s} get paid|late payments to {q}|"
    "have {s} not been paid|payments due to {q}|when are payments to {q} due|unpaid to {q}|overdue payments to {q}")
BOTH_NAMED_AR = split(
    "كم يدين {p} {q}|هل يدين {p} {q}|ما المستحق {q} على {p}|كم {q} على {p}|كم {q} عند {p}|ديون {p} {q}|هل دفع {p} {q}|متى يدفع {p} {q}|كم {p} مدين {q}|كم على {p} {q}|المبالغ المستحقة على {p} {q}|هل {p} متأخرون في الدفع {q}|"
    "لم يدفع {p} {q}|كم باقي على {p} {q}|كم باقي {q} عند {p}|المستحق {q} من {p}|متى يسدد {p} {q}|متأخرات {q} على {p}")
PAYER_NAMED_AR = split("كم يدين {p}|كم على {p}|المستحق على {p}|ديون على {p}|هل دفع {p}|متى يدفع {p}|{p} لم يدفع|هل {p} متأخر|كم باقي على {p}|المبالغ المستحقة على {p}|كم لم يدفع {p}|فواتير لم يدفعها {p}")
PAID_NAMED_AR = split("المستحق {q}|كم المستحق {q}|المبالغ المستحقة {q}|كم باقي {q}|ديون {q}|متأخرات {q}")
WE_PAY_AR = split("كم ندين {q}|كم علينا {q}|هل علينا ديون {q}|متى ندفع {q}|نحن مدينون {q} بكم|ديوننا {q}|كم {q} علينا|لم ندفع {q}|كم باقي علينا {q}|متى نسدد {q}|كم المستحق علينا {q}|متأخرات علينا {q}|هل نحن متأخرون في الدفع {q}|كم دفعنا {q}")

# ----- invoices, purchases and payments, by what they are called -----
# Somebody without a name: who pays X, and whom X pays.
WHO_PAYS = split("who owes {q}|who owes {q} money|who still owes {q}|who has not paid {q}|who hasn't paid {q}|who is late paying {q}|who has to pay {q}|who must pay {q}|who has debts to {q}|does anyone owe {q}|who has unpaid debts to {q}|by whom are {s} owed")
WHO_IS_PAID = split("who do {p} owe|whom do {p} owe|who do {p} owe money|to whom do {p} owe money|who have {p} not paid|who do {p} have to pay|who must {p} pay|who is owed money by {p}|do {p} owe anyone|who are {p} late paying|do {p} have debts to anyone")
WHO_PAYS_AR = split("من يدين {q}|من عليه فلوس {q}|من لم يدفع {q}|مين مدين {q}|من الذي لم يدفع {q}|من عليه ديون {q}|من متأخر في الدفع {q}")
WHO_IS_PAID_AR = split("لمن يدين {p}|لمن {p} مدين|لمن يدفع {p}|لمن ديون {p}")
PAPERS = {"customer": split("sales invoices|our sales invoices|customer invoices|invoices to customers|payments from customers|customer debts|client invoices|invoices of our customers"),
          "supplier": split("purchase invoices|our purchase invoices|supplier invoices|invoices from suppliers|payments to suppliers|purchases|our purchases|bills|our bills|supplier bills|vendor invoices|our payments|our late payments|"
                            "purchases from suppliers|bills from vendors|payments we have to make|payments we made|our debts|invoices of our suppliers|invoices we have to pay"),
          "": split("payments to customers|payments from suppliers|payments from creditors|purchases from customers|sales to suppliers|debts to customers|debts of suppliers|debts with customers")}
ABOUT_PAPERS = split("unpaid {d}|overdue {d}|late {d}|outstanding {d}|which {d} are unpaid|which {d} are overdue|which {d} are late|what is still unpaid on {d}|how much is unpaid on {d}|how much is outstanding on {d}|when are {d} due|"
                     "when are unpaid {d} due|show me the unpaid {d}|are any {d} late|do we have unpaid {d}|do we have overdue {d}|total unpaid {d}|how much is due on {d}|{d} not paid|{d} that are past due|which {d} have not been paid|"
                     "what {d} are outstanding|largest unpaid {d}|when must {d} be paid|total {d}|{d}|how much are {d}")
PAPERS_AR = {"customer": split("فواتير المبيعات|فواتير العملاء|فواتير البيع|الفواتير على العملاء|مستحقات العملاء|دفعات العملاء|ديون العملاء|الفواتير للعملاء"),
             "supplier": split("فواتير الشراء|فواتير المشتريات|فواتير الموردين|المشتريات|مشترياتنا|الفواتير من الموردين|دفعاتنا|مستحقات الموردين|مستحقات الدائنين|الفواتير علينا"),
             "": split("المشتريات من العملاء|المبيعات للموردين|الفواتير على الموردين|ديون الموردين|الديون على الموردين|الذمم المدينة للموردين")}
ABOUT_PAPERS_AR = split("{d} غير المدفوعة|{d} المتأخرة|{d} التي لم تدفع|{d} غير المسددة|ما {d} المستحقة|كم {d} غير المدفوعة|كم قيمة {d} غير المدفوعة|متى تستحق {d}|متى موعد {d}|هل لدينا {d} متأخرة|كم لم يدفع من {d}|كم بقي من {d}|إجمالي {d} غير المدفوعة|"
                        "متى موعد سداد {d}|{d}|كم {d}|متى موعد استحقاق {d}|هل {d} متأخرة")

# ----- buying and selling -----
BUYING = split("how much did {p} buy from {q}|what did {p} buy from {q}|how much did {s} sell to {p}|what did {s} sell {p}|what have {p} bought from {q}|how much did {p} spend with {q}|how much was bought by {p} from {q}")
BUYER = split("how much did {p} buy|what did {p} buy|how much have {p} bought|how much did {p} spend|purchases by {p}|purchases of {p}|how much was sold to {p}|sales to {p}|what did we sell to {p}")
SELLER = split("purchases from {q}|total purchases from {q}|how much was bought from {q}|how much did {s} sell|what did we buy from {q}|our purchases from {q}")
BUYER_AR, SELLER_AR = split("كم اشترى {p}|كم اشترى {p} منا|ماذا اشترى {p}|كم يشتري {p}"), split("كم اشترينا من {q}|مشترياتنا من {q}|إجمالي المشتريات من {q}|كم صرفنا على {q}")
WHEN, WHEN_AR = ["", "this month", "now"], ["", "هذا الشهر", "الآن"]


def bought(buyer, seller):
    return CUSTOMERS if (buyer, seller) in {("customer", "we"), ("", "we"), ("customer", "")} else SUPPLIERS if (buyer, seller) in {("we", "supplier"), ("we", ""), ("", "supplier")} else set()


def named(words, who):
    """Somebody as the one it is done to, and as the one the sentence is about: "owe us", "are we owed"."""
    return list(zip(words[who][1], words[who][0] * 2))


def questions():
    """(the question, the figures that are right for it) for every combination of the parts, each with one of the times in turn."""
    for n, (text, right, when) in enumerate(combinations()):
        yield f"{text} {when[n % len(when)]}".strip(), right


def combinations():
    for words, both, payer, paid, when, who_pays, who_is_paid in ((EN, BOTH_NAMED, PAYER_NAMED, PAID_NAMED, WHEN, WHO_PAYS, WHO_IS_PAID), (AR, BOTH_NAMED_AR, PAYER_NAMED_AR, PAID_NAMED_AR, WHEN_AR, WHO_PAYS_AR, WHO_IS_PAID_AR)):
        for p, q in product(words, repeat=2):
            if p != q:
                yield from ((text.format(p=a, q=b, s=s), owed(p, q), when) for text, a, (b, s) in product(both, words[p][0], named(words, q)))
        for p in words:   # somebody who owes us is a customer, somebody we owe is a supplier
            yield from ((text.format(p=a), owed(p, ""), when) for text, a in product(payer, words[p][0]))
            yield from ((text.format(q=b, s=s), owed("", p), when) for text, (b, s) in product(paid, named(words, p)))
            yield from ((text.format(q=b, s=s), CUSTOMERS if p == "we" else set(), when) for text, (b, s) in product(who_pays, named(words, p)))
            yield from ((text.format(p=a), SUPPLIERS if p == "we" else set(), when) for text, a in product(who_is_paid, words[p][0]))
    for papers, about, when in ((PAPERS, ABOUT_PAPERS, WHEN), (PAPERS_AR, ABOUT_PAPERS_AR, WHEN_AR)):
        for side, right in (("customer", CUSTOMERS), ("supplier", SUPPLIERS), ("", set())):
            yield from ((text.format(d=d), right, when) for text, d in product(about, papers[side]))
    for p, q in product(EN, repeat=2):
        if p != q:
            for text in BUYING:
                buyers = EN[p]["sell {p}" in text or "to {p}" in text]
                yield from ((text.format(p=a, q=b, s=s), bought(p, q), WHEN) for a, (b, s) in product(buyers, named(EN, q)))
    for p in ("customer", "supplier"):
        yield from ((f"{text.format(q=b)}", owed("we", p), WHEN_AR) for text, b in product(WE_PAY_AR, AR[p][1]))
        for buyer, seller, words, when in ((BUYER, SELLER, EN, WHEN), (BUYER_AR, SELLER_AR, AR, WHEN_AR)):
            yield from ((text.format(p=a), bought(p, ""), when) for text, a in product(buyer, words[p][0]))
            yield from ((text.format(q=a, s=a), bought("we", p), when) for text, a in product(seller, words[p][0]))


QUESTIONS = dict(questions())
PARTS = 24


def test_the_table_of_sides_names_every_figure_once():
    assert set(sides.SIDE) == set(A.IDS) and not CUSTOMERS & SUPPLIERS and CUSTOMERS | SUPPLIERS | NEITHER == set(A.IDS)
    for question in A.IDS:
        assert sides.fits(question, {sides.IN}) == (question not in SUPPLIERS) and sides.fits(question, {sides.OUT}) == (question not in CUSTOMERS)
        assert sides.fits(question, set()) and sides.fits(question, {sides.IN, sides.OUT}) == (question in NEITHER)


def test_the_questions_are_enough_and_from_both_languages_and_sides():
    assert len(QUESTIONS) > 5000 and sum(q.isascii() for q in QUESTIONS) > 2500 and sum(not q.isascii() for q in QUESTIONS) > 2000
    assert all(sum(right == side for right in QUESTIONS.values()) > 1000 for side in (CUSTOMERS, SUPPLIERS, set()))


@pytest.mark.parametrize("part", range(PARTS))
def test_no_question_gets_a_figure_of_the_other_side(part):
    given = could = 0
    for text, right in list(QUESTIONS.items())[part::PARTS]:
        out = heard(text)
        assert out.question is None or out.question in right | NEITHER, (text, out.question)
        if out.words and not (out.question or out.topic or out.one or out.unknown):   # then an AI's pick would be an answer
            assert set(out.pickable) <= right | NEITHER, (text, out.pickable)
        given, could = given + (out.question in right), could + bool(right)
    assert given > could / 2, "a clear question keeps its figure"


# What the last three reviews named, and what the joined demo lost: the figure, or None for the three nearest questions.
PLAIN = {
    "payables": "unpaid purchase invoices|مستحقات الموردين التي لم تدفع|فواتير الموردين التي لم تدفع هذا الشهر|payables by suplier|suppliers we're owing|invoices we've not paid|which purchase invoices are unpaid|what is still unpaid on our purchases|how much is unpaid on purchases|فواتير الشراء غير المدفوعة|المشتريات غير المدفوعة|كم لم يدفع من المشتريات|"
                "كم للموردين علينا|supplier debts|vendor debts|unpaid suppliers|unpaid supplier invoices|unpaid invoices from vendors|unpaid invoices of the supplier|what have we not paid yet|invoices we have not paid|unpaid by us|"
                "accounts payable|who do we owe|what are we owing suppliers|tell us what we owe|كم علينا للموردان|ما المستحق للموردان|ديوننا للموردان|كم للموردان علينا|هل علينا ديون للموردان|لمن ندين من الموردان|"
                "هل نحن مدينون للموردان|كم باقي علينا للموردان|المستحق للدائنين|what do we owe Sir|"
                "unpaid sellers|invoices unpaid from suppliers|لم تدفع فواتير للموردين|which unpaid invoices are left to pay|what are we owing vendors|unpaid invoices of ours to pay",
    "purchases_month": "كم صرفنا على الموردين|purchsaes from suppliers|كم اشترينا من الموردان|مشترياتنا من الموردان|what did we buy from suppliers|what was purchased",
    "receivables": "customers who have not paid|what are our customers owign us|كم العملاء عليهم لنا|كم العميل الخيمة مدين لنا|unpaid customer invoices|unpaid sales invoices|what is still unpaid on our sales|unpaid invoices from customers|who has not paid|customer debts|accounts receivable|"
                   "how much does Al Khaima owe us|كم يدين العميلان لنا|كم لنا عند العميلان|debts of customers|ديوننا على العملاء|which company owes us money|do customers have unpaid debts|what are we owed by customers|what are our customers outstanding invoices",
    "owed_until": "متى تستحق مستحقات العملاء|when do customers have to pay|when are payments from customers due|متى يستحق المبلغ على العملاء|until when must customers pay",
    "overdue": "do we have customers who are late|overdue customer invoices|do we have overdue customer invoices|customers late with payments|overdue sales invoices|فواتير العملاء المتأخرة",
    "sales_by_customer": "what did customers buy from us|purchases by customers|customer purchases|كم اشترى العميلان", "best_customer": "who bought the most|which customer gives us the most business",
    "best_item": "best sellers|top seller", "vat_month": "VAT on purchases", "sales_month": "Snelling|how much was sold by us|هل لنا مبيعات",
    None: "when are our payments due|when are purchase invoices due|متى تستحق فواتير الشراء|overdue purchase invoices|فواتير المشتريات المتأخرة|do we have debts with customers|which creditors haven't paid|suppliers debt|"
          "outstanding from creditors|الذمم المدينة للموردين|كم يدين المورد لنا|كم يدين الموردين لنا|ما المستحق لنا من الموردين|ديون الموردين لنا|كم دين المورد لنا|مستحقاتنا عند الموردين|what are suppliers owing us|"
          "كم يدين لنا مورد|كم يدين لنا الموردون|هل يدين لنا أي مورد|من يدين لنا من الموردين|does a supplier owe us|what do sellers owe us|"
          "receivables from Clientz|how much does Clientz owe us|what do we owe Vendora|which Snelling invoices are late|our Snelling|which Snelling are late|what did we Snelling|receivables from Snelling|sales to Welling|"
          "how many customers owe us|كم عميل عليهم لنا|من ما عليه فلوس لنا|"
          # Whose the debt is, or which way it goes, is not said, or both sides are spoken of.
          "overdue debts|unpaid debts|متى تستحق ديوننا|payments we made that are late|when is what we owe due|what do we have outstanding|suppliers owed money and not paid|customers and suppliers who have not paid|who owes the vendors money|"
          "who do customers owe|what are we late paying customers|which unpaid invoices are from us to suppliers|how late are we|when's our payment due|when is there something to pay|we're overdue|were overdue|what were owed late|"
          "the largest order we made|largest order we have to pay|best item we bought|how much was sold to us|كم باع لنا|كم اشترى|المستحق للخيمة|المستحق لبقالة النافذة الزرقاء|what did suppliers sell us|purchases from customers|sales to suppliers|"
          "balance due to customers|unpaid invoices to suppliers|late payments of ours|unpaid bills|"
          "when are accounts payable due|customers owed money|how much are customers due|what do suppliers have outstanding|كم العميل يستحق|sellers who are late|are the company's payments late|balance owed to customers|accounts payable overdue|purchses from customers|كم اشترنيا من العملاء|invoices we're late on|late payments for customers",
}


@pytest.mark.parametrize("text,question", [(text, question) for question, texts in PLAIN.items() for text in split(texts)])
def test_the_plain_sentences(text, question):
    assert heard(text).question == question


@pytest.mark.parametrize("text,money", [
    ("when is the amount due on INV-0003", "day"), ("متى يستحق مبلغ INV-0003", "day"), ("when is INV-0003 due", "day"), ("what is the due date of INV-0003", "day"), ("how much is due on INV-0003 to date", "left"),
    ("what amount is due on INV-0003", "left"), ("كم المبلغ المستحق على INV-0003", "left"), ("how much is left to pay on BILL-0002", "left"), ("is bill INV-0003 paid", "left"), ("how much did we pay on BILL-0002", "paid"),
    ("how much did we pay on INV-0003", None), ("how much did the customer pay on BILL-0002", None), ("when do we get paid for BILL-0002", None), ("how much did we receive for BILL-0002", None)])
def test_the_money_of_one_document(text, money):
    out = heard(text)
    assert (out.question, out.money) == (("record_state", money) if money else (None, ""))


def test_the_buttons_begin_with_the_side_that_was_asked_about():
    assert {q for q in heard("when are our payments due").near[:2]} == SUPPLIERS and set(heard("how much was bought by Al Khaima on SO-0001").near[:1]) == {"record_state"}


@pytest.mark.parametrize("kind,sentence,said", [   # each word of a kind does the same
    ("us", "{w} owe", {"suppliers"}), ("firm", "the {w} owes", {"suppliers"}), ("our", "{w} payments", {"suppliers"}), ("who", "{w} owes", {"customers"}), ("owe", "we {w}", {"suppliers"}),
    ("owed", "we are {w}", {"customers"}), ("owed", "we have {w}", {"suppliers"}), ("get", "we {w}", {"customers"}), ("sell", "we {w}", {"customers"}), ("buy", "{w}", {"suppliers"}), ("debt", "our {w}", {"suppliers"}),
    ("make", "we {w} payments", {"suppliers"}), ("charge", "we were {w}", {"suppliers"}), ("open", "we have {w}", {"customers", "suppliers"}), ("late", "are we {w}", {"suppliers"}), ("paper", "we have outstanding {w}", {"customers", "suppliers"}), ("is", "we {w} owed", {"customers"}),
    ("customer", "{w}", {"customers"}), ("supplier", "{w}", {"suppliers"}), ("and", "suppliers {w} we owe", {"suppliers"})])
def test_the_words_of_one_kind_do_the_same(kind, sentence, said):
    words = [w for w, k in sides._DOES.items() if k == kind and (w.isascii() or sentence == "{w}") and w not in ("ours", "me", "us", "whose", "bill", "bills")]
    assert words
    for word in words:
        assert sides.signs(sentence.format(w=word).split(), {}) == (said or set()), word


def test_the_small_lists_of_words():
    for word in sides._TELL:
        assert sides.signs([word, "us" if word.isascii() else "لنا"], {}) == set(), word
    for word in sides._NOT_OURS:
        assert sides.signs([word, "company", "owes"], {}) == {"customers"}, word
    for word in sides._FIRST:
        assert sides.signs([word, "seller"], {"seller": "sell"}) == {"customers"} != sides.signs(["a", "seller"], {"seller": "sell"}), word
    for word in "debt debts payments unpaid overdue دين ديون الدين الديون متاخرات".split():
        assert sides.signs([word], {}) == {"customers", "suppliers"}, word
    for word, side in (("receivable", "customers"), ("receivables", "customers"), ("payables", "suppliers")):
        assert sides.signs([word], {}) == {side}, word


@pytest.mark.parametrize("concept,side", [("customer", "customers"), ("sales", "customers"), ("sell", "customers"), ("supplier", "suppliers"), ("bill", "suppliers"), ("buy", "suppliers")])
def test_a_word_of_one_side_says_so_alone(concept, side):
    for word in A._plain(A.LEXICON[concept]):
        if word not in ("seller", "sellers", "اشتري", "يشتري"):   # who sells to us, and what somebody else bought
            assert sides.signs([word], {word: concept}) == {side}, word


def test_what_is_done_to_us_by_a_word_nobody_knows_reaches_no_ai():
    assert heard("would you mind teluing me what we owe suppliers").words == "" and heard("كم يستحق الموردان").words == "" and heard("whiuch invoices have we not paid").words == ""


def test_a_number_the_month_does_not_have_is_said_first():
    out = heard("how much do we owe on INV-0003 and INV-9999")
    assert (out.question, out.missing, out.about) == ("record_state", True, None)


def test_a_question_about_both_sides_reaches_no_ai():
    assert heard("sales and purchases").words == heard("ديون الإجمالي").words == heard("how much do customers owe us and what do we owe suppliers").words == ""


@pytest.mark.parametrize("words", [words for concept, words in A.LEXICON.items()
                                   if concept in ("customer", "supplier", "sales", "sell", "buy", "owe", "to_us", "by_us", "invoice", "bill", "order", "paid", "unpaid", "due", "late")])
def test_every_money_word_of_the_lists_has_a_part_in_the_reading(words):
    for word in A._plain(words):
        assert sides._kinds([word], {word: A.SAID[word]})[-1][0], word
