"""WEB-062: a question in other words than the page has. What the AI names is the first button, everyday words are understood by code, a question that nothing here
answers keeps the choice, and one outside the job hears so. No figure of a question that was not asked: every rule of `sides` holds."""
import re

import pytest
from ask_other_words import FIRST_SET, LAST_SET, NONE, SECOND_SET, measure, rows
from test_practice_ask import MONTH, PLAN, A, Chooser, answer, ask, heard, plans_validated_once, split  # noqa: F401 - the fixture works here too
from test_practice_ask_forms import HELD, NOT_LISTED, REPORTED, REPORTED_AR
from test_practice_records import PLANS, sample_month

from services.studio.practice import sides

SETS = {"first": FIRST_SET, "second": SECOND_SET, "last": LAST_SET}


def near(out) -> list:
    return [n["question"] for n in out.get("near") or []]


# ----- what the AI names is the first button ------------------------------------------------------------------------
# No word the lists know, words about something else, one side, both sides, a question no answer fits, a name of the records and one that nobody has.
LOOSE = split("How are we doing this month?|What was that again?|Is there anything I need to know about Mona Haddad?|Which customers pay with a smile?|Did we sell more than we bought?|worst customer|which orders are late|"
              "What should I worry about?|Did anyone forget to pay?|Which bills are open?|sales and stock|ما رأيك|كيف حال الشغل؟|وين رايحة فلوسنا؟|هل وضعنا المالي جيد؟|متى ندفع")


@pytest.mark.parametrize("pick", A.IDS)
def test_whatever_question_the_ai_names_is_the_first_button(pick):
    for text in LOOSE:
        for lang in ("en", "ar"):
            out = ask(text, PLAN, MONTH, HELD, lang, choose := Chooser(pick))
            assert choose.seen, text
            if out["kind"] in ("answer", "which"):   # as before: a word is about it and its figure has no side
                assert out["question"] == pick and out["by"] == "ai" and not sides.SIDE[pick], text
            else:
                assert (out["kind"], near(out)[0], len(set(near(out)))) == ("unsure", pick, 3) and "figure" not in out, (text, out)


@pytest.mark.parametrize("pick", A.IDS)
def test_beside_the_name_of_a_customer_it_is_the_first_button_too(pick):
    out = ask("how good is Al Khaima", PLAN, MONTH, HELD, "en", choose := Chooser(pick))
    assert choose.seen and "khaima" not in choose.seen[0][0]
    assert out["kind"] in ("unsure", "cannot") and near(out)[0] == pick and len(set(near(out))) == 3 and "figure" not in out, out


@pytest.mark.parametrize("pick", [q for q in A.IDS if sides.SIDE[q]])
def test_one_button_of_each_side_stays_beside_it(pick):
    for text in (*REPORTED, *REPORTED_AR, *NOT_LISTED):
        out = ask(text, PLAN, MONTH, HELD, "en", choose := Chooser(pick))
        assert "figure" not in out or out["by"] == "code", text
        if choose.seen and out["kind"] == "unsure":
            assert near(out)[0] == pick and {sides.IN, sides.OUT} <= {sides.SIDE[q] for q in near(out)}, (text, near(out))


# ----- everyday words -----------------------------------------------------------------------------------------------
ANSWERED = {
    "low_stock": "Which product should I order again soon?|What should we reorder?|what do we need to buy again|which items have to be ordered again|What will run out soon?|ما الذي يجب أن نطلبه من جديد؟|وش لازم نطلب مرة ثانية|ايه اللي لازم نشتريه تاني؟|إيش قرب يخلص؟",
    "waiting": "Is there anything I need to sign today?|What needs my signature?|what do I have to sign|does anything need my OK?|What is waiting for my signature?|ما الذي يحتاج توقيعي؟|وش يبي توقيعي|في حاجة محتاجة إمضتي؟|هل هناك ما ينتظر توقيعي اليوم؟",
    "overdue": "Which customers are slow to pay?|Who is slow to pay us?|which clients pay late|who forgot to pay us|Which customers are behind on payment?|أي عميل تأخر في الدفع؟|من تأخر في السداد لنا|مين الزباين اللي بيتأخروا في الدفع؟",
    "sales_month": "بعنا بكام الشهر ده؟|كم بعنا هالشهر",
}


@pytest.mark.parametrize("text,question", [(text, q) for q, texts in ANSWERED.items() for text in split(texts)])
def test_an_everyday_question_with_one_meaning_is_answered_by_code_under_the_question_it_answers(text, question):
    for lang in ("en", "ar"):
        out = ask(text, PLAN, MONTH, HELD, lang, choose := Chooser("payables"))
        assert out == answer(question, PLAN, MONTH, HELD, lang) and out["by"] == "code" and not choose.seen


FIRST = {   # certain enough for the first button, not for a figure
    "overdue": "Did anyone forget to pay?|who pays late|Who is behind on payment?|Who should I call first about money?|مين نسي يدفع؟",
    "sales_month": "How is business?|كيف حال الشغل؟|How are we doing this month?|What did we make this month?",
    "waiting": "sign|my signature|ما المطلوب مني",
    "low_stock": "order again|which goods do we have to get more of|What do I need to buy more of?",
    "stock_on_hand": "stock balance|item balance|كم رصيد المخزون|رصيد الأصناف",
    "vat_month": "VAT balance|رصيد الضريبة",
}


@pytest.mark.parametrize("text,question", [(text, q) for q, texts in FIRST.items() for text in split(texts)])
def test_an_everyday_question_that_may_mean_more_has_its_button_first(text, question):
    for choose in (None, Chooser("none"), Chooser(RuntimeError("down"))):
        out = ask(text, PLAN, MONTH, HELD, "en", choose)
        assert (out["kind"], near(out)[0], len(set(near(out)))) == ("unsure", question, 3) and "figure" not in out


@pytest.mark.parametrize("text,two", [("Did we sell more than we bought?", "sales_month purchases_month"), ("هل بعنا أكثر مما اشترينا؟", "sales_month purchases_month"), ("sales and stock", "sales_month stock_on_hand"),
                                      ("What should I restock and what needs my signature?", "low_stock waiting"), ("Is our financial position good?", "bank_balance receivables"),
                                      ("what should we buy more of", "low_stock best_item"), ("What do I need to buy more of?", "low_stock best_item"), ("what should we order more of", "low_stock best_item")])
def test_where_two_questions_fit_both_come_first(text, two):
    assert set(near(ask(text, PLAN, MONTH, HELD, "en"))[:2]) == set(two.split())


@pytest.mark.parametrize("text,right", [
    ("sign INV-0001 again", "record_state sales_month waiting"), ("what should we order again for INV-0001", "record_state largest_order payables"),   # a document: only its own question comes first
    ("what do we owe Al Mina", "receivables payables overdue"),   # one supplier: the words of the question itself decide
    ("suppliers forgot to pay us", "payables receivables purchases_month")])   # a word that takes the everyday ones back
def test_everyday_words_leave_the_order_alone_where_they_mean_something_else(text, right):
    assert A.find(text, MONTH).near[:3] == tuple(right.split())


@pytest.mark.parametrize("text", split(
    "Which customers order again?|Did Ahmed forget to pay?|which suppliers are slow to pay|are we slow to pay|Is Zebra behind on payment|Which customers of Zebra are slow to pay|did we forget to pay|who did we forget to pay|"
    "Which product did Zebra order again|what did we buy again this month|What needs the signature of Zebra?|how do I sign in|what did I sign last month|did the customer sign|which customers are not slow to pay|"
    "Which customers were slow to pay in September|how many customers are slow to pay|which product should we not order again|who should not sign|أي مورد تأخر في الدفع؟|هل تأخرنا في الدفع؟|من تأخر علينا في الدفع من الموردين|"
    "أحمد نسي يدفع لنا|ما الذي يحتاج توقيع أحمد؟|مين الزباين اللي مش بيتأخروا في الدفع|كم عميل يتأخر في الدفع|"
    "How much is in the till?|are we going to run out|which customers always pay late|who takes the longest to pay us|what are our products worth|what did we not order again|وش ناقصنا|كم في الخزنة|who pays us|which customers pay us|who is to pay us|what do we order|what do I need to buy|what is in the account|what needs my signature for Zebra|what should we order again for Carrefour|which customers are slow to pay in Dubai|وش يبي توقيعي وتوقيع أحمد"))
def test_one_word_that_changes_the_meaning_takes_the_figure_away(text):
    for pick in ("overdue", "low_stock", "sales_month"):
        out = ask(text, PLAN, MONTH, HELD, "en", Chooser(pick))
        assert "figure" not in out or (out["by"], out["question"]) == ("ai", pick), (text, out.get("question"))
    out = ask(text, PLAN, MONTH, HELD, "en")
    assert out["kind"] in ("unsure", "cannot") and "figure" not in out, (text, out.get("question"))


# ----- what no answer fits ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text,first", [("worst customer", "sales_by_customer"), ("Who is our worst client?", "sales_by_customer"), ("أسوأ عميل", "sales_by_customer"), ("which orders are late", "record_state"),
                                        ("where does our money go", "purchases_month"), ("وين رايحة فلوسنا؟", "purchases_month"), ("هل وضعنا المالي جيد؟", "bank_balance"), ("متى ندفع", "payables"), ("What should I worry about?", "overdue")])
def test_a_question_that_nothing_answers_gets_the_nearest_ones(text, first):
    out = ask(text, PLAN, MONTH, HELD, "en")
    assert (out["kind"], near(out)[0]) == ("unsure", first), near(out)


OUTSIDE = "Tell me a joke|What will the weather be tomorrow?|who won the football match|who won the match|what is the capital of France|write me a poem|What time is it?|ما حالة الطقس غداً؟|احكي لي نكتة|احكي لي حكاية|مين كسب الماتش؟|كم الساعة؟"


@pytest.mark.parametrize("text", split(OUTSIDE))
def test_a_question_outside_the_job_hears_what_this_page_does_and_goes_to_no_ai(text):
    for lang in ("en", "ar"):
        out = ask(text, PLAN, MONTH, HELD, lang, choose := Chooser("sales_month"))
        assert (out["kind"], out["text"], len(near(out))) == ("cannot", A.WORDS[lang]["cannot.outside"], 3) and not choose.seen


@pytest.mark.parametrize("text", split("which invoices match|weather and sales|how much stock of the film|how much stretch film do we have|عندنا فيلم تغليف؟|do our customers like football|the match of payments and invoices|حالة طلب|Sales of Weather Company|"
                                       "do our figures match|what is the capital of the business|who is the president of the company|any news|وش الأخبار|ايه الأخبار|وين التقرير الدوري|رقم مسلسل|مين مطر|ايه حكاية الشركة"))
def test_a_question_about_the_company_is_never_called_outside(text):
    assert ask(text, PLAN, MONTH, HELD, "en").get("text") != A.WORDS["en"]["cannot.outside"]


def own_names() -> set:
    """What the practice companies call their own: items, customers, suppliers, cities, groups, units, price lists, warehouses, branches, departments, roles and the company itself, in both languages."""
    out = set()
    for plan in PLANS.values():
        month = sample_month(plan)
        for part in ("items", "customers", "suppliers"):
            for r in month[part]:
                out |= {*r["name"].values(), *(r[k] for k in ("city", "item_group", "customer_group", "supplier_type", "unit") if k in r)}
        named = [*month["stock"]["warehouses"], *month["records"].get("price_list", [])]
        out |= {text for r in named for text in r["name"].values()} | {text for r in (*plan["locations"], *plan["roles"]) for text in r["labels"].values()} | {*plan["company"]["legalName"].values()}
    return out


def test_no_name_of_the_companys_own_is_a_word_for_something_else():
    """"Stretch film roll" is an item, so "film" is no word of a question outside the job. Whole names and each word of them, alone and in a question."""
    names = own_names()
    assert {"Stretch film roll", "رول غلاف شد", "Main warehouse", "Branch 2", "المالك", "Al Noor Trading"} <= names and len(names) > 150
    said = {" ".join(A._plain(name)) for name in names}
    for name in said | {w for name in said for w in name.split() if len(w) > 1 and not w.isdigit()}:
        for text in ((f"how much {name} do we have", f"{name}s", f"where is the {name}") if name.isascii() else (f"كم عندنا {name}", f"وين ال{name}", name)):
            assert A.find(text, MONTH).topic != "outside", text


@pytest.mark.parametrize("text,first", [("tell me about the weather and what should I worry about", "overdue"), ("weather INV-0001", "record_state"), ("does Al Khaima like football", "customer_orders")])
def test_everyday_words_a_document_or_a_customer_keep_it_from_being_called_outside(text, first):
    out = ask(text, PLAN, MONTH, HELD, "en")
    assert out.get("text") != A.WORDS["en"]["cannot.outside"] and near(out)[0] == first, near(out)
    assert ask("weather for INV-9999", PLAN, MONTH, HELD, "en").get("text") != A.WORDS["en"]["cannot.outside"]   # a number that no document has


def test_the_sentence_holds_no_figure_and_is_short():
    for lang in ("en", "ar"):
        said = A.WORDS[lang]["cannot.outside"]
        assert not re.search(r"\d", said) and len(said) < 180


# ----- what no pick of an AI may answer ------------------------------------------------------------------------------
# Money that the practice company does not hold, and two things asked in one: a figure would be of something else, or drop one of the two without a word.
NEVER = split("what do our customers owe the bank|how much money do customers owe the bank|what do we owe the bank|how much money do we have left in the loan|how much money is in the loan|what is our cash flow|how much money goes on bank fees|"
              "cash sales|sales with the bank balance|كم يدين العملاء للبنك|كم ديوننا للبنك|كم المبيعات وكم رصيد البنك|المبيعات مع رصيد البنك|كم رصيدنا في البنك وكم لنا عند العملاء|كم رصيد البنك وكم علينا للموردين|كم المبيعات وكم المخزون|"
              "كم المخزون وكم رصيد البنك|كم رصيد البنك وكم الضريبة|ما الذي ينتظر موافقتي وكم رصيد البنك|كم رصيد البنك وما الذي ينتظر موافقتي|كم الضريبة وكم المبيعات|stock bank balance|VAT bank balance|how much stock do we have how much is in the bank|cash in stock|"
              "stock balance|item balance|VAT balance|how much VAT is in the bank|كم رصيد المخزون|رصيد المستودع|كم رصيد الأصناف|رصيد الضريبة")


@pytest.mark.parametrize("text", NEVER)
def test_a_question_that_no_figure_answers_gets_none_whatever_the_ai_names(text):
    for pick in ("none", *A.IDS):
        out = ask(text, PLAN, MONTH, HELD, "en", choose := Chooser(pick))
        assert out["kind"] in ("unsure", "cannot") and "figure" not in out and len(near(out)) == 3, (text, pick, out.get("question"))
        if choose.seen and pick != "none":
            assert near(out)[0] == pick


# A balance that is not the bank's: what is due, unpaid, late or waiting, who has one, the largest one, somebody's.
OTHER_BALANCES = split("balance due|what is the balance due|unpaid balance|what is the unpaid balance|bills balance|balance of bills|overdue balance|arrears balance|pending balance|approval balance|approved balance|ageing balance|balance limit|"
                       "who has a balance|who still has a balance with us|the most balance|least balance|how much money in the bank is waiting for approval|"
                       "الرصيد غير المدفوع|كم الرصيد غير المدفوع|الرصيد المتأخر|رصيد المتأخرات|الرصيد المعلق|أكبر رصيد|مين عليه أكبر رصيد|مين عليه رصيد|من عليه رصيد|كم الرصيد عليهم|أكثر رصيد")
# These had no figure before either.
SOMEBODYS = split("outstanding balance|balance owed|balance owing|balance payable|account balance of Carrefour|largest balance|who has the largest balance|remaining balance|credit balance|"
                  "رصيد العملاء|رصيد الموردين|الرصيد المستحق|كم الرصيد المستحق|رصيد الديون|باقي الحساب|كم باقي الحساب|الرصيد اللي علينا|كم الرصيد اللي لنا|الرصيد اللي ما اندفع|رصيد كارفور|كم رصيد العميل|رصيد الفاتورة المتأخرة")


@pytest.mark.parametrize("text", [*OTHER_BALANCES, *SOMEBODYS])
def test_a_balance_of_something_else_is_not_what_is_in_the_bank(text):
    for lang in ("en", "ar"):
        out = ask(text, PLAN, MONTH, HELD, lang)
        assert out["kind"] in ("unsure", "cannot") and "figure" not in out and len(near(out)) == 3, (text, out.get("question"))


@pytest.mark.parametrize("text", OTHER_BALANCES)
def test_no_ai_is_asked_about_it_and_none_could_answer(text):
    """The code knows that it is no question for the bank balance, and an AI could only move a button."""
    ask(text, PLAN, MONTH, HELD, "en", choose := Chooser("bank_balance"))
    assert not choose.seen and "bank_balance" not in A.find(text, MONTH).pickable


@pytest.mark.parametrize("text", split("customer balance|balance of customers|balance with our customers|the balances of our clients|supplier balance|what is the balance of our suppliers|invoice balance|purchases balance|orders balance|balance to pay|how much cash did we spend|"
                                       "how much money have we spent|رصيد العملاء|كم رصيد العميل|رصيد الزبائن|رصيد الموردين|رصيد الفواتير|رصيد المشتريات|كم صرفنا كاش"))
def test_the_balance_of_a_customer_or_supplier_is_never_the_banks_whatever_the_ai_names(text):
    for pick in A.IDS:
        out = ask(text, PLAN, MONTH, HELD, "en", Chooser(pick))
        assert out.get("question") != "bank_balance" and (out["kind"] != "answer" or out["question"] == pick), (text, pick)
    assert {"receivables", "payables", "purchases_month", "record_state"} & set(near(ask(text, PLAN, MONTH, HELD, "en")))   # what is owed, bought or open is among the buttons


def test_beside_every_word_the_reader_knows_a_balance_is_the_banks_only_with_a_few():
    for concept, words in A.LEXICON.items():
        for word in words.split():
            for text in (f"{word} balance", f"balance of {word}", f"who has a {word} balance") if word.isascii() else (f"رصيد {word}", f"الرصيد {word}", f"مين عليه رصيد {word}"):
                assert A.find(text, MONTH).question != "bank_balance" or (concept in A.WITH_THE_BANK and not re.search("who|عليه", text)), text


@pytest.mark.parametrize("text", split("bank balance|what is our bank balance|our balance|the balance|cash balance|total bank balance|today's bank balance|balance of the bank account|do we have enough cash|is our bank balance low|how big is our bank balance|status of our bank balance|"
                                       "how much money is in the bank|رصيد البنك|كم رصيدنا في البنك؟|رصيدنا|الرصيد|كم الرصيد|رصيد الشركة|رصيد الكاش|الرصيد النقدي|كم الرصيد اليوم|كم عندنا في البنك|معانا كام في البنك؟"))
def test_the_balance_of_the_bank_is_still_answered_by_code(text):
    assert ask(text, PLAN, MONTH, HELD, "en") == answer("bank_balance", PLAN, MONTH, HELD, "en")


@pytest.mark.parametrize("text,two", [("كم المبيعات وكم رصيد البنك", "sales_month bank_balance"), ("كم المخزون وكم رصيد البنك", "stock_on_hand bank_balance"), ("كم الضريبة وكم المبيعات", "vat_month sales_month"),
                                      ("ما الذي ينتظر موافقتي وكم رصيد البنك", "waiting bank_balance"), ("كم رصيد البنك ومن يعتمد الطلبات الكبيرة", "bank_balance who_approves")])
def test_two_arabic_questions_written_as_one_are_both_offered(text, two):
    assert near(ask(text, PLAN, MONTH, HELD, "ar"))[:2] == two.split()


@pytest.mark.parametrize("text,pick", [("bank and customers", "bank_balance"), ("do we have enough cash to pay suppliers", "bank_balance"), ("كم فلوس عندنا الحين؟", "bank_balance"), ("Do we have money?", "bank_balance"), ("what is left in the bank for purchases", "bank_balance"), ("do we have enough cash to spend", "bank_balance"),
                                       ("cash in the bank from customers", "bank_balance"), ("who approves payments from the bank", "who_approves")])
def test_a_pick_that_fits_is_still_an_answer(text, pick):
    out = ask(text, PLAN, MONTH, HELD, "en", Chooser(pick))
    assert (out["kind"], out["question"], out["by"]) == ("answer", pick, "ai")


# ----- the numbers ----------------------------------------------------------------------------------------------------
def test_there_are_enough_questions_in_both_languages():
    for table in SETS.values():
        texts = [text for text, _ in rows(table)]
        arabic = [text for text in texts if re.search("[\u0600-\u06ff]", text)]
        assert len(texts) == len(set(texts)) >= 60 and len(arabic) >= 25 and len(texts) - len(arabic) >= 25 and set(table) <= {*A.IDS, NONE}


@pytest.mark.parametrize("name", SETS)
def test_other_words_find_their_question_and_never_a_wrong_figure(name, monkeypatch):
    monkeypatch.setattr(A, "answer", lambda question, *_, **__: {"kind": "answer", "question": question, "text": "", "page": {"id": "blueprint"}, "rows": []})   # which question it is, not its sum
    alone, wrong, helped = (measure(SETS[name], lambda text, choose: ask(text, PLAN, MONTH, HELD, "en", choose), pick) for pick in (lambda _: "none", lambda _: "best_item", lambda right: right))
    assert alone["wrong figure"] == wrong["wrong figure"] == helped["wrong figure"] == 0
    assert alone["first"] >= FLOOR[name][0] * alone["of"] and alone["among"] >= FLOOR[name][1] * alone["of"], alone
    assert helped["first"] >= FLOOR[name][2] * helped["of"], helped["missed"]


def test_what_an_ai_that_names_the_wrong_question_can_still_do(monkeypatch):
    """Only a question without a side becomes a figure from the AI's pick, and only for these words of the sets: "money" and "business", for which #1036 lets it pick any question, and a document's words. The
    answer says that the AI chose it and has the other questions below. This list may only get shorter."""
    monkeypatch.setattr(A, "answer", lambda question, *_, **__: {"kind": "answer", "question": question, "text": "", "page": {"id": "blueprint"}, "rows": []})
    sideless, shown = [q for q in A.IDS if not sides.SIDE[q]], set()
    for text, right in (row for table in SETS.values() for row in rows(table)):
        for pick in sideless:
            out = ask(text, PLAN, MONTH, HELD, "en", Chooser(pick))
            if "near" in out and out["kind"] == "answer" and out["question"] != right:
                assert (out["by"], out["question"]) == ("ai", pick)
                shown.add(text)
    assert shown == set(split("How much business did we do this month?|Which bills do we still have to pay?|Which invoices should have been paid by now?|Do we have money?|كم فلوس عندنا الحين؟|Who gives us the most business?|"
                              "How much did we order from suppliers in money?|Can I see how far an order is?"))


# At least this share of the questions: first and among the three without an AI, and first with one that names the right question. The numbers of 2026-12-31 are in the session log.
FLOOR = {"first": (0.95, 0.95, 0.95), "second": (0.9, 0.9, 0.9), "last": (0.65, 0.78, 0.9)}
