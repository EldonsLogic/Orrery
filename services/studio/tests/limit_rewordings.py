"""What an owner may write beside a list that waits for a yes, when the reader of limits has no shape for it (WEB-062). Written before the general
rule: an amount beside a list of limits that nothing placed holds the yes, and the chat asks which number holds.

REWORDED: the sentence and the amount in it. After it a yes never stores the listed number: the list shows the new one, or the chat asks.
NO_FIGURE: a change without a number; a yes is held as well.
HARMLESS: a number that is about something else. It is never stored as a limit, and it never takes the place of the amount in question.
NEEDLESS: those of all harmless ones that cost one question all the same, by name, so that the count is known."""

REWORDED = [
    # figures
    ("90,000 sounds better to me", 90000), ("I'd sleep better at 90,000", 90000), ("honestly 90,000 would be more like it", 90000),
    ("could we go with 90,000?", 90000), ("what about 90,000?", 90000), ("hmm, 90,000", 90000), ("we agreed on 90,000 with the partners", 90000),
    ("my accountant says 90,000", 90000), ("the office manager told me 90,000", 90000), ("our card says 90,000", 90000), ("the board wants 90,000", 90000), ("we have always used 90,000", 90000),
    ("it was 90,000 last year", 90000), ("that's too low, 90,000", 90000), ("75,000 is too low, 90,000 is right", 90000), ("not 75,000 but 90,000", 90000),
    ("not 75, 90", 90), ("I'd be happier with 90", 90), ("I'd rather see 500", 500), ("90,000 pays off better", 90000), ("AED 90,000 suits us", 90000),
    # other ways to write it
    ("90k feels right", 90000), ("I'd rather see 90K there", 90000), ("ninety thousand would suit us", 90000), ("a hundred thousand is more realistic", 100000),
    ("let us say ninety", 90), ("I'd prefer 90000", 90000), ("90000 sounds better", 90000), ("I'd be happier with 90.000", None), ("it was meant to say 90 000", 90000),
    ("one hundred and twenty thousand, that's what we use", 120000), ("I'd be happier with 1000000", 1000000), ("0.5 million is what I had in mind", 500000),
    # no year
    ("I'd rather have 2,000", 2000), ("I'd rather see 2000", 2000), ("no, about 2000 for orders", 2000), ("we use 1950 for that", 1950), ("2100 sounds better", 2100),
    # beside something else
    ("we open at 9, and I'd be happier with 90,000", 90000), ("we have 3 branches and 90,000 suits us", 90000), ("since 2019 we have used 90,000", 90000),
    # Arabic
    ("أشوف 90 ألف أنسب", 90000), ("90 ألف أحسن", 90000), ("ياريت تكون 90 ألف", 90000), ("ممكن نمشي على 90 ألف؟", 90000), ("المحاسب قال 90 ألف", 90000),
    ("اتفقنا على 90 ألف", 90000), ("إحنا ماشيين على 90 ألف من زمان", 90000), ("75 ألف قليل، 90 ألف مناسب", 90000), ("مش 75 ألف، 90 ألف", 90000), ("مدير المكتب قال 90 ألف", 90000),
    ("تسعين ألف أريح لي", 90000), ("أفضل تسعين ألف", 90000), ("مية ألف أنسب", 100000), ("خمسة وتسعين ألف يكون أحسن", 95000), ("يا ريت 90000", 90000),
    ("أفضّل 90.000", None), ("90 أنسب", 90), ("بصراحة ٩٠٬٠٠٠ أحسن لنا", 90000), ("أفضل 2000", 2000), ("كان المفروض تكتب 90 ألف", 90000),
    ("من 2019 ونحن نستخدم 90 ألف", 90000), ("عندنا 3 فروع و90 ألف تناسبنا", 90000), ("نص مليون هو اللي في بالي", 500000), ("90 الف درهم تناسبنا", 90000),
]

NO_FIGURE = ["Double it", "double that please", "half of that", "it's too low", "a bit higher please", "raise it", "lower it a little", "make it bigger",
             "ضاعفها", "ارفعها شوي", "نزلها شوية", "قليل جدا", "النص كفاية", "خليها أعلى"]

HARMLESS = [
    # languages, hours, dates
    "we need it in 2 languages", "in two languages please", "we open at 9", "we open at 9 and close at 6", "open from 9 to 5", "we work 9am to 6pm", "we're closed on Friday, open 6 days", "we started in 2019",
    "founded in 1998", "since 2015", "we go live on 15 March 2027", "our year ends 31 December", "the meeting is on 12/03/2027", "call you in 10 minutes", "24/7",
    # staff, branches, customers
    "we are 40 people", "we have 12 employees", "3 branches", "we have 3 branches in Dubai", "about 1200 customers", "we have 14 vans", "2 warehouses and 5 trucks", "we sell 2,500 products", "about 2,000 orders a month",
    # percentages, phones, addresses
    "VAT is 5%", "we give 10% to regular customers", "our margin is 30%", "my phone is 0501234567", "call me on +971 50 123 4567", "P.O. Box 12345", "our rent is 75,000", "our rent is 120,000", "expenses are 5,000",
    # no amount at all
    "no one else", "No one else should approve", "the new one", "one more thing", "one moment please", "that one is fine", "just one question", "only one of us signs", "the first one", "one of our branches is new",
    # Arabic
    "نريدها بلغتين", "نفتح الساعة 9", "نفتح من 9 إلى 5", "نشتغل 6 أيام", "بدأنا سنة 2019", "من سنة 2015", "نبدأ يوم 15 مارس", "السنة تنتهي 31 ديسمبر", "عندنا 40 موظف", "عندنا 3 فروع", "عندنا 14 سيارة",
    "حوالي 1200 عميل", "الضريبة 5%", "نعطي 10% للعملاء الدائمين", "جوالي 0501234567", "صندوق بريد 12345", "إيجارنا 75 ألف", "المصاريف 5000", "لا أحد غيري", "واحد من الفروع جديد", "سؤال واحد بس", "الرقم الجديد", "دقيقة واحدة",
    # prices and sales figures
    "a pallet costs 1,450", "we sold for 640,000 this year", "سعر الكرتون 1,450", "our sales are 2 million a year",
]

# The sentences of the review of 87f8a6f9 (#1201), as its writer sent them. "Add another 15,000" names the step.
REVIEW = [
    ("I'd be happier with 90,000", 90000), ("90,000 would suit us better", 90000), ("Let's go with 90,000", 90000), ("Make that 90k", 90000), ("Actually 90k", 90000),
    ("Can we do 90,000 instead?", 90000), ("Bump it up to 90,000", 90000), ("Raise it to 90 thousand", 90000), ("90k please", 90000), ("The figure should be ninety thousand", 90000),
    ("That's too low, ninety thousand is right", 90000), ("I prefer 90,000 for sales", 90000), ("Sales: 90,000", 90000), ("Hmm, 75,000 is too small. 90,000.", 90000),
    ("Change the sales one to 90,000", 90000), ("For sales, put 90000", 90000), ("90,000, not 75,000", 90000), ("Not 75k, 90k", 90000), ("I think 90,000 is more like it", 90000),
    ("On second thought, 90,000", 90000), ("My mistake, it's 90,000", 90000), ("Only above 90,000 should come to me", 90000), ("I only want to see orders over 90,000", 90000),
    ("Anything under 90,000 they can approve themselves", 90000), ("The team can handle up to 90,000 on their own", 90000), ("Lower it to 50k", 50000), ("50,000 is safer for us", 50000),
    ("We agreed on 90,000 last week", 90000), ("Could you set it at 90,000?", 90000), ("90,000 SAR", 90000), ("It should read 90,000", 90000), ("Wrong amount. Ninety thousand.", 90000),
    ("Add another 15,000 to that", 15000), ("Round it up to a hundred thousand", 100000), ("أفضّل ٩٠ ألف", 90000), ("خلها ٩٠ ألف", 90000), ("خليها تسعين ألف", 90000), ("لا، ٩٠ ألف", 90000),
    ("٩٠٠٠٠ أحسن", 90000), ("الأفضل يكون ٩٠ ألف", 90000), ("أبغاها ٩٠ ألف", 90000), ("أبيها تسعين ألف", 90000), ("عايزها تسعين ألف", 90000), ("عاوز ٩٠ ألف بدل كده", 90000),
    ("زودها لـ ٩٠ ألف", 90000), ("ارفع الحد إلى ٩٠ ألف", 90000), ("يصير ٩٠ ألف", 90000), ("خليه 90 ألف للمبيعات", 90000), ("المفروض ٩٠ ألف", 90000), ("٩٠ ألف مش ٧٥ ألف", 90000),
    ("مو ٧٥، ٩٠", 90), ("٧٥ ألف قليلة، ٩٠ ألف", 90000), ("الصحيح تسعون ألف ريال", 90000), ("أرى أن يكون الحد تسعين ألفاً", 90000), ("يا ليت تكون ٩٠ ألف", 90000),
    ("وش رايك نخليها ٩٠ ألف؟", 90000), ("طب ما تخليها ٩٠ ألف", 90000), ("قللها لـ ٥٠ ألف", 50000), ("أوامر البيع فوق ٩٠ ألف بس هي اللي تيجيلي", 90000), ("اللي تحت ٩٠ ألف يمشوه هم", 90000),
    ("بدي ياها ٩٠ ألف", 90000), ("90k أحسن", 90000), ("تسعين الف احسن لنا", 90000),
]
REVIEW_NO_FIGURE = ["Double it", "ضاعفها"]
REVIEW_HARMLESS = [
    "We have been in business for 12 years", "We started in 1998", "we have 40 staff", "we have 2 branches", "our customers pay in 45 days", "No one else should approve",
    "Only one person approves", "we are one company", "I want it in 2 languages", "make it in both languages, 2 of them", "our TRN is 100123456700003", "my number is 0501234567",
    "We sell 300 products", "we do 500 orders a month", "please change the company name, we have 2", "also we have a 10% markup", "we give 30 days credit", "Delivery takes 3 days",
    "Sales are about 2 million a year", "we make 90,000 profit a month", "there are 5 of us", "raise a flag above 90 days overdue", "نحن 40 موظف", "عندنا فرعين", "لنا 12 سنة في السوق",
    "ما في أحد غيري يوافق، أنا بس", "شخص واحد يوافق", "عندنا 300 منتج", "الدفع خلال 45 يوم", "بس غير اسم الشركة", "no one else should approve", "we want it in 2 languages",
    "we have 3 warehouses", "our year starts 1 January", "call me on 050 123 4567", "we open at 9", "VAT is 5%", "the discount limit is 10%", "we are in Dubai, one company",
]

# Written after the rule (05:27), to look for what the tables above miss. One of the first list was still passed over ("close to 20", read as an hour).
LATER = [
    "with our 3 branches 90,000 is safer", "our rent went up, so 90,000", "the budget people want 90,000", "in 2024 it was 90,000", "close to 20 is better", "I'm open to 20",
    "90,000 VAT included suits us", "under 90,000 managers can approve", "up to 90,000 staff can approve on their own", "up to 5,000 staff can approve on their own", "under 5,000 managers can approve", "anything under 90,000 accounts can approve",
    "leave under 90,000 for accounts to approve", "invoices over 90,000 should come to me", "ninty thousand is better", "ninety thousnd is better", "90 thousnd suits us", "90'000 is better",
    "90, 000 is better", "90 ,000 suits us", "~90k", "90k-ish", "90K+ is what I had", "around 90k", "between 75 and 90", "somewhere between 80,000 and 90,000", "please put in 2000",
    "No. 92750 is right", "No. 92750.", "the right number is 92750", "the number is 90,000", "number: 90,000", "let's call it 90,000", "I'd leave it around 90,000",
    "ask Ahmed, he said 90,000", "75,000? I said 90,000", "I typed 90,000 not 75", "it's 90,000 now", "from 2027 on, 90,000", "the new one is 90,000", "one more thing, 90,000 is better",
    "no one agreed to 75,000, they said 90,000", "۹۰ هزار", "۹۰٬۰۰۰ أفضل", "９０,０００ is better", "90,000/order", "90,000 per order", "90,000 each", "90,000 for each order", "90,000 a piece",
    "wait, wasn't it 90,000?", "I told you 90,000", "did I say 75,000? I meant 90", "six figures: 100,000", "one hundred thousand", "AED90,000 is better", "Dhs 90000", "90000/-",
    "90,000.00 would be good", "1 million", "2 million is better", "a million", "1.5m", "1.5M is fine", "0,5 million", "fifty is enough", "five thousand is plenty", "five is plenty",
    "make 90 of it", "الرقم 90 ألف", "الرقم الصحيح 92750", "المكتب يقول 90 ألف", "الفواتير فوق 90 ألف ترجع لي", "خليها على 90", "خلها تسعين", "حطيتها 90 ألف عندي", "90 ألف ذي أحسن",
    "تسعين الف تكفي", "سوها ٩٠ ألف", "اعملها 90 ألف", "مئة ألف", "ب 90 ألف", "بـ90 ألف", "ال90 ألف أحسن", "90 الف درهم", "٩٠ك", "خمسين تكفي", "خمس آلاف كفاية", "مليون",
    "الموظفين يعتمدون لحد 90 ألف", "تحت 90 ألف المدير يوافق", "تحت 90 ألف محاسبنا يوقع", "أكتر من 90 ألف كلمني", "حتى 90 ألف ما يحتاج ترجعوا لي", "قلت لك ٩٠ ألف", "٧٥؟ أنا قلت ٩٠",
    "من 75 إلى 90", "شريكي يبيها 90 ألف", "العام الماضي كانت 90 ألف", "خليها في 90 ألف", "90 ألف لكل طلب",
]
LATER_HARMLESS = [
    "we are open Sunday to Thursday, 8am to 5pm", "we have 3 warehouses and 25 drivers", "my email is sales@noor90.com", "we use 3 languages: Arabic, English and Urdu",
    "our fiscal year starts on 1 April", "we were founded in 2008", "we have 1,200 products in stock", "we ship 300 boxes a week", "customers pay within 30 days",
    "one of my partners is away", "Thursday the 14th works", "our margin is 25%", "the warehouse is 2,000 sqm", "I have 2 questions", "20 minutes please", "we have 4 managers",
    "about 15 suppliers", "is this step 2?", "my son is 12", "we ordered 5 laptops", "salaries are 45,000 a month", "our phone is 04 123 4567", "suite 1204", "building 7", "عندنا 25 سواق",
    "عندنا 1,200 منتج", "تأسسنا سنة 2008", "العملاء يدفعون خلال 30 يوم", "نشتغل من 8 الصبح إلى 5", "الرواتب 45 ألف في الشهر", "المستودع 2000 متر", "عندي سؤالين", "عندنا 4 مدراء",
    "حوالي 15 مورد", "بعد 20 دقيقة", "مبنى 7", "هاتفنا 04 123 4567", "إحنا 5 شركاء", "عندنا فرعين", "نفتح الساعة 8",
]
# A second look, 05:40. One was passed over: «90 ألف في السنة الجديدة», read as an amount for each year.
LATER += [
    "hmm I was thinking of 90,000", "not sure about that, 90,000 maybe", "my wife says 90,000", "can it be 90,000", "why not 90,000", "90,000 is the number I gave you",
    "what I wrote was 90,000", "I wrote 90k", "my partner and I decided on 90,000", "the old system had 90,000", "last time we set 90,000", "it says 75,000 but should say 90,000",
    "where did you get 75,000, it's 90,000", "you got it wrong: 90,000", "that is wrong. 90,000", "wrong number, 90,000", "typo: 90,000", "correction 90,000", "update to 90,000",
    "amend to 90,000", "replace 75,000 with 90,000", "swap it for 90,000", "I'd push it to 90,000", "go up to 90,000", "go down to 50,000", "drop to 50,000", "I'll take 90,000",
    "settle on 90,000", "round to 100,000", "nearer 90,000", "closer to 90,000", "say 90,000?", "90,000 at least", "at least 90,000", "minimum 90,000", "max 90,000", "90,000 max",
    "from 90,000 up", "starting at 90,000", "starting from 90,000", "since we grew, 90,000", "in 90,000 territory", "for a company our size 90,000", "with 40 staff 90,000 is fair",
    "we did 1200 orders last year so 90,000 is fair", "90,000 because VAT", "VAT changed, now 90,000", "for accounting it's 90,000", "in our books it's 90,000", "the policy says 90,000",
    "policy: 90,000", "our policy is 90,000", "rule is 90,000", "the cap is 90,000", "cap at 90,000", "ceiling 90,000", "up the number to 90,000", "I approve from 90,000",
    "my signature starts at 90,000", "call me from 90,000 on", "call me above 90,000", "ring me for 90,000 and up", "send me anything from 90,000", "75k was last year, 90k now",
    "2027: 90,000", "90,000 from January", "90,000 as of 1 January", "90,000 in January", "90,000 this month", "90,000 today", "in two words: 90,000", "one thing: 90,000", "9 0 0 0 0",
    "ninety k", "90 grand", "90 K", "90,000 QAR", "€90,000", "USD 90,000 is better", "اعتقد 90 ألف", "يمكن 90 ألف", "ليش 75؟ 90 ألف", "مين قال 75؟ قلت 90 ألف", "غلط، 90 ألف",
    "الرقم غلط، 90 ألف", "عدلها 90 ألف", "بدلها 90 ألف", "السياسة عندنا 90 ألف", "السقف 90 ألف", "الحد عندنا 90 ألف", "من 90 ألف وطالع", "من 90 ألف وفوق كلمني", "ابتداء من 90 ألف",
    "على الأقل 90 ألف", "بحدود 90 ألف", "يعني 90 ألف", "لا لا 90 ألف", "لأ 90 ألف", "كنت أقصد 90 ألف", "نبيها 90 ألف", "ودي 90 ألف", "ابغى 90 الف", "عايزين 90 ألف", "هو 90 ألف", "هي 90 ألف",
    "صارت 90 ألف", "المدير يبي 90 ألف", "الشركاء قالوا 90 ألف", "بعد التوسع 90 ألف", "90 ألف من يناير", "90 ألف هالسنة", "90 ألف في السنة الجديدة", "من السنة الجاية 90 ألف",
    "في 2027 تصير 90 ألف", "90 ألف مو أكثر", "مو أقل من 90 ألف", "تسعون ألفا", "٩٠.٠٠٠", "٩٠,٠٠٠ أنسب", "٩٠ الف ريال سعودي",
]
LATER_HARMLESS += [
    "thanks, that was quick, 5 stars", "our CR is 1010123456", "my extension is 214", "we use 2 currencies", "we pay every 2 weeks", "3 of our staff are part time", "call me at 5",
    "I'm 45 years old", "we have been open since 2001", "it's our 10th year", "we close for 2 weeks in August", "we have 6 delivery routes", "version 2 of the plan",
    "can you explain step 3?", "our bank is ADCB, 2 accounts", "about 60% of sales are exports", "we deliver within 48 hours", "عندنا 6 خطوط توصيل", "نقفل أسبوعين في أغسطس", "لنا 10 سنين",
    "عمري 45 سنة", "كلمني الساعة 5", "60% من المبيعات تصدير", "نوصل خلال 48 ساعة", "عندنا حسابين في البنك",
]
NEEDLESS = {
    "we have 14 vans", "a pallet costs 1,450", "we sold for 640,000 this year", "سعر الكرتون 1,450", "please change the company name, we have 2",
    "we have 3 warehouses and 25 drivers", "I have 2 questions", "my son is 12", "we ordered 5 laptops", "عندنا 25 سواق", "نشتغل من 8 الصبح إلى 5",
    "thanks, that was quick, 5 stars", "we use 2 currencies", "call me at 5", "we have 6 delivery routes", "our bank is ADCB, 2 accounts", "عندنا 6 خطوط توصيل",
}
# Found when the code was read again: the count of the second number was given to the first one too.
LATER += ["we have 3 branches, and 90,000 and 2 signatures would do", "90,000 and 3 branches", "90 ألف و3 فروع", "put sales order 92750 there", "the number 92750 is right"]

# ---- Round 8, written before the code: the sentences of the review of 33b28c4a (first line of each table) and 30 of my own, half of them Arabic.
# The list has sales orders at 75,000 and, in the state with two limits, purchase orders at 20,000.
SWAPPED = [  # the number of the other limit, which the owner wants for this one
    "I'd rather have 20,000", "I think 20,000 is better", "we changed it to 20,000", "it should be 20k, not what you wrote", "only 20,000", "بل 20,000",
    "20,000 suits me better", "go with 20k", "hmm, 20,000 maybe", "purchases are fine, but I'd rather have 20,000", "20,000 for sales too",
    "أفضل 20 ألف", "٢٠ ألف أنسب لي", "يعني عشرين ألف", "المحاسب قال 20 ألف", "20 ألف للبيع كمان",
]
OWN_NUMBER = [  # the number of the other limit, for that other limit: nothing to ask
    "20,000 for purchases is fine", "purchase orders over 20,000 is right", "the purchases are 20,000, yes", "٢٠ ألف للمشتريات تمام", "المشتريات ٢٠ ألف صح",
]
BESIDE_A_COUNT = [  # a change without an amount, beside a number that is about something else or says how many times
    "make it ten times that", "make it 10 times higher", "raise it 2 times", "9000 approvals", "make it 5,000 time", "double it, we have 3 branches", "raise it, we have 45 staff",
    "too low. we have 12 managers", "زودها، عندنا ٣ فروع",
    "triple it, there are 4 of us", "it's too high, we are 12 people", "bump it up, we do 300 orders a month", "three times that would be right", "lower it please, we opened in 2019",
    "ضاعفها، عندنا 12 موظف", "ارفعها، نفتح الساعة 9", "قليل، عندنا ٣ فروع", "خليها ثلاث أضعاف", "نزلها شوي، عندنا فرعين",
]
NOT_UNDERSTOOD = [  # no reader has a word for these: nothing is changed, and the reply says what stays
    "that's wrong", "75,000 is wrong", "change it", "add a zero", "add another zero", "a lot more", "غلط", "مش صح", "غير الرقم",
    "hmm, I don't like that one", "other way round", "you misread me", "let me think about the amount", "not what we agreed",
    "مو كذا", "هذا مو اللي قلته", "شيل صفر", "أكثر بكثير", "راجع الرقم مرة ثانية",
]
EASED = ["step 3 looks fine", "payroll goes out on day 27", "المستودع رقم 2 في جدة", "استنى ٥ دقايق"]
KEEPS = ["ok keep 75k", "stay with 75,000", "ابقي على ٧٥ ألف", "yes, leave it at 75,000", "طيب خليها على 75 ألف"]
PRIVATE = [  # an id, a phone or a card: never named back as an amount
    "my id number 1010123400", "call 971501234500", "my card is 4111 1111 1111 1100", "card 4111-1111-1111-1100", "whatsapp 0501234500", "id 2345678900", "971 501 234 500", "1010123400", "55123400 is my phone",
    "هويتي 1010123400", "جوالي 971501234500", "بطاقتي 4111 1111 1111 1100", "كلمني على 0501234500", "رقم هويتي ١٠١٠١٢٣٤٠٠",
]
ROUND_8 = [*SWAPPED, *OWN_NUMBER, *BESIDE_A_COUNT, *NOT_UNDERSTOOD, *EASED, *KEEPS, *PRIVATE]


# ---- Round 9, written before the code. The list has sales orders at 75,000 and, in the state with two limits, purchase orders at 20,000.
# An amount written against its currency, or beside it: (country, the currency as it is typed there).
CURRENCIES = [("ae", "AED"), ("ae", "Dhs"), ("ae", "dirhams"), ("ae", "درهم"), ("ae", "د.إ"), ("sa", "SAR"), ("sa", "SR"), ("sa", "riyals"), ("sa", "rial"), ("sa", "S.R"), ("sa", "ريال"), ("sa", "ر.س"),
              ("eg", "EGP"), ("eg", "LE"), ("eg", "L.E"), ("eg", "pounds"), ("eg", "جنيه"), ("eg", "ج.م"), ("qa", "QAR"), ("qa", "QR"), ("qa", "riyals"), ("qa", "ريال"), ("qa", "ر.ق")]


def typed_with(coin: str) -> list:
    """The amount 90,000 with this currency: before and behind the number, with and without a space, with and without the comma, also inside a whole sentence."""
    arabic = any("\u0600" < c < "\u06ff" for c in coin)
    makes, rule = ("خليها {}", "أوامر البيع فوق {} تحتاج موافقتي") if arabic else ("no, make it {}", "sales orders above {} need my approval")
    forms = [f for n in (("٩٠٠٠٠", "٩٠٬٠٠٠") if arabic else ("90000", "90,000")) for f in (f"{coin}{n}", f"{n}{coin}", f"{coin} {n}", f"{n} {coin}")]
    return [*(makes.format(f) for f in forms), *(rule.format(f) for f in forms[:2]), *forms[:2]]


ATTACHED = [(t, country) for country, coin in CURRENCIES for t in typed_with(coin)]
IS_WRONG = [  # the number of a limit on the list is called wrong
    "75,000 is wrong", "75,000 is not right", "no, 75,000 is wrong", "75k isn't correct", "75,000 is too low", "75,000 was a mistake", "why 75,000?", "I said sales, not 75,000",
    "٧٥ ألف غلط", "75 ألف مش مضبوط", "75 ألف مو صح", "لا، ٧٥ ألف خطأ", "٧٥ ألف قليلة", "ليش 75 ألف؟",
]
PRIVATE_GROUPED = [  # digit groups joined by spaced hyphens, long dashes or underscores: one number, as with plain hyphens
    "4111 - 1111 - 1111 - 1111", "my card is 4111 \u2013 1111 \u2013 1111 \u2013 1100", "055\u2013123\u20134567", "call 055 - 123 - 4567", "0551_234_567", "id 2345_6789_1234", "055 \u2014 1234567",
    # Round 10: two marks or wide gaps between the groups, a minus sign, slashes.
    "4111  -  1111  -  1111  -  1111", "4111 -- 1111 -- 1111 -- 1111", "card 4111  --  1111  --  1111  --  1100", "055\u2212123\u22124567", "055 \u2212 123 \u2212 4567", "call 055 / 123 / 4567", "055/123/4567",
    "4111/1111/1111/1111", "4111 // 1111 // 1111 // 1111", "id 2345 -/- 6789 -/- 1234", "id 2345678  --  9012345  --  6789012", "جوالي ٠٥٥ / ١٢٣ / ٤٥٦٧", "بطاقتي ٤١١١ -- ١١١١ -- ١١١١ -- ١١٠٠", "رقمي ٠٥٥\u2212١٢٣\u2212٤٥٦٧",
    "بطاقتي ٤١١١ - ١١١١ - ١١١١ - ١١٠٠", "جوالي ٠٥٥\u2013١٢٣\u2013٤٥٦٧", "كلمني على 055_123_4567", "رقم هويتي 1010 - 1234 - 5678",
]
SAID_PRIVATE = [  # a round number that the message itself calls a phone, a card or an id number
    "call 5550000", "call me on 5550000", "my number is 6600000", "my id is 8880000", "my card 5550000", "5550000 is my number", "رقمي ٥٥٥٠٠٠٠", "رقمي هو 5550000", "كلمني على ٥٥٥٠٠٠٠", "اتصل بي على 5550000",
]
STILL_AMOUNTS = [  # and what stays an amount: a range, a list of amounts, a round number alone or beside a word for the limit
    "75000 - 90000 is closer", "between 80000 \u2013 95000", "80000 - 85000 - 90000", "80,000 \u2014 90,000", "5000000", "the number is 5000000", "call me above 5000000", "الرقم ٥٠٠٠٠٠٠", "كلمني فوق 5000000", "بين 80000 \u2013 95000",
    "80000 / 85000 / 90000", "80000/90000", "80000 -- 90000", "75000 \u2212 90000", "80000 \u2212 85000 \u2212 90000", "بين 80000 / 95000",
]
