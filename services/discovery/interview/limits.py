"""The approval limits that a message states, read by code (WEB-062): "sales orders above 90,000 need my approval", «طلبات البيع فوق ٩٠ ألف
تحتاج موافقتي», and a correction, "no, make it 90,000". It stands behind the AI's own reading, so an amount that the owner typed for a
rule is never lost to the usual one. A number is taken only when the wording leaves no doubt: it is the only one for that rule, and every word
that ties it to the rule is known. Else it is asked about. Nothing here is stored without the owner's yes."""
from __future__ import annotations

import re
from bisect import bisect_left
from typing import NamedTuple

from .number_words import PERCENT_AFTER, Phrase, number_copy, read

MONEY, DISCOUNT = ("q_sales_order_threshold", "q_po_threshold"), "q_discount_threshold"
LIMITS = (*MONEY, DISCOUNT)
_END = re.compile(r"[;!?\u061b\u061f\n]|\.(?=\s|$)")
_LIMIT = re.compile(r"\blimits?\b|threshold|(?<![^\W_])(?:ال)?(?:حد|حدود)(?![^\W_])")
_RULE = re.compile(rf"{_LIMIT.pattern}|approv|sign(?:s|ed)?[ \-]?off|authori[sz]|permission|\bmy (?:ok|okay|signature|nod|consent)\b|\b(?:come|go|run|pass)(?:es)? (?:to|through|by|past) me\b"
                   r"|\bok(?:ay)?(?:ed|'d|s)?\b(?= (?:by|from|with) me\b)|\b(?:signed|cleared|checked|confirmed) (?:by|with) me\b|\bi (?:must |have to |want to |need to )?sign\b|\b(?:ask|asks|needs?) me\b"
                   r"|موافق|[اي]وافق|عتماد|[اتين]عتمد|توقيعي|[اي]وقع(?![^\W_]{3})|اذني|[تي]رجع لي|(?<![^\W_])[تي](?:مر|عدي|عدوا|يجي) (?:علي|عليا|عندي|لي)(?![^\W_])")
# What the amount is for: the last of these before it, else the first one after it. The interview has no question about `other`.
_FOR = re.compile(r"(?P<unsure>sales invoices?|فواتير (?:ال)?(?:بيع|مبيعات))|(?P<q_discount_threshold>\bdiscounts?\b|خصم|خصوم|تخفيض)"
                  r"|(?P<q_po_threshold>\bpurchas\w*(?: orders?)?|\bl?pos?\b(?!\W{0,2}box)|\bbuy(?:ing)?\b|procurement|\borders? (?:to|from|with) (?:our |my |the )?(?:suppliers?|vendors?)\b"
                  r"|(?:(?:ال)?طلبات |طلب |امر |(?:ال)?اوامر )?(?:ال)?(?:شراء|مشتريات))"
                  r"|(?P<other>\b(?:expens|salar|wage|credit|pay|petty|advance|loan|leave|refund|return|invoice|bill|budget|revenue|turnover|stock|transfer|vat|trn|tax|phone|mobile|iban|account|card"
                  r"|capital|address|building|villa|office|warehouse|street|road|floor|flat|box|postcode|postal|zip|licen[cs]e|rent|profit|income|whatsapp|fax|website|extension|gate|room|suite|tower)\w*|\b(?:unit|shop|store|plot|block|call|tel|ext) (?=no\b|number|\d)|\b(?:call|ring|reach|contact) (?:me|us)\b"
                  r"|مصاريف|مصروف|نفقات|راتب|رواتب|سلف|ا[ئي]تمان|دفع|فاتور|فواتير|مرتجع|عهد[هة]|ميزاني|تحويل|مخزون|رقم|ضريب|هاتف|جوال|سجل"
                  r"|راسمال|راس ?مال|راس المال|عنوان|مبني|بناي[هة]|فيلا|مكتب|مستودع|شارع|طريق|طابق|شق[هة]|صندوق|بريد|رخص[هة]|ايجار|ارباح|دخل(?:نا|ي)|واتساب|فاكس|اتصل|كلم)"
                  r"|(?P<q_sales_order_threshold>\bsales?\b(?: orders?)?|\borders?\b|بيع|مبيعات|طلب|(?<![^\W_])(?:ال)?(?:امر|اوامر)(?![^\W_]))")
_COIN = r"(?:sar|aed|egp|qar|dhs?|sr|qr|le|usd|[$€£]|riyals?|dirhams?|pounds?|ريال|درهم|جنيه|ر\.س|د\.ا|ج\.م|ر\.ق)"
_BELOW = r"up to|under|below|less than|at most|حتي|اقل من|تحت"
_ABOVE = rf"[>\u2265]=?|\b(?:above|over|exceed\w*|(?:more|greater|higher|bigger) than|beyond|between|at least|{_BELOW})|فوق|(?:اكثر|اكبر|اعلي|اقل) من|تجاوز|[تي]زيد (?:عن|علي)|بين|حتي|تحت"
_STRONG = re.compile(rf"(?:{_ABOVE})[\s:]{{0,3}}(?:{_COIN}\s?)?$")  # it says by itself that the number is a limit
_BOUND = re.compile(rf"(?:{_ABOVE}|\b(?:of|from|worth)|بمبلغ|بقيم[هة])[\s:]{{0,3}}(?:{_COIN}\s?)?$")
_COIN_BEFORE, _COIN_AFTER = re.compile(rf"(?<![^\W_]){_COIN}\s?$"), re.compile(rf"\s?{_COIN}(?![^\W\d_])")
_MORE = re.compile(rf"\s?(?:{_COIN}\w*)?\s?(?:\+|(?:and|or) (?:above|more|over|up|higher)|(?:او |و|ف)(?:ما )?(?:اكثر|فوق|اعلي|اكبر)(?! من)(?![^\W_]))")
_CODE = re.compile(r"(?:\b(?:l?po|order|no\.?|number|file|ref|reference|id)|#|رقم|طلب|امر|ملف)\s?$")  # "order 12345"
_COUNT = re.compile(r"\s?(?:units?|items?|pieces?|pcs|cartons?|box(?:es)?|days?|weeks?|months?|hours?|minutes?|years?|people|(?:sales |purchase )?orders|branch(?:es)?|customers|clients|employees|staff|kgs?|tons?|products?|shops?|stores?"
                    r"|sqm|sqft|m2|met(?:er|re)s?|managers?|suppliers|invoices|trucks?|cars?"
                    r"|قطع|وحد[هة]|وحدات|صنف|اصناف|كرتون|يوم|ايام|شهر|اشهر|ساع|سن[هة]|سنوات|موظف|طلب|فرع|فروع|عميل|عملاء|كيلو|طن|منتج|محل|متجر|متاجر|متر|مدير|مورد|سيار|شاحن)")
_PERIOD = re.compile(rf"\s?(?:{_COIN}\w*)?\s?(?:(?:a|an|per|each|every) (?:day|week|month|quarter|year)|daily|weekly|monthly|yearly|annually"
                     r"|(?:في|ب|كل) ?(?:ال)?(?:يوم|اسبوع|شهر|سن[هة]|عام)|يوميا|اسبوعيا|شهريا|سنويا)(?![^\W_])")
_TURNS = re.compile(rf"\b(?:not?|never|without|cannot|{_BELOW})\b|n['\u2019]t\b|\b(?:dont|doesnt)\b|\b(?:unless|except)\b(?=\D{{0,40}}\d)|(?<![^\W_])الا (?=ب|فوق|اكثر|اذا)|(?<![^\W_])(?:لا|ما في|مافي|مفيش|ليس|لن|بدون|دون|بلا|مش|مو|{_BELOW})(?![^\W_])")
_OLD = re.compile(rf"(?:\b(?:instead of|rather than|not)|بدلا? (?:من|عن)|بدل|وليس|ليس|مش|مو)\s(?:above |over |فوق )?(?:{_COIN}\s?)?$")
_CHANGES = (r"\b(?:(?:make|raise|increase|lower|reduce|decrease|set|put|change) (?:it|that)|change|instead of)\b"
            r"|(?<![^\W_])(?:خلي|خله|اجعل|بدل|ارفع|زود|نزل|خفض|غير(?:ها|ه)?(?![^\W_])|عدل)|(?:ال)?صحيح|the (?:correct|right) (?:one|amount|limit|number|figure)")
_CORRECTS = re.compile(rf"\W*(?:(?:(?:yes|ok|okay|نعم|تمام|طيب)\W+(?:but|لكن|بس)|no|sorry|actually|wait|oops|correction|i mean|i meant|it should|should be|not|لا)(?![^\W_])|عفوا|اسف|معذر[هة]|قصدي|اقصد)|.*(?:{_CHANGES}|\b(?:sorry|i mean|i meant)\b|(?:\bnot|وليس|مش|مو) (?:above |over |فوق )?\d)")
_IT_IS = re.compile(r"\W*(?:it['\u2019]?s|it is|that['\u2019]?s)\s")  # only right below the list
# "no, we have 1500", "our sales are above 90,000": what the company has or sells, and not what a limit is.
_OURS = re.compile(r"\b(?:our|we|us|they|you|have|has|had|was|were|are|(?:day|week|month|year)s?)\b|(?<![^\W_])(?:نحن|احنا|عندنا|عندي|لدينا|لدي|معنا|كان|كانت)(?![^\W_])|(?:بيع|مبيعات|مشتريات|طلبات)نا")
_LESS = re.compile(r"(?:\b(?:under|below|less than|at most)|اقل من|تحت)\s$")
_NO = re.compile(r"^\W{0,9}(?:no|لا)\s*[,\u060c:.!\-]")  # "no, ..." is about what we said, and not a part of the rule
_PARTS = re.compile(r"[,\u060c]| and | و")
_FROM = re.compile(r"\b(?:between|from)\b|بين|من")
_BUT = re.compile(r"\b(?:but|though|however)\b|(?<![^\W_])(?:لكن|ولكن)(?![^\W_])")  # "orders worth 90,000 are common but I approve all"
_SHORT = 10  # words of a correction, or of an answer to the question about a limit; a longer one names its rule
# Between two numbers of one rule: nothing but these ("between 5000 and 6000", "5,000 or 6,000"). `_AGAIN`: the first one is taken back
# ("50000, sorry 90000"). A bare "no" or «لا» right before the second says the opposite as often ("90,000 لا 50,000"), so that is asked about.
_LINKS = rf"(?:[^\w$€£]|\b(?:and|or|to|till|until|maybe|sorry|no|actually|i mean|i meant|rather|wait|make it|{_COIN})\b|{_ABOVE}|(?<![^\W_])(?:و|او|الي|ل|لا|بل|عفوا|اسف|قصدي|اقصد|خليها|ربما|{_COIN})(?![^\W\d_])|[$€£])*"
_LINK, _RANGE = re.compile(_LINKS), re.compile(r"\b(?:or|to|till|until)\b|[\-/\u2010-\u2015]|(?<![^\W_])(?:او|الي)(?![^\W_])")
_AGAIN = re.compile(rf"(?:\s?{_COIN})?[\s,.\-\u2010-\u2015(]+(?:or rather|(?:oh |oops |wait |no,? |لا, ?)?(?:sorry|actually|i mean|i meant|rather|wait|correction|make it|عفوا|اسف|قصدي|اقصد|بل|خليها)(?:,? (?:i mean|i meant|make it|قصدي|اقصد|خليها))?"
                    rf"|(?:no|لا)(?=,))[\s,:]+(?:(?:above|over|more than|فوق|اكثر من) )?(?:{_COIN}\s?)?")
# The words that may stand between a rule and its amount, or beside the amount of a correction. An unknown one ("Marina 4500") is a doubt.
_WORDS = """a an any all each every new the this that these those my our his its it s is are was be been being will would shall should must can may to of at as for in on by with and or but if when once only also
    just now then please thanks thank you i we me us myself value valued total totals totalling amount amounts figure number one size large big single put set make made change changed raise raised lower lowered increase
    increased reduce reduced decrease move update fix correct correction right actually sorry no not yes ok okay oh wait oops mean meant said instead rather than from until more less above over under below up greater
    higher beyond exceed exceeds exceeding between least most limit limits need needs require requires required have has had do does don t doesn go goes gone come comes pass passes before after without
    want wants like anything everything something think thinks guess maybe about around roughly approximately always first ask check checked sign signed sold sell which who them they ones day week month year reach reaches reaching worth and up aed
    اي كل جميع هذا هذه ذلك التي الذي اللي هو هي يكون تكون كان بقيمة قيمة قيمته قيمتها بمبلغ مبلغ مجموع مجموعه اجمالي اجماليها في من عن على الى حتى فوق تحت اكثر اكبر اعلى اقل تجاوز يتجاوز تتجاوز يزيد تزيد زاد بين لا نعم مو مش ليس
    وليس بل بدل بدلا عفوا اسف اسفه معذره قصدي اقصد صحيح صح غير غيره غيرها خلي خليه خليها خله اجعل اجعله اجعلها عدل عدله عدلها ارفع ارفعه ارفعها زود زوده زودها نزل نزله نزلها خفض خفضه خفضها حط حطها فضلك لو سمحت شكرا الان بس فقط
    انا نحن احنا او و ثم حد رقم تحتاج يحتاج محتاج محتاجه لازم يجب يلزم تلزم ضروري الا عليه عليها لي جديد جديده كبير كبيره واحد واحده تمام طيب امر اوامر طلب طلبات لكن قلت بدون ما يطلع يخرج شيء شي حاجه ممكن يمكن اظن اعتقد حوالي تقريبا نحو"""
# What may follow the amount of a rule: these words go on with the rule. Another one may be what is counted ("5000 pallets").
_GOES_ON = """and or but not to for in on by from with within before after unless until if when is are was be must has have had should shall will would can cannot need needs needing needed require requires required
    come comes go goes get gets do does don doesn without only at as also too please thanks now instead rather than i we my me myself that which who the a an per each any excluding including excl incl plus this it then
    gm agm dgm md vp svp ceo cfo coo cto cio cmo bm fm am pm hod hq ho mr mrs ms dr eng manager owner boss director finance management approval sign signs asap even
    تحتاج يحتاج تحتاجون محتاج محتاجه لازم يلزم تلزم يجب تتطلب يتطلب ضروري لا ما مو مش الا او و في من على عن الى ل لي بدون دون قبل بعد يكون تكون هي هو فقط بس بدل بدلا ليس ترجع يرجع تمر يمر تعدي يعدي تروح تيجي يعتمد تعتمد اوافق انا نحن
    يطلع يخرج يتم تتم ينفذ المدير مدير المالك مهندس دا ده دي هذا هذه لو من فضلك شكرا يوافق توافق كل اي عفوا اسف قصدي بل امر اوامر طلب طلبات خليها""".split()


def _flat(text: str) -> str:
    return number_copy(text).replace("ة", "ه")


_KNOWN, _FOLLOWS = frozenset(_flat(_WORDS).split()), frozenset(map(_flat, _GOES_ON))
_WHOLE_WORD = re.compile(rf"[^\W\d_]{{0,9}}(?:{_RULE.pattern}|{_LIMIT.pattern})[^\W\d_]*|[^\W\d_]{{0,9}}(?:{re.sub(r'[?]P<[a-z_]+>', '?:', _FOR.pattern)})[^\W\d_]*|(?<![^\W\d_]){_COIN}\w*")
_WORD, _CUT = re.compile(r"[^\W\d_]+"), (re.compile(r"^[^\W\d_]+"), re.compile(r"[^\W\d_]+$"))  # `_CUT`: what a name leaves of a word ("ضريبة", "البيع")
_FRONTS = ("", *(a + b for a in ("", "و", "ف") for b in ("", "ل", "ب", "ال", "لل", "بال") if a + b))


def _known(word: str, words: frozenset) -> bool:
    """`word` is one of `words`, in Arabic also behind "and", "so", "for", "by" or "the"."""
    return any(word.startswith(x) and word[len(x):] in words for x in _FRONTS)


def _strange(copy: str) -> bool:
    """`copy` holds a word that is neither known here nor the name of a rule or of a limit."""
    return any(not _known(_flat(w), _KNOWN) for w in _WORD.findall(_WHOLE_WORD.sub(" ", copy)))


class _Amount(NamedTuple):
    p: Phrase
    share: bool  # a percent
    coin: bool   # it has a currency
    clear: bool  # surely the amount of a limit
    old: bool    # "not 75,000", or taken back: no new limit


def _again(copy: str, p: Phrase, n: Phrase) -> bool:
    """`p` is taken back, and `n` stands in its place: "above 50000, sorry 90000"."""
    after = re.match(rf"\s?(?:{_COIN}\w*)?\s?(?:for|on|in|لل?|في|على)", copy[n.to:])
    return bool(_AGAIN.fullmatch(copy, p.to, n.at)) and not (after and (m := _FOR.search(copy, n.to)) and m.start() - n.to < 25)


def _amounts(copy: str, words: str, start: int, end: int, found: list, subjects: list, plain: bool, about: set, doubt: bool) -> list:
    """The numbers of one sentence that can be a limit. `plain`: thousands alone are one, and so is "15" beside a discount; `about`: what
    the sentence is about; `doubt`: its words are not all known; `words`: `copy` with spaces for its numbers."""
    stray = []  # a long plain number that nothing calls an amount: "see 1234567"
    linked = [_LINK.fullmatch(copy, a.to, b.at) is not None for a, b in zip(found, found[1:])]
    ends, out = list(range(len(found))), []  # "between 200 and 300 orders": what follows the last one of a range is counted by each
    for i in reversed(range(len(linked))):
        if linked[i] and (_RANGE.search(copy, found[i].to, found[i + 1].at) or _FROM.search(copy[max(start, found[i].at - 40):found[i].at])):
            ends[i] = ends[i + 1]
    for i, p in enumerate(found):
        before, share, last = copy[max(start, p.at - 40):p.at], bool(PERCENT_AFTER.match(copy, p.to)), ends[i]
        coin = bool(_COIN_BEFORE.search(before) or _COIN_AFTER.match(copy, p.to))
        instead = i > 0 and _again(copy, found[i - 1], p) and bool(out) and out[-1].p is found[i - 1] and out[-1].clear  # it stands where the first one stood
        strong = bool(instead or _STRONG.search(before) or _MORE.match(copy, p.to))
        near = [m for m in subjects if m.end() <= p.at][-1:] or [m for m in subjects if m.start() >= p.to][:1]
        daily = _PERIOD.match(copy, found[last].to)  # "sales orders above 90,000 a day" is asked about; "we sell for 90,000 a month" is no limit
        if daily and not (strong and near and near[0].end() <= p.at and re.search("order|طلب|امر", near[0][0])) or not daily and not coin and _COUNT.match(copy, found[last].to):
            continue
        rest = copy[found[last].to:end]
        rest = rest[m.end():] if (m := PERCENT_AFTER.match(rest) or _MORE.match(rest) or re.match(rf"\s?{_COIN}[^\W\d_]*(?![^\W\d_])", rest)) else rest
        word = re.match(r"\s*([^\W\d_]+)", rest)
        counted = bool(daily) or bool(word) and not _known(_flat(word[1]), _FOLLOWS) and not _WHOLE_WORD.match(rest.lstrip())
        gap = (words[near[0].end():p.at] if near[0].end() <= p.at else words[p.to:near[0].start()]) if near else words[start:p.at]
        loose = len(gap) > 200 or _strange(_CUT[near[0].start() >= p.to].sub("", gap) if near else gap)
        if not strong and not (plain and doubt) and counted and (loose or not near):
            continue  # "warehouse of 2000 sqm"
        big = (p.value is None or p.value >= 1000) and not (p.typed and copy[p.at:p.to].isdigit() and (1900 <= (p.value or 1900) <= 2100 or p.to - p.at > 8 or _CODE.search(before)))
        small = plain and p.value is not None and p.value < 1000 and about & set(LIMITS)
        clear = bool(share or coin or _BOUND.search(before) or strong or big and plain or small and DISCOUNT in about)
        beside = i and linked[i - 1] and bool(out) and out[-1].p is found[i - 1] or i < len(linked) and linked[i] and (_STRONG.search(copy[max(start, found[i + 1].at - 40):found[i + 1].at]) or big)
        beside = beside and not share and p.value is not None and p.value >= 100
        if (clear or big or small or beside) and (about or share or coin or p.value is None or p.value >= 100):
            sure = clear and not counted and not (loose and (not strong or _PARTS.search(gap)))
            old = bool(_OLD.search(before)) or i < len(linked) and _again(copy, p, found[i + 1]) and not (i + 1 < len(linked) and linked[i + 1])
            out.append(_Amount(p, share, coin, sure, old))
            stray += [out[-1]] if not clear and not beside and p.to - p.at > 6 and copy[p.at:p.to].isdigit() else []
    return [x for x in out if x not in stray] or out


def shown(value: float, share: bool = False) -> str:
    return f"{int(value) if value == int(value) else value:,}{'%' if share else ''}"


def _seen(text: str, amounts: list) -> dict:
    """{the number: how our question shows it} for `amounts`. One that may be a phone number or a code is shown as ""."""
    out = {}
    for p, share, coin, clear, _ in amounts:
        typed = text[p.start:p.end]
        code = sum(map(str.isdigit, typed)) > (9 if clear or not typed.isdigit() else 6)
        out[p.value] = "" if code else typed if p.value is None else shown(p.value, share)
    return out


def limits_in(text: str, held: dict, asked=None, waiting: tuple = ()) -> tuple:
    """({question: (limit, the owner's words)}, {question: {number: how to show it}}) of `text`: what code is sure of, and the limits that have to be
    asked about with the numbers that they may be. `held`: the limits the owner gave before; `asked`: the question on the screen; `waiting`: the
    questions of the list that waits for a yes."""
    copy, phrases = read(text)
    ruled, sure, unsure, at, carried, headed = bool(_RULE.search(copy)), {}, {}, 0, [], False
    listed = [q for q in LIMITS if q in waiting]
    blank, starts = list(copy), [p.at for p in phrases]
    for p in phrases:
        to = m.end() if (m := PERCENT_AFTER.match(copy, p.to)) else p.to
        blank[p.at:to] = " " * (to - p.at)
    words = "".join(blank)
    for end in [*(m.start() for m in _END.finditer(copy)), len(copy)]:
        part, found, start, at = copy[at:end], phrases[bisect_left(starts, at):bisect_left(starts, end)], at, end + 1
        if not re.search(r"\w", part):
            continue
        rule, question = _RULE.search(part), copy[end:end + 1] in ("?", "\u061f")
        subjects = list(_FOR.finditer(copy, start, end))
        doubt = _strange(words[start:end])
        # Which limit a correction means: the one of this message, of the list, or else of before. Without any there is nothing to correct.
        meant = [*sure, *unsure] or listed or ([asked] if asked in LIMITS and not waiting and not _CORRECTS.match(part) else [])
        meant = meant or ([] if waiting else [q for q in LIMITS if q in held or q == asked])
        named = bool(rule) or any(m.lastgroup in LIMITS for m in subjects)
        corrects = len(part.split()) <= _SHORT and bool(_CORRECTS.match(part) or listed and _IT_IS.match(part) or asked in LIMITS and not waiting and found and not rule) and bool(named or meant or held)
        doubt = doubt or corrects and not rule and bool(_OURS.search(part) or found and _LESS.search(copy[start:found[-1].at]))
        entry = headed and not rule and len({m.lastgroup for m in subjects}) == 1 and subjects[0].lastgroup in LIMITS and not doubt and not corrects  # "Limits:", then "Sales 90,000"
        headed = bool(_LIMIT.search(part)) and not question or headed and not doubt
        alone = len(found) == 1 and not re.search(r"[^\W_]", _COIN_BEFORE.sub("", _BOUND.sub("", copy[start:found[0].at])))
        before, carried = carried, []
        if rule and not found and not question and not _TURNS.search(part) and len({m.lastgroup for m in subjects}) == 1 and subjects[0].lastgroup in LIMITS:
            carried = [subjects[0].lastgroup]  # "Sales orders need my approval", and the amount on the next line
        follows = before if found and not subjects and not corrects and not doubt else []
        bare = alone and not doubt and bool(listed or asked in LIMITS) and not follows  # "90,000" alone: about the list, or about the question on the screen
        plain = bool(corrects or bare or entry or _LIMIT.search(part))
        about = {m.lastgroup for m in subjects} | set(follows) | (set(meant) if corrects or bare else set())
        # "Sales above 90,000" without a word for approval: asked about
        states = not rule and not doubt and bool(subjects) and {m.lastgroup for m in subjects} <= set(LIMITS) and not _OURS.search(part) and all(
            _STRONG.search(copy[max(start, p.at - 40):p.at]) for p in found)
        amounts = _amounts(copy, words, start, end, found, subjects, plain, about, corrects and doubt) if corrects or bare or ruled or states else []
        if not (rule or corrects or bare or follows or any(m.lastgroup in LIMITS for m in subjects)):
            continue
        # "discounts above 10% on orders above 90,000" is one rule with two numbers; "orders above 90,000 and discounts above 10%" are two rules
        mixed = len({x.share for x in amounts}) > 1 and not all(
            (m := next((m for m in subjects if a.p.to <= m.start() < b.p.at), None)) and _PARTS.search(copy[a.p.to:m.start()] + " ") for a, b in zip(amounts, amounts[1:]))
        same = [q for q, v in held.items() if any(v == x.p.value for x in amounts)]
        given = {}  # question: its amounts, and is code sure of each
        for x in amounts:
            p, share = x.p, x.share
            near = [m for m in subjects if m.end() <= p.at][-1:] or [m for m in subjects if m.start() >= p.to][:1]
            kind, pool, unclear = near[0].lastgroup if near else None, (DISCOUNT,) if share else MONEY, mixed or corrects and doubt and not rule
            if share and any(m.lastgroup == DISCOUNT for m in subjects):
                kind = DISCOUNT
            if kind == "other":  # "we are registered for VAT and the approval limit is 90,000": another part of the sentence
                gap = _PARTS.split(copy[near[0].end():p.at] or copy[p.to:near[0].start()])
                kind = None if len(gap) > 1 and _RULE.search(gap[-1] if near[0].end() <= p.at else copy[start:p.at]) else kind
            if kind == "other":  # "sales orders on credit above 90,000": asked about
                since = max((y.to for y in found if y.to <= p.at), default=start)
                own = [m for m in subjects if since <= m.start() < p.at and m.lastgroup in LIMITS]
                split = own and _PARTS.search(copy[own[-1].end():near[0].start()])  # "I approve orders, our capital is above ..." is about the capital
                kind, unclear = own[-1].lastgroup if own and not split else kind, True
            part_of_money = share and kind in MONEY and bool(rule) and x.clear  # "sales orders above 10%": that limit is an amount
            if kind == "other" or share and kind != DISCOUNT and not (corrects or bare or part_of_money):
                continue
            after = next((m for m in subjects if m.start() >= p.to), None)
            if kind in LIMITS and near[0].end() <= p.at and after and after.lastgroup in LIMITS and after.lastgroup != kind and _PARTS.search(
                    copy[near[0].end():p.at]) and not _PARTS.search(copy[p.to:after.start()] + " ") and not any(p.to < y.at < after.start() for y in found):
                both_sides = [kind, after.lastgroup]  # "I handle sales myself and anything over 30,000 on purchases"
            else:
                both_sides = []
            unclear = unclear or bool(both_sides) or bool((m := _RULE.search(copy, p.to, end)) and _BUT.search(copy, p.to, m.start()))
            if kind in (*LIMITS, "unsure"):
                to = [MONEY[0] if kind == "unsure" else kind]
                pair = [m for m in subjects if m.end() <= near[0].start()][-1:]
                if pair and pair[0].lastgroup in MONEY and kind in MONEY and re.fullmatch(r"\s*(?:and|or|&|/|,|او)?\s*(?:و\s*)?(?:ال)?", copy[pair[0].end():near[0].start()]):
                    to = list(dict.fromkeys((pair[0].lastgroup, kind)))  # "sales and purchase orders above 90,000"
            elif follows:
                to = follows
            elif bare:
                to = [asked] if asked in LIMITS and not listed else [q for q in listed if q in pool] or listed
            elif corrects and not rule:
                to = same if len(same) == 1 else [q for q in meant if q in pool] or meant or [q for q in LIMITS if q in held]
                to = to if share or p.value is None or p.value >= 1000 or len(to) == 1 else [q for q in meant if q == DISCOUNT] or to
                unclear = unclear or not meant or bool(set(waiting) - set(LIMITS)) and p.value is not None and p.value < 1000
            else:  # "the limit is 90,000" is about the limit we have; "anything above 90,000 needs my approval" is about each of them
                ours = [q for q in pool if q in listed] or [q for q in pool if q in held] if corrects or _LIMIT.search(part) else []
                to = [asked] if asked in pool and not corrects else same if len(same) == 1 else ours or list(pool)
            if kind in LIMITS and rule and not _LIMIT.search(part) and "order" not in near[0][0] and near[0].end() <= p.at:  # "our sales are above 90,000 and I approve ..."
                turnover = re.search(r"(?<!that )(?<!which )(?<!they )\b(?:is|are|was|were|reach\w*|total\w*)\b", copy[near[0].end():p.at]) and rule.start() + start > p.at
                ours = _OURS.search(copy[start:near[0].end() + 2]) and (m := _RULE.search(copy, p.to, end)) and re.search(r" and | و", copy[p.to:m.start()] + " ")
                unclear = unclear or bool(turnover or ours)
            to = both_sides or to
            both = kind in LIMITS and len(to) > 1
            typed = bare and to == [asked]  # "0.5" as the whole answer to the question about this limit
            fits = (x.clear or typed) and p.value is not None and (not share if to[0] in MONEY else p.value <= 100 and not x.coin) and not (
                to[0] in MONEY and p.value < 1000 and not typed and not x.coin and not _BOUND.search(copy[max(0, p.at - 40):p.at]) and not _MORE.match(copy, p.to))
            for q in to:
                given.setdefault(q, []).append((x, fits and (len(to) == 1 or both) and not unclear and kind != "unsure" and bool(rule or corrects or bare or follows or entry)))
        # "orders above 90,000 don't need approval" is no limit of 90,000, and "orders up to 90,000 don't need approval" is one
        asides = [copy[a.to:b.at] for a, b in zip(found, found[1:]) if _again(copy, a, b)]
        clean = _NO.sub("", part, count=1)
        for aside in asides:
            clean = clean.replace(aside, " ", 1)
        old = [m[0] for x in amounts if (m := _OLD.search(copy[max(0, x.p.at - 40):x.p.at]))]
        turned = rule and (len(_TURNS.findall(clean)) - sum(bool(_TURNS.search(x)) for x in old)) % 2
        moves = re.search(_CHANGES, part)
        for q, seen in given.items():
            stays = [(x, ok) for x, ok in seen if not x.old]
            if moves and len(stays) == 2 and q in held and stays[0][0].p.value == held[q] and re.search(r"(?:\bfrom|(?<![^\W_])من)\s(?:\w+\s)?$", copy[:stays[0][0].p.at]):
                stays = stays[1:]  # "change it from 75,000 to 90,000"
            values = {x.p.value for x, _ in stays}
            if stays and q in held and values == {held[q]} and q not in sure:
                continue  # the limit that we have
            before_it = sure.get(q)
            if len(values) == 1 and all(ok for _, ok in stays) and not (turned or question) and q not in unsure and (before_it is None or corrects or before_it[0] in values):
                p = stays[0][0].p
                sure[q] = p.value, text[p.start:p.end]
            else:
                unsure.setdefault(q, {}).update({**({before_it[0]: shown(before_it[0], q == DISCOUNT)} if before_it else {}), **_seen(text, [x for x, _ in stays or seen])})
                sure.pop(q, None)
    return sure, unsure
