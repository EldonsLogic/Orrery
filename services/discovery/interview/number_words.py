"""The numbers a text states, each as one phrase with its place: in digits ("75,000"), in digits with a word ("1.5 million") and
in words, English or Arabic ("one hundred and fifty thousand", "مية وخمسين ألف") (WEB-062).

A phrase is read whole or not at all. One that can be read in two ways ("one million five hundred", "50 to 60 thousand") has no
value, and its place is still known: then nobody can point at a part of it, and the question is asked again. No model is called
here, and every sum and product is an exact decimal."""
from __future__ import annotations

import re
from decimal import Decimal
from functools import lru_cache
from typing import NamedTuple, Optional

from connectors.sanitise import comparison_copy

from .number_spelling import BEFORE_ONE, COUNTS, ORDINARY, SIGNERS, cuts, near_scale

# A number as typed: its whole run of digits, commas and dots, and of groups of three after a space or an apostrophe ("50 000"),
# so that it is never cut short ("1,000SAR" is not 1).
_GROUP = r"(?:[ '\u2019\u00b7_]| , ?)\d{3}(?!\d)"
RUN = rf"(?:(?<!\d)\d{{1,3}}(?:{_GROUP})+(?:[.,]+\d+)*|(?!(?<!\d)\d{{1,3}}{_GROUP})\d(?:[.,]*\d)*)"
# Commas stand between whole groups of three, a dot before the decimals. "7,5", "1,000,50" and "50.000" can be read in two ways.
# "0551234567" is a phone number or a code.
_CLEAR = re.compile(r"(?![1-9]\d{0,2}\.\d{3}$|0\d{3})(?:\d+|[1-9]\d{0,2}(?:,\d{3})+)(?:\.\d+)?")
MAX_DIGITS = 15  # a float keeps this many as typed; a longer number would be rounded
PERCENT_AFTER = re.compile(r"\s*(?:[%\u066a]|per ?cent|pct\b|(?:ب|في ?)ال(?:مي[هة]|م[اي]?ئ[هة]))")


def number_copy(text: str) -> str:
    """`comparison_copy` with the Arabic thousands and decimal marks as "," and ".", and the Arabic comma inside a number as ","."""
    return re.sub(r"(?<=\d)\u060c(?=\d)", ",", comparison_copy(text).replace("\u066c", ",").replace("\u066b", "."))


def number(run: str) -> Optional[float]:
    """The number a run of digits and marks stands for, or None when its marks do not say which one, or when it has more digits
    than can be kept: it is never guessed and never rounded."""
    return float(run.replace(",", "")) if _CLEAR.fullmatch(run) and sum(map(str.isdigit, run)) <= MAX_DIGITS else None


def _table(rows: dict) -> dict:
    return {w: n for n, words in rows.items() for w in words.split()}


# The words as `_tokens` compares them: "ه" for "ة", "ي" for "ى", a bare alef.
_ONES = _table({
    1: "one single واحد واحده", 2: "two اثنان اثنين اتنين ثنتين", 3: "three ثلاثه ثلاث تلاته تلات", 4: "four اربعه اربع", 5: "five خمسه خمس",
    6: "six سته ست", 7: "seven سبعه سبع", 8: "eight ثمانيه ثماني ثمان تمانيه تمن تمان", 9: "nine تسعه تسع"})
_TEENS = _table({
    10: "ten عشره عشر", 11: "eleven حداشر احداشر", 12: "twelve اتناشر اطناشر اثناشر", 13: "thirteen تلتاشر تلاتاشر تلطاشر ثلطعش ثلاثطعش",
    14: "fourteen اربعتاشر اربعطاشر اربعطعش", 15: "fifteen خمستاشر خمسطاشر خمسطعش", 16: "sixteen ستاشر سطاشر سطعش",
    17: "seventeen سبعتاشر سبعطاشر سبعطعش", 18: "eighteen تمنتاشر تمنطاشر ثمنطعش", 19: "nineteen تسعتاشر تسعطاشر تسعطعش"})
_BEFORE_TEN = _table({1: "احد احدي", 2: "اثنا اثني اثنتا اثنتي"})  # only in "احد عشر": "الاحد" is Sunday
_TENS = _table({
    20: "twenty عشرين عشرون", 30: "thirty ثلاثين ثلاثون تلاتين", 40: "forty fourty اربعين اربعون", 50: "fifty خمسين خمسون",
    60: "sixty ستين ستون", 70: "seventy سبعين سبعون", 80: "eighty ثمانين ثمانون تمانين", 90: "ninety ninty تسعين تسعون"})
_HUNDREDS = {**_table({100: "ميه مئه مائه ميت", 200: "ميتين ميتان ميتي مئتين مئتان مئتي مائتين مائتان مائتي"}),
             **{f"{one}{hundred}": n * 100 for n, ones in {3: "ثلاث ثلث تلات تلت", 4: "اربع ربع", 5: "خمس", 6: "ست", 7: "سبع", 8: "ثمان ثمن تمان تمن",
                                                           9: "تسع"}.items() for one in ones.split() for hundred in ("ميه", "مئه", "مائه", "ميت")}}
# A whole number in one word: the Arabic dual ("فرعين" is two branches).
_WHOLE = _table({2: "فرعين فرعان مخزنين مخزنان مستودعين مستودعان يومين يومان"})
_HUNDRED = {"hundred", "hundreds", "hundered", "hunderd"}
_SCALES = _table({
    1000: "k thousand thousands thousend grand الف الفا الاف الوف تلاف", 10 ** 5: "lakh lakhs lac lacs", 10 ** 7: "crore crores",
    10 ** 6: "m mn mln mio million millions milion millon مليون مليونا ملايين", 10 ** 9: "bn billion billions مليار مليارا مليارات",
    10 ** 12: "trillion trillions تريليون", 12: "dozen دسته درزن"})
_TWO_SCALES = _table({1000: "الفين الفان الفي", 10 ** 6: "مليونين مليونان مليوني", 10 ** 9: "مليارين ملياران"})
_ALONE = set("thousand million billion trillion lakh crore dozen الف مليون مليار تريليون دسته".split())  # "a million" and "مليون" are 1,000,000
_PARTS = {**_table({"0.5": "half نصف نص ½", "0.25": "quarter ربع ¼"}), "¾": "0.75"}
_FRACTIONS = set("quarters third thirds fifth tenth ارباع ثلث ثلثي ثلثين".split())  # "three quarters of a million" is not read
_POINT = {"point", "فاصل", "فاصله"}
_AND, _TO = {"and", "&", "و"}, {"or", "to", "till", "until", "او", "الي", "حتي", "ولا"}
_WORD_BEFORE = re.compile(r"(?:\d|([^\W\d_]+))[\s\-]*$")
_NEAR_COUNT = cuts(w for table in (_ONES, _TEENS, _TENS, _HUNDREDS) for w in table
                   if len(w) > 3 and (w.isascii() or table in (_TENS, _HUNDREDS)))  # "fivty thousand", "خمسن ألف"
_ORDINAL = re.compile(r"second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|\w+(?:ieth|teenth|teen)")
# Words written together: "fivehundred", "onehundredandfifty".
_TOGETHER = sorted((w for w in (*_ONES, *_TEENS, *_TENS, *_HUNDRED, *_SCALES, "and") if w.isascii() and len(w) > 2 and w[-1] != "s"), key=len, reverse=True)
_GLUED, _PIECE = re.compile(rf"(?:{'|'.join(_TOGETHER)}){{2,}}"), re.compile("|".join(_TOGETHER))
_LOOSE = re.compile(r"(?:[\s\-]+[^\W\d_]+){0,2}[\s\-]+")  # what may stand between "fifty" and its "thousand"
# "above fifty thousand and ten branches" are two numbers: nobody has thousands of these. People and orders may be thousands.
_COUNTED = set("branch branches warehouse warehouses store stores shop shops location locations day days week weeks month months year years"
               " فرع فروع فرعا مخزن مخازن مستودع مستودعات محل محلات متجر متاجر يوم ايام يوما شهر اشهر شهور شهرا اسبوع اسابيع سنه سنوات سنين".split())
_MANY = set("employee employees staff people person persons worker workers customer customers supplier suppliers item items order orders"
            " موظف موظفين موظفا موظفون شخص اشخاص عامل عمال عميل عملاء مورد موردين صنف اصناف طلب طلبات".split())
_FOR = re.compile(r"(?:^|\s)(?:for\s|لل)")  # "50,000 for sales plus 20,000 for purchases" are two amounts
# "ال" and "ب" may be joined to the number ("الخمسين ألف", "بمية ألف"), and so may "ل" ("من خمسين لمية"). These are other words with
# a prefix: "I am not", "the lady", "a list", "everyone", "Monday".
_NO_PREFIX = {"ست", "سته", "واحد", "واحده", "اثنين", "اثنان", "اتنين", "ثلث", "ربع", *_WHOLE}
# Something is taken away from the amount: "a million riyals less ...", "a million, less ...", "مليون ريال إلا ...". "إلا" and "but" may
# also begin an exception ("إلا أنا", "but we also sell"), and after a comma "less" may begin a sentence ("less is fine").
_LESS = re.compile(r"(?P<between>(?:\s*[^\s\d,;:!?\u061b\u061f]+(?:\s+[^\s\d,;:!?\u061b\u061f]+){0,5})??)(?:\s+|(?=\+)|(?P<apart>\s*[,;(\u061b\u2010-\u2015-]\s*(?:(?:and|but)\s+|و ?)?|\s+(?:and|but)\s+))"
                   r"(?:(?P<sure>less(?! than)|minus|ناقص[اهة]?|[يت]نقص|short of|shy of|tak(?:e|en|ing) (?:away|off)|(?:deduct|subtract)(?:ed|ing)?)"
                   r"|(?P<more>plus|\+|and another|زائد|زايد)|الا|but|except|without|بدون|من غير)(?:(?<=\+)|(?![^\W_]))\s*")
_ENDED = re.compile(r"[^\W\d_]{3}\.(?!\S)")  # a sentence ends between them
_OFF = re.compile(r"(?:the |any |our |a )?(?:discounts?|vat|tax|taxes|fees?|returns?|costs?)(?![^\W_])")
# "but 10% discounts" and "but one manager can sign" are rules of their own.
_OWN_RULE = re.compile(rf"(?:{PERCENT_AFTER.pattern})?\s+(?:discounts?|vat|tax|ضريب[هة]|خصم|of us|of them)(?![^\W_])")
_WHOLE_OF = {"of", "the", "my", "our", "his", "her", "their", "this", "that", "these", "those", "hour", "hours", "ساعه"}  # "less half the orders" is no half million
_LESS_BEFORE = re.compile(r"(?<![^\W_])(?:(?:less|short of|shy of|الا)(?: an?)?|under an?) $")
_MONEY = re.compile(r"\s*(?:riyals?|rials?|dirhams?|pounds?|dollars?|euros?|sar|aed|egp|qar|usd|eur|sr|qr|dhs?|le|ريالا?|درهما?|جنيها?|دولارا?|[$€£]|(?:ر|د|ج)\.? ?[سقام])\.?")
_BIT = re.compile(r"(?:ال(?:ربع|ثلث|نصف?|خمس|عشر)|a (?:bit|little|few|couple|touch)|شوي[هة]?|شويا|قليلا?|بسيط|كام|كم|حاج[هة]|شي)(?![^\W_])")
_LIST_NUMBER = re.compile(r"1?\d[.)]\s+\S")
_WORD = re.compile(rf"(?P<run>{RUN})|[^\W\d_]+|[&¼½¾]")
_NEXT = re.compile(r"[\s\-]*([^\W\d_]+)")
_BESIDE = re.compile(r"(?P<join>[ \t]*(?:ال)?)|(?P<hyphen>-)|(?P<comma>[ \t]*,[ \t]*)|(?P<dash>[ \t]*[\-\u2010-\u2015/][ \t]*)")
_KINDS = {**{w: ("one", n) for w, n in _ONES.items()}, **{w: ("teen", n) for w, n in _TEENS.items()}, **{w: ("ten", n) for w, n in _TENS.items()},
          **{w: ("before", n) for w, n in _BEFORE_TEN.items()}, **{w: ("hundreds", n) for w, n in _HUNDREDS.items()},
          **{w: ("whole", n) for w, n in _WHOLE.items()}, **{w: ("hundred", 100) for w in _HUNDRED}, **{w: ("scale", n) for w, n in _SCALES.items()},
          **{w: ("scales", n) for w, n in _TWO_SCALES.items()}, **{w: ("part", Decimal(n)) for w, n in _PARTS.items()},
          **{w: ("fraction", 0) for w in _FRACTIONS}, **{w: ("point", 0) for w in _POINT}, **{w: ("and", 0) for w in _AND}, **{w: ("to", 0) for w in _TO},
          "oh": ("typo", 0), "a": ("a", 0), "an": ("a", 0), "of": ("of", 0)}


_COUNTING = {w for w, (kind, _) in _KINDS.items() if kind not in ("and", "to", "a")}


class Phrase(NamedTuple):
    start: int              # its place in the text itself
    end: int
    at: int                 # and in the copy that is read
    to: int
    value: Optional[float]  # None when it can be read in two ways or has too many digits
    typed: bool             # digits alone, without a word


class _Part(NamedTuple):
    value: Optional[Decimal]  # None when it is not read
    scale: int                # its last "thousand" or "million", or 0
    to: int                   # the token after it
    digits: bool = False      # it opens with digits
    hundreds: bool = False    # it has a "hundred"


_NEAR_TENS = cuts(w for table in (_TEENS, _TENS, _HUNDREDS) for w in table if len(w) > 4 + (table is _HUNDREDS))


@lru_cache(maxsize=2048)
def _misspelt(word: str) -> bool:
    """`word` is nearly "thousand" or "fifty": "thousnd", "fivty five thousand"."""
    return near_scale(word) or 4 < len(word) < 12 and word not in ORDINARY and not _ORDINAL.fullmatch(word) and not _NEAR_TENS.isdisjoint(cuts((word,)))


@lru_cache(maxsize=4096)
def _flat(c: str) -> str:
    copy = c if c in "¼½¾" else number_copy(c)
    return "," if copy == "\u060c" else copy


def _tokens(copy: str) -> list:
    """(kind, value, start, end, word, how it is joined to the one before) of every number, and of the words that join numbers."""
    out, last = [], 0

    def add(kind, value, start, end, word):
        nonlocal last
        beside = _BESIDE.fullmatch(copy, last, start) if out and start - last < 40 else None
        how = beside.lastgroup if beside else ""
        if how == "hyphen":  # "seventy-five" is one number, "5-10" is not
            how = "dash" if kind == out[-1][0] == "digits" else "join"
        out.append((kind, value, start, end, word, how))
        last = end

    for m in _WORD.finditer(copy):
        a, b, word = m.start(), m.end(), m[0]
        if m["run"]:
            n = number(word)
            value = None if n is None else Decimal(word.replace(",", ""))
            if copy[a - 1:a] == "." and not re.match(r"[^\W_]|[.,]", copy[max(0, a - 2):a - 1]):  # ".5 million"
                a, value = a - 1, Decimal(f"0.{word}") if word.isdigit() and n is not None else None
            add("digits", value, a, b, word)
            continue
        word = word.replace("ة", "ه").replace("ى", "ي")
        if word not in _KINDS and word[0] == "و":  # "وخمسين"
            kind = _KINDS.get(word[1:]) or next((_KINDS.get(word[len(p):]) for p in ("وال", "وب", "ول") if word.startswith(p)), None)
            if kind:
                add("and", 0, a, a + 1, "و")
                a, word = a + 1, word[1:]
        if word not in _KINDS and word[0] in "ابل":
            for front in ("ال", "لل", "ب", "ل"):
                rest = word[len(front):]
                percent = front == "ال" and _KINDS.get(rest) == ("hundreds", 100) and re.search(r"(?:^|\s)(?:في|ف)\s+$", copy[max(0, a - 6):a])
                if word.startswith(front) and rest in _KINDS and _KINDS[rest][0] not in ("and", "to", "before") and rest not in _NO_PREFIX and not percent:
                    if front in ("ل", "لل"):
                        add("to", 0, a, a + 1, "ل")
                    a, word = a + len(front), rest
                    break
        if word in _KINDS and not (len(word) == 1 and word.isascii() and re.match(r"\.[^\W\d_]", copy[b:b + 2])):  # the K of "K.S.A." is no thousand
            add(*_KINDS[word], a, b, word)
        elif len(word) <= 40 and _GLUED.fullmatch(word):
            for piece in _PIECE.finditer(word):
                add(*_KINDS[piece[0]], a + piece.start(), a + piece.end(), piece[0])
        elif _misspelt(word):
            add("typo", 0, a, b, word)
    return out


_NUMERIC = ("digits", "one", "teen", "ten", "before", "hundreds", "hundred", "whole", "scale", "scales", "part", "a")


class _Reader:
    """Reads the tokens of one text. A part is read from the token `i`; `_below_100` and the rest give None when none starts there."""

    def __init__(self, copy: str):
        self.copy, self.tokens = copy, _tokens(copy)

    def kind(self, i: int, joined: bool = True) -> str:
        """The kind of token `i`, or "" when there is none or (`joined`) something stands between it and the one before."""
        return self.tokens[i][0] if i < len(self.tokens) and (not joined or self.beside(i) == "join") else ""

    def beside(self, i: int) -> str:
        """How token `i` stands beside the one before: "join", "comma", "dash", or "" when they are apart."""
        return self.tokens[i][5] if i < len(self.tokens) else ""

    def value(self, i: int):
        return self.tokens[i][1]

    def after(self, i: int) -> str:
        """The word right after token `i`."""
        m = _NEXT.match(self.copy, self.tokens[i][3])
        return m[1].replace("ة", "ه").replace("ى", "ي") if m else ""

    def percent(self, i: int) -> bool:
        return bool(PERCENT_AFTER.match(self.copy, self.tokens[i][3]))

    def skip(self, i: int, *kinds: str) -> int:
        """The token after `i` when `i` is one of `kinds`, else `i`."""
        return i + 1 if self.kind(i) in kinds else i

    def _below_100(self, i: int, digits: bool = False) -> Optional[_Part]:
        kind = self.kind(i, False)
        english = bool(kind) and self.tokens[i][4].isascii()
        if kind == "digits" and digits and self.value(i) is not None and self.value(i) < 100 and self.value(i) % 1 == 0:
            return _Part(self.value(i), 0, i + 1)
        if kind == "ten":
            more = english and self.kind(i + 1) == "one" and self.tokens[i + 1][4].isascii()  # "twenty five"
            return _Part(Decimal(self.value(i) + (self.value(i + 1) if more else 0)), 0, i + 1 + more)
        if kind in ("one", "before"):
            if self.kind(i + 1) == "teen" and self.tokens[i + 1][4] in ("عشر", "عشره") and not english:  # "خمسة عشر"
                return _Part(Decimal(self.value(i) + 10), 0, i + 2)
            if kind == "one" and not english and self.kind(i + 1) == "and" and self.kind(i + 2) == "ten":  # "خمسة وعشرين"
                return _Part(Decimal(self.value(i) + self.value(i + 2)), 0, i + 3)
        return _Part(Decimal(self.value(i)), 0, i + 1) if kind in ("one", "teen") else None

    def _hundreds(self, i: int, base: int, digits: bool = False) -> _Part:
        """`base` hundreds have been read up to token `i`; "and fifty" may follow. In "one hundred and two hundred" it does not."""
        j = self.skip(i, "and")
        more = self._below_100(j, digits=True) if self.kind(j) else None
        apart = more and (self._listed(more, j > i) or base > 100 and self.percent(more.to - 1)
                          or self.kind(j) == "digits" and more.value < 10 and self.after(more.to - 1) in SIGNERS)  # "five hundred and 15 percent"
        if more and not apart and self.kind(more.to) != "hundred" and not (more.to - j == 1 and self.kind(j) == "one" and self.kind(more.to) == "hundreds"):
            return _Part(base + more.value, 0, more.to, digits, True)
        return _Part(Decimal(base), 0, i, digits, True)

    def _count(self, i: int) -> Optional[_Part]:
        """What stands in front of "thousand": "a hundred and fifty", "two and a half", "1.5", "one point five"."""
        kind = self.kind(i, False)
        if kind == "digits":
            n = self.value(i)
            if self.kind(i + 1) == "hundred":
                return self._hundreds(i + 2, n * 100, True) if n is not None and n < 10 and n % 1 == 0 else _Part(n and n * 100, 0, i + 2, True, True)
            part = _Part(None if self.kind(i + 1) == "scale" and self._marked(i) else n, 0, i + 1, True)
        elif kind == "hundreds":
            part = self._hundreds(i + 1, self.value(i))
        elif kind == "hundred" and self.tokens[i][4] != "hundreds" and not self._vague(i):
            part = self._hundreds(i + 1, 100)
        elif kind == "a" and self.kind(i + 1) == "hundred":
            part = self._hundreds(i + 2, 100)
        elif kind == "one" and self.kind(i + 1) in ("hundred", "hundreds") and self.value(i + 1) == 100:
            part = self._hundreds(i + 2, self.value(i) * 100)
        else:
            part = self._below_100(i)
            if part and self.kind(part.to) == "hundred":  # "fifteen hundred"
                part = _Part(part.value * 100, 0, part.to + 1, hundreds=True)
        if part is None:
            return None
        if self.kind(part.to) == "point" and self.kind(part.to + 1) in ("one", "digits"):
            j, tail = part.to + 1, ""
            while self.kind(j) == "one":
                j, tail = j + 1, tail + str(self.value(j))
            if not tail:
                j, tail = j + 1, self.tokens[j][4]
            known = part.value is not None and part.value % 1 == 0 and tail.isdigit()
            return _Part(part.value + Decimal(f"0.{tail}") if known else None, 0, j, part.digits)
        half = self._half(part.to)
        if half:
            sure = half[2] and part.value is not None and part.value % 1 == 0 and part.value % 100 != 0
            return _Part(part.value + half[0] if sure else None, 0, half[1], part.digits)
        return part

    def _half(self, i: int) -> Optional[tuple]:
        """("and a half" or "½" at token `i`, the token after it, it is sure). "two and half a million" is not: it goes on to "million"."""
        if self.kind(i) == "part" and self.tokens[i][4] in "¼½¾":
            return self.value(i), i + 1, True
        j = self.skip(i + 1, "a") if self.kind(i) == "and" else i
        if j == i or self.kind(j) != "part":
            return None
        to = self.skip(j + 1, "of")
        unsure = self.kind(to) == "a" and self.kind(to + 1) == "scale"
        return self.value(j), to + 1 if unsure else j + 1, not unsure

    def _marked(self, i: int) -> bool:
        """A mark right before the digits may belong to them: "AED.5 million", " ,5 million"."""
        a = self.tokens[i][2]
        return bool(re.search(r"[^\W_]\.$|(?:^|\s),$", self.copy[max(0, a - 2):a]))

    def _vague(self, i: int, behind: bool = False) -> bool:
        """The "thousand" at token `i` is not one thousand: "a few thousand", "hundreds thousand", "fivty thousand", "خمسن ألف".
        `behind`: a number stands a word or two in front, and only a word like "above" keeps the two apart."""
        if self.kind(i) and self.kind(i - 1, False) in ("hundred", "scale"):
            return True
        a = self.tokens[i][2]
        m = _WORD_BEFORE.search(self.copy[max(0, a - 24):a])
        word = (m[1] or "0").replace("ة", "ه").replace("ى", "ي") if m else ""
        bare = word[1:] if word[:1] == "و" else word
        if behind and word.isascii() and word not in BEFORE_ONE or {word, bare} & (COUNTS | _COUNTING) or _ORDINAL.fullmatch(word):
            return True
        return len(bare) > 3 and bare not in BEFORE_ONE and not _NEAR_COUNT.isdisjoint(cuts((bare,)))

    def _loose(self, to: int) -> int:
        """The token after a "thousand" that stands a word or two behind the number, when it is not one thousand: "fifty odd thousand", or 0."""
        k = to
        while self.kind(k, False) in ("and", "to", "a", "of"):
            k += 1
        found = self.kind(k, False) in ("scale", "hundred") and _LOOSE.fullmatch(self.copy, self.tokens[to - 1][3], self.tokens[k][2])
        return k + 1 if found and self._vague(k, True) else 0

    def part(self, i: int) -> Optional[_Part]:
        """One number with its own "thousand" or "million"."""
        kind = self.kind(i, False)
        if kind == "whole":
            return _Part(Decimal(self.value(i)), 0, i + 1)
        if kind == "scales":
            return self._scaled(_Part(Decimal(2), 0, i + 1), self.value(i))
        j = self.skip(i + 1, "a") if kind == "a" else i
        if kind == "part" or kind == "a" and self.kind(i + 1) == "part":  # "half a million"
            j = i + (kind == "a")
            to = self.skip(self.skip(j + 1, "of"), "a")
            return self._scaled(_Part(self.value(j), 0, to)) if self.kind(to) == "scale" else None
        if kind == "fraction" or kind in ("one", "digits") and self.kind(i + 1) == "fraction":  # "three quarters of a million"
            to = self.skip(self.skip(i + 1 + (kind != "fraction"), "of"), "a")
            return self._scaled(_Part(None, 0, to)) if self.kind(to) == "scale" else None
        bare = i + (kind == "a")
        if self.kind(bare, bare > i) == "scale" and self.tokens[bare][4] in _ALONE and (kind == "a" or not self._vague(i)):
            return self._scaled(_Part(Decimal(1), 0, bare + 1), self.value(bare))
        count = self._count(i)
        return self._scaled(count) if count else None

    def _scaled(self, count: _Part, scale: int = 0) -> _Part:
        value, to = count.value and count.value * (scale or 1), count.to
        while self.kind(to) == "scale":
            scale, to = self.value(to), to + 1
            value = value and value * scale
        half = self._half(to) if scale else None
        if half:  # "a million and a half", but not "a hundred thousand and a half"
            sure = half[2] and value is not None and count.value < 10 and count.value % 1 == 0
            return _Part(value + half[0] * scale if sure else None, scale, self.skip(half[1], "scale"), count.digits)
        return _Part(value, scale, to, count.digits, count.hundreds)

    def phrase(self, i: int) -> Optional[tuple]:
        """(value or None, the token after it) of the longest number that starts at token `i`. A misspelt word in it leaves it unread."""
        if self.kind(i, False) == "typo" and self.tokens[i][4] != "oh":  # "hundrd fifty thousand"
            found = (None, i) if self.kind(self.skip(i + 1, "and")) in _NUMERIC else None
        else:
            found = self._phrase(i)
        if found is None and self.kind(i, False) in ("hundred", "scale"):  # the "thousand" of "fivty thousand and ten"
            found = None, i + 1
            while self.kind(found[1]):
                found = None, found[1] + 1
        if found is None:
            return None
        value, to = found
        loose = self._loose(to) if to > i and (value is None or value < 1000) else 0
        if not loose and self.kind(to, to > i) != "typo":
            return found
        to = loose or to + 1
        while self.kind(to):
            to += 1
        return None, to

    def _phrase(self, i: int) -> Optional[tuple]:
        part = self.part(i)
        if part is None:
            return None
        if not part.scale:
            return self._lone(i, part)
        value, scale, to = part.value, part.scale, part.to
        while True:
            comma, near = self.beside(to) in ("comma", "dash"), bool(self.beside(to))
            j = to + (near and self.kind(to, False) == "and")
            more = self.part(j) if near and (j == to or self.kind(j)) else None
            if more is None or more.value is not None and more.value >= scale or not more.scale and self._apart(more, j > to, comma, value):
                break
            unsure = more.value is None or value is None or comma or not more.scale and scale > 1000
            value, scale, to = None if unsure else value + more.value, more.scale, more.to
            if not scale:
                break
        more = self.part(to + 1) if self.kind(to) in ("to", "point") and self.kind(to + 1) else None
        if more and (more.value is None or more.value < 1000) and not (self.kind(to) == "to" and self._counted(more.to - 1)):
            return None, more.to  # "a million or two", "fifty thousand point five", but not "fifty thousand or 2 managers"
        return value, to

    def _counted(self, last: int) -> bool:
        """The number that ends at token `last` counts something, or is a percent: it changes no amount."""
        return self.percent(last) or self.after(last) in _COUNTED | _MANY | SIGNERS or bool(_OWN_RULE.match(self.copy, self.tokens[last][3]))

    def _listed(self, more: _Part, joined: bool) -> bool:
        """`more` numbers the next line of a list: "1. 10K 2. 15%"."""
        return not joined and bool(_LIST_NUMBER.match(self.copy, self.tokens[more.to - 1][2]))

    def less(self, i: int, value: Optional[Decimal], to: int) -> tuple:
        """The number of the tokens `i` to `to` with what is taken away from it: "مليون إلا ربع" is 750,000, the rest is not read."""
        at = self.tokens[i + (self.kind(i, False) == "a")][2]
        if _LESS_BEFORE.search(self.copy[max(0, at - 24):at]):
            value = None
        m = _LESS.match(self.copy, self.tokens[to - 1][3])
        if not m:
            return value, to
        near, j, far = not m["between"] or bool(_MONEY.fullmatch(m["between"])), to, len(m["between"].split()) > 2
        if not near and (_ENDED.search(m["between"]) or m["more"] and (m["more"] == "+" or _FOR.search(m["between"]))):
            return value, to
        exception = not (m["sure"] or m["more"])
        while j < len(self.tokens) and self.tokens[j][2] < m.end():
            j += 1
        if j < len(self.tokens) and self.tokens[j][2] == m.end():
            taken = self.phrase(j)
            if taken:
                larger = None not in (value, taken[0]) and taken[0] >= value  # "but a million goes to Sara"
                last = taken[1] - 1  # "إلا 3 عملاء" and "but 10% discount" are exceptions, "but 10%" is taken away
                own = not self.percent(last) or m["more"] or _OWN_RULE.match(self.copy, self.tokens[last][3])
                apart = self._counted(last) and (far or not m["sure"] and own) or exception and (far or larger)
                return (value, to) if apart else (None, taken[1])
            j = self.skip(j + 1, "part", "fraction") - 1 if self.kind(j, False) == "a" else j
            if self.kind(j, False) in ("part", "fraction") and not (far and exception and self.after(j) in _WHOLE_OF):
                sure = near and not m["more"] and self.kind(j, False) == "part" and self.kind(to - 1, False) == "scale" and value == self.value(to - 1)
                sure = sure and not self.percent(j) and self.after(j) not in _WHOLE_OF | _COUNTED | _MANY and not self.after(j).startswith("ال")
                return value * (1 - self.value(j)) if sure else None, j + 1
        off = m["sure"] and (not m["apart"] or m["sure"] != "less" or _OFF.match(self.copy, m.end()))
        return None if near and (off or _BIT.match(self.copy, m.end())) else value, to

    def _apart(self, more: _Part, joined: bool, comma: bool, value: Optional[Decimal]) -> bool:
        """`more`, a number under a thousand after `value` ("fifty thousand"), is a number of its own: "and ten percent", "and 3 branches"."""
        after = self.after(more.to - 1)
        if self.percent(more.to - 1) or after in _COUNTED or self._listed(more, joined):
            return True
        if more.digits and (comma or more.value is None or more.value % 1 != 0 or joined and after in _MANY):
            return True
        # "above fifty thousand and ten employees sign" and "20 thousand 15 per day", but "we are two thousand and ten employees"
        some = more.value is not None and value is not None and value >= 10000 and more.value < 100
        few = more.value is not None and more.value < 10 or some and more.digits
        rule = after in SIGNERS or after == "per" and more.digits or _OWN_RULE.match(self.copy, self.tokens[more.to - 1][3])
        if few and rule or after in _MANY and (some or few and more.digits):
            return True
        return comma and not more.hundreds and not more.digits

    def _lone(self, i: int, part: _Part) -> tuple:
        """A number without "thousand" is whole, unless the next one may lend it its own: "50 to 60 thousand", "one fifty thousand"."""
        value, to, how = part.value, part.to, self.beside(part.to)
        alone = value, to
        if value is None or value >= 1000 or not how:
            return alone
        j = to + (self.kind(to) in ("and", "to"))
        more = self.part(j) if j == to or self.kind(j) or self.beside(j) == "dash" else None
        if more is None or more.value is not None and more.value <= value:
            return alone
        if (how == "dash" or self.kind(to) == "to") and more.value is not None and more.scale and value * more.scale >= more.value:
            return alone  # "from 500 to 1 thousand" goes up: 500 is no 500 thousand
        if how == "comma":  # "one hundred, fifty thousand", but not "ten, fifty thousand"
            lent = part.hundreds and more.scale and not more.hundreds
        elif how == "join" and j == to and part.digits and more.digits:  # "branch 5 50 thousand"
            lent = False
        else:
            lent = more.scale or more.hundreds and not part.hundreds or j == to and not more.digits and self.kind(i, False) == "one"
        return (None, more.to) if lent else alone


def _kept(value: Optional[Decimal]) -> Optional[float]:
    """The value, or None when it has more digits than can be kept."""
    if value is None or not value.is_finite() or value.adjusted() > MAX_DIGITS or len(f"{value.normalize():f}".replace(".", "").lstrip("0")) > MAX_DIGITS:
        return None
    return float(value)


@lru_cache(maxsize=16)
def read(text: str) -> tuple:
    """(the copy of `text` that is read, every number it states as a `Phrase`, in order)."""
    pieces = [_flat(c) for c in text]
    copy, places = "".join(pieces), [i for i, piece in enumerate(pieces) for _ in piece]
    reader, out, i = _Reader(copy), [], 0
    while i < len(reader.tokens):
        found = reader.phrase(i)
        if found is None:
            i += 1
            continue
        kind, value, to = reader.tokens[i][0], *reader.less(i, *found)
        at, end = reader.tokens[i + (kind == "a")][2], reader.tokens[to - 1][3]  # a quote may leave out the "a"
        out.append(Phrase(places[at], places[end - 1] + 1, at, end, _kept(value), kind == "digits" and to == i + 1))
        i = to
    return copy, tuple(out)


# The short words that may stand right behind a number. Another one may be a "million" nobody can be sure of ("1.5 mil", "1.5 م").
# Codes of other currencies are known too: `services/studio/currency.py` asks about them in its own words.
CURRENCY_CODES = set("""    kwd bhd omr jod iqd syp lbp yer ils irr sdg lyd tnd dzd mad djf etb kes ugx tzs ngn ghs zar inr pkr bdt lkr npr afn
    cad cny jpy hkd sgd myr thb php idr vnd krw twd aud nzd chf sek nok dkk isk pln czk huf uah rub kzt azn brl mxn""".split())
_SHORT = re.compile(r"\s{0,3}([^\W\d_]+)(?!\.?[^\W_])")
_SHORT_KNOWN = set("""a i an am as at be by do go he if in is it me mr ms my no of ok on or so to up us vs we act add ads all and any are art ask
    asap bag big box but buy can ceo cfo coo cto cio cmo cso gm vp md evp svp avp hod hr hrm hq dr vip pa vat cut day did due each eg etc ex exc fee fix for get goes
    got had has her him his hod how inc its ie let lot low man max may men min mom mrs must net new nor not now odd off old one our out own pay per plz pls put
    say see set she sir six tax ten the thx too top two up use via was way who why yes yet you your
    pc pct pcs kg kgs gm gms ton lb lbs km cm sqm cbm ltr ctn pkt pkg qty nos hrs min sec yr yrs mth wk wks qtr ytd po lpo lc pr rfq
    sar sr aed dh dhs egp le qar qr usd eur gbp ر د ج و ب ف او في من عن مع هو هي ما لا لم لن كل اي ان اه اذ له لي لك لو مو هم كي بس ثم حد دا ده دي ذا قد يا بل اب ام
    سم كم طن رس رق جم""".split()) | CURRENCY_CODES
_SHORT_MORE = {"mil", "mill", "mills", "mm", "thou", "thous", "ملي", "مليو"}  # these too, longer or in capitals


def unknown_unit(text: str, copy: str, p: Phrase) -> bool:
    """A short word that nobody knows stands right behind the number `p`. A lone letter after thousands is a title ("50,000 م. سالم")."""
    m = _SHORT.match(copy, p.to) if p.value is not None and not copy[max(0, p.at - 1):p.at].isalpha() else None  # "B2B" is a code
    word = m[1] if m else ""
    if word in _SHORT_MORE:
        return True
    short = len(word) <= (3 if word.isascii() else 2) and not (len(word) > 1 and text[p.end:p.end + 9].lstrip()[:len(word)].isupper())  # capitals may be a currency
    return bool(word) and short and (p.typed or p.value >= 1000) and word not in _SHORT_KNOWN and not (len(word) == 1 and p.value >= 1000)


def number_values(text: str) -> set:
    """Every number the text states, each one whole. One that can be read in two ways, or that is too long, is left out."""
    return {p.value for p in read(text)[1] if p.value is not None}


# Payment terms are kept in days: a month is 30 and a week is 7.
_PERIODS = _table({30: "month months شهر شهور اشهر", 7: "week weeks اسبوع اسابيع"})
_NAMED = {**_table({30: "month شهر", 7: "week اسبوع", 60: "شهرين شهران", 14: "اسبوعين اسبوعان"})}  # stated without a number
_HALF_MORE = re.compile(r"\s+(?:and |و ?)(?:a )?(?:half|نصف|نص)(?![^\W_])")
_HALF_OF = re.compile(r"(?<![^\W_])(?:half|نصف|نص) (?:a |ال)?$")


def day_values(text: str) -> set:
    """Every period the text states, in days. "2 months" is 60 and never 2; "a month and a half" is 45."""
    (copy, found), out, counted = read(text), set(), set()

    def add(days, period, at, end):
        out.add(days + period / 2 if _HALF_MORE.match(copy, end) else period / 2 if _HALF_OF.search(copy[max(0, at - 9):at]) else days)

    for p in found:
        m = _NEXT.match(copy, p.to)
        period = _PERIODS.get(m[1].replace("ة", "ه").replace("ى", "ي")) if m else None
        if period:
            counted.add(m.start(1))
        if p.value is not None:
            add(p.value * period, period, p.at, m.end()) if period else out.add(p.value)
    for m in re.finditer(r"[^\W\d_]+", copy):
        if m[0] in _NAMED and m.start() not in counted:
            add(_NAMED[m[0]], 30 if _NAMED[m[0]] % 30 == 0 else 7, m.start(), m.end())
    return out
