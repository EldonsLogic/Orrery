"""The approval limits that a message states, read by code (WEB-062). An amount is a limit only when its whole sentence is one of a few plain
shapes: "sales orders above 90,000 need my approval", "the limit for discounts is 15%", «طلبات البيع فوق ٩٠ ألف تحتاج موافقتي», or an amount alone
below a question or a list that is about one limit. Any other sentence with an amount that may belong to a limit gets a question; its words are
not weighed. So a new wording costs one question, and never a wrong limit. Nothing here is stored without the owner's yes."""
from __future__ import annotations

import re
from bisect import bisect_left

from .number_words import _MONTH, PERCENT_AFTER, read

MONEY, DISCOUNT = ("q_sales_order_threshold", "q_po_threshold"), "q_discount_threshold"
LIMITS = (*MONEY, DISCOUNT)
_END = re.compile(r"[;!?\u061b\u061f\n]|\.(?=\s|$)")
_COIN = (r"(?:sar|aed|egp|qar|usd|eur|dhs?|sr|qr|le|[$€£]|riyals?|dirhams?|pounds?|dollars?|euros?|ريالا?|درهما?|جنيها?|دولارا?|يورو|ر\.س|د\.ا|ج\.م|ر\.ق)")
_COIN_BEFORE, _COIN_AFTER = re.compile(rf"(?<![^\W_]){_COIN}\s?$"), re.compile(rf"\s?{_COIN}(?![^\W\d_])")

# ---- The plain shapes. They are matched on `_skeleton`: one space between words, "#" for an amount with its currency, "%" for a percentage.
_MANY = r"(?:(?:any|all|every|each|the|our|my|new|اي|كل|جميع) )*"
_PAPER = r"(?:(?:ال)?(?:طلب|طلبات|امر|اوامر) )"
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
_SET = r"(?:(?:please )?(?:set|make|put) |(?:خلي|اجعل|حط) )"
_LIMIT_OF = rf"(?:(?:approval )?(?:limit|threshold) (?:for|on|of) {_MANY}{_ONE}|{_ONE} (?:approval )?(?:limit|threshold)|(?:ال)?حد (?:(?:ال)?(?:موافقه|اعتماد) )?(?:علي |ل)?{_ONE})"
_THE = r"(?:(?:the|my|our) )?"
_RAISE = r"(?:(?:please )?(?:change|raise|increase|lower|reduce|decrease) |(?:غير|ارفع|زود|نزل|خفض) )"
_HELLO = r"(?:(?:please|also|ok|okay|yes|sorry|(?:no|لا) ,|نعم|طيب|عفوا|من فضلك) (?:, )?)*"
_THANKS = r"(?:(?: ,)? (?:please|thanks|thank you|too|first|myself|(?:(?:as|since|because|and) )?(?:im|i am) the owner|[وف]?انا المالك|لان(?:ي|ني)(?: انا)? المالك|من فضلك|لو سمحت|شكرا|بنفسي|اولا))*"
_PLAIN = re.compile(_HELLO + "(?:" + "|".join((
    rf"{_ITEMS} {_NEEDS}", rf"i (?:(?:want to|must|have to|need to|should) )?(?:approve|sign) {_ITEMS}", rf"(?:ask|check with) me (?:before|about) {_ITEMS}",
    rf"(?:انا )?(?:اوافق|اوقع) علي {_ITEMS}", rf"{_SET}?{_THE}{_LIMIT_OF} (?:(?:is|:|should be|to|at|هو|يكون) )?[#%]", rf"{_RAISE}{_THE}{_LIMIT_OF} (?:to|الي) [#%]",
    rf"(?:ال)?حد (?:هو )?[#%] ل?ل?{_ONE}", rf"{_THE}(?:(?:approval )?limits|حدود (?:ال)?موافقه) : {_ONE} (?:: )?[#%](?:(?: ,| and| , and) {_ONE} (?:: )?[#%]| (?:, )?و{_ONE} (?:: )?[#%])*",
)) + ")" + _THANKS)
_MAKE = (r"(?:(?:(?:please )?(?:(?:make|set|put) (?:it|that)(?: to| at)?|(?:change|raise|increase|lower|reduce|decrease|bring) (?:it|that) to|(?:keep|leave)(?: it)?(?: at)?)|its|it is|it should be|should be|that is|i (?:mean|meant|said)"
         r"|(?:the )?(?:correct|right) (?:one|amount|limit|number) is|(?:(?:the|my) )?(?:approval )?limit (?:is|:|should be)|خليها|خليه|خلها|اجعلها|اجعله|حطها"
         r"|(?:ارفع|نزل|خفض|زود|غير)(?:ها|ه) (?:الي|ل)|(?:ال)?صحيح|اقصد|قصدي|(?:ال)?حد(?: (?:ال)?موافقه)?(?: هو)?)(?: ,)? )")
_SAYS = rf"(?:{_MAKE}|(?:i think|i(?:d| would) say|lets say|maybe|about|around|لنقل|نقول|حوالي|تقريبا|اظن|ممكن)(?: ,)? )"
# How a correction opens. "About" is no part of it: "no, about 2500 for orders" may be a count.
_LEAD = rf"(?:sorry|actually|wait|oops|(?:ok|okay|yes|نعم|طيب|تمام) ,|ok but|yes but|(?:nope|no|لا)(?: ,|(?= {_SAYS}))|عفوا|اسف|معذره|نعم لكن|طيب لكن|نعم بس)(?: ,)? "
_POLITE = r"(?:(?: ,)? (?:please|thanks|instead|من فضلك|لو سمحت|شكرا))*"
# A correction that names a limit of the list: "no, make it 90,000 for sales orders", "make sales orders 90,000", «لا، ٩٠ ألف لأوامر البيع».
_CORRECTS = re.compile(rf"(?P<cue>(?:{_LEAD}|{_MAKE})*)(?:(?:above |over |فوق )?[#%] (?:(?:for|on) {_MANY}|لل?(?:كل )?){_ONE}"
                       rf"|(?P<set>{_SET})?{_MANY}{_ONE} (?(set)(?:to |at )?|should be )[#%]){_POLITE}")
# An amount alone, for the one limit that the question or the list is about: "no, make it 90,000", "let's say 90,000", «الصحيح ٩٠ ألف». The name of
# a limit beside it ("about 2000 orders") says nothing about approval: it counts only in "orders above 90,000", and only at the question about that limit (`of`, `over`).
_ABOUT_IT = re.compile(
    rf"(?:{_LEAD})*{_SAYS}*(?:(?:anything|اي شيء|كل شيء|(?P<of>{_MANY}{_ONE})) )?"
    rf"(?P<over>(?:above|over|more than|up to|no more than|فوق|اكثر من|حتي) )?[#%](?: or more| or above| او اكثر| وفوق)?"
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
_CODE = re.compile(r"(?:\b(?:(?:l?po|order|file|ref|reference)(?: no)?|no\.|number|id)|#|رقم|طلب|امر|ملف)\s?$")  # "order 12345"
_PHONE = re.compile(r"(?:\+|\b0)\d(?:[ \-./()]{0,2}\d){6,}|\b\d{2,3}[ .\-]\d{3}[ .\-]\d{4}\b")
_MINUS = re.compile(r"(?:(?<![^\W_])(?:minus|ناقص|سالب)\s|(?<![\w ])[\-\u2212]|^[\-\u2212]|(?<= )[\-\u2212])$")  # "-5", but not "above 5000-6000"
_COUNT = re.compile(r"\s?(?:more )?(?:units?|items?|pieces?|pcs|cartons?|box(?:es)?|days?|weeks?|months?|hours?|minutes?|years?|people|(?:sales |purchase )?orders|branch(?:es)?|customers|clients|employees|staff|kgs?|tons?|products?|shops?|stores?"
                    r"|sqm|sqft|m2|met(?:er|re)s?|managers?|suppliers|invoices|trucks?|cars?"
                    r"|قطع|وحد[هة]|وحدات|صنف|اصناف|كرتون|يوم|ايام|شهر|اشهر|ساع|سن[هة]|سنوات|موظف|طلب(?!(?:ات)? ال)|امر(?![^\W_]| ال)|اوامر(?! ال)|فرع|فروع|عميل|عملاء|كيلو|طن|منتج|محل|متجر|متاجر|متر|مدير|مورد|سيار|شاحن)")
_PERIOD = re.compile(rf"\s?(?:{_COIN}\w*)?\s?(?:(?:a|an|per|each|every) (?:day|week|month|quarter|year)|daily|weekly|monthly|yearly|annually"
                     r"|(?:في|ب|كل) ?(?:ال)?(?:يوم|اسبوع|شهر|سن[هة]|عام)|يوميا|اسبوعيا|شهريا|سنويا)(?![^\W_])")
# "our sales are 90,000", "we sold for ...": what the company has or sells, unless the sentence has a word for approval
_OURS = re.compile(r"\b(?:our|we|us|they|you|(?<!rather )(?<!to )have|has|had|was|were)\b|(?<![^\W_])(?:نحن|احنا|عندنا|عندي|لدينا|لدي|معنا|كان|كانت)(?![^\W_])|(?:بيع|مبيعات|مشتريات|طلبات)نا")
# "we sold for 90,000", "sales were ... last quarter", "it costs ...", "we give 10%": what something sells for, costs or brings in
_FIGURE = re.compile(r"\b(?:sales|purchases) (?:are|were|was|reached|hit|grew|rose)\b|\bs(?:ell|old)s?\b[^,]* (?:for|at)\b|\b(?:costs?|prices?|paid|bought)\b|\bwe (?:also )?(?:give|offer)\b|\blast (?:year|quarter|month)\b"
                     r"|(?<![^\W_])(?:سعر|ثمن|كلفت|تكلف|بعنا|اشترينا|وصلت|بلغت|زادت|(?:ال)?ماضي|ب?[نت](?:عطي|منح|قدم)(?![^\W_]))")
_UP = r"\b(?:raise|increase|bump|lift|add|higher|more)\b|(?<![^\W_])(?:زود|زيد|ارفع|رفع)[^\W_]{0,2}(?![^\W_])"
_DOWN = r"\b(?:lower|reduce|decrease|cut|drop|knock|take|less)\b|(?<![^\W_])(?:نزل|خفض|قلل|نقص|انقص)[^\W_]{0,2}(?![^\W_])"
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
_PARTS = re.compile(r"[,\u060c]| and | و")
_PAIR = re.compile(r"\s*(?:and|or|&|/|,|او)?\s*(?:و\s*)?(?:ال)?")
_LINK = re.compile(rf"(?:[\s\-/\u2010-\u2015]|{_COIN}|\b(?:and|or|to)\b|(?<![^\W_])(?:و|او|الي)(?![^\W\d_]))*")


def shown(value: float, share: bool = False) -> str:
    return f"{int(value) if value == int(value) else value:,}{'%' if share else ''}"


def said(words: str) -> str:
    """The amount that these words of the owner state, as our replies write it; one that has no clear value stays as it was typed."""
    value = next((p.value for p in read(words)[1]), None)
    return words if value is None else shown(value, bool(PERCENT_AFTER.search(words.lower())))


def _skeleton(copy: str, start: int, end: int, found: list) -> str:
    out, at = [], start
    for p in found:
        share = PERCENT_AFTER.match(copy, p.to)
        out += [_COIN_BEFORE.sub("", copy[at:p.at]), " % " if share else " # "]
        at = share.end() if share else m.end() if (m := _COIN_AFTER.match(copy, p.to)) else p.to
    text = re.sub(r"['\u2019]", "", "".join([*out, copy[at:end]])).replace("ة", "ه")
    return re.sub(r"\s+", " ", re.sub(r"([,:>])", r" \1 ", re.sub(r"[\"\-\u2010-\u2015«»“”()*•]", " ", text.replace("\u060c", ",")))).strip(" ,.:")


def _counts(copy: str, p, coin: bool, order: bool = False) -> bool:
    """The number `p` says how many, or how much in a day or a year: "2000 orders", "90,000 a month", or which day: "31 December"."""
    return bool(_PERIOD.match(copy, p.to) and not order or not coin and (_COUNT.match(copy, p.to) or _MONTH.match(copy, p.to)))


def _numbers(copy: str, start: int, end: int, found: list, phones: list, names: list, loose: bool) -> list:
    """The numbers of a sentence that can be an amount of money or a percentage: no count, phone, year or code. `loose`: a small one can be one too."""
    out, counted = {}, False
    for i in reversed(range(len(found))):
        p, before = found[i], copy[max(start, found[i].at - 40):found[i].at]
        above, coin = bool(_ABOVE.search(before) or _MORE.match(copy, p.to)), bool(_COIN_BEFORE.search(before) or _COIN_AFTER.match(copy, p.to))
        linked = i + 1 < len(found) and _LINK.fullmatch(copy, p.to, found[i + 1].at)  # "between 200 and 300 orders" counts both
        order = above and any(m.end() <= p.at and re.search("order|طلب|امر", m[0]) for m in names)  # "sales orders above 90,000 a day"
        bare = p.typed and copy[p.at:p.to].isdigit() and not above and not coin and (_CODE.search(before) or 1900 <= (p.value or 0) <= 2100 or p.to - p.at > 6)
        counted, share = _counts(copy, p, coin, order) or linked and counted, bool(PERCENT_AFTER.match(copy, p.to))
        if not (counted or bare or _MINUS.search(before) or any(a <= p.at < b for a, b in phones)):
            out[i] = (p, share, coin, above), above or coin or share or loose or p.value is None or p.value >= 1000, linked

    def sure(i: int) -> bool:  # "between 500 and 900": the one beside it says what a small number is
        return i in out and out[i][1]
    return [out[i][0] for i in sorted(out) if sure(i) or out[i][2] and sure(i + 1) or i - 1 in out and out[i - 1][2] and sure(i - 1)]


def _fits(q: str, value, share: bool, coin: bool) -> bool:
    return value is not None and value > 0 and (value <= 100 and not coin if q == DISCOUNT else not share)


def limits_in(text: str, held: dict, asked=None, waiting: tuple = ()) -> tuple:
    """({question: (limit, the owner's words)}, {question: {the owner's words: the limit it would be, or None}}) of `text`: what a plain sentence states, and
    what has to be asked about. `held`: the limits the owner gave before; `asked`: the question on the screen; `waiting`: the questions of the list
    that waits for a yes. A limit of that list can be `asked` about too: the owner has written another amount for it, and picks one."""
    copy, phrases = read(text)
    sure, unsure, at, carried, stated = {}, {}, 0, [], ()
    listed, starts, phones = [q for q in LIMITS if q in waiting], [p.at for p in phrases], [m.span() for m in _PHONE.finditer(copy)]
    here = asked if asked in LIMITS and (not waiting or asked in waiting) else None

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
                _counts(copy, p, coin) or any(a <= p.at < b for a, b in phones) or _MINUS.search(copy[start:p.at]) or copy[p.to:p.to + 1] == "-" or p.to - p.at > 8 and copy[p.at:p.to].isdigit() for p, _, coin in typed):
            plain = _skeleton(copy, start, end, found)
            alone = _ABOUT_IT.fullmatch(plain) if len(found) == 1 and not ("%" in plain and here in MONEY) else None
            line = _CORRECTS.fullmatch(plain) if waiting and len(found) == 1 else None
        to = [m.lastgroup for m in _NAMED.finditer(plain)]
        alone = alone if not (alone and alone["of"]) or to == [here] and alone["over"] else None  # "orders above 90,000", when that is the question; "sales 90,000" may be a figure
        corrects = bool(_CHANGES.match(part)) or any(_AFTER.match(copy, p.to) for p in found)
        given = []  # (question, its number, a percentage, with a currency) of a plain sentence
        if len(to) == len(typed) and _PLAIN.fullmatch(plain):
            given = [(q, *x) for k, x in zip(to, typed) for q in (MONEY if k == "both" else (k,))]
        elif line and len(to) == 1 and set(both := MONEY if to[0] == "both" else to) <= {*listed} and (line["cue"] or line["set"] or to == [here]):
            given = [(q, *typed[0]) for q in both]
        elif alone and (here or (listed or _LIMIT.search(part)) and ours(typed[0][0].value, *typed[0][1:])):
            given = [(q, *typed[0]) for q in ([here] if here else ours(typed[0][0].value, *typed[0][1:]))]
        if given:
            for q, p, share, coin in given:
                words, value = text[p.start:p.end], p.value if _fits(q, p.value, share, coin) else None
                small = q in MONEY and value is not None and value < 1000 and not coin and not (here and alone)  # "500" may be 500 thousand
                mixed = alone and (len(given) > 1 or bool(set(waiting) - set(LIMITS)) and (value or 0) < 1000 or bool(waiting) and not listed and not (sure or unsure))
                if value is not None and held.get(q) == value and q not in sure and q not in unsure and not (here == q in waiting):
                    continue  # the limit that we have
                if value is None or small or mixed or q in unsure or q in sure and sure[q][0] != value:
                    doubt(q, p, value)
                else:
                    sure[q] = value, words
                    stated = (*stated, q)
            continue
        about, parts, digits = {m.lastgroup for m in names}, [m.span() for m in _PARTS.finditer(copy, start, end)], [(p.at, p.to) for p in found]
        parts = [(a, b) for a, b in parts if not ((i := bisect_left(digits, (a + 1,)) - 1) >= 0 and a < digits[i][1])]  # not the comma of 90,000
        if not (rule or about & set(LIMITS) or before or here or corrects):
            continue
        for p, share, coin, above in _numbers(copy, start, end, found, phones, names, bool(corrects or here or _LIMIT.search(part) or DISCOUNT in about))[:30]:  # more in one sentence is a table, and the question names five
            cut = bisect_left(parts, (p.at,))
            left, right = parts[cut - 1][1] if cut else start, parts[cut][0] if cut < len(parts) else end
            near = [m for m in names if left <= m.start() < p.at][::-1] or [m for m in names if p.to <= m.start() < right]
            near = near or ([] if _RULE.search(copy, left, p.at) else [m for m in names if m.end() <= left][::-1] or names)
            name = next((m for m in near if m.lastgroup != "other"), near[0]) if near and left <= near[0].start() < p.at else near[0] if near else None
            kind = name.lastgroup if name else None
            if kind == "other" or not rule and not corrects and (_FIGURE.search(part) and (share or kind not in listed) or not here and (_OURS.search(part) and not (above and "order" in name[0] if name else False) or share and kind in MONEY)):
                continue
            pair = [m for m in names if name and m.end() <= name.start() and m.lastgroup in MONEY and kind in MONEY and _PAIR.fullmatch(copy, m.end(), name.start())]
            if share and here in MONEY and not rule and not name:
                continue  # "100%" at a question about an amount: it is asked again
            by, word = _BY.search(copy[max(start, p.at - 20):p.at]), _BEFORE.search(copy, start, p.at)
            word = word if word and (by or not above and not _TO.search(copy, word.end(), p.at)) else None if above else _AFTER.match(copy, p.to)
            amount = next((x.value for x in read(text[p.start:p.end])[1]), None) if word else p.value  # `read` gives "5000 less" no value
            to = [q for q in LIMITS if q == kind or pair and q == pair[-1].lastgroup] or before or ([here] if here else (corrects or _LIMIT.search(part)) and (ours(amount, share, coin) or ours(amount, False, coin)))
            to = to or (((DISCOUNT,) if share else MONEY) if rule else [])
            for q in to:
                value = amount if _fits(q, amount, share, coin) else None
                if by or word:  # "raise it by 5,000", "5000 more": the sum, when the limit that it changes is confirmed
                    value = held[q] + (-value if _LOWERS.search(word[0]) else value) if word and value is not None and q in held and q not in waiting and share == (q == DISCOUNT) else None
                    value = value if _fits(q, value, share, coin) else None
                doubt(q, p, None if value == held.get(q) else value)
    # "from 75,000 to 90,000", where 75,000 is the limit that we have: only the other one is new
    return sure, {q: {w: v for w, v in seen.items() if v is not None} or seen for q, seen in unsure.items()}
