"""One owner message, several answers (WEB-062). The model only points at facts; this code decides what is kept.

Every fact must come with the owner's own words (`quote`), found in the message. For a number, a text or the staff band,
code also finds the value in those words (the company name: anywhere in the message). A choice or a yes/no that code
cannot read there (`read_by_code`) rests on the owner's yes alone. What passes is stored as `proposed`: it reaches no
draft until the owner says yes. The model's reply is untrusted data, like the message itself. Nothing here calls a
provider: the port is injected, and it is given the message without the numbers that `hide_registration` finds."""
from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache
from itertools import islice
from typing import Any, Iterator, Optional

from connectors.sanitise import comparison_copy

from .catalog import Question, ValueRejected, validate_values
from .extract import (MAX_OWNER_TEXT, NO, RUN, _norm, clean_untrusted, detect_language, no_limit, number, number_copy, number_spans, over,
                      parse_deterministic)
from .session import MAX_QUOTE, Session

MAX_FACTS, MAX_OTHER = 60, 5
MAX_PLACES = 20  # different spellings of one quote that are tried, however often the owner repeats the words

_UNITS = {w: n for n, words in {
    1: "one single واحد واحده", 2: "two اثنان اثنين اتنين", 3: "three ثلاثه ثلاث تلاته تلات",
    4: "four اربعه اربع", 5: "five خمسه خمس", 6: "six سته ست", 7: "seven سبعه سبع", 8: "eight ثمانيه ثماني تمانيه تمن",
    9: "nine تسعه تسع", 10: "ten عشره عشر", 11: "eleven", 12: "twelve", 13: "thirteen", 14: "fourteen", 15: "fifteen",
    16: "sixteen", 17: "seventeen", 18: "eighteen", 19: "nineteen"}.items() for w in words.split()}
_TENS = {w: n for n, words in {
    20: "twenty عشرين عشرون", 30: "thirty ثلاثين ثلاثون تلاتين", 40: "forty اربعين اربعون", 50: "fifty خمسين خمسون",
    60: "sixty ستين ستون", 70: "seventy سبعين سبعون", 80: "eighty ثمانين ثمانون تمانين",
    90: "ninety تسعين تسعون"}.items() for w in words.split()}
MULTIPLIERS = {w: n for n, words in {
    100: "hundred hundreds", 1000: "k thousand thousands الف الفا الاف تلاف", 10 ** 5: "lakh lakhs lac lacs", 10 ** 7: "crore crores",
    10 ** 6: "m mn million millions مليون مليونا ملايين", 10 ** 9: "bn billion billions مليار مليارا"}.items() for w in words.split()}
# A whole number in one word: the Arabic dual ("فرعين" is two branches) and the round hundreds and thousands.
_WHOLE = {w: n for n, words in {
    2: "فرعين فرعان مخزنين مخزنان مستودعين مستودعان يومين يومان", 100: "ميه مئه مائه", 200: "ميتين مئتين مئتان مائتين",
    2000: "الفين الفان"}.items() for w in words.split()}
# Payment terms are kept in days: a month is 30 and a week is 7.
_PERIODS = {w: n for n, words in {30: "month months شهر شهور اشهر", 7: "week weeks اسبوع اسابيع"}.items() for w in words.split()}
_ONE_PERIOD = {"month", "week", "شهر", "اسبوع"}
_TWO_PERIODS = {"شهرين": 60, "شهران": 60, "اسبوعين": 14, "اسبوعان": 14}
_TERMS = ("q_customer_terms", "q_supplier_terms")
_TOKEN = re.compile(rf"{RUN}|[^\W\d_]+")
_ASCII_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "0123456789" * 2)
# A code on its own: every part holds a digit, but for one to three capitals in front ("CN 1234567", never "Call 055...").
# Its letters may be of any alphabet: "1234-أب-56" is one too.
_CODE = re.compile(r"(?:[A-Z]{1,3} )?(?:[^\W\d_]|[\-/])*\d(?:[^\W_]|[\-/])*(?: (?:[^\W\d_]|[\-/])*\d(?:[^\W_]|[\-/])*)*")
_DIGITS_AND_MARKS = re.compile(r"[\d\s./_\-\u2010-\u2015]+")  # "3000 1234 5600 003" is one number
_VAT_WORD = re.compile(r"\bvat\b|\btax\b|\btrn\b|ضريب")
_VAT_NUMBER = re.compile(r"(?<!\d)(?![7٧۷][8٨۸][4٤۴])\d{15}(?!\d)")  # 784 starts an Emirates ID, which has 15 digits too
REGISTRATION = ("q_cr_number", "q_vat_number")  # the model is never asked these, and a value it returns is refused
_ABOUT_REGISTRATION = (*REGISTRATION, "q_vat_registered", "q_vat_filing", "q_prices_include_vat", "q_einvoice_environment")
_REGISTRATION_WORD = re.compile(r"regist|licen[cs]|(?<![a-z])(?:tax|(?:c\.? ?r|crn|reg|vat|trn|tin|lic)(?![a-z]))"
                                r"|سجل|تسجيل|تجاري|ضريب|ضرا[ئي]ب|رخص|ترخيص|تراخيص"
                                r"|(?<![^\W\d_])[وبل]?س(?: ?[./\-] ?| )ت(?![^\W\d_])")  # the last is "س.ت"
_HIDDEN = re.compile(r"\[pd:\w+\]")              # what stands where something was taken out
_HIDDEN_NUMBER = re.compile(r"\[pd:(?!email)\w+\]")
_GROUPED = r"(?<![^\W_])\d{1,3}(?:[,٬]\d{3})+(?:[.٫]\d{1,2})?(?![^\W_])"  # 75,000 is an amount
_PIECE = r"[^\W\d_]*\d[^\W_]*"
_SPLIT_CODE = re.compile(rf"(?P<amount>{_GROUPED})|(?<![^\W_]){_PIECE}(?:[\s_/.\-‐-―]{{1,3}}(?!{_GROUPED}){_PIECE})*")
# A plain 75000 reads as an amount beside a currency, or just after a word such as "above", on the same line. Max alone
# may be a person. SR and LE (capitals only: "Sr" is a title) and QR count after the number, but not in "QR code"; before
# it they may open a code ("SR 123456"), so there SR and LE count only when a limit word stands in front.
_MONEY = (r"(?:SAR|AED|EGP|QAR|USD|EUR|Dhs|riyals?|dirhams?|pounds?|dollars?|euros?|[$€£]"
          r"|ريال(?:ات|ا\u064b?|\u064bا)?|درهم|دراهم|جنيها?|دولار|ر\.س|د\.إ|ج\.م|ر\.ق)")
_LIMIT = (r"(?:above|over|exceed(?:s|ing)?|(?:more|greater|higher|less) than|up to|at (?:least|most)"
          r"|(?:limit|threshold|maximum)(?: of| is|:)?|max of"
          r"|و?الحد ال[أا](?:قص[ىي]|دن[ىي])(?: هو|:)?"
          r"|و?(?:فوق|(?:[أا]كثر|[أا]كبر|[أا]على|[أا]قل) من|[تي]?تجاوز|[تي]زيد (?:عن|على)|حتى))")
_GAP = r"[^\S\r\n\u2028\u2029]"  # a space that does not end the line
_AFTER = rf"(?:{_MONEY}|(?-i:SR|LE|QR(?![\s_\-]{{0,3}}(?i:codes?|كود)(?![^\W_]))))"
_PLAIN = r"(?![0٠۰])\d{5,12}(?:[.٫]\d{1,2})?(?![^\W_]|[.٫,٬/\-]\d)"
_CODE_OR_AMOUNT = re.compile(
    rf"(?P<amount>{_GROUPED}|(?<![^\W_]){_LIMIT}{_GAP}{{1,3}}(?:(?:{_MONEY}|(?-i:SR|LE)){_GAP}?)?{_PLAIN}"
    rf"|(?<![^\W_]){_MONEY}{_GAP}?{_PLAIN}"
    rf"|(?<![^\W_])(?:[وب]ـ?)?(?![0٠۰])\d{{5,12}}(?:[.٫]\d{{1,2}})?{_GAP}?{_AFTER}(?![^\W_]|[\s:\-]{{0,3}}(?:\d|\[pd:(?:number|phone))))"
    rf"|(?<![^\W_]){_PIECE}", re.I)


@dataclass
class TellResult:
    understood: list = field(default_factory=list)      # question ids now proposed, in catalogue order
    changed: list = field(default_factory=list)         # confirmed answers the owner now states differently
    kept: list = field(default_factory=list)            # confirmed answers the owner went back to; the change is dropped
    other_requests: list = field(default_factory=list)  # the owner's words for things that are not this job
    dropped: int = 0                                    # facts the model gave that code does not keep
    hidden: bool = False                                # a long number was kept from the model and not read here
    suspicious: bool = False                            # the message holds instruction-like text
    failed: bool = False                                # no usable reply: ask one question at a time


def _words(text: str) -> list:
    # "ة" and "ه" are typed interchangeably, and so are "ى" and "ي"
    return _TOKEN.findall(number_copy(text).replace("ة", "ه").replace("ى", "ي"))


def number_values(text: str) -> set:
    """Every number the text states, in digits or words, but for one that can be read in two ways (`number`). A number followed
    by "thousand" is only the product, so a value that lost its multiplier is never found. The product is exact ("1.1 million")."""
    toks, out, i = _words(text), set(), 0
    while i < len(toks):
        t, bare = toks[i], toks[i][1:] if toks[i][:1] == "و" else ""
        n, i = number(t), i + 1
        if n is None:
            n = _WHOLE.get(t, _WHOLE.get(bare))
        if n is None and t in _TENS:
            n = _TENS[t]
            if i < len(toks) and t.isascii() and _UNITS.get(toks[i], 99) < 10:  # "twenty five"
                n, i = n + _UNITS[toks[i]], i + 1
        if n is None and (t in _UNITS or bare in _UNITS):
            n = _UNITS.get(t, _UNITS.get(bare))
            if i < len(toks) and toks[i][:1] == "و" and toks[i][1:] in _TENS:  # "خمسه واربعين"
                n, i = n + _TENS[toks[i][1:]], i + 1
        if n is None and bare in _TENS:
            n = _TENS[bare]
        if n is None:
            continue
        exact = Decimal(repr(n))
        while i < len(toks) and toks[i] in MULTIPLIERS:
            exact, i = exact * MULTIPLIERS[toks[i]], i + 1
        out.add(float(exact))
    return out


def day_values(text: str) -> set:
    """Every period the text states, in days. "2 months" is 60 and never 2."""
    toks, out, rest = _words(text), set(), []
    for t in toks:
        if t in _TWO_PERIODS:
            out.add(_TWO_PERIODS[t])
        elif t in _PERIODS:
            before = number_values(rest[-1]) if rest else set()
            if before:
                rest.pop()
                out |= {n * _PERIODS[t] for n in before}
            elif t in _ONE_PERIOD and not (rest and rest[-1][0].isdigit()):  # not "7,5 شهر"
                out.add(_PERIODS[t])
        else:
            rest.append(t)
    return out | number_values(", ".join(rest))


def _within(part: str, whole: str) -> bool:
    """`part` is in `whole` on word boundaries, whatever the case, digits or punctuation. The Arabic "and" is written
    joined to the next word, so a part may start just after it."""
    p, w = _norm(part), f" {_norm(whole)} "
    return bool(p) and (f" {p} " in w or f" و{p} " in w)


@lru_cache(maxsize=4096)
def _in_word(c: str) -> bool:
    """`c` is part of a word for `_norm`: a letter, a digit, or a mark that it drops inside a word."""
    copy = comparison_copy(c)
    return not copy or c in "'\u2019" or any(x.isalnum() for x in copy)


@lru_cache(maxsize=16)
def _word_spans(text: str) -> tuple:
    """(word as `_norm` writes it, start, end) of every word; a placeholder is never cut."""
    out, i = [], 0
    while i < len(text):
        hidden, j = _HIDDEN.match(text, i), i
        if hidden:
            j = hidden.end()
        while not hidden and j < len(text) and _in_word(text[j]):
            j += 1
        out += [(w, i, j) for w in _norm(text[i:j]).split()]
        i = max(j, i + 1)
    return tuple(out)


def _places(quote: str, text: str) -> Iterator[tuple]:
    """(start, end) of every place where `text` has the words of `quote`, but for one that cuts a number: "5" is not in "2,5",
    and "50" is not in "50 thousand"."""
    want, spans, quote = _norm(quote).split(), _word_spans(text), quote.strip()
    have, typed, amount = [w for w, _, _ in spans], number_spans(text), bool(want and number_values(want[-1]))

    def cuts(at: int) -> bool:
        """`at` is inside a typed number: after the start and before the end of the last one that starts before it."""
        k = bisect_left(typed, (at,)) - 1
        return k >= 0 and at < typed[k][1]

    for i in range(len(have) - len(want) + 1 if want else 0):
        if have[i] in (want[0], "و" + want[0]) and have[i + 1:i + len(want)] == want[1:]:
            start, end = spans[i][1], spans[i + len(want) - 1][2]
            start -= start > 0 and text[start - 1] == quote[0]  # "?" or "%" belongs to the words when both have it
            end += text[end:end + 1] == quote[-1]
            short = amount and i + len(want) < len(have) and have[i + len(want)] in MULTIPLIERS
            if not (short or cuts(start) or cuts(end)):
                yield start, end


def _typed(text: str) -> str:
    """The owner's text on one line. A number that was taken out shows as "…"."""
    return " ".join(_HIDDEN.sub("…", text).split())


def _owner_words(quote: str, text: str) -> Iterator[str]:
    """The words of `quote` at every place in `text`, as the owner typed them: the model's own case, punctuation and
    invisible marks are never kept."""
    return (_typed(text[start:end]) for start, end in _places(quote, text))


# One thing ends a sentence for certain: a full stop after a word of four letters or more, when the next word can open a
# sentence and does not take this one back ("We are registered now. No, ..."). After a shorter word, a word with a capital
# ("Equip. Trading"), a number or one of these forms, the full stop may belong to an abbreviation or a decimal, and after "?"
# the answer may follow: then the owner is shown more.
_SHORT_FORMS = set("approx assoc bldg constr contr corp dept dist equip estb excl govt incl intl mgmt misc natl prof sept".split())
_TAKES_BACK = NO | {"not", "but", "لكن", "ولكن"}
_MARKS = r"\u064B-\u0655\u0670"  # Arabic vowel marks, madda, hamza and the small alef of "لٰكن"
_LETTER = rf"(?:[^\W\d_][{_MARKS}]*)"  # with its marks. A word never starts after a mark: that keeps `_STOP` fast
_STOP = re.compile(rf"(?<![\w.{_MARKS}])({_LETTER}{{4,}})\.(?=\s+({_LETTER}+))")
_PAUSE = re.compile(r"[,;:.!?،؛؟](?=\s)|\n")  # a very long sentence is never cut between two of these around the quote


def _around(quote: str, words: str, text: str) -> tuple:
    """(before, after): the rest of the sentence that `words` (the quote as typed) stand in, so that the owner sees a "not"
    beside them. When they stand in several sentences, all of these are shown. A sentence of over `MAX_QUOTE` characters is
    cut, with "…", outside the words and the part between two marks that holds them. Empty when nothing is beside them."""
    ends = [0, *(m.end() for m in _STOP.finditer(text) if not m[1][0].isupper() and m[1] not in _SHORT_FORMS
                 and not m[2][0].islower() and _norm(m[2]) not in _TAKES_BACK), len(text)]
    pauses = sorted({*ends, *(m.end() for m in _PAUSE.finditer(text))})
    places, shown = list(_places(quote, text)), []
    for start, end in places:
        a, b = ends[bisect_right(ends, start) - 1], ends[bisect_left(ends, end)]
        if len(text[a:b].strip()) > MAX_QUOTE:
            first, last = pauses[bisect_right(pauses, start) - 1], pauses[bisect_left(pauses, end)]
            room = max(0, MAX_QUOTE - (last - first))
            left = max(a, first - max(room // 2, room - (b - last)))
            right = min(b, last + room - (first - left))
            while a < left < first and not text[left - 1].isspace():  # only whole words
                left += 1
            while last < right < b and not text[right].isspace():
                right -= 1
            a, b = left, right
        if shown and a <= shown[-1][1]:
            shown[-1] = [min(a, shown[-1][0]), max(b, shown[-1][1])]
        else:
            shown.append([a, b])
    start, end = next(p for p in places if _typed(text[slice(*p)]) == words)
    before = ("" if shown[0][0] in ends else "… ") + " … ".join(text[a:min(b, start)] for a, b in shown if a <= start)
    after = " … ".join(text[max(a, end):b] for a, b in shown if b >= end) + ("" if shown[-1][1] in ends else " …")
    before, after = (re.sub(r"\s+", " ", _HIDDEN.sub("…", x)) for x in (before, after))
    before, after = before.lstrip(), after.rstrip()
    return (before, after) if before or after not in ("", ".") else ()


def _in_band(band: str, quote: str) -> bool:
    lo, _, hi = band.rstrip("+").partition("-")
    if not hi and not over(quote):
        lo = int(lo) + 1  # 100 people are in "50-100"; "100+" starts after them
    return any(int(lo) <= n <= (int(hi) if hi else float("inf")) for n in number_values(quote))


def read_by_code(q: Question, values: dict, quote: str) -> bool:
    """False for a choice or a yes/no that code cannot read in the quote: then only the model says so, and the owner is
    asked to check it. For the rest `supported` has found the value in the owner's words; that it answers this
    question, and not another one, is still the model's reading."""
    return (q.type not in ("choice", "boolean", "multi_choice") or q.id == "q_size_band"
            or parse_deterministic(q, quote) == values)


def supported(q: Question, values: dict, quote: str, text: str) -> bool:
    """The quoted words hold the value. A choice or a yes/no that code cannot read is left to the owner's own
    confirmation; one that contradicts what code can read is refused."""
    if q.type == "text_pair":  # the names may be quoted apart
        return all(_within(str(v), text) for v in values.values())
    if q.id in REGISTRATION:  # read by code, which may have left out the spaces and marks
        said = _norm(quote).replace(" ", "")
        return all(_norm(str(v)).replace(" ", "") in said for v in values.values())
    if q.type == "text":
        return all(_within(str(v), quote) and _within(str(v), text) for v in values.values())
    if q.type in ("integer", "number"):
        have = day_values(quote) if q.id in _TERMS else number_values(quote)
        if q.type == "number":  # a limit: "-5" is not 5. Before a count a dash may open a line ("-3 branches")
            have -= no_limit(q, text)
        return all(float(v) in have for v in values.values())
    if q.id == "q_size_band":
        return _in_band(next(iter(values.values())), quote)
    read = parse_deterministic(q, quote)
    return read is None or read == values


def hide_registration(text: str, asked: Optional[str] = None) -> str:
    """`text` without the numbers that may identify a company or a person.

    In every message: each unbroken code of five digits or more, unless it reads as an amount: 75,000, or a plain 75000
    on the same line as a currency beside it or a word such as "above" just before it. SR, LE and QR count after the
    number, but not in "QR code"; SR and LE also between such a word and the number ("above SR 75000").
    In a message that has one of the registration, licence or tax words above (`tell` looks for them before a mask can take
    them out), or that comes while the next question (`asked`, shown or not) is about them (`_ABOUT_REGISTRATION`): each code of five digits or more in all, also when
    spaces, dots, dashes, slashes or underscores split it, and only 75,000 is read as an amount.
    Not found: a number in words or unusual characters, one with under five digits, one that reads as an amount, one that
    is split in a message with none of those words, and one that is split in another way, such as by letters (`tell` takes
    that one out when it is the whole message)."""
    strict = asked in _ABOUT_REGISTRATION or _REGISTRATION_WORD.search(comparison_copy(text))
    out, at = [], 0
    for m in (_SPLIT_CODE if strict else _CODE_OR_AMOUNT).finditer(text):
        if not m["amount"] and sum(c.isdigit() for c in m[0]) >= 5:
            out += [text[at:m.start()], "[pd:number]"]
            at = m.end()
    return "".join([*out, text[at:]])


def _code_alone(text: str) -> tuple:
    """(the code as typed, the code to store) when the whole message is one code of five digits or more. Else both are empty."""
    code = text.strip().rstrip(" .،,;؛:!?؟")  # "1010123456." is still the number on its own
    plain = code.translate(_ASCII_DIGITS)
    if _DIGITS_AND_MARKS.fullmatch(plain):
        plain = re.sub(r"\D", "", plain)
    return (code, plain) if _CODE.fullmatch(plain) and sum(c.isdigit() for c in plain) >= 5 else ("", "")


def _registration_facts(asked: Optional[str], catalog, text: str) -> list:
    """Company registration and VAT numbers are read here, and the model is not asked for them: a number of 5 to 15
    digits sent on its own while its question is on the screen (`asked`), or a single 15-digit number in a message that
    names VAT or tax. One written with only digits, spaces, dots, dashes, slashes and underscores is stored as digits;
    one with letters stays as typed."""
    q = catalog.get(asked) if asked else None
    code, plain = _code_alone(text)
    # over 15 digits (a VAT number's length) it is two numbers, and joining them would make a wrong one
    if q and q.id in REGISTRATION and code and sum(c.isdigit() for c in plain) <= 15:
        return [{"qid": q.id, "values": {q.keys[0]: plain}, "quote": code}]
    found = set(_VAT_NUMBER.findall(text))
    if len(found) == 1 and _VAT_WORD.search(comparison_copy(text)):
        number = found.pop()
        return [{"qid": "q_vat_number", "values": {"vat_number": number.translate(_ASCII_DIGITS)}, "quote": number}]
    return []


def _checked(catalog, item: Any, heard: str, text: str) -> tuple:
    """(question, values, the owner's words) of one fact, or ValueRejected. `heard` is the message as its reader had it."""
    if not isinstance(item, dict) or set(item) != {"qid", "values", "quote"}:
        raise ValueRejected("fact shape")
    q = catalog.get(item["qid"]) if isinstance(item["qid"], str) else None
    quote = item["quote"]
    if q is None or not isinstance(quote, str) or len(quote) > MAX_QUOTE:
        raise ValueRejected("unknown question, or no usable quote")
    values = validate_values(q, item["values"])
    if q.type in ("text", "text_pair") and q.id not in REGISTRATION and not all(_within(str(v), text) for v in values.values()):
        raise ValueRejected("the owner did not write the value")  # once here, not again for every place of the quote
    for words in islice(dict.fromkeys(_owner_words(quote, heard)), MAX_PLACES):  # each spelling is checked once
        if len(words) <= MAX_QUOTE and supported(q, values, words, text):
            return q, values, words
    raise ValueRejected("the owner did not write the quoted words, or they do not support the value")


def tell(iv, s: Session, owner_text: str, port) -> TellResult:
    """Read one free-form owner message with `port`. Never raises for a bad reply: `failed` says so instead."""
    text, hits = clean_untrusted(owner_text, MAX_OWNER_TEXT)
    out = TellResult(suspicious=bool(hits))
    iv.begin_turn(s)
    if hits:
        s.flag("injection_suspected", None, "instruction-like text in owner message: " + ",".join(sorted({h[0] for h in hits})))
    if not text.strip():
        return out
    s.language = detect_language(text, s.language)
    waiting = bool(s.pending) or any(a["status"] == "proposed" for a in s.answers.values())
    asked = None if waiting else s.current  # while a list waits for a yes, the next question is not on the screen
    own = _registration_facts(asked, iv.catalog, text)
    heard = text
    for f in own:
        heard = heard.replace(f["quote"], "[pd:number]")
    # What the port gets, whatever it masks itself: a port may name a `mask` of its own, which runs first. The next
    # question counts here even before it is shown. A message that is only a code is not sent when letters split its digits
    # ("1234-CD-56"), or when that question is about registration, VAT or e-invoicing.
    code = "" if own else _code_alone(text)[1]
    alone = bool(code) and (s.current in _ABOUT_REGISTRATION or any(c.isalpha() for c in re.search(r"\d.*\d", code)[0]))
    # The words are looked up in the owner's text: a mask can take "tax" or "licence" out with an e-mail address or an IBAN.
    about = REGISTRATION[0] if _REGISTRATION_WORD.search(comparison_copy(text)) else s.current
    sent = "[pd:number]" if alone else hide_registration(getattr(port, "mask", str)(heard), about)
    out.hidden = alone or len(_HIDDEN_NUMBER.findall(sent)) > len(_HIDDEN_NUMBER.findall(heard))
    facts = [(f, text) for f in own]
    if _norm(_HIDDEN.sub(" ", sent)):  # something besides the numbers
        reply = iv.call_port(s, port, {
            "task": "extract_message", "language": s.language, "source": "owner", "untrusted_text": sent,
            "asked": asked, "questions": [{**iv._qview(q), "text": q.text["en"]} for q in iv.catalog.questions
                                          if q.id not in REGISTRATION]})
        if (not isinstance(reply, dict) or set(reply) != {"facts", "other_requests"}
                or any(not isinstance(v, list) for v in reply.values())):
            out.failed = True
            if not facts:
                return out
            reply = {"facts": [], "other_requests": []}  # the number that code read is kept
        for item in reply["facts"][:MAX_FACTS]:
            if isinstance(item, dict) and item.get("qid") in REGISTRATION:
                out.dropped += 1
                s.flag("ungrounded", None, "fact dropped: a registration number from the model")
            else:
                facts.append((item, sent))
        for asks in reply["other_requests"][:MAX_OTHER]:
            words = next(_owner_words(asks, sent), "") if isinstance(asks, str) and len(asks) <= MAX_QUOTE else ""
            if words and len(words) <= MAX_QUOTE:
                s.flag("outside_request", None, words)
                out.other_requests.append(words)
    kept: dict = {}
    for item, source in facts:
        try:
            q, values, quote = _checked(iv.catalog, item, source, text)
            if hits and not read_by_code(q, values, quote):
                raise ValueRejected("the message is flagged, and code cannot read this answer in it")
            around = _around(item["quote"], quote, source)
            if q.id in REGISTRATION:  # `source` is the owner's own text here, and may hold other numbers
                around = tuple(_HIDDEN.sub("…", hide_registration(getattr(port, "mask", str)(x), q.id)) for x in around)
        except (ValueRejected, OverflowError) as e:
            out.dropped += 1
            s.flag("ungrounded", None, f"fact dropped: {e}")
            continue
        kept.setdefault(q.id, []).append((q, values, quote, around))
    for q in iv.catalog.questions:
        found = kept.get(q.id, [])
        if len({repr(sorted(v.items())) for _, v, *_ in found}) > 1:  # two values: ask rather than choose
            out.dropped += len(found)
            s.flag("ungrounded", q.id, "two values for one question; both dropped")
        elif found:
            _, values, quote, around = found[0]
            waited = q.id in s.pending
            if iv.propose(s, q, values, quote, around):
                out.understood.append(q.id)
            elif q.id in s.pending:
                out.changed.append(q.id)
            elif waited:
                out.kept.append(q.id)
    iv.advance(s)
    return out
