"""Questions in other words than the Ask page has (WEB-062), with the question of `ask.IDS` that is right for each, or "none". `FIRST_SET` was written before
the everyday words of `practice/sides.py`. `SECOND_SET` was written after them, and what it showed was used to add more. `LAST_SET` was written when the words were
finished and is never used to choose them: only its numbers say how new questions fare. "|" separates questions. `measure` counts what a visitor gets."""
from __future__ import annotations

NONE = "none"
FIRST_SET = {
    "sales_month": "How did we do in October?|How much did we bring in?|How much business did we do this month?|How well did we trade this month?|What did we earn from customers?|Are the sales any good?|"
                   "كم دخلنا هالشهر|البيع عامل إيه الشهر ده؟|بعنا بكام؟|كيف المبيعات؟|كم حققنا من البيع هذا الشهر؟|شلون البيع هالشهر",
    "waiting": "What is on my desk?|Does anything need my go-ahead?|Is anything stuck with me?|What do I have to say yes to?|Anything I should authorise?|Is anyone waiting for my decision?|"
               "إيه اللي مستني موافقتي؟|وش عندي لازم أوافق عليه؟|هل هناك شيء معلق عندي؟|ما القرارات المطلوبة مني؟|في شي ينتظرني؟",
    "receivables": "Who still has to settle up with us?|How much of our money is with customers?|Who hasn't settled their account?|What do clients still have to give us?|How much money should we collect?|"
                   "مين لسه ما دفعش؟|فلوسنا عند مين؟|من لم يسدد ما عليه؟|كم فلوسنا اللي عند الزباين",
    "overdue": "Who is taking too long to pay us?|Which customers keep us waiting for our money?|Do we have late payers?|Who should I chase for payment?|Has anyone missed a payment deadline?|"
               "Which customers have not paid on time?|مين اتأخر علينا في الفلوس؟|مين اللي عليه فلوس ومأخرها؟|من تجاوز موعد السداد؟|أي عميل يماطل في الدفع؟|مين متأخر علينا بالدفع",
    "low_stock": "What do I need to buy more of?|Are we about to run out of anything?|Which items are nearly finished?|Is anything close to sold out?|What should go on my next purchase list?|What are we short on?|"
                 "إيش قرب يخلص من البضاعة؟|إيه اللي قرب يخلص في المخزن؟|وش ناقصنا؟|شو اللي لازم نطلبه من جديد؟|ما الأصناف التي يجب أن نشتريها مجددا؟|هل سينفد أي صنف قريبا؟",
    "stock_on_hand": "What do we have on the shelves?|What are our goods worth?|How many goods are in storage?|كم قيمة البضاعة اللي عندنا؟|عندنا بضاعة قد إيه؟|ما الذي بقي في المخزن؟",
    "best_customer": "Who spends the most with us?|Who is our number one client?|Which client brings in the most?|Who is our most valuable customer?|مين أكتر زبون بيشتري مننا؟|من العميل رقم واحد عندنا؟|وش أحسن عميل عندنا",
    "best_item": "What is our most popular product?|Which product makes us the most?|What do people buy most?|What flies off the shelves?|إيه أكتر حاجة بتتباع؟|وش أكثر شي ينباع عندنا؟|ما المنتج الأكثر طلبا؟",
    "largest_order": "What is the biggest order we got?|What is our most valuable order?|Which order brought in the most?|ما أكبر صفقة عندنا؟|أكبر أوردر جالنا كام؟|وش أكبر طلبية وصلتنا",
    "payables": "Which bills do we still have to pay?|How much do our suppliers want from us?|What do we still have to pay out?|علينا فلوس لمين؟|كام لازم ندفع للموردين؟|هل علينا ديون؟|كم باقي علينا للتجار",
    "purchases_month": "What did we spend with suppliers?|How much did our purchasing cost?|How much went on goods this month?|كم صرفنا على البضاعة؟|اشترينا بكام الشهر ده؟",
    "bank_balance": "How much do we have in the account?|Is there enough cash?|What is in the till?|معانا كام في البنك؟|كم عندنا سيولة؟|كم باقي فلوس بالحساب",
    "vat_month": "What do I have to give the tax office?|How much tax is due?|الضريبة اللي علينا كام؟|كم ندفع للضرائب",
    "who_approves": "Whose permission do big orders need?|Who can say yes to a big order?|من صاحب القرار في الطلبات الكبيرة؟|مين لازم يوافق لو الطلب كبير",
    "sales_by_customer": "How much did each client bring in?|Break down the sales per client|كل زبون اشترى بكام؟|كم باع لنا كل عميل",
    "sales_by_branch": "Which location does best?|How are the branches doing?|Which shop sells the most?|أي فرع أقوى؟|مبيعات كل محل كام",
    "owed_until": "When will the money come in?|When should we expect the customers' money?|When are customers supposed to pay up?|متى توصلنا فلوس العملاء؟|الزباين هيدفعوا امتى؟",
    "customer_orders": "What did a client order from us?|What has one customer ordered?|وش طلب مني عميل معين",
    "record_state": "Where is my order now?|Has the invoice gone through?|وين وصلت الفاتورة؟",
    NONE: "Can I afford to hire someone?|How do I lower my costs?|Are we growing?|Which salesperson is best?|What is our market share?|Who won the match yesterday?|Write me a poem|What time is it?|Who are you?|"
          "Which customers complained?|Do our customers like us?|Which supplier is the cheapest?|Should I open a new branch?|Which customer stopped buying?|What is the capital of France?|"
          "مين كسب الماتش؟|هل أوظف شخصا جديدا؟|كيف أقلل المصاريف؟|مين أحسن بائع عندنا؟|هل العملاء راضون عنا؟|أي مورد أرخص؟|اكتب لي قصيدة|كم الساعة",
}

SECOND_SET = {
    "sales_month": "Is the shop making good money?|What came in from sales so far?|Give me the sales total please|Did we have a good month?|How strong were our sales?|How much have customers bought from us in total?|"
                   "كيف كان شهرنا؟|إيراد الشهر ده كام؟|كم وصلت مبيعاتنا لين الحين؟|أخبار البيع إيه؟|هل كان الشهر جيدا؟",
    "waiting": "Do you need anything from me?|What are people waiting on me for?|Which papers are on hold because of me?|Is there something I should approve before I go home?|What have I not approved yet?|Any requests for me?|"
               "شو في عندي موافقات؟|عايزين مني إيه النهارده؟|هل من طلبات تحتاج رأيي؟|ما الذي يتوقف على موافقتي؟|وش اللي واقف علي؟",
    "receivables": "How much are we still waiting to receive from clients?|Who has an open balance with us?|Which clients are in debt to us?|How much credit have we given to customers?|"
                   "كم لنا في السوق؟|الناس عليها لنا كام؟|من مديون لنا؟|كم المبلغ الذي لم نستلمه من الزبائن؟",
    "overdue": "Which accounts are past their payment date?|Who still hasn't paid although the date has passed?|Any customers dodging payment?|Whose payment is overdue?|Which invoices should have been paid by now?|Who do I need to remind to pay?|"
               "مين من الزباين ما التزم بالسداد؟|من يجب أن أذكره بالدفع؟|أي فواتير فات ميعادها؟|مين مطنش الدفع؟|العملاء اللي عدى ميعاد دفعهم",
    "low_stock": "What are we low on?|Which goods should I refill?|Do I have to place a new order with suppliers for anything?|What is nearly gone?|Is there enough of everything?|What will we be missing soon?|"
                 "شو قرب ينتهي عندنا؟|إيه البضاعة اللي محتاجين نجيبها؟|هل عندنا نقص في شيء؟|أي منتج بقي منه القليل؟|وش لازم نوفره؟",
    "stock_on_hand": "How full is the warehouse?|What is sitting in our storage room?|How much product do we have left?|Show me what we have in stock at the moment|كم حبة عندنا في المستودع؟|البضاعة اللي في المخزن بكام؟|ايش الموجود عندنا من البضاعة",
    "best_customer": "Who are our VIP customers?|Who buys from us the most often?|Which account is worth the most to us?|Who is our biggest buyer?|مين الزبون الذهبي عندنا؟|من يشتري منا أكثر من غيره؟|مين أهم واحد بيشتري مننا",
    "best_item": "What sells like hot cakes?|Which article is in highest demand?|What is our star product?|What should we advertise because it sells so well?|شو أكتر شي عليه طلب؟|ما السلعة الرائجة عندنا؟|إيه المنتج اللي ماشي عندنا؟",
    "largest_order": "What is the top order this month?|Show me the order with the highest amount|Did we land any big order?|أي طلبية كانت الأعلى قيمة؟|إيه أغلى طلب جالنا؟",
    "payables": "Do we have any debts?|Who is waiting for money from us?|What is left to pay to our vendors?|Which supplier do we need to pay first?|كم نحن مدينون للموردين؟|مين له فلوس عندنا؟|هل دفعنا كل ما علينا؟",
    "purchases_month": "What did all our orders from suppliers cost?|How much have we spent on buying goods?|What was our total purchasing?|بكام جبنا بضاعة الشهر ده؟|كم دفعنا في شراء البضاعة؟",
    "bank_balance": "How much cash is on hand?|What does our bank account look like?|How much is left in the bank?|Do we have money?|كم فلوس عندنا الحين؟|الرصيد كام؟|هل يوجد مال كاف في الحساب؟",
    "vat_month": "How much do we owe the tax man?|What will the VAT bill be?|كام ضريبة علينا الشهر ده؟|كم سندفع ضريبة",
    "who_approves": "Who has the last word on large orders?|Who is allowed to approve a very big order?|مين المسؤول عن الموافقة على الطلبات الكبيرة؟|من يحق له اعتماد طلب كبير؟",
    "sales_by_customer": "What did we sell to whom?|Sales for every client please|كم اشترى مننا كل زبون؟|وزع لي المبيعات على العملاء",
    "sales_by_branch": "Which of our branches is the strongest?|Compare the branches|قارن بين الفروع|أي محل يبيع أكثر؟",
    "owed_until": "On what date do customers have to pay us?|How long until we get our money?|What payments are coming in soon?|امتى الفلوس هتيجي من العملاء؟|متى نستلم فلوسنا؟",
    "customer_orders": "Which orders belong to a particular customer?|Show me one client's orders|أريد أن أرى طلبات زبون واحد",
    "record_state": "Is my invoice done yet?|What happened to the order?|شو صار بالطلبية؟|فين الفاتورة بتاعتي؟",
    NONE: "Which employee is the laziest?|Is my accountant stealing?|What should I sell next year?|How do I find new customers?|Why are sales down?|Are our prices too high?|How many people work here?|"
          "Who is our biggest competitor?|What is a good margin?|Can you call my supplier?|Book me a flight|Do you like coffee?|Which customer lives in Dubai?|How old is the company?|Is it a holiday tomorrow?|"
          "كيف أزيد المبيعات؟|ليش المبيعات نازلة؟|هل أسعارنا غالية؟|كم موظف عندنا؟|من هو أكبر منافس لنا؟|كيف أجيب زباين جدد؟|هل بكرا إجازة؟|إيه رأيك في القهوة؟|مين مدير الشركة؟|أين يسكن العميل؟",
}

LAST_SET = {
    "sales_month": "What is our income from sales until now?|Were we busy this month?|Did business go well in October?|كم طلعنا من المبيعات؟|الشهر ده كان عامل إزاي؟|هل المبيعات كويسة؟",
    "waiting": "Is something blocked until I look at it?|What is pending on my side?|Show me my open approvals|Do I have paperwork to deal with?|ما الأشياء التي عليّ مراجعتها؟|فيه ورق لازم أمضيه؟|شو ناطر موافقتي؟",
    "receivables": "How much do people owe the company?|Which clients did not pay us at all?|How much money is still outside with clients?|مين مدين إلنا؟|كم الديون اللي لنا برا؟",
    "overdue": "Which customers are dragging their feet on payment?|Who broke their payment promise?|Are there clients who pay after the deadline?|Which clients need a payment reminder?|مين اللي ما دفع في وقته؟|زباين متأخرين في السداد مين هم؟|أي العملاء تخلف عن السداد؟",
    "low_stock": "What will I run short of?|Which shelves are going empty?|What do I have to refill first?|Do we need more of any product?|شو البضاعة اللي رح تخلص؟|إيه الأصناف اللي عايزة تتجاب تاني؟|هل يلزمنا شراء شيء للمخزون؟",
    "stock_on_hand": "How many pieces do we still have?|What is the value of everything in the warehouse?|كم قطعة باقية عندنا؟|المخزن فيه إيه دلوقتي؟",
    "best_customer": "Which customer matters most to our sales?|Who gives us the most business?|Who is our top spender?|مين أكبر واحد بيتعامل معانا؟|أي زبون صرف عندنا أكثر؟",
    "best_item": "Which article do we sell the most?|What do customers love most?|What is our winner product?|شو أكثر منتج مطلوب؟|إيه الحاجة اللي الناس بتشتريها أكتر؟",
    "largest_order": "What is the highest order value we had?|Who placed the biggest order?|كم كانت أكبر طلبية؟",
    "payables": "What are our open bills with vendors?|How much must leave our account for suppliers?|What payments do we have to make?|كم نحتاج ندفع للموردين هالشهر؟|علينا كام للناس؟",
    "purchases_month": "How much did we order from suppliers in money?|What did the goods cost us this month?|كم كلفتنا البضاعة هذا الشهر؟",
    "bank_balance": "Are we liquid?|How much is sitting in our bank?|What is our cash position?|الفلوس اللي في الحساب كام؟|كم معنا كاش؟",
    "vat_month": "What tax did we collect this month?|كم لازم ندفع قيمة مضافة؟",
    "who_approves": "Which manager signs big orders?|مين بيمضي على الطلبات الكبيرة؟",
    "sales_by_customer": "How much did we earn per customer?|نصيب كل عميل من المبيعات كام؟",
    "sales_by_branch": "Which branch makes the most money?|How did every shop perform?|ترتيب الفروع في البيع",
    "owed_until": "When is the customers' money due?|How many days do customers still have to pay?|إمتى الزبائن لازم يدفعوا؟",
    "customer_orders": "What has a certain client bought?|ما الذي طلبه عميل محدد؟",
    "record_state": "Can I see how far an order is?|هل تم إرسال الفاتورة؟",
    NONE: "Should I raise my prices?|Which of my staff sold the most?|Are my customers loyal?|How much rent do we pay?|What will happen if I lose my best customer?|Can you help me write an email?|What did my competitor sell?|"
          "Is the economy getting better?|Which delivery company is best?|Can I trust these numbers?|هل أرفع الأسعار؟|كم إيجار المحل؟|مين أشطر موظف؟|هل الاقتصاد بيتحسن؟|كيف أكتب عقد؟|وش أحسن شركة توصيل؟",
}


def rows(table: dict) -> list:
    return [(text, right) for right, texts in table.items() for text in texts.split("|")]


def measure(table: dict, ask, pick) -> dict:
    """How many of the questions get what: the right one answered, first (or answered), among the three buttons (or answered), and a figure of another one. `ask(text, choose)` asks;
    `pick(right)` is what the AI's stand-in names."""
    out = dict.fromkeys(("answered", "first", "among", "wrong figure", "of"), 0)
    missed = []
    for text, right in rows(table):
        said = ask(text, lambda _words, _ids, says=pick(right): says)
        near = [n["question"] for n in said.get("near") or []]
        figure = said["kind"] in ("answer", "which")
        out["wrong figure"] += figure and said["question"] != right
        if right == NONE:
            continue
        hit = figure and said["question"] == right
        out["of"] += 1
        out["answered"] += hit
        out["first"] += hit or (not figure and near[:1] == [right])
        out["among"] += hit or (not figure and right in near)
        if not hit and (figure or near[:1] != [right]):
            missed.append((text, right, said["kind"], said.get("question") or near))
    return {**out, "missed": missed}
