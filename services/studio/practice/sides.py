"""Whose money a question is about. Every figure of `ask` stands on the customers' side (what we sell, what customers owe and pay us), on the suppliers' side (what we
buy, owe and pay) or on neither: `SIDE`.

A figure of one side is shown only for a question of the lists below: the whole question, word for word, is one of the sentences that these forms spell out. Every other
question about money, invoices, bills or orders gets the buttons of both sides, so a sentence that nobody foresaw costs one tap. One more word is another sentence.

A form is a sentence with choices: `(still|)` is "still" or nothing, `{customers}` is one of the names in `WORDS`. The one open place is a customer or a document that code
found in the records: `ask` writes "customer" or "document" for it, and only `OF_CUSTOMER` and `OF_DOCUMENT` are read then. The words are compared as `ask._plain` writes them: no
signs, one spelling for Arabic letters that look alike. To add a question, add its form here and its answer to `test_practice_ask_forms.py`."""
from __future__ import annotations

import re
from typing import Callable

IN, OUT = "customers", "suppliers"   # money that comes in, money that goes out
SIDE = {**dict.fromkeys(("receivables", "overdue", "owed_until", "sales_month", "sales_waiting", "sales_by_customer", "sales_by_branch", "best_customer", "best_item", "largest_order",
                         "customer_orders"), IN), **dict.fromkeys(("payables", "purchases_month"), OUT),
        # Of the whole company, or the answer says itself whose document it is.
        **dict.fromkeys(("waiting", "who_approves", "vat_month", "record_state", "low_stock", "stock_on_hand", "bank_balance"))}

WORDS = {
    "customers": "(our |the |)(customers|clients)", "suppliers": "(our |the |)(suppliers|vendors)", "each customer": "(each|every) (customer|client)", "a customer": "(customer|client)",
    "sales invoices": "(our |the |)(customer invoices|customers invoices|client invoices|sales invoices|invoices to customers)",
    "purchase invoices": "(our |the |)(supplier invoices|suppliers invoices|supplier bills|suppliers bills|vendor invoices|vendor bills|purchase invoices|invoices from suppliers|bills from suppliers)",
    "show": "(what are |show |list |)(all |)", "unpaid": "(unpaid|outstanding|open)", "now": "( now| right now| today| currently| at the moment| in total|)", "month": "( this month| for the month| so far this month| in total|)",
    "العملاء": "(العملاء|عملائنا|الزبائن|زبائننا)", "للموردين": "(للموردين|لموردينا)", "الموردين": "(الموردين|موردينا)", "عميل": "(عميل|زبون)",
    "فواتير العملاء": "(فواتير العملاء|فواتير عملائنا|فواتير الزبائن|فواتير المبيعات|فواتير البيع)", "فواتير الموردين": "(فواتير الموردين|فواتير موردينا|فواتير المشتريات|فواتير الشراء)",
    "ما": "(ما |ما هي |أي |كم |)", "هل لدينا": "(هل |)(لدينا |عندنا |لدي |عندي |هناك |فيه |يوجد |توجد )(أي |)", "لدينا": "( لدينا| عندنا|)", "الآن": "( الآن| حاليا| اليوم| الحين| دلوقتي|)", "الشهر": "( هذا الشهر| الشهر| لهذا الشهر|)",
}

FORMS = {
    "receivables": """
        who (still |)owes us( money|){now}
        who owes us( money|) and how much
        which (customers|clients) (still |)owe us( money|){now}
        (how much|how much money|what) do {customers} (still |)owe( us| to us|){now}
        (how much|how much money|what) are we (still |)owed( by {customers}|){now}
        (how much|what) is (still |)owed (to us|to us by {customers}|by {customers}){now}
        (who owes|which customer owes|which client owes|which customers owe|which clients owe) us the most( money|)
        who (still |)(has to|needs to|must) pay us
        (the |)(money|amount|total) owed (to us|to us by {customers}|by {customers})
        (what|how much) {customers} (still |)owe us
        does (anyone|anybody) (still |)owe us( money|)
        (what are |show |)(our |the |)(total |accounts |)(receivables|receivable)( from {customers}|)
        what are {customers} owing( us|)
        (how much is |what is |)outstanding from {customers}
        who (has not|hasnt|have not|did not|didnt) (paid|pay) us( yet|)
        which (customers|clients) (have not|havent|did not|didnt) (paid|pay)( us|)( yet|)
        {show}{unpaid} {sales invoices}
        (which|what) {sales invoices} are (still |){unpaid}
        (which|what) {sales invoices} (are not paid|have not been paid|havent been paid)( yet|)
        (do we have |are there )(any |){unpaid} {sales invoices}
        (من|مين|أي عميل) (عليه|عليهم) (مبالغ|فلوس|أموال|ديون|مال) لنا( وكم|)
        (من|مين|من الذي) (يدين|مدين|مدينون) لنا( بالمال| بفلوس| بمبالغ|)( وكم|)
        كم (يدين|تدين) لنا {العملاء}{الآن}
        كم (لنا|باقي لنا|بقي لنا|لنا باقي|المستحق لنا|المبلغ المستحق لنا) (عند|على|لدى) {العملاء}{الآن}
        (ما |كم |)(المستحق|المبالغ المستحقة|المبلغ المستحق)( لنا|) (على|من|عند) {العملاء}
        (ما |كم |)مستحقاتنا (على|عند|لدى) {العملاء}
        (ما |كم |)ديون {العملاء}( لنا|)
        هل (لنا|لدينا) (مستحقات|مبالغ|فلوس|ديون) (عند|على|لدى) {العملاء}
        (من|مين) (لم يدفع|لم يسدد) لنا( بعد|)
        مين ما دفع لنا
        {ما}{فواتير العملاء} غير (المدفوعة|المسددة)
        (أي |){فواتير العملاء} غير (مدفوعة|مسددة)
        {هل لدينا}فواتير (عملاء|مبيعات) غير (مدفوعة|مسددة)
        {ما}{فواتير العملاء} التي لم (تدفع|تسدد|يدفعها العملاء|يسددها العملاء)( بعد|)""",
    "overdue": """
        (which|what) {sales invoices} are (overdue|late|past due|past their due date)
        {show}(overdue|late) {sales invoices}
        (are there |do we have |have we got |)(any |)(overdue|late) {sales invoices}
        are (any |){sales invoices} (overdue|late)
        (which|what) (customers|clients) are (late|overdue|late paying us|late in paying us|late with payment)
        who is (late|overdue) paying us
        (our |)(overdue|late) (customers|clients)
        {ما}{فواتير العملاء} المتأخرة
        (ما |أي |){فواتير العملاء} (متأخرة|تجاوزت موعدها)
        {هل لدينا}فواتير (عملاء|مبيعات) (متأخرة|تجاوزت موعدها)
        (من |من هم |)(العملاء|عملائنا|الزبائن) (المتأخرين|المتأخرون)( في الدفع| عن الدفع| عن السداد|)
        {هل لدينا}عملاء (متأخرين|متأخرون)( في الدفع| عن الدفع| عن السداد|)""",
    "owed_until": """
        when (do|must|should) {customers} (have to |need to |)pay( us|)
        when will {customers} pay( us|)
        when {customers} (have to|must) pay( us|)
        when are {sales invoices} due
        when will {sales invoices} be paid
        {sales invoices} by due date
        who owes us and (until when|by when)
        how long do {customers} have( left|) to pay( us|)
        (accounts |)(receivable|receivables) aging
        متى (يدفع|يسدد|يجب أن يدفع|يجب أن يسدد)( لنا|) {العملاء}
        متى تستحق {فواتير العملاء}
        متى موعد (سداد|دفع|استحقاق) {فواتير العملاء}
        متى موعد سداد {العملاء}
        (من|مين) مدين لنا وحتى متى
        أعمار الذمم المدينة""",
    "sales_month": """
        how much (did we sell|have we sold|do we sell){month}
        (what were|what are|how much were|how much are|how were|how are|how is|show |)( our| the| total| our total| the total| the company|) sales{month}
        (what are |what were |show |)this month sales
        (what is|what was|how much is|how much was|)( our| the| total| our total|) (revenue|turnover|sales revenue){month}
        (the |our |)sales (figure|figures){month}
        how much (we sold|we have sold|revenue did we make){month}
        sales by month
        كم بعنا{الشهر}
        (ما |ما هي |كم |كم هي |كم بلغت |)(إجمالي |مجموع |)(المبيعات|مبيعاتنا|مبيعات الشركة){الشهر}
        (ما |ما هي |كم |كم بلغت |)(إجمالي |مجموع |)مبيعات( هذا|) الشهر
        (ما |ما هي |كم |)(إيرادات|إيراداتنا|الإيرادات){الشهر}""",
    "sales_waiting": """
        (which|what) sales are (waiting|pending|on hold)( for approval| for a person|)
        (how many|how much) sales are (waiting|pending|on hold)( for approval|)
        (are there |do we have |)(any |)sales (waiting for|awaiting|pending) approval
        (our |)(pending|waiting|unapproved) sales
        أي مبيعات تنتظر (قرار شخص|الموافقة|الاعتماد)
        (ما |كم |)المبيعات (المعلقة|التي تنتظر الموافقة|التي تنتظر الاعتماد|بانتظار الموافقة|بانتظار الاعتماد)
        مبيعات بانتظار (الموافقة|الاعتماد)""",
    "sales_by_customer": """
        (show |what are |)(our |the |total |)sales (by|per|for each|to each|of each) {a customer}{month}
        (our |total |)sales to {customers}{month}
        (our |)customer sales
        (revenue|turnover) (by|per) {a customer}{month}
        how much did we sell to {each customer}{month}
        how much did {each customer} (buy|buy from us|spend with us){month}
        (which|what) (customers|clients) did we sell to{month}
        (كم |)(المبيعات|مبيعاتنا) (حسب العميل|حسب العملاء|لكل عميل|لكل زبون){الشهر}
        مبيعات كل {عميل}
        كم بعنا لكل {عميل}{الشهر}
        كم اشترى كل {عميل}{الشهر}""",
    "sales_by_branch": """
        (show |what are |)(our |the |total |)sales (by|per|for each|of each) branch{month}
        (our |)branch sales
        which branch (sells|sold) (the |)most{month}
        how much (did (each|every) branch sell|(each|every) branch sold){month}
        (what is |which is |)(our |the |)best branch
        (المبيعات|مبيعاتنا) (حسب الفرع|حسب الفروع|لكل فرع){الشهر}
        مبيعات (الفروع|كل فرع)
        كم باع كل فرع{الشهر}
        أي فرع باع أكثر""",
    "best_customer": """
        (who is |who are |who was |which is |what is |)(our |the |)(best|top|biggest|largest|most important) (customer|customers|client|clients){month}
        who our (best|biggest|largest|top) {a customer} is
        top (3|three|5|five) (customers|clients)
        which {a customer} (buys|bought) (the |)most( from us|){month}
        who (buys|bought) (the |)most from us{month}
        (من |من هو |مين |)(أفضل|أكبر|أهم|أحسن) {عميل}{لدينا}{الشهر}
        (من |من هم |)(أفضل|أكبر|أهم) (العملاء|عملائنا|الزبائن)
        (من |)أكثر {عميل} (يشتري|اشترى)( منا|){الشهر}""",
    "best_item": """
        (what is |what are |which is |what was |)(our |the |)(best|top|best selling|top selling|most sold) (item|items|product|products){month}
        (what is |what are |)(our |the |)best (seller|sellers){month}
        (which|what) (item sells|item sold|items sell|product sells|product sold|products sell) (best|most|the best|the most){month}
        what do we sell (most|the most|the most of){month}
        what our (best|top) (item|product) is
        what (sells|sold) (best|most|the best|the most){month}
        (ما |ما هو |ما هي |)(أفضل|أحسن) (صنف|منتج|الأصناف|المنتجات)( مبيعا|){لدينا}{الشهر}
        (ما |ما هو |ما هي |)أكثر (صنف|منتج|الأصناف|المنتجات) مبيعا{لدينا}{الشهر}
        (ما |ما هو |)(الصنف|المنتج) (الأكثر|الأفضل) مبيعا{الشهر}""",
    "largest_order": """
        (what is |what was |which is |show |)(our |the |)(largest|biggest|highest|top|most expensive) (sales order|customer order){month}
        (what is |what was |)(our |the |)(largest|biggest|highest) order from (a customer|customers){month}
        which sales order is the (largest|biggest|highest){month}
        (ما |ما هو |)(أكبر|أضخم|أعلى) (طلب|أمر) (بيع|مبيعات){لدينا}{الشهر}""",
    "customer_orders": """
        {show}(our |the |)(customer orders|customers orders|sales orders)
        (what are |)(the |)orders (of|by|from) (a customer|one customer|customer|customers)
        {ما}(طلبات|أوامر) (البيع|المبيعات)
        {ما}طلبات {العملاء}
        {ما}طلبات عميل( معين|)""",
    "payables": """
        (what|how much|how much money) do (we|i) (still |)owe( to|)( {suppliers}|){now}
        (who|whom) do (we|i) (still |)owe( money|)( to|){now}
        to whom do we (still |)owe( money|)
        (who|which supplier|which vendor) do we owe the most( money|)
        which (suppliers|vendors) do we (still |)owe( money|)( to|){now}
        (what|how much|how much money) (must|should) we pay {suppliers}
        (who|which suppliers|which vendors) do we (still |)(have to|need to) pay
        (what|how much|how much money) do we (still |)(have to|need to) pay {suppliers}
        (what|how much) we (still |)owe( to|)( {suppliers}|)
        do we (still |)owe (anyone|anybody|{suppliers})( money| anything|)
        (the |)(money|total|amount) we owe( to|)( {suppliers}|)
        (how much|what|money|the money|the total) (is |)(still |)owed to {suppliers}( by us|)
        (what are |how much are |show |)(our |the |)(total |accounts |)payables( to {suppliers}|)
        (our |)accounts payable
        (what are |how much are |)our debts( to {suppliers}|)
        debts to {suppliers}
        (who|which suppliers|which vendors) have we not paid( yet|)
        {show}{unpaid} {purchase invoices}
        (which|what) {purchase invoices} are (still |){unpaid}
        (which|what) {purchase invoices} (are not paid|have not been paid|havent been paid|have we not paid|havent we paid)( yet|)
        {purchase invoices} we have not paid( yet|)
        do we have (any |){unpaid} {purchase invoices}
        كم علينا( أن ندفع|)( {للموردين}|){الآن}
        ماذا علينا (أن ندفع|{للموردين}|أن ندفع {للموردين}){الآن}
        (كم|بكم) ندين {للموردين}
        لمن (ندين|ندين بالمال|نحن مدينون)
        (كم|ماذا) (ندفع|يجب أن ندفع|لازم ندفع) {للموردين}
        (ما |كم |)(المستحق|المبلغ المستحق|المبالغ المستحقة)( علينا|) {للموردين}
        (ما |كم |)ديوننا {للموردين}
        (ما |كم |إجمالي |)مستحقات {الموردين}( علينا| لدينا|)
        {ما}{فواتير الموردين} غير (المدفوعة|المسددة)
        (أي |){فواتير الموردين} غير (مدفوعة|مسددة)
        {هل لدينا}فواتير (موردين|مشتريات|شراء) غير (مدفوعة|مسددة)
        {ما}{فواتير الموردين} التي لم (تدفع|تسدد|ندفعها|نسددها)( بعد|)""",
    "purchases_month": """
        (how much|what) (did we buy|have we bought|did we purchase|have we purchased)( from {suppliers}|){month}
        (how much|what) we (bought|have bought)( from {suppliers}|){month}
        how much (did we spend|have we spent)( on purchases| on suppliers|){month}
        (what were |what are |how much were |how much are |show |)(our |the |total |our total |the total |)purchases( from {suppliers}|){month}
        (كم|ماذا) (اشترينا|شرينا)( من الموردين|){الشهر}
        كم (صرفنا|أنفقنا)( على المشتريات| على الشراء| على الموردين|){الشهر}
        (ما |ما هي |كم |كم بلغت |)(إجمالي |مجموع |)(المشتريات|مشترياتنا)( من الموردين|){الشهر}
        (ما |ما هي |كم |كم بلغت |)(إجمالي |مجموع |)مشتريات( هذا|) الشهر""",
    # One line of the VAT of the month, which has both.
    "vat_out": """
        (how much |what is |how much is |)(the |)vat on (our |)(sales|sales invoices|customer invoices){month}
        (كم |ما |)(ضريبة المبيعات|الضريبة على المبيعات|ضريبة القيمة المضافة على المبيعات){الشهر}""",
    "vat_in": """
        (how much |what is |how much is |)(the |)vat on (our |)(purchases|purchase invoices|supplier invoices|supplier bills){month}
        (كم |ما |)(ضريبة المشتريات|الضريبة على المشتريات|ضريبة القيمة المضافة على المشتريات){الشهر}""",
}
# About one customer of the records. «للعميل» stands for an Arabic name with a word written onto it («للسحاب», "to Al Sahab"): that turns round who owes.
OF_CUSTOMER = {
    "receivables": """
        (how much|how much money|what) does customer (still |)owe( us| to us|){now}
        does customer (still |)owe us( money| anything|)
        customer (still |)owes us
        (how much is |what is |money |)(still |)owed (to us |)by customer
        (how much is |what is |)outstanding from customer
        (our |)receivables from customer
        (show |what are |)(the |)(unpaid|outstanding|open) invoices (of|to|for) customer
        كم (يدين|تدين) لنا customer{الآن}
        كم (لنا|باقي لنا|بقي لنا) (عند|على|لدى) customer{الآن}
        كم على customer لنا
        هل على customer (مبالغ|فلوس|أموال|ديون) لنا""",
    "customer_orders": """
        customer
        (show |what are |)(all |)(the |)orders (of|from|by) customer{month}
        (show |what are |)(the |)customer orders{month}
        what did customer (order|buy|buy from us|order from us){month}
        what has customer (ordered|bought){month}
        (ما |ما هي |)(طلبات|طلبيات|أوامر) (customer|للعميل){الشهر}
        ماذا (طلب|طلبت|اشترى|اشترت) customer( منا|){الشهر}""",
}
# What is paid or left on one document. Its number says whose it is, so words that name nobody need no form; these are for the words that say who pays.
OF_DOCUMENT = {
    IN: """
        (how much|how much money|what) (do they|does the customer|does customer) (still |)owe( us|) on document
        (did|have) (they|the customer|customer) (pay|paid)( us|)( the amount of|) document( in full|)
        has (the customer|customer) paid( us|)( the amount of|) document( in full|)
        (how much|how much money|what) (did|have|has) (they|the customer|customer) (pay|paid)( us|) (on|for) document
        (how much|how much money) (should|must) (they|the customer|customer) pay( us|) on document
        (how much|how much money) (do they|does the customer|does customer) (have|need) to pay( us|) on document
        (how much|how much money) (did|have) we (receive|received|collect|collected) (on|for) document
        (how much|what) (was|has been|is) paid by (the customer|customer) on document
        have we (received|collected) (the money for|payment for|the payment for) document
        when (must|should|will) (they|the customer|customer) pay( us|)( for|) document
        كم لنا (في|على|من) document
        كم (دفع|سدد)( لنا|) (العميل|customer) (من|على) document
        كم دفعوا( لنا|) (من|على) document
        كم (استلمنا|قبضنا|حصلنا) (من|على) document
        هل (دفع|سدد)( لنا|) (العميل|customer) document""",
    OUT: """
        (how much|how much money|what) do we (still |)owe( supplier| the supplier|) on document
        (did|have) we (pay|paid) document( in full|)
        (how much|how much money|what) (did|have) we (pay|paid)( supplier| the supplier|) (on|for) document
        (how much|how much money) (must|should) we pay( supplier| the supplier|) on document
        (how much|what) (was|has been|is) paid by us on document
        when (must|should) we pay document
        when do we (have|need) to pay document
        كم علينا (في|على|من) document
        كم (دفعنا|سددنا) (من|على) document
        هل (دفعنا|سددنا) document
        متى (ندفع|نسدد|يجب أن ندفع|يجب أن نسدد) document""",
}


def _sentences(form: str) -> list:
    """Every sentence that a form spells out."""
    while said := re.search(r"\{([^{}]+)\}", form):
        words = WORDS[said[1]]
        form = form.replace(said[0], words if "(" in words else f"({words})")
    if not (said := re.search(r"\(([^()]*)\)", form)):
        return [form]
    return [sentence for choice in said[1].split("|") for sentence in _sentences(form[:said.start()] + choice + form[said.end():])]


def spelled(forms: dict, plain: Callable) -> dict:
    """{sentence: its question} for a table of forms. `plain` writes a text as the words of a question are read."""
    out: dict = {}
    for question, lines in forms.items():
        for line in filter(None, map(str.strip, lines.splitlines())):
            for sentence in _sentences(line):
                said = " ".join(plain(sentence))
                if out.setdefault(said, question) != question:
                    raise ValueError(f"{said!r} is a sentence of {out[said]} and of {question}")
    return out
