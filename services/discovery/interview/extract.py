"""Deterministic helpers: language, intake cleaning, rule-based answer parsing, grounding check."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Optional

from connectors.detect import instruction_hits
from connectors.sanitise import comparison_copy, strip_controls

from .catalog import Question

MAX_OWNER_TEXT = 4000
MAX_DOC_TEXT = 20000
_AR = re.compile(r"[؀-ۿ]")
_LAT = re.compile(r"[A-Za-z]")
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
YES = {"yes", "y", "yeah", "yep", "sure", "correct", "true", "ok", "okay", "نعم", "ايوه", "ايوا", "اي", "ايه",
       "صح", "طبعا", "بلي", "اكيد", "تمام"}
NO = {"no", "n", "nope", "false", "لا", "كلا", "لأ", "لاء", "مو", "مش"}
UNKNOWN = ("i dont know", "i do not know", "not sure", "no idea", "dont know", "skip", "later",
           "لا اعرف", "ما اعرف", "مش عارف", "مو متاكد", "لست متاكد", "ما ادري", "لا ادري", "تخطي", "لاحقا", "مدري",
           "مش متاكد", "مو عارف", "لا اعلم", "no clue", "لا اذكر", "مش فاكر", "لا فكرة", "no opinion")
# A number as typed: its whole run of digits, commas and dots, and of groups of three after a space or an apostrophe ("50 000"),
# so that it is never cut short ("1,000SAR" is not 1).
_GROUP = r"(?:[ '\u2019\u00b7_]| , ?)\d{3}(?!\d)"
RUN = rf"(?:(?<!\d)\d{{1,3}}(?:{_GROUP})+(?:[.,]+\d+)*|(?!(?<!\d)\d{{1,3}}{_GROUP})\d(?:[.,]*\d)*)"
_RUN = re.compile(RUN)
_NUM = re.compile(rf"(?<![\w.])(?<![\d.,][.,]){RUN}(?!\w|[.,]+\d)")
_SPACED = re.compile(rf"(?<![\d+])(?<!\d[ '\u2019\-])[1-9]\d{{0,2}}(?:{_GROUP})+(?![ \-]?\d)")  # not a part of a code or a phone number
_DASH = r"[-\u2010-\u2015\u2212]"
_BELOW_ZERO = re.compile(rf"(?:(?<!\d)(?<![a-z]{{4}})(?<![\u0621-\u064a]){_DASH}|^ *{_DASH} +(?=\S+ ?%?$)|(?<![^\W_])(?:minus|negative|سالب|ناقص) )({RUN})")
_MINUS_AFTER = re.compile(rf"(?<![\d.,])({RUN}) ?{_DASH}\s*$")  # "5-", when nothing follows
_OF_A_HUNDRED = re.compile(rf"(?<![\d.,])({RUN}) ?(?:[%\u066a]|per ?cent|(?:ب|في ?)ال(?:مي[هة]|م[اي]?ئ[هة]))")
_DOCUMENT = re.compile(r"(?<![^\W_])(?:po|lpo|pr|rfq|inv|invoice|ref)[ .:#]{1,3}\d+(?![.,]?\d)|#\d")  # "PO 12345", but not "PO 50,000"
# Commas stand between whole groups of three, a dot before the decimals. "7,5", "1,000,50" and "50.000" can be read in two ways.
# "0551234567" is a phone number or a code.
_CLEAR = re.compile(r"(?![1-9]\d{0,2}\.\d{3}$|0\d{3})(?:\d+|[1-9]\d{0,2}(?:,\d{3})+)(?:\.\d+)?")
MAX_DIGITS = 15  # a float keeps this many as typed; a longer number would be rounded
_DOTS_AS_GROUPS = re.compile(r"[1-9]\d{0,2}(?:\.\d{3})+")


def detect_language(text: str, fallback: str = "en") -> str:
    ar, lat = len(_AR.findall(text)), len(_LAT.findall(text))
    if ar == 0 and lat == 0:
        return fallback
    return "ar" if ar >= lat else "en"


def clean_untrusted(text: Any, limit: int) -> tuple:
    """(clean text, injection hits). The text is data: stripped of invisible characters and capped."""
    if not isinstance(text, str):
        return "", []
    clean, _ = strip_controls(text)
    clean = clean[:limit]
    return clean, instruction_hits(comparison_copy(clean))


def _norm(text: str) -> str:
    return " ".join(_WORD.findall(comparison_copy(text).replace("'", "").replace("\u2019", "")))


_OPENS = re.compile(r"(?:(?:is|are) (?:it|that|this|there|you|we|they)"
                    r"|(?:do|does|can|could|will|would|should|may) (?:you|i|we|they)"
                    r"|(?:what|which|who|when|where|why|how) (?:is|are|do|does|did|can|should|much|many|long)"
                    r"|هل|ماذا|لماذا|ما (?:هو|هي)) ")


def question_mark(text: str) -> bool:
    """The text holds a question mark, Latin (any width) or Arabic."""
    marks = comparison_copy(text)
    return "?" in marks or "\u061f" in marks


def asks(text: str) -> bool:
    """The message is a question: it holds a question mark, or opens like one ("is that right", "do you ..."). "is" opens
    a question, but for a name typed "IS Trading"."""
    n = _norm(text)
    return (question_mark(text) or bool(_OPENS.match(n))
            or n.split()[:1] == ["is"] and not text.lstrip().startswith("IS "))


_FOLLOWS = {"is": ("it", "that", "all"), "you": ("thank",)}  # "that is right" is a statement; "yes, is that right" asks
_FILLER = {"thats", "that", "is", "it", "all", "please", "thanks", "thank", "you", "هذا", "كله", "شكرا"}


def plain_yes_no(text: str) -> Optional[bool]:
    """True or False when the whole message is a yes ("yes, that's right") or a no; None for anything more, so
    "no, 3 branches" is a correction and not a refusal, and "is that right?" is a question and not a yes."""
    if asks(text):
        return None
    said = _norm(text).split()
    if any(t in _FOLLOWS and before not in _FOLLOWS[t] for before, t in zip(["", *said], said)):
        return None
    toks = [t for t in said if t not in _FILLER]
    if toks and all(t in YES or t in ("right", "صحيح", "مضبوط") for t in toks):
        return True
    if said and all(t in NO for t in said):  # only no words: "no, that's all" may mean that nothing has to change
        return False
    return None


# A phrase counts from the start of a word ("مش عارفة"), a single word only whole ("Skipper" and "التخطيط" are names), and
# either one also after the Arabic "and" or "so" that is joined to it. "أي" after it is "any", and not the "yes" of `YES`.
_UNKNOWN = re.compile(r"(?:^| )[\u0648\u0641]?(?:(?:" + "|".join(p for p in UNKNOWN if " " in p) + r")[^\W_]*"
                      r"|(?:" + "|".join(p for p in UNKNOWN if " " not in p)
                      + r"|skipp(?:ed|ing)|(?:ا|ن|سا|لن)?تخطي(?:ه|ها)?)(?= |$))(?: اي(?= ))?")


def is_unknown(text: str) -> bool:
    """The text says "I don't know", "skip" or "later", alone or beside something else (`answers_too`)."""
    return bool(_UNKNOWN.search(_norm(text)))


_OVER = re.compile(r"\+|\b(?:over|above|exceed\w*|(?:more|greater|higher) than|or more)\b|اكثر|اكبر|فوق|تجاوز|يزيد|تزيد"
                   r"|\b(?:plus|زا[يئ]د|بلس)\b(?! \d)")  # "100 plus", but not "100 people plus 3 branches"


def over(text: str) -> bool:
    """The text says "more than" a number: "100+", "over 100", "100 or more". The bare number is not that."""
    return bool(_OVER.search(comparison_copy(text)))


def number_copy(text: str) -> str:
    """`comparison_copy` with the Arabic thousands and decimal marks as "," and ".", and the Arabic comma inside a number as ","."""
    return re.sub(r"(?<=\d)\u060c(?=\d)", ",", comparison_copy(text).replace("\u066c", ",").replace("\u066b", "."))


def number(run: str) -> Optional[float]:
    """The number a run of digits and marks stands for, or None when its marks do not say which one, or when it has more digits
    than can be kept: it is never guessed and never rounded."""
    return float(run.replace(",", "")) if _CLEAR.fullmatch(run) and sum(map(str.isdigit, run)) <= MAX_DIGITS else None


def numbers(text: str) -> list:
    return [n for run in _NUM.findall(number_copy(text)) if (n := number(run)) is not None]


def unclear_number(text: str) -> str:
    """The first number whose comma, dot or space may be a decimal or a thousands mark, or "". A date (1.5.2026) is not one."""
    copy = number_copy(text)
    return next((m[0] for m in _RUN.finditer(copy) if number(m[0]) is None
                 and ("," in m[0] or _DOTS_AS_GROUPS.fullmatch(m[0]) or _SPACED.match(copy, m.start()))), "")


def long_number(text: str) -> bool:
    """The text has a number with more digits than `number` can keep."""
    return any(sum(map(str.isdigit, run)) > MAX_DIGITS for run in _RUN.findall(number_copy(text)))


def _passed_over(text: str) -> bool:
    """The text has a number that `number` does not read and that is no date (1.5.2026): a message is never read without it."""
    return any(number(run) is None and run.count(".") < 2 for run in _RUN.findall(number_copy(text)))


def below_zero(text: str) -> set:
    """The numbers the text states with a minus: "-5", "minus 5" and "5-" are not 5."""
    copy = number_copy(text)
    return {number(run) for run in _BELOW_ZERO.findall(copy) + _MINUS_AFTER.findall(copy)}


def no_limit(q: Question, text: str) -> set:
    """The numbers of the text that cannot be the limit `q` asks for: one below zero, and for an amount also a percent."""
    return below_zero(text) | ({number(run) for run in _OF_A_HUNDRED.findall(number_copy(text))} if q.id != "q_discount_threshold" else set())


@lru_cache(maxsize=4096)
def _flat(c: str) -> str:
    copy = number_copy(c)
    return "," if copy == "\u060c" else copy if len(copy) == 1 else "_"


@lru_cache(maxsize=16)
def number_spans(text: str) -> tuple:
    """(start, end) in `text` itself of every number as typed."""
    return tuple(m.span() for m in _RUN.finditer("".join(map(_flat, text))))


# Everyday names of a country or a kind of business, beside the full label and the code of the question list.
_ALSO = {"sa": ("saudi", "ksa", "السعودية"), "ae": ("uae", "emirates", "الإمارات"),
         "trading_distribution": ("trading", "wholesale", "wholesaler", "import", "importer", "distribution", "distributor", "تجارة", "تجارية",
                                  "جملة", "استيراد", "توزيع", "موزع", "مستورد"),
         "retail": ("retailer", "store", "محل", "متجر", "تجزئة"),
         "restaurant": ("cafe", "café", "coffee shop", "مطعم", "مقهى", "كافيه"), "services": ("service", "agency", "خدمات", "وكالة"),
         "manufacturing": ("manufacturer", "تصنيع"),
         "other": ("something else", "none of these", "none of them", "غير ذلك", "شيء آخر", "نشاط آخر")}


@lru_cache(maxsize=256)
def _name_in(label: str) -> re.Pattern:
    """Finds a normalised label as whole words ("wholesaler" does not name "sa"); an English plural and the Arabic
    prefixes for and, in, by, for, as and the are allowed."""
    return re.compile(rf"(?:^| )[\u0648\u0641\u0628\u0644\u0643]{{0,2}}(?:\u0627\u0644)?{re.escape(label)}s?(?= |$)")


def _option_names(q: Question, value: Any) -> set:
    """Every name of one option, normalised: its value, its labels and its everyday names."""
    labels = next(names for v, names in q.options if v == value)
    return {n for x in (value, labels.get("ar", ""), labels.get("en", ""), *_ALSO.get(value, ())) if (n := _norm(str(x)))}


# Short messages that hold a yes or a no word and answer neither.
_NO_ANSWER = re.compile(r"(?:^| )(?:dunno|maybe|perhaps|probably|no (?:comment|problem|worries|doubt|question|matter|preference)|not (?:no|false)"
                        r"|ربما|يمكن|ممكن|لا علم|لا شك|مش دلوقتي|(?:ليه|ليش|لم|لما) لا"
                        r"|(?:لا (?:نعرف|افهم|يهم|باس|مشكل)|(?:مش|مو) (?:فاهم|صحيح|مضبوط|مظبوط|بالضبط|اوي|قوي|كتير|كثير|دا[يئ]م|مهم"
                        r"|مشكل|فارق))[^\W_]*)(?= |$)")
_PART = re.compile(r"[^,;:.!?\n،؛؟]+[?؟]?")
_NOT = re.compile(r"(?:^| )(?:not|never|cannot|no longer|(?:is|are|do|does|did|was|were|ca|wo)nt|مش|مو|ليس|ليست|لسنا"
                  r"|غير(?! الي )|لا (?!نحن )[نيت][^\W_]+)(?= |$)|^(?:(?:احنا|نحن) )?ما [نيت]")
_ONLY = re.compile(r"(?:^| )(?:only|just|outside|فقط|بس|الا|سوي|خارج)(?= |$)")  # "we don't sell outside Egypt" is Egypt

# "We left Egypt", "anyone but the owner", and "outside" without a "not" beside it.
_AWAY = re.compile(r"(?:^| )(?:left|leaving|moved from|closed|except|excluding|(?<!no one )(?<!nobody )(?<!none )but|تركنا|غادرنا|خرجنا|اغلقنا|قفلنا"
                   r"|عدا|باستثناء)(?= |$)")
_OUTSIDE = re.compile(r"(?:^| )(?:outside|خارج|الا|سوي)(?= |$)")
# A yes or a no beside one of these is about another time.
_NOT_NOW = re.compile(r"(?:^| )(?:next|soon|almost|progress|pending|was|were|قريبا?|بعدين|(?:ال)?(?:جاي|قادم)[هة]?)(?= |$)")

# What stands beside a no. A word of `_BUT` says the thing itself ("no, we are", "لا، عندنا"), so it needs a "not" as well.
_BUT = set("we i it they there are is am do does did have has its thats weve theyre registered include included inclusive always sometimes usually"
           " often mostly all both everything already still right active نحن احنا انا عندنا عندي لدينا لدي مسجل مسجلين مسجلون مسجله تسجيل نسجل"
           " شامل شامله تشمل يوجد توجد موجود موجوده فيه نستخدمها دايما دائما احيانا غالبا الكل كله كلها".split())
_NO_BUT = re.compile(r"(?:^| )(?:no (?:issues?|objections?|harm|of course)|dont (?:worry|mind)|لا (?:[نيت]?مانع|يمنع|اعتراض|تقلق)"
                     r"|(?:لا|ما) (?:زال|زلنا|[نيت]زال)|(?:not|never|longer) (?:unregistered|without|exclu\w+)|(?:مش|مو|ليس|لسنا) (?:غير|بدون))(?= |$)")
_PAUSED = re.compile(r"(?:^|\s)(?:no|لا|كلا)\s*[،,.;؛:!\-]+\s*(?!نحن)[نيت]")  # "لا، نصدر" is not "لا نصدر"
_TWO_WORDS = re.compile(r"\b(?:are|(?<!we )were|is|do|does|have) not\b")  # "no, we are not" has the length of "no, we aren't"
# At these questions a wrong No takes the tax out of the plan, so every word beside the no must be one of `_BUT` or of these.
_VAT = ("q_vat_registered", "q_prices_include_vat")
_BESIDE_NO = set("not never dont doesnt arent isnt havent hasnt yet really currently now longer thanks thank you sorry vat tax unregistered without"
                 " excluded excluding exclusive"
                 " شكرا عفوا اسف للاسف بعد لسه لسا حاليا الان الحين ليس ليست لسنا غير لم ما بدون ضريبه الضريبه".split())


def _stays_no(q: Question, n: str, text: str) -> bool:
    """The words beside the no leave it one: "no thanks" and "no, not yet" do, "no, registered" and "لا مانع" do not."""
    beside = set(n.replace("\u0629", "\u0647").split()) - NO
    denied = _NOT.search(n) or beside & {"havent", "hasnt", "لم", "ما"}
    return (bool(denied or not beside & _BUT) and not _NO_BUT.search(n) and not _PAUSED.search(comparison_copy(text))
            and (q.id not in _VAT or beside <= _BUT | _BESIDE_NO))


def _says(text: str, name: str) -> bool:
    """The text states the option `name`: not in a question ("Do you support Egypt?") and not beside a "not" ("not the
    owner", "the owner does not"). "Not only Egypt" and "Egypt, not Dubai" state it."""
    asked, parts = asks(text), []
    for part in _PART.findall(text):
        n = _norm(part)
        if m := _name_in(name).search(n):
            rest = n[m.end():]
            n = n[:m.end()] + ("" if rest.startswith((" not ", " مش ", " مو ")) else rest)
            unsaid = not _ONLY.search(n) if _NOT.search(n) else _OUTSIDE.search(n)
            parts.append(not (asked and asks(part)) and not unsaid and not _AWAY.search(n))
    return any(parts) or not parts and bool(_name_in(name).search(_norm(text)))


# "We run a restaurant in Doha" names the business. "We sell to restaurants", "a barber shop" and "we closed our shop" only
# mention one: beside the name, code takes these words and a place behind it, and nothing else.
_BUSINESS_WORDS = set("we i it its is are am were im this our my the a an one and or company business firm owner run own have operate"
                      " manage do in small family hi hello yes well ok"
                      " نحن احنا انا عندنا عندي لدينا لدي ندير نملك نمتلك نشغل شركه شركتنا مؤسسه مشروع مشروعنا نشاط نشاطنا هي هو عباره عن"
                      " نعمل نشتغل في او و صغير صغيره عائلي".split())
_PLACE = {"in", "at", "with", "based", "near", "called", "في", "مع", "اسمه", "اسمها"}


def _business(q: Question, text: str) -> Optional[str]:
    n = _norm(text).replace("\u0629", "\u0647")  # the two are typed interchangeably at the end of a word
    names = {x.replace("\u0629", "\u0647"): v for v, _ in q.options for x in _option_names(q, v)}
    if asks(text) or n not in names and (_NOT.search(n) or re.search(r"\b(?:we|i|it) (?:were|was)\b", n)):
        return None
    named = set()
    for x in sorted(names, key=len, reverse=True):  # "coffee shop" before "shop"
        found = re.sub(rf"(?:^| )\u0648?(?:\u0627\u0644)?{re.escape(x)}[s\u0627]?(?= |$)", " *", n)
        named |= {names[x]} if found != n else set()
        n = found
    before, _, after = n.rpartition("*")
    rest = after.split()
    while rest and rest[0] in _BUSINESS_WORDS - _PLACE:
        rest.pop(0)
    plain = all(t in _BUSINESS_WORDS or t == "*" or t.isdigit() for t in before.split())
    return named.pop() if len(named) == 1 and plain and (not rest or rest[0] in _PLACE or rest[0].startswith("بال")) else None


# "50 thousand" is not 50, "2 months" is not 2 days and "not 3" is not 3: the question is asked again. `_norm` has made "آ" and "أ" "ا".
_NOT_BARE = re.compile(r"^(?:not|مش|مو) (?=\d)|(?:^| )(?:k|hundreds?|thousands?|grand|lakhs?|lacs?|crores?|m|mn|millions?|bn|billions?|half|weeks?|months?|years?"
                       r"|(?:و|ب)?(?:ال)?(?:مي[هة]|م[اي]?ئ[هة]|الف|الاف|تلاف|الفين|مليون|مليونين|ملايين|مليار|نص|نصف|اسبوع|اسبوعين|اسابيع"
                       r"|شهر|شهرين|شهور|اشهر|سن[هة]|سنتين|سنين|سنوات))(?= |$)")

_PERCENT = re.compile(r"(?:^| )(?:ب|في?) ?ال(?:مي[هة]|م[اي]?ئ[هة])(?= |$)")  # "10 بالمية" is ten percent, and "5 مية" five hundred


def parse_deterministic(q: Question, text: str) -> Optional[dict]:
    """A {key: value} dict when a simple rule decides the answer unambiguously, else None (ask the model)."""
    if q.id == "q_sector":
        return {q.id: v} if (v := _business(q, text)) else None
    n = _norm(text) if q.type != "boolean" else _TWO_WORDS.sub("dont", _norm(text))
    toks = n.split()
    if q.type == "boolean" and (whole := plain_yes_no(text)) is not None:
        return {q.keys[0]: whole}
    if q.type == "boolean" and 0 < len(toks) <= 3 and not asks(text) and not _NO_ANSWER.search(n) and not _NOT_NOW.search(n):
        yes, no = any(t in YES for t in toks), any(t in NO for t in toks)
        if yes != no and (not _NOT.search(n.replace("why not", "")) if yes else _stays_no(q, n, text)):  # "not correct", "yes, not really"
            return {q.keys[0]: yes}
    elif q.type == "choice":
        hits = ([v for v, _ in q.options if n in _option_names(q, v)]  # "50-100" is not also "100+"
                or [v for v, _ in q.options if any(_name_in(x).search(n) for x in _option_names(q, v))])
        if (len(hits) == 1 and (not str(hits[0]).endswith("+") or over(text))  # "100" does not say "100+"
                and any(_says(text, x) for x in _option_names(q, hits[0]))):
            return {q.keys[0]: hits[0]}
    elif q.type in ("integer", "number"):
        nums = numbers(text)
        if q.id == "q_discount_threshold":
            n = _PERCENT.sub("", n)
        if (len(nums) == 1 and (q.type == "number" or nums[0].is_integer()) and not unclear_number(text) and not _passed_over(text)
                and not (no_limit(q, text) or _DOCUMENT.search(number_copy(text)) if q.type == "number" else below_zero(text))
                and not asks(text) and not _NOT_BARE.search(n)):
            return {q.keys[0]: int(nums[0]) if q.type == "integer" else nums[0]}
    return None


# Words that add nothing beside "I don't know": "sorry, I really don't know yet". One that is missing here only means that
# the question is asked again.
_FILLERS = set("i we really just honestly sorry please this that it question now yet today maybe me ask well ill will tell"
               " ok okay thanks thank you and or then the to at moment next answer about inshallah still hmm lets dunno"
               " احنا يعني طيب ممكن خلينا لسه لسا بعد للحين"
               " هذا هذه السؤال الان الحين دلوقتي حاليا اليوم والله ان شاء الله بس انا نحن او يمكن ربما شكرا من فضلك لو سمحت اسف عفوا"
               " معلش تمام صراحه صراحة بصراحه بصراحة شيء شي عن".split())


# "I'm not sure", "I have no idea", "no idea at all", "for now": words that only open or close the phrase. Read before the
# punctuation goes, so "I am, not sure" stays a yes beside a doubt.
_BESIDE = re.compile(r"\b(?:(?:i['\u2019]?m|i am) +(?=(?:really +|still +)?not sure)|i have +(?=(?:really +)?no idea)|for +(?=now\b))"
                     r"|(?<=no idea) +at all\b", re.I)


def answers_too(text: str) -> bool:
    """Beside "I don't know" the text says something more: "yes, not sure when", "registered, number later". The usual
    setting could then be the opposite of what the owner said, so every word that is not a mere filler counts."""
    rest = _UNKNOWN.sub(" ", _norm(_BESIDE.sub("", text))).split()
    # "this one" and "that one" name the question; "one" by itself is a number
    return any(t not in _FILLERS and not (t == "one" and before in ("this", "that")) for before, t in zip(["", *rest], rest))


_LEAD = {"in", "the", "we", "are", "it", "is", "its", "our", "a", "by", "في", "نحن", "هي", "هو"}


def plain_choice(q: Question, text: str) -> bool:
    """The message is only the name of the one option it names ("in Egypt"); "not in Egypt" and "leaving Egypt" are more."""
    rest, read = _norm(text), parse_deterministic(q, text) if q.type == "choice" else None
    if read is None:
        return False
    for x in sorted(_option_names(q, read[q.keys[0]]), key=len, reverse=True):  # "saudi arabia" before "saudi"
        rest = _name_in(x).sub(" ", rest)
    return set(rest.split()) <= _LEAD


def grounded(q: Question, values: dict, text: str) -> bool:
    """Free-text and numeric values must appear in what the owner wrote; models may not invent them."""
    if q.type in ("text", "text_pair"):
        hay = _norm(text)
        return all(_norm(str(v)) in hay for v in values.values())
    if q.type in ("integer", "number"):
        have = numbers(text)
        return all(float(v) in have for v in values.values()) and not (q.type == "number" and no_limit(q, text) & set(values.values()))
    return True
