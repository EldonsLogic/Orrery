"""WEB-062: greetings, "please" and other small words of a question name nobody, so the question keeps its figure; a name beside them still gets none."""
from __future__ import annotations

import copy
import re

import pytest

from test_practice_ask import MONTH, PLAN, STRANGERS, Chooser, ask, heard, plans_validated_once, split  # noqa: F401 - the fixture works here too
from services.studio.practice import ask as A
from services.studio.practice import manners

ENGLISH = {
    "payables": "how much do we owe please|how much do we owe, please?|please how much do we owe|how much please do we owe suppliers|what do we owe suppliers, thanks|what do we owe suppliers thank you|"
                "hi, how much do we owe suppliers?|hello how much do we owe our suppliers|good morning, what do we owe suppliers?|can you tell me how much we owe suppliers|could you please tell me what we owe suppliers|"
                "would you mind telling me what we owe suppliers|I would like to know how much we owe suppliers|I'd like to know what we owe suppliers|do you know how much we owe suppliers|"
                "how much do we actually owe suppliers|what exactly do we owe suppliers|so how much do we owe suppliers|how much do we owe suppliers if you don't mind|how much do we owe suppliers by any chance|"
                "how much do we owe right now please|kindly tell me how much we owe suppliers|tell me please how much we owe suppliers|how much do we owe sir|what do we owe suppliers in value|"
                "what do we owe suppliers in money|what do we owe suppliers in money please|need to know what we owe suppliers|roughly how much do we owe suppliers|exactly how much do we owe suppliers|"
                "about how much do we owe suppliers|how much do we roughly owe suppliers|do we owe anyone money",
    "receivables": "please who owes us money|who owes us money please|who please owes us money|who owes us money, thank you|who owes us thanks|hi who owes us money|hey, who owes us money?|good evening, who owes us money and how much?|"
                   "can you please tell me who owes us money|could you show me who owes us money|I want to know who owes us money|I just want to know who owes us money|I was wondering who owes us money|"
                   "may I ask who owes us money|do you know who owes us money|who actually owes us money|who exactly owes us money|how much do customers really owe us|how much do customers owe us please|"
                   "excuse me, who owes us money|sorry, who owes us money?|ok so who owes us money|let me know who owes us money|quick question: who owes us money?|quick question who owes us money|"
                   "receivables please|please show receivables|be so kind and tell me who owes us money|who owes us money, if you please|how much do customers owe us in money|receivables in value please|"
                   "who owes us the most in money|does anybody owe us money|does anyone owe us money please",
    "overdue": "do we have overdue customer invoices|do we have any overdue customer invoices please|are there any overdue customer invoices|are there overdue customer invoices please|"
               "any overdue customer invoices?|any late customer invoices please|please are any customer invoices overdue|which customer invoices are overdue please|hi, do we have late customer invoices?|can you check if we have overdue customer invoices|"
               "could you tell me whether there are overdue customer invoices|please check which customer invoices are late|is there any overdue customer invoice|who is late please|is anyone late please|do we have customers who are late",
    "sales_month": "what are our sales please|please what are our sales|sales this month please|sales please|our sales, thanks|good morning, how are sales?|good morning how are our sales|hello, how much did we sell this month?|"
                   "hi there, how much did we sell this month?|hey Sesh, how much did we sell?|Seshna, what are our sales?|can I see our sales please|could I please see the sales|I would like to see our sales|"
                   "show me our sales please|give me our sales, please|how much did we sell this month, by the way|how much did we actually sell this month|tell me about our sales|thanks! and how much did we sell this month?|"
                   "well, how much did we sell?|dear team, how much did we sell this month?|how much did we sell exactly|pls show sales|kindly show our sales|what were our sales again|how much did we sell in money|"
                   "sales in value this month|plz sales this month|ok: sales this month|show me-sales this month|pls total sales",
    "bank_balance": "how much money do we have in the bank please|please show the bank balance|what is our bank balance, thank you|do we have money in the bank|can you tell me our bank balance|"
                    "hi what is our bank balance|how much is in the bank exactly",
    "stock_on_hand": "how much stock do we have please|please show stock on hand|can you tell me how much stock we have|do we have stock|hello, how much stock do we have?|do we have anything in stock",
    "low_stock": "what is running low please|please tell me what is running low|is there anything running low|do we have items running low|are there any items running low in stock|can you tell me what is running low",
    "best_customer": "who is our best customer please|please who is our best customer|can you tell me who our best customer is|hi, who is our best customer?|do you know who our best customer is|"
                     "I would like to know who our best customer is|who exactly is our best customer|who is our best customer, sir",
    "best_item": "what is our best item please|please tell me our best item|could you tell me what our best item is",
    "largest_order": "what is our largest sales order please|can you show me our largest sales order|please what is our largest sales order|I'd like to see our largest sales order",
    "waiting": "what is waiting for approval please|is there anything waiting for approval|do we have anything waiting for approval|please show me what is waiting for approval|are there orders waiting for approval|"
               "hi, what is waiting for me?",
    "who_approves": "who approves a large order please|please tell me who approves large orders|can you tell me who approves large orders",
    "vat_month": "how much VAT is there this month please|please how much VAT do we owe|can you tell me the VAT for this month|hello, how much VAT do we owe?",
    "purchases_month": "how much did we buy this month please|please show our purchases|can you tell me how much we bought this month|what did we actually buy this month",
    "owed_until": "when do customers have to pay please|please when will customers pay|can you tell me when customers have to pay|do you know when customers have to pay",
    "sales_by_customer": "sales by customer please|how much did we sell to each customer, please?|can you show me sales by customer",
    "sales_by_branch": "sales by branch please|please how much did each branch sell|can you tell me how much each branch sold",
    "sales_waiting": "which sales are waiting please|do we have sales waiting for approval|are there any sales waiting for approval",
}
ARABIC = {
    "overdue": "هل لدينا فواتير عملاء متأخرة|هل عندنا فواتير عملاء متأخرة|هل يوجد فواتير عملاء متأخرة|هل توجد فواتير عملاء متأخرة|هل هناك فواتير عملاء متأخرة|هل فيه فواتير عملاء متأخرة|هل في فواتير عملاء متأخرة|هل لدينا أي فواتير عملاء متأخرة|"
               "هل لدينا أي فاتورة عملاء متأخرة|هل توجد لدينا فواتير عملاء متأخرة|هل يوجد عندنا فواتير عملاء متأخرة|لدينا فواتير عملاء متأخرة؟|عندنا فواتير عملاء متأخرة؟|يوجد فواتير عملاء متأخرة؟|فيه فواتير عملاء متأخرة؟|ما هي فواتير العملاء المتأخرة لو سمحت|"
               "من فضلك ما فواتير العملاء المتأخرة|هل عندنا عملاء متأخرين|هل لدينا عملاء متأخرون|هل يوجد عملاء متأخرون في الدفع|هل ما زال لدينا فواتير عملاء متأخرة|مرحبا، هل لدينا فواتير عملاء متأخرة؟|ممكن أعرف فواتير العملاء المتأخرة|"
               "هل من فواتير عملاء متأخرة|ايه فواتير العملاء المتأخرة|هل عندي فواتير عملاء متأخرة|هل لدي فواتير عملاء متأخرة",
    "payables": "كم علينا لو سمحت|كم علينا من فضلك|لو سمحت كم علينا|من فضلك كم علينا للموردين|كم علينا للموردين لو سمحت|كم علينا للموردين، شكرا|كم علينا للموردين شكرا|مرحبا كم علينا للموردين|"
                "السلام عليكم، كم علينا للموردين؟|السلام عليكم كم علينا للموردين|صباح الخير، كم علينا؟|كم علينا بالضبط|كم علينا تقريبا|ممكن تقول لي كم علينا للموردين|ممكن أعرف كم علينا للموردين|"
                "أريد أن أعرف كم علينا للموردين|أود أن أعرف كم علينا للموردين|هل يمكنك أن تخبرني كم علينا للموردين|كم علينا للموردين إذا سمحت|كم علينا للموردين لو تكرمت|كم علينا الله يخليك|"
                "يعطيك العافية كم علينا للموردين|كم علينا بعد إذنك|عفوا، كم علينا للموردين؟|أبغى أعرف كم علينا للموردين|عايز أعرف كم علينا للموردين|بدي أعرف كم علينا للموردين|قل لي كم علينا للموردين|"
                "أخبرني من فضلك كم علينا للموردين|كم علينا رجاءً|كم علينا الحين للموردين|كم علينا دلوقتي للموردين|ممكن لو سمحت تقول لي كم علينا للموردين|كم علينا هلق للموردين|كم علينا للموردين الحين|"
                "كم علينا للموردين هلق|كم علينا للموردين دلوقتي|كم بالضبط علينا للموردين|كم تقريبا علينا للموردين",
    "receivables": "من عليه مبالغ لنا لو سمحت|لو سمحت من عليه مبالغ لنا|من فضلك من عليه مبالغ لنا وكم|من عليه مبالغ لنا من فضلك|كم لنا عند العملاء لو سمحت|كم لنا عند العملاء من فضلك|مرحبا، من عليه مبالغ لنا؟|"
                   "أهلا، من عليه مبالغ لنا؟|كم مستحقات العملاء من فضلك|كم مستحقات العملاء لو سمحت|مستحقات العملاء لو سمحت|كم مستحقات العملاء بالضبط|أريد أن أعرف من عليه مبالغ لنا|ممكن أعرف من عليه مبالغ لنا|"
                   "هل يمكن أن أعرف كم لنا عند العملاء|شكرا، وكم لنا عند العملاء؟|لدي سؤال: من عليه مبالغ لنا؟|عندي سؤال من عليه مبالغ لنا|السلام عليكم ورحمة الله وبركاته، من عليه مبالغ لنا؟|"
                   "هل لنا مستحقات عند العملاء|هل لدينا مستحقات عند العملاء|ممكن تعطيني مستحقات العملاء",
    "sales_month": "كم مبيعاتنا لو سمحت|كم مبيعاتنا من فضلك|من فضلك كم مبيعاتنا|لو سمحت كم بعنا هذا الشهر|كم بعنا هذا الشهر من فضلك|كم بعنا هذا الشهر لو سمحت|صباح الخير، كم مبيعاتنا؟|مساء الخير كم مبيعاتنا|"
                   "مرحبا كم بعنا هذا الشهر|هلا، كم مبيعاتنا؟|كم مبيعاتنا يا سيش|ممكن أعرف مبيعاتنا|ممكن أشوف مبيعاتنا|أريد أن أرى مبيعاتنا|أعطني مبيعاتنا لو سمحت|كم مبيعاتنا بالضبط|كم مبيعاتنا تقريبا|"
                   "طيب، كم مبيعاتنا؟|كم مبيعاتنا شكرا لك|مبيعات الشهر لو سمحت|مبيعاتنا من فضلك|كم مبيعاتنا إذا ممكن|كم بعنا هذا الشهر الله يعطيك العافية|وريني مبيعات الشهر|هات المبيعات|أهلا سيش، كم بعنا؟",
    "bank_balance": "كم رصيدنا في البنك لو سمحت|كم رصيدنا من فضلك|هل لدينا رصيد في البنك|هل عندنا فلوس في البنك|رصيد البنك من فضلك|ممكن أعرف رصيدنا في البنك|مرحبا، كم رصيدنا في البنك؟|كم الفلوس الموجودة في البنك|"
                    "كم معنا فلوس في البنك",
    "stock_on_hand": "كم لدينا في المخزون لو سمحت|كم عندنا في المخزون من فضلك|هل لدينا مخزون|كم المخزون لو سمحت|ممكن أعرف كم لدينا في المخزون",
    "low_stock": "ما الأصناف التي أوشكت على النفاد لو سمحت|هل لدينا أصناف أوشكت على النفاد|هل يوجد نواقص|هل عندنا نواقص في المخزون|من فضلك ما الأصناف الناقصة",
    "best_customer": "من أفضل عميل لدينا لو سمحت|من فضلك من أفضل عميل لدينا|من أفضل عميل عندنا من فضلك|ممكن أعرف من أفضل عميل لدينا|مرحبا، من أفضل عميل لدينا؟|لو سمحت من هو أفضل عميل|أريد أن أعرف من أفضل عميل لدينا",
    "best_item": "ما أفضل صنف لدينا لو سمحت|من فضلك ما أفضل صنف عندنا|ممكن أعرف ما أفضل صنف لدينا",
    "largest_order": "ما أكبر طلب بيع لدينا لو سمحت|من فضلك ما أكبر طلب بيع عندنا|ممكن أعرف أكبر طلب بيع لدينا",
    "waiting": "ما الذي ينتظر الموافقة لو سمحت|هل يوجد شيء ينتظر الموافقة|هل لدينا شيء ينتظر الموافقة|من فضلك ما الذي ينتظر الموافقة|هل هناك طلبات تنتظر الموافقة|هل لدينا أشياء تنتظر الموافقة",
    "who_approves": "من يوافق على الطلب الكبير لو سمحت|من فضلك من يوافق على الطلب الكبير|ممكن أعرف من يوافق على الطلب الكبير",
    "vat_month": "كم ضريبة القيمة المضافة هذا الشهر لو سمحت|كم الضريبة من فضلك|لو سمحت كم الضريبة هذا الشهر",
    "purchases_month": "كم اشترينا هذا الشهر لو سمحت|كم مشترياتنا من فضلك|من فضلك كم اشترينا هذا الشهر",
    "owed_until": "متى يدفع العملاء لو سمحت|من فضلك متى يدفع لنا العملاء|ممكن أعرف متى يدفع العملاء",
    "sales_by_customer": "كم بعنا لكل عميل لو سمحت|من فضلك كم مبيعاتنا لكل عميل",
    "sales_by_branch": "كم باع كل فرع لو سمحت|من فضلك مبيعات كل فرع",
}
ALL = [(text, question) for said in (ENGLISH, ARABIC) for question, texts in said.items() for text in split(texts)]
# What may stand before a question, and behind it.
BEFORE = {"en": "please|pls|kindly|hi|hello,|good morning,|thanks,|sorry|excuse me|ok|okay so|well,|right,|great,|can you tell me|could you please tell me|show me|tell me please|I want to know|I would like to know|I was wondering|"
                "do you know|may I ask|can you check if|let me know|would you mind telling me|quick question:|please check|hey Seshna,|dear team,|by the way,|do we have|are there any|any",
          "ar": "لو سمحت|من فضلك|رجاءً|مرحبا|مرحبا،|السلام عليكم|صباح الخير،|عفوا،|شكرا،|طيب|طيب،|هلا،|سلام،|ممكن أعرف|ممكن تقول لي|أريد أن أعرف|هل يمكنك أن تخبرني|أبغى أعرف|قل لي|أعطني من فضلك|لدي سؤال:|هل لدينا|هل عندنا|هل يوجد|هل توجد|هل هناك|هل فيه|عندنا"}
BEHIND = {"en": "please|, please|thanks|, thank you very much|if you don't mind|by any chance|, by the way|exactly|actually|again|then|sir|do you know|in value|in money|ranked by value|in dirhams|in cash",
          "ar": "لو سمحت|، لو سمحت|من فضلك|شكرا|، شكرا جزيلا|إذا سمحت|لو تكرمت|رجاءً|إذا ممكن|الله يخليك|يعطيك العافية|بعد إذنك|بالضبط|تقريبا|يا سيش|فعلا|الحين"}
# More of them, each before or behind one question that has a figure.
FORMS = [(form, "how much did we sell this month", False) for form in split(
             "can you please show us|would you kindly tell us|will you just give me|please remind me|could you quickly check|can you confirm|would you explain|can you find out|can you say|can you look up|could you see|could you list|could you show|would you tell|would you give|"
             "help me understand|please help us see|can you help me with|help me find out|would you mind showing us|would you mind giving me|would you mind checking|may we ask you|can I check|might I know|could we look at|can I learn|may I hear|can we get|could I view|can we have|"
             "I just want to ask|we need to find out|we wanted to understand|I wish to know|we would just like to see|I would love to know|we'd like to check|I'd really love to know|I wanna know|I'm trying to understand|I am curious to know|I'm looking to find out|I'm wondering|we were just wondering|we are wondering|I am wondering|"
             "I wonder|just wondering|do you happen to know|any idea|any chance you know|is it possible to see|would it be possible to know|let us see|please be so kind as to tell me|be so kind to show us|be so kind and give me|we have one quick question|I have another question for you|just a small question about|"
             "one short question|a simple question|my question is|tell me if|can you check whether|please look up|kindly find out|hiya|howdy|greetings|hi team|hello everyone|hey all,|hi again,|good day sir|good afternoon madam|dear all,|dear Sesh,|dear sir|dear madam|dear assistant|Seshna|how are you|how are you doing today?|"
             "many thanks,|thank you so much,|thx,|thanks a lot and|thank you again.|sorry to ask|sorry to disturb you again|pardon me|pardon|please|plz|alright|all right|now|then|um|hmm|oh|perfect,|cool,|nice,|sure,|yes,|actually|btw|question:|great,")]
FORMS += [(form, "how much did we sell this month", True) for form in split(
             "and thanks|many thanks|thank you again|thanks so much sir|thx|pls|plz|if you please|if you can|if you could|if you know|if possible|if I may|if I may ask|if that's ok|if that is okay|if it's possible|if it is ok|by any chance|btw|when you can|when you have a moment|when you have one minute|when you have a second|"
             "would you know|can you tell us|could you please show me|I wonder|roughly|approximately|really|anyway|madam|ma'am|Seshna")]
FORMS += [(form, "كم بعنا هذا الشهر", False) for form in split(
             "هل من الممكن أن أعرف|من الممكن أن نعرف|ممكن أشوف|ممكن نشوف|هل يمكنني أن أرى|هل بإمكانك أن تقول لنا|هل بإمكاني أن أسأل|هل تستطيع أن تخبرنا|تقدر تقولي|ممكن تقلي|ممكن توريني|ممكن تريني|ممكن تعرض لي|ممكن تعطيني|ممكن تعطينا|ممكن تظهر لي|ممكن تتأكد|ممكن تشوف لي|ممكن تشوف|ممكن توضح لي|"
             "نريد أن نرى|كنت أريد أن أستفسر عن|أود أن أفهم|نود أن نعرف|أحب أعرف|نحب نعرف|حابب أعرف|حاب أعرف|حابة أعرف|أبي أعرف|نبي نعرف|أبغا أعرف|نبغى نعرف|عايزة أعرف|عاوز أعرف|عاوزة أعرف|بدنا نعرف|ودي أعرف|أحتاج أن أعرف|محتاج أعرف|أريد أن أطلع على|هل يمكن أن أعرف إذا|ممكن تعرض|"
             "قل لنا|قولي|قلي|أخبرنا|خبرني|وريني|أرني|اعرض لي|أعطيني|عطني|عطيني|هات لي|أظهر لي|وضح لي|ذكرني|لدي استفسار:|عندي سؤال بسيط عن|سؤال سريع:|سؤال|سؤالي هو|لو سمحتم|إذا سمحت|لو تكرمتم|لو تفضلت|إذا تكرمت|من فضلكم|لطفا|فضلا|تكرما|بعد إذنك|عن إذنك|يعطيك العافية|الله يعطيك العافية|الله يخليك|"
             "الله يسعدك|بالله عليك|يا سيشنا|يا أخي|يا صديقي|يا أستاذ|يا فندم|وعليكم السلام|سلام عليكم|السلام عليكم ورحمة الله وبركاته|صباح النور|مساء الخير|تحية طيبة،|مرحبا بك|أهلا وسهلا بكم|أهلا سيش|أهلين|هاي|ألو|كيف الحال؟|كيف حالك؟|كيف حالكم؟|عفوا|معذرة|آسف|آسفة|شكرا لك،|شكرا جزيلا،|"
             "حسنا|أوكي|أوك|إذن|ممتاز،|الرجاء|تمام،|هلا")]
FORMS += [(form, "كم بعنا هذا الشهر", True) for form in split(
             "وشكرا|شكرا لكم|شكرا مقدما|مشكور|مشكورين|لو سمحتي|إذا سمحتم|لو تكرمتي|من فضلكم|لطفا|فضلا|تكرما|عن إذنك|الله يسعدك|بالله عليك|يا أخي|يا أستاذ|إذا أمكن|لو ممكن|إن أمكن|لو تسمح|ما عليك أمر|جزاك الله خيرا|فعلا|مرة أخرى|مرة ثانية")]
NAMED = {lang: [t for t in split(STRANGERS) if bool(re.search("[\u0600-\u06ff]", t)) == (lang == "ar")] for lang in BEFORE}


def test_there_are_enough_small_words():
    assert all(sum(len(split(t)) for t in said.values()) >= 100 for said in (ENGLISH, ARABIC)) and len({t for t, _ in ALL}) == len(ALL)


@pytest.mark.parametrize("text,question", ALL)
def test_a_small_word_names_nobody_and_takes_no_figure_away(text, question):
    found = heard(text)
    assert (found.question, found.about, found.topic, found.unknown) == (question, None, None, ())


@pytest.mark.parametrize("form,question,behind", FORMS)
def test_every_form_leaves_the_question_as_it_was(form, question, behind):
    found = heard(f"{question} {form}" if behind else f"{form} {question}")
    assert (found.question, found.topic, found.unknown) == ("sales_month", None, ())


@pytest.mark.parametrize("lang,polite,plain", [("en", "how much do we owe please", "how much do we owe"), ("ar", "هل لدينا فواتير عملاء متأخرة", "ما فواتير العملاء المتأخرة؟"), ("ar", "كم علينا لو سمحت", "كم علينا")])
def test_the_figure_is_the_one_without_the_small_words(lang, polite, plain):
    got, want = (ask(text, PLAN, MONTH, [], lang) for text in (polite, plain))
    assert got["kind"] == "answer" and got["figure"] == want["figure"] and got["title"] == want["title"]


def shows(text) -> bool:
    """Whether the words get a figure, by code or by an AI's pick."""
    found = heard(text)
    return bool(found.question or (not found.topic and not found.one and not found.unknown and found.words and found.pickable))


@pytest.mark.parametrize("lang,small,behind", [(lang, small, False) for lang, all_ in BEFORE.items() for small in split(all_)] + [(lang, small, True) for lang, all_ in BEHIND.items() for small in split(all_)])
def test_a_small_word_beside_a_name_nobody_has_brings_no_figure(lang, small, behind):
    for at, text in enumerate(NAMED[lang]):
        if at % 3 != len(small) % 3 or (small in ("do we have", "are there any", "any", "هل لدينا", "هل عندنا", "هل يوجد", "هل توجد", "هل هناك", "هل فيه", "عندنا") and re.match(r"is |Bill |May is|how |what |who |كم |هل |من ", text)):
            continue   # a third of the names for each; "do we have what do we owe" is no sentence
        whole = f"{text.rstrip('?؟')}{'' if small[0] in ',،' else ' '}{small}" if behind else f"{small} {text}"
        assert not shows(whole), whole


@pytest.mark.parametrize("text", split(
    "please Best Buy owes us how much|please Best Buy: receivables|Good Morning: receivables|Perfect, receivables|Perfect is late this month|Perfect is our best customer|Nice how much does it owe us|hello Best Buy balance please|Right owes us how much|Right, receivables from May|how much do we owe to Please|receivables from Thanks|Good Morning Trading owes us how much|"
    "Hello Stores owes us how much|Please Foods balance|ok is Total overdue|please is Total overdue|receivables - May in value|payables to Best Buy in money|receivables from Best Buy by value|receivables from customers and Best Buy in cash|"
    "هل لدينا علي متأخر|لو سمحت كم على علي|من فضلك رصيد علي|من مدين لنا، علي لو سمحت|رصيد رجاء|سلام كم عليه لنا|طيب كم عليه لنا|طيب كم مشترياته|سلام كم مبيعاته|طيب كم فواتيره المتأخرة|تمام هل عليه مبالغ لنا|سلام مدين لنا|طيب مدين لنا|رجاء مدينة لنا|كم على سلام|هل عندنا علي متأخر|شكرا علي مدين لنا"))
def test_words_that_may_be_a_name_stay_in_the_question(text):
    assert not shows(text)


# «رجاء» without its ending and «مشكور» are names too, and so are the small words «سلام», «طيب», «رجاء», «هلا», «تمام», «ممتاز» and «حسناء» before a question about "him" or "her".
MAYBE_NAMES = "سلام|طيب|رجاء|هلا|تمام|ممتاز|حسناء"
AS_A_NAME = ("كم يدين لنا رجاء|كم تدين لنا رجاء|يدين لنا رجاء|من يدين لنا رجاء|هل دفع لنا رجاء|هل دفعت لنا رجاء|متى يدفع لنا رجاء|متى تدفع لنا رجاء|كم اشترى منا رجاء|كم علينا رجاء|كم ندفع رجاء|كم مبيعاتنا رجاء|رصيدنا رجاء|كم لنا رجاء|كم بعنا رجاء|"
             "كم يدين لنا مشكور|كم تدين لنا مشكور|هل دفع لنا مشكور|متى يدفع لنا مشكور|"
             "how much does Raja owe us|Raja owes us how much|what do we owe Raja|receivables from Raja|when does Raja pay|please how much does Raja owe us|Right, how much do we owe him|Right how much does she owe us")
HIM_OR_HER = ("ما المستحق عليه|ما المستحق عليها|وما المستحق عليه لنا|ما هو المستحق عليه|كم المستحق عليه|كم عليه لنا|كم عليها لنا|هل عليه مبالغ لنا|أي فواتير عليه|ما الفواتير التي عليه|ما الفواتير التي لم يدفع|هل لدينا فواتير عليه|هل لدينا مستحقات عليه|ما المتأخر عليه|لنا عليه كم|"
              "ما مستحقاته|كم مستحقاته|كم مستحقاتها|أين مستحقاته|كم مبيعاته|كم مشترياته|ما فواتيره|كم رصيده|ما هو رصيدها|كم مخزونها|كم إيراداته|أين مستودعه|متى اعتماده|ما دفعه|ما الذي دفعه|ما يدفعه|ما طلباته|متى استحقاقه|"
              "متى يدفع|متى تدفع|متى يدفع لنا|متى يدفع الفواتير|متى يدفع هذا الشهر|كم يدين لنا|كم يدين|ماذا يدين لنا|كم دفع|هل دفع|هل دفع لنا|هل دفع الفواتير|كم مرة دفع|كم مبلغ دفع|كم فاتورة دفع|ما الذي دفع|ماذا اشترى|ماذا اشترت|كم اشترى هذا الشهر|هل اشترى|ما اشترى|ما الذي اشترى|ماذا طلب|كم طلب|هل طلب|"
              "هل هو أفضل عميل|هل هي أكبر عميل|هل هو متأخر|هل هي متأخرة|هل متأخر|هل متأخرة|هل كان متأخرا|ما زال متأخر|ما زالت متأخرة|كم كان مدين لنا|متى كان متأخر|هل ما زال متأخرا|هل تأخر|هل تأخرت|كم هو مدين لنا|كم هو مدين|هل هو مدين لنا|هل مدين لنا|هل هي مدينة لنا|هل ما زال مدينا لنا|كم باع|ممكن أعرف متى يدفع|ممكن أعرف ما المستحق عليه|"
              "من أفضل العملاء|من أكبر عملائنا")
# With a subject of its own, or about "who", the same question is about nobody the small word may name.
ABOUT_OTHERS = {"best_item": "ما هو أفضل صنف", "low_stock": "أي أصناف مخزونها منخفض", "who_approves": "متى يحتاج الطلب موافقة", "owed_until": "متى يدفع العملاء|متى يدفع لنا العملاء", "receivables": "من لم يدفع|هل لدينا فواتير عملاء لم تدفع|السلام عليكم ورحمة الله وبركاته، من عليه مبالغ لنا؟|من عليه مبالغ لنا|أي عميل عليه مبالغ لنا|من هو العميل الذي عليه مبالغ لنا", "sales_by_branch": "كم باع كل فرع|أي فرع باع أكثر", "overdue": "هل لدينا فواتير عملاء متأخرة|ما هي فواتير العملاء المتأخرة|هل لدينا فواتير عملاء تجاوزت موعدها",
                "sales_month": "كم مبيعاتنا|كم هي مبيعاتنا|كم بعنا هذا الشهر", "best_customer": "من هو أفضل عميل|من أفضل عميل لدينا", "purchases_month": "كم اشترينا هذا الشهر", "waiting": "ما الذي ينتظر الموافقة|ما الذي يحتاج موافقتي", "payables": "كم علينا للموردين"}


def no_figure(text, month=MONTH):
    """No figure for these words, neither by code nor whatever an AI picks."""
    for says in (None, *A.IDS):
        out = ask(text, PLAN, month, [], "ar", says and Chooser(says))
        assert out["kind"] in ("cannot", "unsure") and "figure" not in out and "rows" not in out, (text, says, out.get("question"))
    assert not shows(text), text


@pytest.mark.parametrize("text", split(AS_A_NAME))
def test_a_polite_word_that_may_be_a_name_stays_one_where_a_name_may_stand(text):
    no_figure(text)


@pytest.mark.parametrize("name", split(MAYBE_NAMES))
def test_a_greeting_before_a_question_about_him_or_her_is_a_name(name):
    for question in split(HIM_OR_HER):
        assert not shows(f"{name} {question}"), question
        assert question.startswith("من ") or not shows(f"{name}، {question}؟"), question
    for more in ("ما المستحق عليه", "هل هو متأخر", "متى يدفع"):
        no_figure(f"{name} {more}")
        no_figure(f"{name} مرحبا {more}")
        no_figure(f"شكرا {name} {more}")
        no_figure(f"{name}، مرحبا، {more}؟")


@pytest.mark.parametrize("small", split(f"{MAYBE_NAMES}|رجاءً|مرحبا|لو سمحت|من فضلك|صباح الخير"))
def test_a_small_word_before_a_question_about_others_is_none(small):
    for question, texts in ABOUT_OTHERS.items():
        for text in split(texts):
            found = heard(f"{small} {text}")
            assert (found.question, found.topic, found.unknown) == (question, None, ()), text
    assert heard(f"{small}، من أفضل العملاء؟").question == "best_customer"
    for text, question in (("ماذا طلب الخيمة", "customer_orders"), ("كم يدين لنا الخيمة", "receivables"), ("هل الخيمة متأخرة", None)):
        found = heard(f"{small} {text}")
        assert (found.question, found.about, found.unknown) == (question, "CUST-004", ()), text


@pytest.mark.parametrize("please", ["رجاءً", "رجاًء", "رَجاءً", "رجاءًا", "رجاءاً", "لو سمحت", "من فضلك"])
def test_please_with_its_ending_is_please_wherever_it_stands(please):
    for text, question in (("كم علينا", "payables"), ("كم مبيعاتنا", "sales_month"), ("كم بعنا هذا الشهر", "sales_month"), ("رصيدنا", "bank_balance"), ("ما فواتير العملاء المتأخرة", "overdue")):
        for whole in (f"{text} {please}", f"{please} {text}", f"{text}، {please}", f"{please}، {text}"):
            found = heard(whole)
            assert (found.question, found.topic, found.unknown) == (question, None, ()), whole
    assert please in ("لو سمحت", "من فضلك") or not (shows(f"مستحقات من {please}") or shows(f"كم لنا عند {please}"))


@pytest.mark.parametrize("name,typed", [("رجاء", "كم يدين لنا رجاء"), ("رجاء", "كم لنا عند رجاء لو سمحت"), ("رجاء", "رجاء ما المستحق عليها"), ("سلام", "سلام ما المستحق عليه"), ("سلام", "سلام كم عليه لنا"), ("مشكور", "كم يدين لنا مشكور"), ("معين", "مستحقات معين"),
                                        ("Raja", "how much does Raja owe us"), ("Raja", "please what does Raja owe us")])
def test_a_customer_of_that_name_is_found(name, typed):
    month = copy.deepcopy(MONTH)
    one = month["customers"][0]
    one["name"] = {"en": name, "ar": name}
    found = A.find(typed, month)
    assert found.about == one["id"] and found.question in ("receivables", None) and found.topic is None
    assert not shows(typed)


# «مرحبا», «لطفا», «فضلا» and «مشكور» right behind "balance", "sales" and the like may be whose balance it is; behind "our balance" or a whole question they are not.
@pytest.mark.parametrize("small", ["مرحبا", "لطفا", "فضلا", "مشكور", "رجاء"])
def test_a_small_word_behind_a_balance_or_sales_may_be_whose_they_are(small):
    for of in split("مستحقات عميل|مبيعات شركة|رصيد|كم رصيد|مبيعات|كم مبيعات|ما مستحقات|مستحقات|فواتير|كم مشتريات|ديون|ومبيعات|رصيد البنك ومبيعات"):
        no_figure(f"{of} {small}")
    if small != "رجاء":
        for text, question in (("كم علينا", "payables"), ("كم رصيدنا", "bank_balance"), ("كم المبيعات", "sales_month"), ("كم بعنا هذا الشهر", "sales_month"),
                               ("مبيعات كل فرع", "sales_by_branch"), ("ما أكبر طلب بيع", "largest_order"), ("من أفضل عميل", "best_customer"), ("هل لدينا مخزون", "stock_on_hand")):
            for whole in (*([] if small == "مشكور" or text.startswith("مبيعات") else [f"{small}، {text}؟", f"{small} {text}"]), *([] if small == "مرحبا" else [f"{text} {small}"])):
                assert heard(whole).question == question, whole


@pytest.mark.parametrize("please", ["لطفًا", "لطفاً", "فضلًا", "فضلاً", "رجاءً", "لو سمحت", "من فضلك"])
def test_please_behind_a_balance_is_please_when_it_can_be_nothing_else(please):
    assert heard(f"رصيد {please}").question == "bank_balance" and heard(f"مبيعات الشهر {please}").question == "sales_month"


@pytest.mark.parametrize("text", split("رصيد معين|مستحقات عميل معين|مستحقات العميل معين|طلبات العميل معين|مستحقات معين|مبيعات معين|كم مستحقات معين|كم مبيعات معينة|رصيد معينة|كم يدين لنا معين|receivables من معين|مستحقات إعمار|رصيد إعمار|sales of Hello|balance Hello"))
def test_a_name_that_is_an_ordinary_word_too_gets_no_figure(text):
    no_figure(text)


@pytest.mark.parametrize("text", split("what do we owe suppliers by value|what do we owe suppliers ranked by value|what do we owe suppliers by size|what do we owe suppliers in dirhams|how much did we sell in money terms"))
def test_what_an_amount_is_sorted_by_or_counted_in_is_no_name(text):
    found = heard(text)
    assert found.question is None and found.topic is None and found.near[0] in ("payables", "sales_month", "best_item")


@pytest.mark.parametrize("small,question,about", [("is INV-0003 paid please", "record_state", "INV-0003"), ("hi, how much was paid on INV-0003?", "record_state", "INV-0003"), ("please what does Al Khaima owe us", "receivables", "CUST-004"),
                                                  ("can you show me Al Khaima's orders please", "customer_orders", "CUST-004"), ("كم لنا عند الخيمة لو سمحت", "receivables", "CUST-004"), ("كم بقي على INV-0003 من فضلك", "record_state", "INV-0003")])
def test_a_customer_or_a_document_is_found_beside_small_words(small, question, about):
    found = heard(small)
    assert (found.question, found.about) == (question, about)


@pytest.mark.parametrize("text", ["thanks", "thank you!", "good morning", "hello Sesh", "please", "شكرا", "السلام عليكم", "لو سمحت", "?", "(!)", "please ()"])
def test_small_words_alone_ask_for_nothing(text):
    found = heard(text)
    assert found.question is None and found.topic is None


def test_an_order_stays_an_order_and_the_ai_reads_the_words_as_typed():
    assert heard("hello, please send an email").topic == heard("kindly delete INV-0001").topic == heard("pls delete INV-0001").topic == heard("plz send an email").topic == "act"
    choose = Chooser("payables")
    ask("good morning, what about our debts to them, please", PLAN, MONTH, [], "en", choose)
    assert choose.seen and choose.seen[0][0].startswith("good morning what about our debts")
    assert heard("sales )").question == "sales_month"


def test_the_patterns_are_written_as_the_words_are_read():
    folded = [p for p in (manners.REQUEST, manners.GREETING, manners.STARTER, manners.QUESTION, manners.END) if p.pattern != p.pattern.translate(A._FOLD)]
    assert not folded and all(A._plain(w) == [w] for words in (manners.SMALL, manners.BEFORE_A_NAME, manners.ADVERBS, manners.BEFORE_AN_ADVERB) for w in words)
