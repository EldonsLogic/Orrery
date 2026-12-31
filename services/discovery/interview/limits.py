"""The approval limits that a message states, read by code (WEB-062). An amount is a limit only when its whole sentence is one of a few plain
shapes: "sales orders above 90,000 need my approval", "the limit for discounts is 15%", «طلبات البيع فوق ٩٠ ألف تحتاج موافقتي», or an amount alone
below a question or a list that is about one limit. Any other sentence with an amount that may belong to a limit gets a question; its words are
not weighed. So a new wording costs one question, and never a wrong limit. Nothing here is stored without the owner's yes."""
from __future__ import annotations

import re
from bisect import bisect_left

from .number_vocabulary import COUNTED, MONTHS, SIGNERS, WHOLE
from .number_words import _MONTH, _NEXT, PERCENT_AFTER, read

MONEY, DISCOUNT = ("q_sales_order_threshold", "q_po_threshold"), "q_discount_threshold"
LIMITS = (*MONEY, DISCOUNT)
_END = re.compile(r"[;!?\u061b\u061f\n]|\.(?=\s|$)")
_COIN = (r"(?:sar|aed|egp|qar|usd|eur|dhs?|[sq]\.?r|l\.?e|[$€£]|riy?als?|dirhams?|pounds?|dollars?|euros?|ريالا?|درهما?|جنيها?|دولارا?|يورو|ر\.س|د\.ا|ج\.م|ر\.ق)")
_COIN_BEFORE, _COIN_AFTER = re.compile(rf"(?<![^\W_]){_COIN}\s?$"), re.compile(rf"\s?{_COIN}(?![^\W\d_])")

# ---- The plain shapes. They are matched on `_skeleton`: one space between words, "#" for an amount with its currency, "%" for a percentage.
_MANY, _PAPER = r"(?:(?:any|all|every|each|the|our|my|new|اي|كل|جميع) )*", r"(?:(?:ال)?(?:طلب|طلبات|امر|اوامر) )"
_BUY = r"شراء?(?![^\W_])"  # also «شرا», as people type it; a longer word («شراكة», «شراب») is another one
_RULES = {"both": rf"sales(?: orders)? and purchase orders|purchase(?: orders)? and sales orders|{_PAPER}?(?:ال)?بيع وال?{_BUY}|{_PAPER}?(?:ال)?{_BUY} وال?بيع",
          DISCOUNT: r"(?:sales )?discounts?(?: on (?:sales )?orders?)?|(?:ال)?(?:خصم|خصومات|تخفيض|تخفيضات)(?: علي (?:ال)?(?:طلبات|مبيعات))?",
          MONEY[1]: rf"purchase orders?|purchases|orders? to suppliers|{_PAPER}?(?:ال)?(?:{_BUY}|مشتريات)",
          MONEY[0]: rf"sales orders?|sales|orders?|{_PAPER}?(?:ال)?(?:بيع|مبيعات)|(?:ال)?(?:طلبات|طلب)"}
_ONE = rf"(?:{'|'.join(_RULES.values())})"
_NAMED = re.compile(r"(?<!\S)و?(?:لل|ل)?(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _RULES.items()) + r")(?!\S)")
_OVER = (r"(?:(?:that are|which are|worth|of|اللي|التي|بقيمه) )?(?:above|over|more than|greater than|bigger than|exceeding|>|فوق|اكثر من|اكبر من|اعلي من|[تي]تجاوز|[تي]زيد (?:عن|علي)) [#%]"
         r"|(?:(?:of|from|من) )?[#%] (?:(?:or|and) (?:more|above|over|up)|او اكثر|واكثر|فاكثر|وفوق)")
_ITEM = rf"{_MANY}{_ONE}(?: ,)? (?:{_OVER})"
_ITEMS = rf"{_ITEM}(?:(?: ,| and| , and) {_ITEM}| (?:, )?و{_ITEM})*"
_NEEDS = (r"(?:(?:needs?|requires?|must have) (?:(?:my|the owners|owner) )?(?:approval|ok|okay|sign off|signature|permission)|needs? me"
          r"|(?:must|has to|have to|should|needs? to) (?:be (?:approved|okayed|signed|checked) (?:by|with) me|(?:go|come|pass) (?:to|through|by) me)"
          r"|(?:(?:لازم|يجب ان) )?(?:تحتاج|يحتاج|محتاجه|محتاج|تتطلب|يتطلب) (?:الي )?(?:موافقتي|اعتمادي|توقيعي|موافقه|اعتماد)"
          r"|(?:لازم|يجب ان) (?:(?:اوافق|اوقع)(?: علي(?:ه|ها))?|(?:اوقع|اعتمد)(?:ه|ها)|(?:تمر|يمر|تعدي|يعدي) (?:علي|عليا)|(?:ترجع|يرجع) لي))")
_SET, _THE, _RAISE = r"(?:(?:please )?(?:set|make|put) |(?:خلي|اجعل|حط) )", r"(?:(?:the|my|our) )?", r"(?:(?:please )?(?:change|raise|increase|lower|reduce|decrease) |(?:غير|ارفع|زود|نزل|خفض) )"
_LIMIT_OF = rf"(?:(?:approval )?(?:limit|threshold) (?:for|on|of) {_MANY}{_ONE}|{_ONE} (?:approval )?(?:limit|threshold)|(?:ال)?حد (?:(?:ال)?(?:موافقه|اعتماد) )?(?:علي |ل)?{_ONE})"
_HELLO, _POLITE = r"(?:(?:please|also|ok|okay|yes|sorry|(?:no|لا) ,|نعم|طيب|عفوا|من فضلك) (?:, )?)*", r"(?:(?: ,)? (?:please|thanks|instead|من فضلك|لو سمحت|شكرا))*"
_THANKS = r"(?:(?: ,)? (?:please|thanks|thank you|too|first|myself|(?:(?:as|since|because|and) )?(?:im|i am) the owner|[وف]?انا المالك|لان(?:ي|ني)(?: انا)? المالك|من فضلك|لو سمحت|شكرا|بنفسي|اولا))*"
_PLAIN = re.compile(_HELLO + "(?:" + "|".join((
    rf"{_ITEMS} {_NEEDS}", rf"i (?:(?:want to|must|have to|need to|should) )?(?:approve|sign) {_ITEMS}", rf"(?:ask|check with) me (?:before|about) {_ITEMS}",
    rf"(?:انا )?(?:اوافق|اوقع) علي {_ITEMS}", rf"{_SET}?{_THE}{_LIMIT_OF} (?:(?:is|:|should be|to|at|هو|يكون) )?[#%]", rf"{_RAISE}{_THE}{_LIMIT_OF} (?:to|الي) [#%]",
    rf"(?:ال)?حد (?:هو )?[#%] ل?ل?{_ONE}", rf"{_THE}(?:(?:approval )?limits|حدود (?:ال)?موافقه) : {_ONE} (?:: )?[#%](?:(?: ,| and| , and) {_ONE} (?:: )?[#%]| (?:, )?و{_ONE} (?:: )?[#%])*",
)) + ")" + _THANKS)
_MAKE = (r"(?:(?:(?:please )?(?:(?:make|set|put) (?:it|that)(?: to| at)?|(?:change|raise|increase|lower|reduce|decrease|bring) (?:it|that) to|(?:keep|leave|stay|stick)(?: it)?(?: at| with)?)|its|it is|it should be|should be|that is|i (?:mean|meant|said)"
         r"|(?:the )?(?:correct|right) (?:one|amount|limit|number) is|(?:(?:the|my) )?(?:approval )?limit (?:is|:|should be)|(?:خليها|خلها|ابقي)(?: علي)?|خليه|اجعلها|اجعله|حطها"
         r"|(?:ارفع|نزل|خفض|زود|غير)(?:ها|ه) (?:الي|ل)|(?:ال)?صحيح|اقصد|قصدي|(?:ال)?حد(?: (?:ال)?موافقه)?(?: هو)?)(?: ,)? )")
_SAYS = rf"(?:{_MAKE}|(?:i think|i(?:d| would) say|lets say|maybe|about|around|لنقل|نقول|حوالي|تقريبا|اظن|ممكن)(?: ,)? )"
# How a correction opens. "About" is no part of it: "no, about 2500 for orders" may be a count.
_LEAD = rf"(?:sorry|actually|wait|oops|(?:ok|okay|yes|نعم|طيب|تمام)(?: ,|(?= (?:(?:the )?#|keep|leave|stay|stick|خل|ابق)))|ok but|yes but|(?:nope|no|لا)(?: ,|(?= {_SAYS}))|عفوا|اسف|معذره|نعم لكن|طيب لكن|نعم بس)(?: ,)? "
# A correction that names a limit of the list: "no, make it 90,000 for sales orders", "make sales orders 90,000", «لا، ٩٠ ألف لأوامر البيع».
_CORRECTS = re.compile(rf"(?P<cue>(?:{_LEAD}|{_MAKE})*)(?:(?:above |over |فوق )?[#%] (?:(?:for|on) {_MANY}|لل?(?:كل )?){_ONE}"
                       rf"|(?P<set>{_SET})?{_MANY}{_ONE} (?(set)(?:to |at )?|should be )[#%]){_POLITE}")
# The answer to our question about several limits: "90,000 for sales orders and 30,000 for purchase orders".
_EACH = rf"(?:(?:above |over |فوق )?[#%] (?:(?:for|on) {_MANY}|لل?(?:كل )?){_ONE}|{_SET}?{_MANY}{_ONE} (?:to |at |should be |: )?[#%])"
_PICKS = re.compile(rf"(?:{_LEAD}|{_MAKE})*{_EACH}(?:(?: ,)?(?: and)? (?:و ?)?{_EACH})*{_POLITE}")
# An amount alone, for the one limit that the question or the list is about: "no, make it 90,000", "let's say 90,000", «الصحيح ٩٠ ألف». The name of
# a limit beside it ("about 2000 orders") says nothing about approval: it counts only in "orders above 90,000", and only at the question about that limit (`of`, `over`).
_ABOUT_IT = re.compile(
    rf"(?:{_LEAD})*{_SAYS}*(?:(?:anything|اي شيء|كل شيء|(?P<of>{_MANY}{_ONE})) )?"
    rf"(?P<over>(?:above|over|more than|up to|no more than|فوق|اكثر من|حتي) )?(?:the )?[#%](?: or more| or above| او اكثر| وفوق)?"
    r"(?:(?: ,)? (?:please|thanks|is (?:fine|ok|okay|good|right|correct|enough)|should be (?:fine|ok|okay|enough)|works|من فضلك|لو سمحت|شكرا|مناسب|كويس|زين|تمام|يكفي))*")

# ---- What makes a sentence worth a question, and which limits its amount may belong to.
_LIMIT = re.compile(r"\blimits?\b|threshold|(?<![^\W_])(?:ال)?(?:حد|حدود)(?![^\W_])")
_RULE = re.compile(rf"{_LIMIT.pattern}|approv|sign(?:s|ed)?[ \-]?off|authori[sz]|permission|\bmy (?:ok|okay|signature|nod|consent)\b|\b(?:come|go|run|pass)(?:es)? (?:to|through|by|past) me\b"
                   r"|\bok(?:ay)?(?:ed|'d|s)?\b(?= (?:by|from|with) me\b)|\b(?:signed|cleared|checked|confirmed) (?:by|with) me\b|\bi (?:must |have to |want to |need to )?sign\b|\b(?:ask|asks|needs?) me\b"
                   r"|موافق|[اي]وافق|عتماد|[اتين]عتمد|توقيعي|[اي]وقع(?![^\W_]{3})|اذني|[تي]رجع لي|(?<![^\W_])[تي](?:مر|عدي|عدوا|يجي) (?:علي|عليا|عندي|لي)(?![^\W_])")
_FOR = re.compile(r"(?P<q_discount_threshold>\bdiscounts?\b(?: on (?:\w+ ){0,2}orders?\b)?|(?:خصم|خصوم|تخفيض)[^\W_]*(?: علي (?:ال)?طلبات)?)"
                  r"|(?P<q_po_threshold>\bpurchas\w*(?: orders?)?|\bl?pos?\b(?!\W{0,2}box)|\bbuy(?:ing)?\b|procurement|\borders? (?:to|from|with) (?:our |my |the )?(?:suppliers?|vendors?)\b"
                  rf"|(?:(?:ال)?طلبات |طلب |امر |(?:ال)?اوامر )?(?:ال)?(?:شراء|مشتريات|(?<![^\W_])[وف]?(?:ب?ال|لل?)?{_BUY}))"
                  r"|(?P<other>\b(?:expens|salar|wage|credit|pay|petty|advance|loan|leave|refund|return|(?<!sales )invoice|bill|budget|revenue|turnover|stock|transfer|vat|trn|tax|phone|mobile|iban|account|card"
                  r"|capital|address|building|villa|office|warehouse|street|road|floor|flat|box|postcode|postal|zip|licen[cs]e|rent|profit|income|whatsapp|fax|website|extension|gate|room|suite|tower)\w*|\b(?:unit|shop|store|plot|block|call|tel|ext) (?=no\b|number|\d)|\b(?:call|ring|reach|contact) (?:me|us)\b"
                  r"|مصاريف|مصروف|نفقات|راتب|رواتب|سلف|دفع|فاتور|فواتير(?! (?:ال)?(?:بيع|مبيعات))|مرتجع|عهد[هة]|ميزاني|تحويل|مخزون|رقم|ضريب|هاتف|جوال|سجل"
                  r"|راسمال|راس ?مال|راس المال|عنوان|مبني|بناي[هة]|فيلا|مكتب|مستودع|شارع|طريق|طابق|شق[هة]|صندوق|بريد|رخص[هة]|ايجار|ارباح|دخل(?:نا|ي)|واتساب|فاكس|اتصل|كلم)"
                  r"|(?P<q_sales_order_threshold>\bsales?\b(?: orders?)?|\borders?\b|بيع|مبيعات|طلب|(?<![^\W_])(?:ال)?(?:امر|اوامر)(?![^\W_]))")
_ABOVE = re.compile(rf"(?:[>\u2265]=?|\b(?:above|over|exceed\w*|(?:more|greater|higher|bigger|less) than|beyond|between|at least|at most|up to|under|below)|فوق|(?:اكثر|اكبر|اعلي|اقل) من|تجاوز|[تي]زيد (?:عن|علي)|بين|حتي|تحت)[\s:]{{0,3}}(?:{_COIN}\s?)?$")
_MORE = re.compile(rf"\s?(?:{_COIN}\w*)?\s?(?:\+|(?:and|or) (?:above|more|over|up|higher)|(?:او |و|ف)(?:ما )?(?:اكثر|فوق|اعلي|اكبر)(?! من)(?![^\W_]))")
_CODE = re.compile(r"(?:\b(?:(?:l?po|order|file|ref|reference|invoice)(?: no\.?| number)?|id)|#|(?:طلب|امر|ملف|فاتور[هة])(?: رقم)?)\s?$")  # "order 12345", but not "No. 95500" and "the number 95500"
# Seven digits or more in one run: an id, a phone or a card, unless it is a round amount, one with decimals, or two amounts ("75000 90000").
_LONG = re.compile(r"(?<![\d,])(?!(?:(?=(?:\W?\d){7,9}(?!\W?\d))(?:\W?[1-9]){1,3}[\W0]*|\d{4,6}\.\d\d?|\d(?:[ .]\d{3}){2}|\d{2,4}00\W+\d{2,4}00)(?!\W?\d))\d(?:[ \-./()]{0,2}\d){6,}(?!,?\d)")
# Digit groups joined by one to three hyphens, dashes, minus signs, underscores or slashes, with or without spaces: three of them, or two with a zero in front. But not the amounts
# "80000 - 85000 - 90000", the days "30/60/90/120", dates or years.
_GROUPS = re.compile(r"(?<![\d,])(?=(?:[ _/\-\u2010-\u2015\u2212]*\d){7})(?!(?:\d*[05]0|[1-9]\d?5|[1-9]?[1-46-9]0)(?:~(?:\d*[05]0|[1-9]\d?5|[1-9]?[1-46-9]0))+(?!\d|~\d))(?!(?:\d\d?~){0,2}(?:19|20)\d\d(?:~(?:\d\d?|(?:19|20)\d\d))*(?!\d|~\d))(?:0\d+(?=~)|\d\d+(?=~\d+~\d\d))(?:~\d\d+)+(?!,?\d)"
                     .replace("~", r" {0,2}[\-_/\u2010-\u2015\u2212](?: ?[\-_/\u2010-\u2015\u2212]){0,2} {0,2}"))
# A round number of seven digits or more is a phone, a card or an id when the words right beside it say so: "call 5550000", «رقمي ٥٥٥٠٠٠٠», "5550000 is my number".
_ID, _ID_AFTER = re.compile(r"(?:\b(?:(?:call|ring|reach|contact)(?: (?:me|us))?(?: (?:on|at))?|(?:card|id|my number)(?: (?:number|no))?(?: is)?)|(?<![^\W_])(?:(?:اتصل|كلم)[^\W_]{0,2}(?: بي| بنا)?(?: علي)?|(?:رقم|بطاقت|هويت)(?:ي|نا)(?: هو)?))[\s:#]{1,3}$"), re.compile(r"\s?(?:(?:is|هو|هذا) )?(?:my (?:number|id|card)|(?:رقم|بطاقت|هويت)(?:ي|نا))(?![^\W_])")
_MINUS = re.compile(r"(?:(?<![^\W_])(?:minus|ناقص|سالب)\s|(?<![\w ])[\-\u2212]|^[\-\u2212]|(?<= )[\-\u2212])$")  # "-5", but not "above 5000-6000"
_COUNT = re.compile(r"\s?(?:more )?(?:(?:units?|items?|pieces?|pcs|cartons?|box(?:es)?|days?|weeks?|months?|hours?|minutes?|years?|people|(?:sales |purchase )?orders|branch(?:es)?|customers|clients|employees|staff|kgs?|tons?|products?|shops?|stores?"
                    r"|sqm|sqft|m2|met(?:er|re)s?|managers?|suppliers|invoices|trucks?|cars?|languages?|of (?:us|them|our))(?![a-z])|(?:"
                    r"قطع|وحد[هة]|وحدات|صنف|اصناف|كرتون|يوم|ايام|شهر|اشهر|ساع|سن[هة]|سنوات|موظف|طلب(?!(?:ات)? ال)|امر(?![^\W_]| ال)|اوامر(?! ال)|فرع|فروع|عميل|عملاء|كيلو|طن|منتج|محل|متجر|متاجر|متر|مدير|مورد|سيار|شاحن|دق(?:يق|ا[يئ]ق)|لغ[هة]|لغات))")
_FEW = COUNTED | SIGNERS | set("staff employees people موظف موظفين الموظفين".split())
_WHICH = re.compile(r"(?<![^\W_])(?:step|day|page|version|رقم|خطو[هة]|يوم|صفح[هة])\s$")  # "step 3", "on day 27", «المستودع رقم 2»
_DATE = re.compile(r"(?<![\d.,])(?:\d{1,4}([/.\-])\d{1,2}\1\d{1,4}|(?:[0-2]?\d|3[01])[/:][0-5]?\d)(?![\d,])")
_IN = re.compile(rf"(?:\b(?:(?<!put )in|since|from|year)|(?<![^\W_])(?:في|من|منذ|سن[هة]|عام|{'|'.join(MONTHS)})),?\s$")  # "since 2019", "15 March 2027"
_CLOCK, _NTH = re.compile(r"\s?(?:[ap]\.?m\b|o'?clock|صباحا|مساء)"), re.compile(r"(?:st|nd|rd|th)\b")
_HOURS = re.compile(r"(?:\b(?:open|clos)\w*\b(?! to\b)|\b[ap]m\b|clock|(?<![^\W_])(?:نفتح|نقفل|نغلق|نسكر|(?:ال)?ساع[هة]|(?:ال)?دوام))[^,\u060c]*$")
# What stands between a noun of another kind (`_FOR`, "other") and its number. Some of those nouns are verbs too, or say nothing alone: "leave 90,000", «الرقم 90 ألف».
_IS = re.compile(rf"[^\W\d_]{{0,3}}(?:[\s:=.]|\b(?:is|are|was|of|no|number|about|around|over|above|more than)\b|(?<![^\W_])(?:هو|هي|رقم|حوالي|فوق|اكثر من)(?![^\W_])|{_COIN})*")
_OF = re.compile(rf"\s?{_COIN}?\s?(?:(?:for|on|in|of) (?:(?:the|our|my) )?|لل?|(?:من|في|علي) (?:ال)?|(?=profit|income|revenue|turnover|ارباح|دخل))")
_LOOSELY = re.compile(r"account|office|card|invoice|leave|call|ring|reach|contact|advance|return|transfer|pay(?!ment|roll)|رقم|دفع|تحويل|اتصل|كلم|مكتب|فاتور|فواتير")
# The words beside a number that call it wrong: "75,000 is too low", "I never said 75,000", «٧٥ ألف غلط».
_WRONG = re.compile(rf"\s?(?:{_COIN}\s)?(?:(?:is|was|looks?|seems?|sounds?|هو|هذا) )?(?:(?:just|still|also|much|way|far) )?(?:wrong|incorrect|an? (?:mistake|error)|too (?:low|high|small|big|little|much)|(?:(?<=is )|(?<=was ))not\b|(?:is|was)n['\u2019]?t\b"
                    r"|غلط|خطا|(?:مو|مش|مب|ليس|غير) (?:صح|مضبوط|اللي|مناسب)|(?:قليل|كثير|كتير|عالي|واطي)[هة]?(?![^\W_]))")
_NOT = re.compile(r"(?:(?<!why )\bnot|\bwhy|\bnever (?:said|wrote)|(?<![^\W_])(?:وليس|مش|مو|ليش|ليه))\s$")
_PERIOD = re.compile(rf"\s?(?:{_COIN}\w*)?\s?(?:(?:a|an|per|each|every) (?:day|week|month|quarter|year)|daily|weekly|monthly|yearly|annually"
                     r"|(?:في|ب|كل) ?(?:ال)?(?:يوم|اسبوع|شهر|سن[هة]|عام)|يوميا|اسبوعيا|شهريا|سنويا)(?![^\W_]| ال)")  # but «في السنة الجديدة» is a time
# "our sales are 90,000", "we sold for ...": what the company has or sells, unless the sentence has a word for approval
_OURS = re.compile(r"\b(?:our|we|us|they|you|(?<!rather )(?<!to )have|has|had|was|were)\b|(?<![^\W_])(?:نحن|احنا|عندنا|عندي|لدينا|لدي|معنا|كان|كانت)(?![^\W_])|(?:بيع|مبيعات|مشتريات|طلبات)نا")
# "we sold for 90,000", "sales were ... last quarter", "it costs ...", "we give 10%": what something sells for, costs or brings in
_FIGURE = re.compile(r"\b(?:sales|purchases) (?:are|were|was|reached|hit|grew|rose)\b|\bs(?:ell|old)s?\b[^,]* (?:for|at)\b|\b(?:costs?|prices?|paid|bought)\b|\bwe (?:also )?(?:give|offer)\b|\blast (?:year|quarter|month)\b"
                     r"|(?<![^\W_])(?:سعر|ثمن|كلفت|تكلف|بعنا|اشترينا|وصلت|بلغت|زادت|(?:ال)?ماضي|ب?[نت](?:عطي|منح|قدم)(?![^\W_]))")
_UP, _DOWN = r"\b(?:raise|increase|bump|lift|add|higher|more)\b|(?<![^\W_])(?:زود|زيد|ارفع|رفع)[^\W_]{0,2}(?![^\W_])", r"\b(?:lower|reduce|decrease|cut|drop|knock|take|less)\b|(?<![^\W_])(?:نزل|خفض|قلل|نقص|انقص)[^\W_]{0,2}(?![^\W_])"
_STEP, _LOWERS = re.compile(f"{_UP}|{_DOWN}"), re.compile(rf"{_DOWN}|اقل")
_MORE_BY = r"(?:more|extra|higher|less|lower|اكثر|اعلي|زياد[هة]|اقل)(?![^\W_])"  # "5000 higher", «أعلى بـ ٥٠٠٠», but not "5000 or more"
_BEFORE, _AFTER = re.compile(rf"{_STEP.pattern}|(?<![^\W_]){_MORE_BY}"), re.compile(rf"\s?(?:{_COIN}\w*)?\s?{_MORE_BY}(?! (?:than|or|and|من)(?![^\W_]))")
# The next sentence takes back the one before: it opens with a no or points back ("No they don't", "Forget that", «هذا كان زمان»).
_BACK = re.compile(r"\W*(?:(?:no|not|nope|never|don't|dont|actually|wait|sorry|oops|but|that|this|it|they|those|these)\b(?!'?s (?:all|it)\b)"
                   r"|[وف]?(?:لا|ما|مو|مش|مب|ليس|لم|لن|هذا|هذه|هذي|ذلك|هي|هو|كان|بس|لكن|خلاص|عفوا|اسف)(?![^\W_]))|.*(?<!s )\b(?:that|this|it|them|those)\W*$")
# But this one says nothing about the limit: "It's a family business.", "This is important.", "No VAT for us.", «ما عندنا ضريبة».
_ASIDE = re.compile(r"\W*(?:(?:it|this|that)(?:'?s| is) (?:(?:very |really |so )?important(?: (?:to|for) (?:me|us))?|(?:a|an|our) (?:\w+ )?(?:business|company|firm|shop))|no (?:vat|tax(?:es)?)(?: (?:for|on) us| here)?"
                    r"|(?:هذا|هذي|هي|هو) (?:مهم[هة]?(?: جدا)?|شرك[هة](?: \w+)?)|(?:ما|لا) (?:عندنا|يوجد|في) (?:ضريب[هة]|vat))\W*")
_TO, _BY = re.compile(r"\b(?:to|at|than|or|and)\b|(?<![^\W_])(?:الي|حتي|علي|من)(?![^\W_])"), re.compile(rf"(?:\bby|بمقدار)\s(?:{_COIN}\s?)?$")
_CHANGES = re.compile(rf"\W*(?:no|not|sorry|actually|wait|oops|لا|عفوا|اسف|معذر[هة]|قصدي|اقصد)(?![^\W_])|.*(?:{_STEP.pattern}|\b(?:make|set|put|change)\b|\bnot \d|instead|correct|(?<![^\W_])(?:خلي|خله|اجعل|بدل|غير|عدل|(?:وليس|مش|مو)(?![^\W_]))|صحيح)|\W*(?:اعلي|اكثر|اقل) ب\W*\d")
_PARTS, _PAIR = re.compile(r"(?<!\d)[,\u060c]|[,\u060c](?!\d)| and | و"), re.compile(r"\s*(?:and|or|&|/|,|او)?\s*(?:و\s*)?(?:ال)?")  # not the comma of 90,000
_LINK = re.compile(rf"(?:[\s\-/\u2010-\u2015]|{_COIN}|\b(?:and|or|to)\b|(?<![^\W_])(?:و|او|الي)(?![^\W\d_]))*")


def said(words: str) -> str:
    """The amount that these words of the owner state, as our replies write it; one that has no clear value stays as it was typed."""
    value = next((p.value for p in read(words)[1]), None)
    return words if value is None else f"{int(value) if value == int(value) else value:,}{'%' if PERCENT_AFTER.search(words.lower()) else ''}"


def _skeleton(copy: str, start: int, end: int, found: list) -> str:
    out, at = [], start
    for p in found:
        share = PERCENT_AFTER.match(copy, p.to)
        out += [_COIN_BEFORE.sub("", copy[at:p.at]), " % " if share else " # "]
        at = share.end() if share else m.end() if (m := _COIN_AFTER.match(copy, p.to)) else p.to
    text = re.sub(r"['\u2019]", "", "".join([*out, copy[at:end]])).replace("ة", "ه")
    return re.sub(r"\s+", " ", re.sub(r"([,:>])", r" \1 ", re.sub(r"[\"\-\u2010-\u2015«»“”()*•]", " ", text.replace("\u060c", ",")))).strip(" ,.:")


def _counts(copy: str, p, coin: bool, order: bool = False) -> bool:
    """The number `p` says how many, or how much in a day or a year: "2000 orders", "90,000 a month", or which one: "31 December", "step 3". But "sales orders above 90,000 a day" (`order`)."""
    if (period := _PERIOD.match(copy, p.to) and not order) or coin:
        return bool(period)
    if (m := _NEXT.match(copy, p.to)) and m[1] in _FEW:  # few have thousands of these: "9000 approvals", "up to 5,000 staff can approve"
        return (p.value or 10000) < (1000 if m[1] in SIGNERS or _ABOVE.search(copy, max(0, p.at - 40), p.at) else 10000)
    return bool(_COUNT.match(copy, p.to) or (p.value or 32) <= 31 and (_MONTH.match(copy, p.to) or _WHICH.search(copy, max(0, p.at - 9), p.at)))


def _within(run, copy: str, p, reach: int = 24) -> bool:
    return any(m.start() < p.to and m.end() > p.at for m in run.finditer(copy, max(0, p.at - reach), p.to + reach))


def is_private(copy: str, p) -> bool:
    """`p` is a part of a phone, a card or an id number, by its groups or by the words beside it."""
    return bool(_within(_GROUPS, copy, p, 40) or copy[p.at:p.to].isdigit() and p.to - p.at > 6 and (_ID.search(copy, max(0, p.at - 40), p.at) or _ID_AFTER.match(copy, p.to)))


def _elsewhere(copy: str, start: int, p, coin: bool) -> bool:
    """The number `p` is plainly about something else: a date, an hour, a year, a code, "one" of something, or what the word beside it names ("our rent is ...")."""
    before, bare = copy[max(start, p.at - 40):p.at], p.typed and copy[p.at:p.to].isdigit()
    return bool(_within(_DATE, copy, p) or p.value == 1 and not PERCENT_AFTER.match(copy, p.to) or copy[p.at:p.to] in WHOLE
                or not coin and (p.typed and (before[-1:].isascii() and before[-1:].isalpha() or _NTH.match(copy, p.to)) or (p.value or 25) <= 24 and (_CLOCK.match(copy, p.to) or _HOURS.search(before[-25:]))
                                 or bare and 1900 <= (p.value or 0) <= 2100 and _IN.search(before) or _within(_LONG, copy, p) or is_private(copy, p))
                or any(m.lastgroup == "other" and not _LOOSELY.match(m[0]) for m in _beside(copy, start, p)))


def _beside(copy: str, start: int, p) -> list:
    """The nouns right beside the number `p` that say what it is: "our rent is 90,000", "20,000 for purchases"."""
    near, behind = [*_FOR.finditer(copy, max(start, p.at - 40), p.at)][-1:], _FOR.search(copy, p.to, p.to + 40)
    return [*(m for m in near if _IS.fullmatch(copy, m.end(), p.at)), *([behind] if behind and (m := _OF.match(copy, p.to, behind.end())) and m.end() == behind.start() else [])]


def _refused(copy: str, p, rows: dict) -> list:
    """The limits on the list (`rows`) that have the number `p`, when the words beside it call it wrong. It is about them, not about another one."""
    return [q for q, v in rows.items() if v == p.value] if (_WRONG.match(copy, p.to) or _NOT.search(copy, max(0, p.at - 14), p.at)) else []


def left_over(text: str, placed: set, now: dict, listed=None) -> dict:
    """{question: the owner's words} for each amount of `text` that nothing placed, beside a list with the limits `now` ({question: limit}): it may be the number that the owner
    wants, so their next yes says nothing about the listed one. It needs no word for a limit or a correction. `placed`: the amounts, and the words of the owner, that the list
    or a question has. `listed`: all limits of the list; the number of one of them is known for that one alone: "I'd rather have 20,000" may be about the other."""
    copy, phrases = read(text)
    listed, out, at, starts = listed or now, {}, 0, [p.at for p in phrases]
    for end in [*(m.start() for m in _END.finditer(copy)), len(copy)]:
        found, start, at = phrases[bisect_left(starts, at):bisect_left(starts, end)], at, end + 1
        beside = {p.at: {m.lastgroup for m in _beside(copy, start, p)} for p in found}
        without = {m.lastgroup for m in _FOR.finditer(copy, start, end) if found}.difference(*beside.values())  # "20,000 for purchases is fine" says nothing about sales, but "20,000 for purchases, sales too" does
        for p, share, coin, _ in _numbers(copy, start, found, (), True, False):
            words = text[p.start:m.end() if (m := PERCENT_AFTER.match(text.lower(), p.end)) else p.end]
            wrong = [q for q in _refused(copy, p, listed) if q in beside[p.at] or not beside[p.at] & set(LIMITS)]
            for q in now if words not in placed and (p.value is None or p.value not in placed) else ():
                if q in wrong or not wrong and (q == DISCOUNT and (share or p.value is None or p.value <= 100 and not coin) or q != DISCOUNT and not share) and (q in without or all(p.value != listed.get(x, "") for x in beside[p.at])) \
                        and (p.value is None or now[q] not in (p.value, p.value * 1000 if len(now) == 1 else p.value)):
                    out.setdefault(q, []).append(words)
    return out


def _numbers(copy: str, start: int, found: list, names, loose: bool, sure_of: bool = True) -> list:
    """The numbers of a sentence that can be an amount of money or a percentage: no count, phone, year or code. `loose`: a small one can be one too.
    Without `sure_of` also "2000", which may be a year, and "order 12345", which may be a code."""
    out, counted = {}, False
    for i in reversed(range(len(found))):
        p, before = found[i], copy[max(start, found[i].at - 40):found[i].at]
        above, coin = bool(_ABOVE.search(before) or _MORE.match(copy, p.to)), bool(_COIN_BEFORE.search(before) or _COIN_AFTER.match(copy, p.to))
        linked = i + 1 < len(found) and _LINK.fullmatch(copy, p.to, found[i + 1].at)  # "between 200 and 300 orders" counts both, "90,000 and 3 branches" only the second
        counted = _counts(copy, p, coin, above and any(m.end() <= p.at and re.search("order|طلب|امر", m[0]) for m in names)) or linked and counted and p.value is not None and p.value < (found[i + 1].value or 0)
        other = sure_of and (_MINUS.search(before) or p.typed and copy[p.at:p.to].isdigit() and not above and not coin and (1900 <= (p.value or 0) <= 2100 or _CODE.search(before)))
        if not (counted or other or not (above and sure_of) and _elsewhere(copy, start, p, coin)):
            out[i] = (p, share := bool(PERCENT_AFTER.match(copy, p.to)), coin, above), above or coin or share or loose or p.value is None or p.value >= 1000, linked
    sure = {i for i in out if out[i][1]}  # "between 500 and 900": the one beside it says what a small number is
    return [out[i][0] for i in sorted(out) if i in sure or out[i][2] and i + 1 in sure or i - 1 in sure and out[i - 1][2]]


def _fits(q: str, value, share: bool, coin: bool) -> bool:
    return value is not None and value > 0 and (value <= 100 and not coin if q == DISCOUNT else not share)


def limits_in(text: str, held: dict, asked=None, waiting: tuple = (), doubted: tuple = ()) -> tuple:
    """({question: (limit, the owner's words)}, {question: {the owner's words: the limit it would be, or None}}) of `text`: what a plain sentence states, and
    what has to be asked about. `held`: the limits the owner gave before; `asked`: the question on the screen; `waiting`: the questions of the list
    that waits for a yes; `doubted`: those of its limits that our question is about, because the owner has written another amount: they pick one."""
    copy, phrases = read(text)
    sure, unsure, at, carried, stated = {}, {}, 0, [], ()
    listed, starts = [q for q in LIMITS if q in waiting], [p.at for p in phrases]
    here = doubted[0] if len(doubted) == 1 else asked if asked in LIMITS and not waiting else None

    def unsettle(*qids) -> None:
        for q in [x for x in qids if x in sure]:
            value, words = sure.pop(q)
            unsure.setdefault(q, {})[words] = value

    def doubt(q: str, p, value) -> None:
        unsettle(q)
        unsure.setdefault(q, {})[text[p.start:m.end() if (m := PERCENT_AFTER.match(text.lower(), p.end)) else p.end]] = value

    def ours(value, share: bool, coin: bool) -> list:
        """The limits that an amount without a name may be about: those of this message, of the list, or else the ones given before."""
        pool = (DISCOUNT,) if share else MONEY if coin or (value or 0) > 100 else LIMITS
        return next((found for rows in ((*sure, *unsure), listed, () if waiting and listed else held) if (found := [q for q in LIMITS if q in rows and q in pool])), [])

    for end in [*(m.start() for m in _END.finditer(copy)), len(copy)]:
        found, start, at = phrases[bisect_left(starts, at):bisect_left(starts, end)], at, end + 1
        part = copy[start:end]
        if part.strip(" -*."):
            unsettle(*(stated if _BACK.match(part) and not _ASIDE.fullmatch(part) else ()))
            stated = ()
        names, rule, before, carried = list(_FOR.finditer(copy, start, end)), _RULE.search(part), carried, []
        if not found:
            carried = [m.lastgroup for m in names if m.lastgroup in LIMITS][:1] if rule else before if not part.strip(" -*") else []
            continue
        typed = [(p, bool(PERCENT_AFTER.match(copy, p.to)), bool(_COIN_BEFORE.search(copy[max(start, p.at - 9):p.at]) or _COIN_AFTER.match(copy, p.to))) for p in found]
        plain, alone, line = "", None, None
        if copy[end:end + 1] not in ("?", "\u061f") and not any(
                _counts(copy, p, coin) or _MINUS.search(copy[start:p.at]) or copy[p.to:p.to + 1] == "-" or p.to - p.at != 7 and _within(_LONG, copy, p) for p, _, coin in typed):
            plain = _skeleton(copy, start, end, found)
            alone = _ABOUT_IT.fullmatch(plain) if len(found) == 1 and not ("%" in plain and here in MONEY) else None
            line = _CORRECTS.fullmatch(plain) if waiting and len(found) == 1 else None
        to = [m.lastgroup for m in _NAMED.finditer(plain)]
        alone = alone if not (alone and alone["of"]) or to == [here] and alone["over"] else None  # "orders above 90,000", when that is the question; "sales 90,000" may be a figure
        corrects = bool(_CHANGES.match(part)) or any(_AFTER.match(copy, p.to) for p in found)
        given = []  # (question, its number, a percentage, with a currency) of a plain sentence
        if len(to) == len(typed) and _PLAIN.fullmatch(plain):
            given = [(q, *x) for k, x in zip(to, typed) for q in (MONEY if k == "both" else (k,))]
        elif doubted and set(to) <= {*doubted} and len(to) == len(typed) and _PICKS.fullmatch(plain):
            given = [(q, *x) for q, x in zip(to, typed)]
        elif line and len(to) == 1 and set(both := MONEY if to[0] == "both" else to) <= {*listed} and (line["cue"] or line["set"] or to == [here]):
            given = [(q, *typed[0]) for q in both]
        elif alone and (here or (listed or _LIMIT.search(part)) and ours(typed[0][0].value, *typed[0][1:])):
            given = [(q, *typed[0]) for q in ([here] if here else ours(typed[0][0].value, *typed[0][1:]))]
        if given:
            for q, p, share, coin in given:
                words, value = text[p.start:p.end], p.value if _fits(q, p.value, share, coin) else None
                small = q in MONEY and value is not None and value < 1000 and not coin and not (here and alone)  # "500" may be 500 thousand
                mixed = alone and (len(given) > 1 or bool(set(waiting) - set(LIMITS)) and (value or 0) < 1000 or bool(waiting) and not listed and not (sure or unsure))
                if value is not None and held.get(q) == value and q not in sure and q not in unsure and q not in doubted:
                    continue  # the limit that we have
                if value is None or small or mixed or q in unsure or q in sure and sure[q][0] != value:
                    doubt(q, p, value)
                else:
                    sure[q] = value, words
                    stated = (*stated, q)
            continue
        about, parts = {m.lastgroup for m in names}, [m.span() for m in _PARTS.finditer(copy, start, end)]
        if not (rule or about & set(LIMITS) or before or here or corrects):
            continue
        for p, share, coin, above in _numbers(copy, start, found, names, bool(corrects or here or _LIMIT.search(part) or DISCOUNT in about))[:30]:  # more in one sentence is a table, and the question names five
            cut = bisect_left(parts, (p.at,))
            left, right = parts[cut - 1][1] if cut else start, parts[cut][0] if cut < len(parts) else end
            near = [m for m in names if left <= m.start() < p.at][::-1] or [m for m in names if p.to <= m.start() < right]
            near = near or ([] if _RULE.search(copy, left, p.at) else [m for m in names if m.end() <= left][::-1] or names)
            name = next((m for m in near if m.lastgroup != "other"), near[0]) if near and left <= near[0].start() < p.at else near[0] if near else None
            kind = name.lastgroup if name else None
            if kind == "other" or _refused(copy, p, {q: held.get(q) for q in listed}) or share and here in MONEY and not rule and not name or not rule and not corrects and (_FIGURE.search(part) and (share or kind not in listed) or not here and (_OURS.search(part) and not (above and "order" in name[0] if name else False) or share and kind in MONEY)):
                continue  # also "100%" at a question about an amount: it is asked again
            pair = [m for m in names if name and m.end() <= name.start() and m.lastgroup in MONEY and kind in MONEY and _PAIR.fullmatch(copy, m.end(), name.start())]
            by, word = _BY.search(copy[max(start, p.at - 20):p.at]), _BEFORE.search(copy, start, p.at)
            word = word if word and (by or not above and not _TO.search(copy, word.end(), p.at)) else None if above else _AFTER.match(copy, p.to)
            amount = next((x.value for x in read(text[p.start:p.end])[1]), None) if word else p.value  # `read` gives "5000 less" no value
            to = [q for q in LIMITS if q == kind or pair and q == pair[-1].lastgroup] or before or ([here] if here else (corrects or _LIMIT.search(part)) and (ours(amount, share, coin) or ours(amount, False, coin)))
            for q in to or (((DISCOUNT,) if share else MONEY) if rule else ()):
                if share and q != DISCOUNT and q in doubted and not (by or word):
                    continue  # "60% of sales are exports" is no answer to our question, and takes no place in it
                value = amount if _fits(q, amount, share, coin) else None
                if by or word:  # "raise it by 5,000", "5000 more": the sum, when the limit that it changes is confirmed
                    value = held[q] + (-value if _LOWERS.search(word[0]) else value) if word and value is not None and q in held and q not in waiting and share == (q == DISCOUNT) else None
                    value = value if _fits(q, value, share, coin) else None
                if rule or q not in waiting or value is None or value != held.get(q):
                    doubt(q, p, None if value == held.get(q) else value)
    return sure, {q: {w: v for w, v in seen.items() if v is not None} or seen for q, seen in unsure.items()}  # "from 75,000 to 90,000": only the new one
