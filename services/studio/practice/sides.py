"""Whose money a question is about. Every figure of `ask` stands on the customers' side (what we sell, what customers owe and pay us), on the suppliers' side (what we
buy, owe and pay) or on neither: `SIDE`.

A figure of one side is shown only for a question of the lists below: the whole question, word for word, is one of the sentences that these forms spell out. Every other
question about money, invoices, bills or orders gets the buttons of both sides, so a sentence that nobody foresaw costs one tap. One more word is another sentence.

A form is a sentence with choices: `(still|)` is "still" or nothing, `{customers}` is one of the names in `WORDS`. The one open place is a customer or a document that code
found in the records: `ask` writes "customer" or "document" for it, and only `OF_CUSTOMER` and `OF_DOCUMENT` are read then. The words are compared as `ask._plain` writes them: no
signs, one spelling for Arabic letters that look alike. To add a question, add its form here and its answer to `test_practice_ask_forms.py`.

Everyday words ("order again", "needs my signature") stand at the end. `EVERYDAY` has whole sentences too, for figures without a side. `HINTS` are words that only say which
buttons come first, so a wrong one costs a tap and never shows a figure. `OUTSIDE` are words of questions that have nothing to do with a company."""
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
    "ما": "(ما |ما هي |أي |كم |)", "هل لدينا": "(هل |)(لدينا |عندنا |لدي |عندي |هناك |فيه |يوجد |توجد )(أي |)", "لدينا": "( لدينا| عندنا|)", "الآن": "( الآن| حاليا| اليوم| الحين| دلوقتي|)", "الشهر": "( هذا الشهر| الشهر| لهذا الشهر| هالشهر| الشهر ده|)",
    "late payers": "(slow to pay|slow in paying|slow at paying|behind on payment|behind on payments|behind on their payments|behind with payment|behind with payments|behind with their payments)",
    "in paying": "(في الدفع|في السداد|عن الدفع|عن السداد|بالدفع|بالسداد)",
    "I": "(i|we)", "things": "( product| products| item| items| goods| stock|)", "again": "(reorder|restock|order again|buy again|order soon|buy soon|order again soon|buy again soon|reorder soon|restock soon|order next|buy next)",
    "sign": "(sign|sign off|sign today|sign now|sign off today|sign this month)", "my yes": "(my|our) (signature|ok|okay|approval|sign off|go ahead|permission|yes)", "today": "( today| now| right now| at the moment|)",
    "ما الذي": "(ما الذي|ماذا|ايه|ايه اللي|وش|وش اللي|ايش|ايش اللي|شو|شو اللي)", "الأصناف": "(ما|أي|ما هي|وش|ايش|شو|ايه) (الأصناف|أصناف|المنتجات|منتجات|البضاعة|بضاعة|صنف|منتج)( التي| اللي|)",
    "لازم": "(لازم|يجب أن|يجب|نحتاج أن|نحتاج|محتاجين|المفروض)", "نطلب": "(نطلب|نطلبه|نطلبها|اطلب|اطلبه|نشتري|نشتريه|نشتريها|اشتري|اشتريه)", "من جديد": "(من جديد|مرة أخرى|مرة ثانية|مرة تانية|مجددا|تاني|ثاني|قريبا)",
    "شيء": "(شيء|شي|حاجة|أي شيء|أي شي|أي حاجة|مستند|مستندات|طلبات|فواتير)", "توقيعي": "(توقيعي|إمضائي|إمضتي|امضائي|موافقتي|اعتمادي|توقيع مني|موافقة مني)", "اليوم": "( اليوم| الان| الآن| الحين| دلوقتي| النهارده|)",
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
        (which|what) (customers|clients) (are {late payers}|pay late|pay slowly|forgot to pay|have forgotten to pay|missed a payment)( us|)
        (which|what) (customer|client) (is {late payers}|pays late|pays slowly|forgot to pay|has forgotten to pay|missed a payment)( us|)
        who (is slow to pay us|is slow in paying us|is slow at paying us|is behind on paying us|is behind in paying us|pays us late|pays us slowly|forgot to pay us|has forgotten to pay us|is taking too long to pay us|takes too long to pay us)
        {ما}{فواتير العملاء} المتأخرة
        (ما |أي |){فواتير العملاء} (متأخرة|تجاوزت موعدها)
        {هل لدينا}فواتير (عملاء|مبيعات) (متأخرة|تجاوزت موعدها)
        (من |من هم |)(العملاء|عملائنا|الزبائن) (المتأخرين|المتأخرون)( في الدفع| عن الدفع| عن السداد|)
        {هل لدينا}عملاء (متأخرين|متأخرون)( في الدفع| عن الدفع| عن السداد|)
        (أي|من) {عميل} (تأخر|يتأخر|متأخر|بيتأخر|اتأخر) {in paying}
        (من|مين) (العملاء|الزبائن|الزباين) (الذين|اللي) (تأخروا|يتأخرون|بيتأخروا|اتأخروا) {in paying}
        (من|مين) (تأخر|يتأخر|متأخر|بيتأخر|اتأخر) {in paying} لنا""",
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
        بعنا (بكام|بكم|بقد ايه|كام){الشهر}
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

# Everyday sentences with one meaning, for figures without a side. Read as the forms above, the whole question word for word, but as patterns (`pattern`): spelled out they would be too many.
EVERYDAY = {
    "low_stock": """
        (which|what){things} (should|must|do) {I} (need to |have to |){again}
        (which|what){things} (need|needs|have|has) to be (reordered|restocked|ordered again|bought again|ordered soon|bought soon){today}
        (which|what){things} (need|needs) (reordering|restocking|to be topped up|topping up){today}
        (which|what){things} (will|is going to|are going to|is about to|are about to) (run out|sell out|be sold out|run low)( soon| next| first|)
        (is anything|are any items|are any products) (about to|going to) (run out|sell out|run low)( soon|)
        are we (about to|going to) run (out of|low on) (anything|something|stock|any item|any product)( soon|)
        {ما الذي} {لازم} {نطلب} {من جديد}
        {الأصناف} {لازم} {نطلب} {من جديد}
        {ما الذي} (قرب يخلص|قربت تخلص|هيخلص|بيخلص|يخلص|سينفد|راح يخلص)( قريبا| عندنا| من المخزون| في المخزون| من البضاعة|)
        {الأصناف} (قرب يخلص|قربت تخلص|هتخلص|بتخلص|ستنفد|سينفد|راح تخلص|راح يخلص)( قريبا| عندنا| من المخزون| في المخزون|)
        (ما|وش|ايش|شو|ايه) (ناقصنا|ناقص عندنا|الناقص عندنا) (في المخزون|في المخزن|في المستودع|من البضاعة|من الأصناف)""",
    "waiting": """
        what (do|must|should|have) {I} (need to |have to |to |){sign}
        (is there |do {I} have |have {I} got |)(anything|something) (that |)({I} (need to|have to|must|should)|for me to|to) {sign}
        (do|must|should) {I} (need to |have to |){sign} (anything|something){today}
        (what|does anything|do any documents|which documents) (needs|need|requires|require) {my yes}{today}
        (what is |what documents are |which documents are |is anything |is something |anything )(waiting for|awaiting|pending|stuck without) {my yes}{today}
        (what|does anything|is anything|anything) (do {I} have to approve|is waiting for me|waits for me|waiting for me|waiting on me){today}
        {ما الذي} (يحتاج|محتاج|ينتظر|بانتظار|مستني|يبي|يبغى|يحتاج الى|بحاجة الى) {توقيعي}{اليوم}
        (هل |)(هناك|يوجد|في|فيه|عندي|لدي) (شيء|شي|حاجة|ما|أي شيء|أي شي|أي حاجة|مستند|مستندات) (يحتاج|تحتاج|محتاج|محتاجة|ينتظر|تنتظر|مستني|مستنية|بانتظار) {توقيعي}{اليوم}
        {ما الذي} (لازم|يجب أن|علي أن|المفروض) (أوقعه|أوقع عليه|أوقع|أمضيه|أمضي عليه|أوافق عليه|أعتمده){اليوم}
        (وش|ايش|شو|ايه|ما|هل|في شي|في حاجة) (عندي لازم أوافق عليه|عندي لازم أوقعه|عندي لازم أوقع عليه|عندي للتوقيع|عندي للموافقة){اليوم}""",
    "stock_on_hand": """
        (what is |how much is |)(our |the |)(stock|inventory) worth{today}
        (how much|what) (are |is )(our|the) (goods|stock|inventory) (worth|worth in total)
        (كم |ما |ايش |)قيمة (المخزون|البضاعة|بضاعتنا|مخزوننا)( اللي عندنا| عندنا| لدينا| التي لدينا| في المخزن| في المستودع|)
        (كم|قد ايه|ايش|شو) (البضاعة|المخزون) (اللي عندنا|عندنا|لدينا|الموجود|الموجودة)""",
    "bank_balance": """
        how much (money |cash |)(do we have|have we got|is there|is left|is) in (the |our |)(account|accounts|bank account|bank accounts){today}
        how much (money|cash) (do we have left|have we got left|have we got){today}
        (كم|كام) (معانا|عندنا|لدينا|باقي|بقي|فيه|في)( فلوس| كاش| نقد| مبلغ|) (في البنك|بالبنك|في الحساب|بالحساب)
        (معانا|عندنا) (كام|كم) (في البنك|بالبنك|في الحساب|بالحساب)
        (كم|كام) (عندنا|لدينا|معانا) (سيولة|كاش|نقد|نقدا)""",
}

# Words that bring a question to the front of the buttons, the narrower ones first: (the questions, the words, words that take it back). Nothing here shows a figure. The patterns are for
# plain words with every Arabic letter as typed: `ask` writes the letters that look alike in one way before it reads them.
_SUPPLIER = r"(?:suppliers?|vendors?|مورد|المورد|موردين|الموردين|للموردين|موردينا|التجار|للتجار)"
_BUYER = r"(?:customers?|clients?|buyers?|عميل|العميل|عملاء|العملاء|عملائنا|زبون|الزبون|زبائن|الزبائن|زبائننا|زباين|الزباين)"
_WE_PAY = rf"\b(?:{_SUPPLIER}|(?:do|must|should|did|are|were|can) (?:we|i)(?! have (?!to\b))|have (?:we|i)|(?:we|i) (?:still )?(?:are|were|must|should|have to|need to|owe|pay|forgot)|our (?:bills|debts?)|تأخرنا|احنا|نحن|ندفع|نسدد)\b"
_WE_MUST_PAY = rf"\b(?:{_SUPPLIER}|(?:do|must|should) (?:we|i) (?:have to |need to |)(?:pay|settle)|ندفع|نسدد|tax|vat|ضريبة|الضريبة|للضرائب)\b"
_MOST = r"(?:most|best|top|biggest|largest|highest|greatest|number one|no 1|favou?rite|أكثر|أكتر|الأكثر|أفضل|الأفضل|أكبر|الأكبر|أهم|الأهم|أحسن|الأحسن|أقوى|أعلى|رقم واحد)"
_WORST = r"(?:worst|weakest|least|lowest|smallest|poorest|أسوأ|أقل|أضعف|أصغر|الأسوأ|الأقل)"
_THING = r"(?:products?|items?|goods|articles?|things?|صنف|الصنف|أصناف|الأصناف|منتج|المنتج|منتجات|المنتجات|بضاعة|البضاعة|حاجة|شي|شيء|سلعة)"
_PLACE = r"(?:branch(?:es)?|locations?|shops?|stores?|outlets?|sites?|showrooms?|فرع|الفرع|فروع|الفروع|فروعنا|محل|المحل|محلات|المحلات|معرض|معارض)"
_PAPER = r"(?:orders?|invoices?|deliver\w+|shipments?|documents?|quotations?|فاتورة|الفاتورة|طلبية|الطلبية|طلبي|طلبيتي|الطلب|شحنة|الشحنة|مستند|المستند|أوردر|الأوردر)"
_PAY = (r"(?:pay|pays|paid|paying|payments?|settle[sd]?|settling|money|invoices?|bills?|owes?|dues?|و?دفع\w*|الدفع|بالدفع|[يت]دفع\w*|[بح]يدفع\w*|هيدفع\w*|سداد|السداد|بالسداد|[يت]سدد\w*|فلوس\w*|الفلوس|موعد\w*|مواعيد\w*|ميعاد\w*)")
_BILL = r"(?:pay|pays|paid|paying|payments?|settle[sd]?|settling|invoices?|bills?|owes?|dues?|debts?|دفع\w*|الدفع|بالدفع|سداد|السداد)"
_LATE = (r"(?:slow|slowly|slowest|slower|late|later|latest|behind|overdue|delay\w*|forgets?|forgot|forgotten|miss(?:ed|es|ing)?|drag\w*|too long|longest|so long|ages|deadlines?|reluctant|on time|in time|past|passed|by now|should have|dodg\w*|avoid\w*|ignor\w*|refus\w*|"
         r"و?متأخر\w*|المتأخر\w*|[يتا]?تأخر\w*|بيتأخر\w*|و?مأخر\w*|[يت]ماطل\w*|مماطل\w*|نسي|نسى|ناسي\w*|نسيوا|نسوا|طول|طولوا|بطيء|بطيئين|في موعده|في الموعد|في وقته|التزم\w*|ملتزم\w*|مطنش\w*|[يت]تهرب\w*|عدى|عدت|فات|فاتت)")
_ALLOW = (r"(?:sign(?:s|ed|ing)?(?! (?:in|up|out)\b)|signatures?|say yes|say no|yes|ok|okay|permission|go ahead|green light|decides?|decision|allow(?:s|ed)?|authori[sz]\w*|approv\w*|"
          r"last word|final say|in charge|responsible|القرار|يقرر|يوقع|توقيع|يوافق|موافقة|الموافقة|يعتمد|اعتماد|صلاحية|المسؤول|مسؤول|يحق)")
_BIG = r"(?:big|bigger|large|larger|huge|high value|expensive|كبير|كبيرة|الكبير|الكبيرة|ضخم|ضخمة)"
_ORDER = r"(?:orders?|deals?|contracts?|طلب|الطلب|طلبات|الطلبات|طلبية|الطلبية|طلبيات|أوردر|أوردرات|أمر|أوامر)"
_AGAIN = r"(?:again|more|soon|next|من جديد|مرة أخرى|مرة ثانية|مرة تانية|مجددا|تاني|ثاني|قريبا|زيادة|أكثر)"
_WE_BUY = r"(?:نطلب|أطلب|نشتري|أشتري|نجيب|أجيب)\w*"
_WHEN = r"(?:when|how soon|how long|what (?:date|day)|by when|until when|متى|امتى|إمتى|ايمتى)"
_ONE = r"(?:an?|one|certain|specific|single|particular)"
HINTS = (
    # two questions, or none of the list
    ("sales_month purchases_month", r"\b(?:sell|sold|sales|sale|selling|بعنا|مبيعاتنا|المبيعات)\b.*\b(?:bought|buy|purchases?|purchased|spent|spend|اشترينا|شرينا|مشترياتنا|المشتريات)\b|"
                                    r"\b(?:bought|purchases?|purchased|spent|spend|اشترينا|شرينا|مشترياتنا|المشتريات)\b.*\b(?:sell|sold|sales|بعنا|مبيعاتنا|المبيعات)\b", ""),
    ("bank_balance receivables payables", r"\bfinanc\w+|\bafford\b|\b(?:المالي|المالية|المادي)\b|\bالوضع مادي\b", ""),
    ("overdue low_stock waiting", r"\bworr(?:y|ied|ying)\b|\bproblems?\b|\battention\b|\burgent\w*\b|\bcareful\b|\bwatch out\b|\b[أيت]?قلق\w*\b|\bمشكل\w*\b|\b(?:ال)?مشاكل\b|\b[أن]نتبه\b|\bعاجل\w*\b|\bمستعجل\w*\b", rf"\b{_BUYER}\b"),
    ("sales_by_customer overdue best_customer", rf"\b{_WORST}\b.*\b{_BUYER}\b|\b{_BUYER}\b.*\b{_WORST}\b", ""),
    ("best_item stock_on_hand low_stock", rf"\b{_WORST}\b.*\b(?:{_THING}|sell\w*|مبيعا)\b|\b{_THING}\b.*\b{_WORST}\b|\bslow moving\b|\bdead stock\b|\b(?:doesnt|dont|does not|do not|not) sell\w*\b", ""),
    ("purchases_month payables bank_balance", r"\b(?:where|how)\b.*\bmoney\b.*\b(?:go|goes|going|gone|went|spent)\b|\bmoney (?:go|goes|going|gone|went)\b|\b(?:costs?|expenses?|spending|outgoings?|overheads?)\b|"
                                              r"\b(?:مصاريف|المصاريف|مصاريفنا|مصروفات|المصروفات|مصروفاتنا|تكاليف|التكاليف|تكاليفنا|تكلفة)\b|\b(?:راحت|رايحة|تروح|بتروح|تذهب|ذهبت)\b.*\b(?:فلوس\w*|الفلوس|أموالنا|المال)\b|"
                                              r"\b(?:فلوس\w*|الفلوس|أموالنا)\b.*\b(?:راحت|رايحة|تروح|بتروح|تذهب|ذهبت)\b", ""),
    # who has to say yes, and where a document is
    ("who_approves", rf"\b(?:who|whose|من|مين|لمن)\b(?=.*\b{_BIG}\b)(?=.*\b{_ORDER}\b).*\b{_ALLOW}\b|\bصاحب القرار\b|\b{_ALLOW}\b(?=.*\b{_BIG}\b).*\b{_ORDER}\b", ""),
    ("record_state overdue customer_orders", rf"\b(?:late|delayed|متأخر\w*|المتأخر\w*)\b(?=.*\b{_ORDER}\b)|\b{_ORDER}\b.*\b(?:late|delayed|delivered|shipped|arriv\w+|متأخر\w*|المتأخر\w*|وصل\w*)\b", rf"\b(?:{_PAY}|{_MOST})\b"),
    ("record_state", rf"\b(?:where is|where are|what happened to|track|وين|فين|أين)\b.*\b{_PAPER}\b|\b(?:{_PAPER}|payment)\b.*\b(?:gone through|go through|went through|arrived?|reached|shipped|ready|processed|sent|status|progress)\b|\bوصلت?\b.*\b{_PAPER}\b|\bصار\b.*\bب(?:الطلبية|الفاتورة|الطلب|الشحنة)\b|\b(?:my|the) {_PAPER} done\b", ""),
    # money
    ("owed_until overdue", rf"\b{_WHEN}\b.*\b(?:{_PAY}|get|receive|collect|توصل\w*|تجي\w*|نقبض|نستلم|نحصل|{_BUYER})\b|\b(?:money|payments?)\b.*\bcoming in\b|\b(?:[هب]?يدفع\w*|يسدد\w*|توصل\w*)\b.*\b{_WHEN}\b", _WE_MUST_PAY),
    ("overdue receivables", rf"\b(?:chas(?:e|ing)|remind|nudge|call|ring|phone|contact|press|follow up|أتصل|أكلم|أطالب\w*|نطالب\w*|أذكر\w*|نذكر\w*|أبدأ)\b.*\b(?:{_PAY}|debts?|first|أولا|أول)\b", rf"\b{_SUPPLIER}\b"),
    ("receivables overdue", r"\bcollect(?:ed|ing)?\b|\bget (?:our|the|my) money\b|\bdebtors?\b|\b(?:waiting|still|yet) to (?:receive|get)\b|\bopen balances?\b|\bcredit\b|\bdebts?\b.*\bto us\b|\b(?:كم|كام|علي\w*)\b.*\bلنا\b|\bلنا\b.*\b(?:كم|كام)\b|\bنستلم\w*\b|\bمديون\w* لنا\b", rf"\b(?:{_SUPPLIER}|باع\w*|اشترى|طلب\w*|{_MOST})\b"),
    ("payables overdue", rf"\b{_BILL}\b(?=.*{_WE_PAY})|{_WE_PAY}.*\b{_BILL}\b|\b{_SUPPLIER}\b.*\b(?:wants?|expect\w*|waiting)\b|\bpay out\b|\b(?:in|our) debts?\b(?!.*\bus\b)|\bwe have\b.*\bdebts?\b|\bmoney from us\b|\bل(?:ه|هم)\b.*\bفلوس\b.*\bعندنا\b|\bعلينا\b.*\b(?:فلوس|ديون|مبالغ|للتجار|لمين|لمن|للناس)\b|\b(?:ندين|ندفع|نسدد)\b",
     r"\b(?:tax\w*|vat|account|bank|chase|expect|remind|us|زكاة|ضريبة|الضريبة|للضرائب|الضرائب|تأخر علينا|متأخر علينا|اتأخر علينا)\b"),
    ("overdue receivables", rf"\b{_LATE}\b.*\b(?:{_PAY}|payers?|علينا)\b|\b{_PAY}\b.*\b{_LATE}\b|\bkeep\w* us waiting\b|\bwaiting for (?:our|the|their) (?:money|payment)\b|\bbad payers?\b|\bpast due\b|\b{_BUYER} (?:ال)?متأخر\w*\b|"
                            r"\bتجاوز\w*\b.*\bموعد\w*\b|\bفات\w* (?:ال)?موعد\w*\b|\b[يت]ماطل\w*\b", rf"{_WE_PAY}|\b{_WHEN}\b"),
    ("vat_month", r"\btax\w*\b|\bvat\b|\b(?:ال|لل)?ضرائب\b|\b(?:ال)?ضريبة\b|\bالزكاة\b", r"\b(?:before|without|excluding|including|with|قبل|بدون|شامل\w*|مع|sales|purchases|مبيعات|المبيعات|مشتريات|المشتريات)\b"),
    # goods
    ("low_stock best_item", r"\b(?:order|buy) more of\b", ""),   # what runs low, or what sells well
    ("low_stock", rf"\b(?:re ?order|re ?stock|replenish|refill|top up|stock up)\w*\b|\b(?:order|buy|purchase|get)\b.*\b{_AGAIN}\b|\brun(?:s|ning)? (?:out|short|low)\b|\bran out\b|\b(?:nearly|almost|close to|about to be|soon)\b.*\b(?:gone|finished|out|empty|sold out)\b|"
                  r"\bsold out\b|\bshort (?:on|of)\b|\b(?:shopping|purchase|buying|order) list\b|\bnext (?:order|purchase)\b|\b[يتبهح]*خلصت?\b|\bس?[ينت]نفد\w*\b|\bنفدت?\b|\benough (?:of|stock|goods)\b|\bmissing\b|\blow on\b|\b(?:ال)?ناقص\w*\b|\bنقص\b|\b(?:القليل|قليل|قليلة)\b|\bنوفر\w*\b|\bنواقص\b|\bقرب\w* [يت]نتهي\b|"
                  rf"\b{_WE_BUY}\b(?=.*\b{_AGAIN}\b)|\b(?:لازم|نحتاج|محتاج\w*) {_WE_BUY}\b", rf"\b(?:{_BUYER}|{_SUPPLIER}|cash|money|فلوس|كاش)\b"),
    # what waits for a person
    ("waiting", r"\bsign(?! (?:in|up|out)\b)\b|\bsignatures?\b|\bmy desk\b|\bin ?(?:box|tray)\b|\bgo aheads?\b|\bgreen light\b|\bmy (?:ok|okay|yes|decisions?|say|permission|approval|input)\b|\bsay yes\b|\bauthori[sz]\w*\b|\b(?:stuck|waiting|wait|waits)\b.*\b(?:me|my|on|for)\b|"
                r"\bneeds? me\b|\b(?:from|for|on|by) me\b|\bمني\b|\bرأيي\b|\bواقف\w* علي\b|\b(?:decide|decisions?)\b|\bto do\b|\b(?:ال)?توقيع\w*\b|\b[أن]وقع\w*\b|\b(?:ال)?إمض\w*\b|\b[أن]مضي\w*\b|\bموافقت[يك]\b|\b[أن]وافق\w*\b|\b[أن]عتمد\w*\b|\b(?:ال)?قرار\w*\b|\b(?:ينتظرني|مستنيني|معلق\w*|مكتبي)\b|\b(?:ال)?مطلوب مني\b",
     rf"\bwaiting for (?:our|the|their) (?:money|payment)\b|\bkeep\w* us waiting\b|\b(?:{_PAY}|bought|buys?|{_BUYER})\b"),
    # who and what sells
    ("sales_by_branch", rf"\b(?:which|what|each|every|per|by|compare|best|strongest|أي|كل|حسب|مبيعات|أفضل|أقوى)\b.*\b{_PLACE}\b|\b(?:branch(?:es)?|فرع|الفرع|فروع|الفروع|فروعنا)\b", rf"\b(?:{_SUPPLIER}|stock|inventory|open|online)\b"),
    ("sales_by_customer", rf"\b(?:each|every|per|by|break ?down|split|كل|لكل|حسب)\b.*\b{_BUYER}\b|\b{_BUYER}\b.*\b(?:breakdown|one by one)\b|\bsell\b.*\bwhom\b|\bwho did we sell\b|\b(?:وزع|قسم)\w*\b.*\b{_BUYER}\b", rf"\b(?:{_PAY}|orders?)\b"),
    ("best_customer", rf"\b{_MOST}\b.*\b{_BUYER}\b|\b{_BUYER}\b.*\b(?:{_MOST}|valuable|loyal|important)\b|\b(?:valuable|loyal|important)\b.*\b{_BUYER}\b|\bwho\b.*\b(?:spends?|buys?|bought|brings?|orders?)\b.*\bmost\b|\bvips?\b|"
                      rf"\b(?:من|مين)\b.*\b{_MOST}\b.*\b(?:[يب]?يشتري\w*|اشترى)\b", rf"\b(?:owes?|{_THING})\b"),
    ("best_item", rf"\b(?:popular|flies|fly|hits?|in demand|fast(?:est)? moving|sells? (?:\w+ )?(?:best|most|well|fast|fastest|like)|hot cakes|star product|best ?sell\w*|top ?sell\w*|buy (?:the )?most)\b|\b{_THING}\b.*\b(?:{_MOST}|رواجا|طلبا|مبيعا)\b|"
                  rf"\b{_MOST}\b.*\b(?:{_THING}|sellers?|[يت]نباع|[يتب]*تباع|مبيعا)\b", rf"\b(?:{_BUYER}|{_PLACE}|orders?|deals?)\b"),
    ("largest_order", rf"\b(?:{_MOST}|valuable|expensive|أضخم|أغلى)\b.*\b(?:{_ORDER}|transactions?|sale|صفقة|صفقات|عقد|بيعة)\b|\b(?:orders?|deals?|sale)\b.*\b{_MOST}\b", rf"\b(?:{_BUYER}|purchase orders?)\b"),
    ("receivables", rf"\b(?:our|the) money\b.*\b(?:{_BUYER}|people|out there)\b|\b(?:hasnt|havent|has not|have not|not|still)\b.*\b(?:settled?|paid)\b|\bsettle\w* (?:up )?(?:with us|their)\b|\b{_BUYER}\b.*\b(?:to|must|should) give us\b|\bowes?\b.*\bus\b|"
                    rf"\b(?:فلوسنا|أموالنا|حقنا|حقوقنا|مستحقاتنا)\b.*\b(?:عند|مع|على|لدى|{_BUYER})\b|\b(?:لم|ما|لسه|لسا|مش) (?:ما )?(?:دفع\w*|يدفع\w*|سدد\w*|يسدد\w*)\b|\b(?:مدفعش|مدفعوش|دفعش|دفعوش)\b|\b(?:نحصل|تحصيل|نقبض)\b|\bعليه(?:م)?\b.*\b(?:لنا|فلوس|ديون)\b", rf"\b(?:{_SUPPLIER}|ندفع|نسدد|(?:have|did) (?:we|i))\b"),
    ("customer_orders", rf"\b{_ONE}\b.*\b{_BUYER}\b.*\border\w*\b|\border\w*\b.*\b{_ONE}\b.*\b{_BUYER}\b|\b(?:طلب\w*|الطلبات)\b.*\b(?:عميل|زبون)\b", rf"\b(?:{_PAY}|{_MOST})\b"),
    # the month as a whole
    ("purchases_month payables", r"\b(?:spend|spent|purchas\w*|bought)\b|\bwent (?:on|to|into)\b|\b(?:صرفنا|أنفقنا|اشترينا|شرينا|جبنا|شراء|الشراء)\b", rf"\b(?:{_BUYER}|with us|from us)\b"),
    ("bank_balance", r"\bin (?:the|our|my) (?:accounts?|till|safe|box|hand|bank)\b|\b(?:cash|liquid\w*|funds|till)\b|\bmoney (?:is |do we have )?left\b|\b(?:do we have|have we got) (?:any |enough )?money\b|\b(?:فلوس|الفلوس|مال)\b.*\b(?:عندنا|معانا|لدينا)\b|\b(?:عندنا|معانا|لدينا) (?:فلوس|مال)\b|\b(?:ال)?(?:سيولة|كاش|نقد|خزنة|خزينة|صندوق)\b|\bب?الحساب\b|\bب?البنك\b", ""),
    ("stock_on_hand", rf"\b(?:shel(?:f|ves)|storage|store ?room|on hand)\b|\b(?:how (?:much|many)|value|worth|left)\b.*\b(?:goods|merchandise|stock)\b|\b(?:goods|merchandise|stock)\b.*\b(?:worth|value|left)\b|\b{_THING}\b.*\bleft\b|\bرصيد {_THING}\b|\b{_THING} balances?\b|\b(?:ال)?(?:بضاعة|بضاعتنا|مخزن|مخازن|مستودع|رف|رفوف)\b",
     rf"\b(?:{_BUYER}|sell|sold|spent|went|bought|صرفنا|اشترينا|شراء|{_MOST})\b"),
    ("sales_month", r"\bhows?\b.*\b(?:business|trade|trading|things|we doing|we do|it going|company|performing|shop)\b|\bhow (?:\w+ )?(?:did|do|are|have|were) we (?:do|doing|done|perform\w*|trad\w*)\b|\b(?:bring|brings|brought|bringing|take|took|taken|taking) in\b|"
                    r"\b(?:made|make|makes|earn\w*|income|takings|performance|performing)\b|\b(?:دخلنا|دخل|الدخل|حققنا|عملنا|سوينا|كسبنا|البيع|بعنا|الشغل|شغلنا|أداء|أداؤنا|السوق)\b|"
                    r"\b(?:كيف|شلون|إزاي|ازاي|أخبار|إيه أخبار)\b.*\b(?:العمل|الشركة|شركتنا|المبيعات|المحل|الأمور|الوضع|الدنيا)\b", r"\b(?:purchase|order|make sure|worst)\b"),
)
# Words of questions that have nothing to do with a company. They count only when no word of the question is about one, and none of them may be a word of a name in the records ("Stretch film roll")
# or have a second meaning in a business (figures that match, a serial number, the periodic report).
OUTSIDE = (r"\b(?:weather|rain(?:ing|y)?|snow(?:ing)?|sunny|jokes?|riddles?|poems?|poetry|songs?|lyrics|movies?|football|soccer|cricket|tennis|won the (?:match|game)|recipes?|horoscope|zodiac|prime minister|"
           r"capital of (?!(?:the |our |my |this )?(?:business|company|firm|shop|store)\b)|translate|homework|fairy tale|bedtime story|what time is it|what is the time|"
           r"الطقس|طقس|الجو|المطر|أمطار|تمطر|درجة الحرارة|نكتة|نكت|نكته|قصيدة|أغنية|أغاني|مباراة|المباراة|الماتش|ماتش|كرة القدم|وصفة|طبخة|برجي|عاصمة|ترجم|كم الساعة|الساعة كم|احكي? لي (?:حكاية|قصة))\b")


def pattern(lines: str, fold: dict) -> re.Pattern:
    """The forms of one question as one pattern for a whole question; `fold` writes letters that look alike in one way."""
    while said := re.search(r"\{([^{}]+)\}", lines):
        words = WORDS[said[1]]
        lines = lines.replace(said[0], words if "(" in words else f"({words})")
    return re.compile("|".join(filter(None, map(str.strip, lines.translate(fold).splitlines()))))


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
