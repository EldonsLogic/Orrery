"""The approval limits that a message states, read by code (WEB-062): "sales orders above 90,000 need my approval", «طلبات البيع فوق ٩٠ ألف
تحتاج موافقتي», and a correction, "no, make it 90,000". It stands behind the AI's own reading, so an amount that the owner typed for a
rule is never lost to the usual one: what cannot be placed for sure is asked for. Nothing here is stored without the owner's yes."""
from __future__ import annotations

import re

from .number_words import PERCENT_AFTER, read

MONEY, DISCOUNT = ("q_sales_order_threshold", "q_po_threshold"), "q_discount_threshold"
LIMITS = (*MONEY, DISCOUNT)
_END = re.compile(r"[;!?\u061b\u061f\n]|\.(?=\s|$)")
_LIMIT = re.compile(r"\blimits?\b|threshold|(?<![^\W_])(?:ال)?حد(?![^\W_])")
_RULE = re.compile(rf"{_LIMIT.pattern}|approv|sign(?:s|ed)?[ \-]?off|authori[sz]|permission|\bmy (?:ok|okay|signature)\b|\b(?:come|go)(?:es)? (?:to|through) me\b"
                   r"|موافق|[اي]وافق|عتماد|[اتين]عتمد|توقيعي|اذني|[تي]رجع لي")
# What the amount is for: the last of these before it, else the first one after it. The interview has no question about `other`.
_FOR = re.compile(r"(?P<unsure>sales invoices?|فواتير (?:ال)?(?:بيع|مبيعات))|(?P<q_discount_threshold>\bdiscounts?\b|خصم|خصوم|تخفيض)"
                  r"|(?P<q_po_threshold>\bpurchas\w*(?: orders?)?|\bl?pos?\b|\bbuy(?:ing)?\b|procurement|(?:(?:ال)?طلبات |طلب |امر |(?:ال)?اوامر )?(?:ال)?(?:شراء|مشتريات))"
                  r"|(?P<other>\b(?:expens|salar|wage|credit|pay|petty|advance|loan|leave|refund|return|invoice|bill|budget|revenue|turnover|stock|transfer|vat|trn|tax|phone|mobile|iban|account|card|number)\w*"
                  r"|مصاريف|مصروف|نفقات|راتب|رواتب|سلف|ا[ئي]تمان|دفع|فاتور|فواتير|مرتجع|عهد[هة]|ميزاني|تحويل|مخزون|رقم|ضريب|هاتف|جوال|سجل)"
                  r"|(?P<q_sales_order_threshold>\bsales?\b(?: orders?)?|\borders?\b|بيع|مبيعات|طلب|(?<![^\W_])(?:ال)?(?:امر|اوامر)(?![^\W_]))")
_COIN = r"(?:sar|aed|egp|qar|dhs?|sr|qr|le|usd|[$€£]|riyals?|dirhams?|pounds?|ريال|درهم|جنيه)"
_BELOW = r"up to|under|below|less than|at most|حتي|اقل من|تحت"
_BOUND = re.compile(rf"(?:\b(?:above|over|exceed\w*|(?:more|greater|higher|bigger) than|beyond|of|from|between|at least|worth|{_BELOW})|فوق|(?:اكثر|اكبر|اعلي|اقل) من|تجاوز"
                    rf"|[تي]زيد (?:عن|علي)|بين|بمبلغ|بقيم[هة]|حتي|تحت)[\s:]{{0,3}}(?:{_COIN}\s?)?$")
_COIN_BEFORE, _COIN_AFTER = re.compile(rf"(?<![^\W_]){_COIN}\s?$"), re.compile(rf"\s?{_COIN}(?![^\W\d_])")
_MORE = re.compile(rf"\s?(?:{_COIN}\w*)?\s?(?:\+|(?:and|or) (?:above|more|over|up|higher)|او اكثر|وما فوق|فما فوق|فاكثر)")
_CODE = re.compile(r"(?:\b(?:l?po|order|no\.?|number)|#|رقم|طلب|امر)\s?$")  # "order 12345"
# A count is no amount. In a correction nothing but these may follow the amount: "no, 1200 customers" is about the customers.
_COUNT = re.compile(r"\s?(?:units?|items?|pieces?|pcs|cartons?|box(?:es)?|days?|weeks?|months?|hours?|years?|people|orders|branch(?:es)?|customers|employees|staff|kgs?|tons?"
                    r"|قطع|وحد|صنف|اصناف|كرتون|يوم|ايام|شهر|موظف|طلب|فرع|فروع|عميل|عملاء|كيلو|طن)")
_CLOSES = re.compile(rf"\s?(?:{_COIN}\w*)?\s*(?:$|[^\w\s]|(?:not|instead|rather|and|but|for|please|thanks|now|مو|مش|وليس|بدل|بدلا|لل\w+|لو|من فضلك)(?![^\W_]))")
_TURNS = re.compile(rf"\b(?:not?|never|without|cannot|{_BELOW})\b|n['\u2019]t\b|\b(?:dont|doesnt)\b|(?<![^\W_])(?:لا|ليس|لن|بدون|دون|بلا|مش|مو|{_BELOW})(?![^\W_])")
_OLD = re.compile(rf"(?:\b(?:instead of|rather than|not)|بدلا? (?:من|عن)|بدل|وليس|ليس|مش|مو)\s(?:above |over |فوق )?(?:{_COIN}\s?)?$")
_CORRECTS = re.compile(r"\W*(?:(?:no|sorry|actually|wait|oops|correction|i mean|i meant|it should|should be|not|لا)(?![^\W_])|عفوا|اسف|قصدي|اقصد|غير|عدل)"
                       r"|.*(?:\b(?:make (?:it|that)|change|instead of)\b|(?<![^\W_])(?:خلي|خله|اجعل|بدل))")
_NO = re.compile(r"\W*(?:no|لا)\s*[,\u060c:.!\-]")  # "no, ..." is about what we said, and not a part of the rule
_PARTS = re.compile(r"[,\u060c]| and | و")
_SHORT = 10  # words of a correction; a longer one names its rule


def _amounts(copy: str, found: list, plain: bool, about: set) -> list:
    """(phrase, it is a percent, it has a currency, it is surely an amount) of each number that can be a limit. `plain`: thousands alone are one,
    and so is "15" beside a discount; `about`: what the sentence is about."""
    out = []
    for p in found:
        before, share = copy[max(0, p.at - 40):p.at], bool(PERCENT_AFTER.match(copy, p.to))
        coin = bool(_COIN_BEFORE.search(before) or _COIN_AFTER.match(copy, p.to))
        if _COUNT.match(copy, p.to) and not coin:
            continue
        big = (p.value is None or p.value >= 1000) and not (p.typed and copy[p.at:p.to].isdigit() and (1900 <= (p.value or 1900) <= 2100 or p.to - p.at > 8 or _CODE.search(before)))
        clear = bool(share or coin or _BOUND.search(before) or _MORE.match(copy, p.to) or big and plain)
        small = plain and p.value is not None and p.value < 1000 and about & set(LIMITS)
        if (clear or big or small) and (about or share or coin or p.value is None or p.value >= 100):
            clear = clear or bool(small) and DISCOUNT in about
            out.append((p, share, coin, clear))
    return [x for x in out if x[3] or not copy[x[0].at:x[0].to].isdigit()] or out  # "above 90,000 needs my approval, see file 1234567"


def limits_in(text: str, held: dict, asked=None, waiting: bool = False) -> tuple:
    """({question: (limit, the owner's words)}, {question: its amounts}) of `text`: what code is sure of, and the rules whose amount has to
    be asked for. `held`: the limits the owner gave before; `asked`: the question on the screen; `waiting`: a list waits for a yes."""
    copy, phrases = read(text)
    ruled, sure, unsure, at = bool(_RULE.search(copy)), {}, {}, 0
    for end in [*(m.start() for m in _END.finditer(copy)), len(copy)]:
        part, found, start, at = copy[at:end], [p for p in phrases if at <= p.at < end], at, end + 1
        short, rule, question = len(part.split()), _RULE.search(part), copy[end:end + 1] in ("?", "\u061f")
        corrects = short <= _SHORT and bool(_CORRECTS.match(part))
        alone = len(found) == 1 and not re.search(r"[^\W_]", _COIN_BEFORE.sub("", _BOUND.sub("", copy[start:found[0].at])))
        bare = alone and (waiting or asked in LIMITS)  # "90,000" alone: about the list, or about the question on the screen
        subjects = list(_FOR.finditer(copy, start, end))
        plain = bool(corrects or bare or _LIMIT.search(part))
        amounts = _amounts(copy, found, plain, {m.lastgroup for m in subjects}) if corrects or bare or ruled else []
        if not rule:
            amounts = [x for x in amounts if (_CLOSES.match(copy, x[0].to) if corrects or bare else subjects)]
        mixed = len({share for _, share, *_ in amounts}) > 1  # "discounts above 10% on orders above 90,000" is one rule with two numbers
        same, named = [q for q, v in held.items() if any(v == p.value for p, *_ in amounts)], {}  # question: its amounts, and is code sure of each
        for p, share, coin, clear in amounts:
            near = [m for m in subjects if m.end() <= p.at][-1:] or [m for m in subjects if m.start() >= p.to][:1]
            kind, pool, doubt = near[0].lastgroup if near else None, (DISCOUNT,) if share else MONEY, mixed
            if share and any(m.lastgroup == DISCOUNT for m in subjects):
                kind = DISCOUNT
            if kind == "other":  # "we are registered for VAT and the approval limit is 90,000": another part of the sentence
                gap = _PARTS.split(copy[near[0].end():p.at] or copy[p.to:near[0].start()])
                kind = None if len(gap) > 1 and _RULE.search(gap[-1] if near[0].end() <= p.at else copy[start:p.at]) else kind
            if kind == "other":  # "sales orders on credit above 90,000": asked about
                since = max((x.to for x in found if x.to <= p.at), default=start)
                kind, doubt = next((m.lastgroup for m in subjects if since <= m.start() < p.at and m.lastgroup in LIMITS), kind), True
            if kind == "other" or share and kind != DISCOUNT and not (corrects or bare):
                continue
            if kind in (*LIMITS, "unsure"):
                to = [MONEY[0] if kind == "unsure" else kind]
            else:
                to = [asked] if asked in (LIMITS if bare else pool) and not corrects else same if len(same) == 1 else [q for q in pool if q in held] or list(pool)
            fits = clear and p.value is not None and (not share if to[0] in MONEY else p.value <= 100 and not coin)
            for q in to:
                named.setdefault(q, []).append((p, fits and len(to) == 1 and not doubt and kind != "unsure" and bool(rule or corrects or bare)))
        # "orders above 90,000 don't need approval" is no limit of 90,000, and "orders up to 90,000 don't need approval" is one
        old = [m[0] for p, *_ in amounts if (m := _OLD.search(copy[max(0, p.at - 40):p.at]))]
        turned = rule and (len(_TURNS.findall(_NO.sub("", part, count=1))) - sum(bool(_TURNS.search(x)) for x in old)) % 2
        for q, given in named.items():
            stays = [x for x in given if not _OLD.search(copy[max(0, x[0].at - 40):x[0].at])]
            new = [x for x in stays if q not in held or x[0].value != held[q]]
            if stays and not new:
                continue  # the limit that we have
            if len({p.value for p, _ in new}) == 1 and new[0][1] and not (turned or question) and q not in sure and q not in unsure:
                sure[q] = new[0][0].value, text[new[0][0].start:new[0][0].end]
            else:
                unsure.setdefault(q, set()).update(p.value for p, _ in new or given)
                sure.pop(q, None)
    return sure, unsure
