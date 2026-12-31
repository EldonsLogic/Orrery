"""One owner message, several answers (WEB-062). The model only points at facts; this code decides what is kept.

Every fact must come with the owner's own words (`quote`), found in the message. For a number, a text or the staff band,
code also finds the value in those words (the company name: anywhere in the message). A choice or a yes/no that code
cannot read there (`read_by_code`) rests on the owner's yes alone. What passes is stored as `proposed`: it reaches no
draft until the owner says yes. (An answer to the question just asked goes to `Interviewer.answer` and counts at once.)
The model's reply is untrusted data, like the message itself. Nothing here calls a provider: the port is injected, and it
is given the message without the numbers that `hide_registration` finds."""
from __future__ import annotations

import re
import unicodedata
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import islice
from typing import Any, Iterator, Optional

from connectors.sanitise import comparison_copy

from .catalog import Question, ValueRejected, instantiate_module, strip_marks, validate_values, without_personal
from .extract import MAX_OWNER_TEXT, NO, _norm, clean_untrusted, detect_language, long_number, over, parse_deterministic, stated, unclear_number
from .limits import LIMITS, is_private, left_over, limits_in, said
from .number_words import number_values, read
from .session import MAX_OFFERED, MAX_QUOTE, Session

MAX_FACTS, MAX_OTHER = 60, 5
MAX_PLACES = 20  # different spellings of one quote that are tried, however often the owner repeats the words

_ASCII_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "0123456789" * 2)
# A code on its own: every part holds a digit, but for one to three capitals in front ("CN 1234567", never "Call 055...").
# Its letters may be of any alphabet: "1234-أب-56" is one too.
_CODE = re.compile(r"(?:[A-Z]{1,3} )?(?:[^\W\d_]|[\-/])*\d(?:[^\W_]|[\-/])*(?: (?:[^\W\d_]|[\-/])*\d(?:[^\W_]|[\-/])*)*")
_DIGITS_AND_MARKS = re.compile(r"[\d\s./_\-\u2010-\u2015]+")  # "3000 1234 5600 003" is one number
# A run of digits with spaces, dots, dashes, slashes or underscores between them, and "SA" in front as on some Saudi papers. "+" and "00"
# open a phone number.
_JOIN = r"(?:[^\S\r\n]|[./_\-\u2010-\u2015]){0,3}"
_RUN = re.compile(rf"(?<![^\W_])(?<!\+)(?<!\+ )(?:(?-i:SA){_JOIN})?(?P<digits>\d(?:{_JOIN}\d)*)(?![^\W_])")
_S_T = r"س(?: ?[./\-] ?| )ت"  # "س.ت", short for the commercial registration
_JOINED = r"(?<![^\W\d_])[وف]?(?:لل|[بلك]?(?:ال)?)"  # what Arabic writes joined in front of a word: and, so, by, for, like, the
# The commercial registration in Arabic: «السجل», «سجل», «سجلنا», «التسجيل التجاري», «الرقم التجاري», «س.ت». «تجاري» alone is an ordinary word
# («النشاط التجاري»), and «السجل الضريبي» is the one for VAT.
_REGISTER = (rf"{_JOINED}(?:سجل(?:ات)?(?:نا|ي|ه|ها|هم|ك|كم)?(?:(?:ال)?تجار[يى])?(?! (?:ال)?ضريب)"
             rf"|(?:تسجيل|قيد|رقم)(?:نا|ي|ه|ها|هم|ك|كم)?[\W_]{{0,3}}(?:ال)?تجار[يى]|{_S_T})(?![^\W\d_])")
# «سجل», «سجلي», «سجله» and «سجلها» also ask us to record the number. They are read so only where the words around them leave no doubt: the
# message opens with them, or a polite word, a yes, the VAT number or the number itself stands just before; and the number follows at once, or
# words such as «عندك» do. «سجل» and «سجلي» need such a word or a "please", for alone they are "register" and "my register" too.
_RECORD_IT, _RECORD = ("سجله", "سجلها"), ("سجل", "سجلي")
_PLEASE = r"(?:ال)?رجاء[اً]?|[اأ]رجو|من فضلك|لو سمحت"
_ASKS_TO_RECORD = re.compile(rf"(?<![^\W\d_])(?:(?P<please>{_PLEASE})|نعم|طيب|تمام|الرقم|(?:ال)?ضريب[يى]|vat|trn)$", re.I)
_RECORD_HERE = re.compile(rf"(?:(?:عند|لدي)(?:ك|كم)|الرقم|{_PLEASE})(?![^\W\d_])")
_MARKS_AROUND = " \t\r\n.,:;!،؛-\u2013\u2014\"'«»()"
# Which number it is: the words of the VAT number, and those of the other numbers that may have as many digits (phone, bank account, card, ID,
# device, order, invoice, licence).
_NAMES = re.compile(
    r"(?P<other>\btax invoices?\b|فاتور[ةه] ضريبي[ةه])"
    r"|(?P<vat>\b(?:vat|v\.a\.t|tax|trn)\b(?: registration)?(?: (?:id|card|account|certificate|licen[cs]e)\b)?|ضريب)"
    r"|\b(?:(?:tele)?phones?|mobiles?|cell|tel|whats ?app|fax|call|iban|account|bank|swift|cards?|visa|master ?card|amex|id|identity|iqama|passport"
    r"|imei|serial|orders?|invoices?|licen[cs]e|commercial|c\.? ?r(?:\.? ?n)?)\b"
    r"|هاتف|هواتف|تليفون|تلفون|جوال|موبايل|محمول|واتس|[اأ]تصل|اتصال|فاكس|[اآأ]يبان|حساب|بنك|مصرف|بطاق[ةهت]|فيزا|ماستر|هوي[ةهت]|[إا]قام[ةهت]|جواز"
    rf"|{_REGISTER}"
    r"|رخص[ةهت]|ترخيص|فاتور[ةهت]|الطلب(?![^\W\d_])|تسلسلي", re.I)
_END = " .،,;؛:!?؟"  # "1010123456." is still the number on its own
_CLAUSE = re.compile(r"[,;!?،؛؟\n]|\.(?!\w)")
_LONG_VAT_NUMBER = 15  # only one of this length is read out of a sentence: nine digits there can be a phone number, alone they are read
REGISTRATION = ("q_cr_number", "q_vat_number")  # the model is never asked these, and a value it returns is refused
# With only its own name in front a number is still on its own: "TRN 123456789", "C.R.: 1010-123-456", «الرقم الضريبي: 123456789». Behind a
# name the parts of one number are those that people write (threes; for the commercial registration four and six): "TRN 2026 12345" is a year
# and another number, and "CR 0501234567" is a phone number. A word for "number" may stand between the two: "CR No. 1010123456".
_SPLIT = r"[ ./_\-\u2010-\u2015]"
_NUMBER_WORD = r"(?: ?(?:number|no\.?|#|رقم))?"
_ITS_NAME = {"q_cr_number": rf"(?:c\.?r\.?(?:n\.?)?|commercial registration|(?:(?:ال)?رقم )?(?:(?:ال)?سجل (?:ال)?تجار[يى]|{_S_T}\.?)){_NUMBER_WORD}",
             "q_vat_number": r"(?:(?:v\.?a\.?t\.?|tax)(?: registration)?(?: id)?|t\.?[ir]\.?n\.?|(?:ال)?رقم (?:ال)?ضريب[يى]"
                             rf"|(?:(?:ال)?رقم )?(?:ال)?تسجيل (?:ال)?ضريب[يى]){_NUMBER_WORD}"}
_ITS_DIGITS = {"q_cr_number": rf"(?!0)\d+|(?!0|19|20[0-4])\d{{4}}{_SPLIT}\d{{3}}{_SPLIT}?\d{{3}}", "q_vat_number": rf"\d+|\d{{3}}(?:{_SPLIT}\d{{3}})+"}
_ABOUT_REGISTRATION = (*REGISTRATION, "q_vat_registered", "q_vat_filing", "q_prices_include_vat", "q_einvoice_environment")
_REGISTRATION_WORD = re.compile(r"regist|licen[cs]|(?<![a-z])(?:tax|(?:c\.? ?r|crn|reg|vat|trn|tin|lic)(?![a-z]))"
                                r"|سجل|تسجيل|تجاري|ضريب|ضرا[ئي]ب|رخص|ترخيص|تراخيص"
                                rf"|{_JOINED}{_S_T}(?![^\W\d_])")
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

# A change that names no number: "double it", "a bit higher", "it's too low", «ضاعفها», «ارفعها شوي», «قليل جدا».
_NUDGE = re.compile(r"\b(?:double|triple|halve|twice|half) (?:it|that|this|of (?:it|that|this))\b|\b(?:raise(?! a flag)|increase|lower|reduce|decrease|bump|higher|bigger|smaller)\b|\btoo (?:low|high|small|big|little|much)\b|\btimes (?:that|this|it|as)\b"
                    r"|(?<![^\W_])(?:ضاعف|دبل|(?:ال)?ضعف|(?:ال)?نصف?(?:ها|ه)?|(?:زود|زيد|ارفع|نزل|خفض|قلل|كبر|صغر)(?:ها|ه|وها)|اعلي|اقل)"
                    r"|(?:^|[,\u060c;.!?\u061f\n])\W*(?:هذا |هاد |ده |مبلغ )?(?:قليل|كثير|كتير|عالي|واطي)[هة]?(?: (?:جدا|شوي[هة]?|اوي|قوي|علينا|مر[هة]))*\s*(?=[,\u060c;.!?\u061f\n]|$)")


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
    limits: list = field(default_factory=list)          # the owner's words for approval limits that code read, and the AI did not
    asked: list = field(default_factory=list)           # approval limits with an amount to ask about, now in `Session.offers`
    misfit: bool = False                                # the message corrects the country, and its VAT number has the length of the one before
    moved: list = field(default_factory=list)           # registration numbers that waited, and were for the country before this one
    unplaced: dict = field(default_factory=dict)        # the same for a limit in the list that waits for a yes: {question: the owner's words}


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
    and neither "50" nor "fifty thousand" is in "one hundred and fifty thousand"."""
    want, spans, quote = _norm(quote).split(), _word_spans(text), quote.strip()
    have, whole = [w for w, _, _ in spans], read(text)[1]
    front = re.match(r"\W*", quote)[0]  # "$." of "$.5 million"

    def cuts(at: int) -> bool:
        """`at` is inside a number: after the start and before the end of the last one that starts before it."""
        k = bisect_left(whole, (at,)) - 1
        return k >= 0 and at < whole[k].end

    for i in range(len(have) - len(want) + 1 if want else 0):
        if have[i] in (want[0], "و" + want[0]) and have[i + 1:i + len(want)] == want[1:]:
            start, end = spans[i][1], spans[i + len(want) - 1][2]
            start -= len(front) if text.endswith(front, 0, start) else start > 0 and text[start - 1] == quote[0]  # "?" or "%" belongs to the words when both have it
            end += text[end:end + 1] == quote[-1]
            if not (cuts(start) or cuts(end)):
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
        # in the quote and in the message: "fifty thousand and ten" of "fifty thousand and ten percent" is not one number
        return {float(v) for v in values.values()} <= stated(q, quote) & stated(q, text)
    if q.id == "q_size_band":
        return _in_band(next(iter(values.values())), quote)
    read = parse_deterministic(q, quote)
    return read is None or read == values


def hide_private(text: str) -> str:
    """`text` without the phone, card and id numbers that only their groups ("4111 - 1111 - ...") or the words beside them ("call 5550000") give away."""
    copy, phrases = read(text)
    for p in reversed(phrases):
        if is_private(copy, p):
            text = f"{text[:p.start]}[pd:number]{text[p.end:]}"
    return text


def hide_registration(text: str, asked: Optional[str] = None) -> str:
    """`text` without the numbers that may identify a company or a person.

    In every message: each Emirates ID (`without_personal`), and each unbroken code of five digits or more, unless it reads as an amount: 75,000, or a plain 75000
    on the same line as a currency beside it or a word such as "above" just before it. SR, LE and QR count after the
    number, but not in "QR code"; SR and LE also between such a word and the number ("above SR 75000").
    In a message that has one of the registration, licence or tax words above (`tell` looks for them before a mask can take
    them out), or that comes while the next question (`asked`, shown or not) is about them (`_ABOUT_REGISTRATION`): each code of five digits or more in all, also when
    spaces, dots, dashes, slashes or underscores split it, and only 75,000 is read as an amount.
    Not found: a number in words or unusual characters, one with under five digits, one that reads as an amount, one that
    is split in a message with none of those words, and one that is split in another way, such as by letters (`tell` takes
    that one out when it is the whole message)."""
    text = hide_private(without_personal(text, "[pd:number]"))
    strict = asked in _ABOUT_REGISTRATION or _REGISTRATION_WORD.search(comparison_copy(text))
    out, at = [], 0
    for m in (_SPLIT_CODE if strict else _CODE_OR_AMOUNT).finditer(text):
        if not m["amount"] and sum(c.isdigit() for c in m[0]) >= 5:
            out += [text[at:m.start()], "[pd:number]"]
            at = m.end()
    return "".join([*out, text[at:]])


def without_marks(text: str) -> str:
    """What `hide_registration` left of a message, without the marks that it put in."""
    return _HIDDEN.sub(" ", text)


def _code_alone(text: str) -> tuple:
    """(the code as typed, the code to store) when the whole message is one code of five digits or more. Else both are empty."""
    code = text.strip().rstrip(_END)
    plain = code.translate(_ASCII_DIGITS)
    if _DIGITS_AND_MARKS.fullmatch(plain):
        plain = re.sub(r"\D", "", plain)
    return (code, plain) if _CODE.fullmatch(plain) and sum(c.isdigit() for c in plain) >= 5 else ("", "")


def number_alone(text: str) -> str:
    """The code to store when the whole message is one, else empty."""
    return _code_alone(text)[1]


def _number_for(q: Question, text: str) -> tuple:
    """`_code_alone` for the registration number that `q` asks for: only its digits are stored when its own name stands in front."""
    code = text.strip().rstrip(_END)
    named = re.fullmatch(rf"(?:{_ITS_NAME[q.id]}) ?[:\-]? ?({_ITS_DIGITS[q.id]})", code.translate(_ASCII_DIGITS), re.IGNORECASE)
    digits = re.sub(r"\D", "", named[1]) if named else ""
    return (code, digits) if len(digits) >= 5 else _code_alone(text)


def named_number(text: str, *qids: str) -> bool:
    """The whole message is one number of five digits or more, whatever its length and parts, behind the name of a registration number (`qids`:
    of one of these)."""
    names = "|".join(_ITS_NAME[x] for x in qids or REGISTRATION)
    found = re.fullmatch(rf"(?:{names}) ?[:\-]? ?({_DIGITS_AND_MARKS.pattern})", text.strip().rstrip(_END).translate(_ASCII_DIGITS), re.IGNORECASE)
    return found is not None and sum(map(str.isdigit, found[1])) >= 5


def unfit_number(q: Question, text: str, country: Optional[str], named: bool = False) -> bool:
    """The number given for `q`, a registration number, is one that a plan of this country cannot hold (`instantiate.number_digits`). It is
    the whole message, alone or behind its name, or (`named`) stands in words that name it. Where the length is not known, the plan decides."""
    if instantiate_module().number_digits(q.keys[0], country) is None or q.id == REGISTRATION[1] and vat_number_in(text, True, country)[1]:
        return False
    alone = _number_for(q, text)[1]
    if not alone and named_number(text, q.id):
        return True  # behind its name, and not written as such a number is ("CR: 0501234567", "trn: 2026 12345")
    codes = [alone] if alone else [number_alone(m[0]) for m in _SPLIT_CODE.finditer(text) if not m["amount"]] if named else []
    return any(codes) and not any(instantiate_module().number_fits(q.keys[0], x, country) for x in codes)


def _plain(text: str) -> str:
    """`text` as the names of the numbers are looked up in it: without vowel marks, stretched letters and invisible characters, one space for several."""
    kept = "".join(c for c in text if c != "\u0640" and unicodedata.category(c) not in ("Mn", "Cf"))
    return re.sub(r"[^\S\r\n]+", " ", kept)


def _apart(text: str) -> str:
    """`text` with a space for each sign that nobody sees and that `clean_untrusted` takes out, so that it joins no two words."""
    return re.sub(" +", " ", "".join(strip_marks(c) or " " for c in text))


def _asks_to_record(text: str, w: re.Match, start: int, end: int) -> bool:
    """`w` is "record it" beside the number at `start` to `end`, and not the name of the commercial registration."""
    if w[0] not in _RECORD_IT + _RECORD or re.search("تجار[يى]", text[w.end():]):
        return False
    before = text[:w.start()].rstrip(_MARKS_AROUND)
    between = (text[w.end():start] if w.end() <= start else text[w.end():]).strip(_MARKS_AROUND)
    front, here = _ASKS_TO_RECORD.search(before[-20:]), _RECORD_HERE.match(between)
    return bool((not before or front or w.start() >= end >= len(before)) and (here or not between)
                and (w[0] in _RECORD_IT or here or front and front["please"]))


def vat_number_in(text: str, asked: bool = False, country: Optional[str] = None, corrected: bool = False) -> tuple:
    """(the VAT number as typed, its digits) when the message holds one single run with exactly the digits of one, else two empty texts. The
    word beside it decides: the last one before it in its part of the sentence, else the first one after it, else the nearest. One that names
    another number refuses it. Without any such word it counts only when we have just `asked` for it, or miss it in the plan.
    In a `country` whose numbers have another length (Egypt) a sentence gives none: there the number is read when it stands alone, or beside its
    name in the message that `corrected` the country."""
    length = instantiate_module().vat_number_digits(country) or _LONG_VAT_NUMBER
    if length != _LONG_VAT_NUMBER:
        if not corrected:
            return "", ""
        asked = False  # nine digits can be a phone number: only its name says what it is
    runs = {}
    for m in _RUN.finditer(text):
        digits = re.sub(r"\D", "", m["digits"]).translate(_ASCII_DIGITS)
        if len(digits) == length and not digits.startswith("00") and without_personal(digits) == digits:
            runs.setdefault(digits, m)
    if len(runs) != 1:
        return "", ""
    (digits, m), = runs.items()
    before = _plain(text[:m.start()])
    start, end = len(before), len(before) + len(m[0])
    text = before + m[0] + _plain(text[m.end():])
    words = [w for w in _NAMES.finditer(text) if (w.end() <= start or w.start() >= end) and not _asks_to_record(text, w, start, end)]
    first = max((c.end() for c in _CLAUSE.finditer(text, 0, start)), default=0)
    last = min((c.start() for c in _CLAUSE.finditer(text, end)), default=len(text))
    near = ([w for w in words if first <= w.start() < start][-1:] or [w for w in words if end <= w.start() < last][:1]
            or sorted(words, key=lambda w: max(start - w.end(), w.start() - end))[:1])
    return (m[0], digits) if (near[0]["vat"] is not None if near else asked) else ("", "")


def _registration_facts(asked: Optional[str], catalog, text: str, country: Optional[str], corrected: bool = False) -> list:
    """Company registration and VAT numbers are read here, and the model is not asked for them: the VAT number in a sentence
    (`vat_number_in`), or a number of 5 to 15 digits sent on its own while its question is on the screen (`asked`). One written
    with only digits, spaces, dots, dashes, slashes and underscores is stored as digits, and so is one behind its own name; one with other
    letters stays as typed. Once the country is known, a number with letters beside it must fit it."""
    q = catalog.get(asked) if asked else None
    code, plain = _code_alone(text)
    typed, number = vat_number_in(text, asked == REGISTRATION[1], country, corrected)
    if number and (not code or asked != REGISTRATION[0]):  # alone at the question for the commercial registration, it is an answer to that one
        return [{"qid": "q_vat_number", "values": {"vat_number": number}, "quote": typed}]
    if q and q.id in REGISTRATION:
        code, plain = _number_for(q, text)
        if country and any(map(str.isalpha, code)) and not instantiate_module().number_fits(q.keys[0], plain, country):
            return []  # behind a name it must be exactly the number of that country: not a phone number, and none in Qatar, whose length we do not know
    # over 15 digits (the longest VAT number) it is two numbers, and joining them would make a wrong one
    if q and q.id in REGISTRATION and code and sum(c.isdigit() for c in plain) <= 15:
        return [{"qid": q.id, "values": {q.keys[0]: plain}, "quote": code}]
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


def _more(old, new) -> list:
    """The amounts of a question that is open, and new ones. The first one stays, however many follow."""
    seen = {}
    for x in (*(old or ()), *new):
        seen.setdefault(said(x) if isinstance(x, str) else x, x)  # "90,000" and "90k" are one
    rows = list(seen.values())
    return rows[:1] + rows[1:][-(MAX_OFFERED - 1):]


def _doubt(s: Session, qid: str, words) -> list:
    s.doubts[qid] = _more(s.doubts.get(qid), [w[:MAX_QUOTE] for w in words])
    return s.doubts[qid]


def nudge(text: str) -> str:
    """The words of `text` that want a listed limit changed and name no amount for it, whatever other number stands beside them."""
    return found[0].strip(" ,.!?\u060c\u061f\n") if (found := _NUDGE.search(read(text)[0])) else ""


def hold(s: Session, text: str, placed: set = frozenset(), before: Optional[dict] = None) -> dict:
    """The rule that stands behind every reader (WEB-062): an amount written beside a list of limits, which is not in it and which nothing `placed`, holds the
    next yes until the owner says which number counts (`Talk._settle`). It needs no AI, no name of a limit and no word that corrects. So does "double it".
    `before`: the listed limits before this message; one that it changed took its number, and the old one is off the list."""
    now = {q: (s.pending.get(q) or s.answers[q]["values"])[q] for q in LIMITS if q in s.pending or s.answers.get(q, {}).get("status") == "proposed"}
    before = now if before is None else before
    moved = {v for q in {*now, *before} if now.get(q) != before.get(q) for v in (now.get(q), before.get(q))}
    about = {q: v for q, v in now.items() if q in s.doubts} or now
    found = left_over(text, {*placed, *moved}, about, now)
    if not (found or moved) and (words := nudge(text)):
        found = {q: [words] for q in now}
    return {q: _doubt(s, q, words) for q, words in found.items()}


def _offer(q: Question, seen: dict, text: str, mask, open_: Optional[dict] = None) -> dict:
    """What the chat keeps to ask whether an amount of `text` is the limit `q` (`limits_in`): the amounts, and the owner's words around the first one. With
    the question that is `open_` already, its amounts stay in it."""
    values, words = [], next(iter(seen))
    for value in dict.fromkeys(v for v in seen.values() if v is not None):
        try:
            values.append(validate_values(q, {q.id: value})[q.id])
        except (ValueRejected, OverflowError):
            pass  # not an amount that a plan can hold: the owner is asked which one it is
    quote = next(_owner_words(words, text), "")
    around = tuple(_HIDDEN.sub("…", hide_registration(mask(x), q.id)) for x in _around(words, quote, text)) if quote else ()
    old = open_ or {}
    # an amount that cannot be read ("90.000") or kept is named, and then no other one is offered for a yes; "60%" beside an amount of money is neither
    lost = any(p.value is None for w in seen for p in read(w)[1]) or any(v is not None for v in seen.values()) and not values
    return {"typed": _more(old.get("typed"), seen), "values": _more(old.get("values"), values) if quote and not lost else [], **({"quote": quote} if quote else {}), **({"around": list(around)} if around else {})}


def tell(iv, s: Session, owner_text: str, port, rest: bool = True, limits_too: bool = False) -> TellResult:
    """Read one free-form owner message with `port`. Never raises for a bad reply: `failed` says so instead. Without `rest` only code reads:
    beside a number that it knows, the message says nothing. With `limits_too`, as in the chat, code also reads the approval limits."""
    text, hits = clean_untrusted(owner_text, MAX_OWNER_TEXT)
    out = TellResult(suspicious=bool(hits))
    iv.begin_turn(s)
    if hits:
        s.flag("injection_suspected", None, "instruction-like text in owner message: " + ",".join(sorted({h[0] for h in hits})))
    if not text.strip():
        return out
    s.language = detect_language(text, s.language)
    waiting, open_ = bool(s.pending) or any(a["status"] == "proposed" for a in s.answers.values()), next(iter(s.offers), None)
    asked = None if waiting or s.offers else s.current  # while a list or an amount waits for a yes, the next question is not on the screen
    country = iv.country(s)

    def registration(corrected: bool = False) -> list:
        found = _registration_facts(asked, iv.catalog, text, country, corrected)
        at = (True, country, True) if corrected else (True,)
        joined = found and vat_number_in(text, *at)[0] and not vat_number_in(_apart(owner_text), *at)[0]
        return [] if joined else found  # "phone<hidden sign>number 3000..." became "phonenumber"

    def left(placed: set = frozenset()) -> None:
        """The amounts that nothing placed (`hold`). Below a question about an amount they go into that question."""
        if not limits_too:
            return
        out.unplaced.update(hold(s, text, placed, {q: v for q, v in given.items() if q in listed}))
        if not waiting and open_ in s.offers:
            more = left_over(text, {*placed, *s.offers[open_]["values"]}, {open_: None}).get(open_, ())
            if seen := {w: next((p.value for p in read(w)[1]), None) for w in more if read(w)[1]}:
                s.offers[open_] = _offer(iv.catalog.get(open_), seen, text, getattr(port, "mask", str), s.offers[open_])
                out.asked.append(open_)

    own = registration()
    # Code reads the approval limits too, and keeps those that the AI passes over, or that were not sent to it ("above 90000" beside "VAT").
    given = {q: next(iter((s.pending.get(q) or s.answers[q]["values"]).values())) for q in LIMITS
             if q in s.pending or s.answers.get(q, {}).get("status", "default") != "default"}
    listed = tuple(dict.fromkeys([*(q for q, a in s.answers.items() if a["status"] == "proposed"), *s.pending]))
    doubted = [q for q in s.doubts if q in listed]
    limits, unsure = limits_in(text, given, asked or open_, listed, tuple(doubted)) if rest and limits_too else ({}, {})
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
    if rest and _norm(without_marks(sent)) and not named_number(text):  # something besides the numbers and the name of one
        reply = iv.call_port(s, port, {
            "task": "extract_message", "language": s.language, "source": "owner", "untrusted_text": sent,
            "asked": asked, "questions": [{**iv._qview(q), "text": q.text["en"]} for q in iv.catalog.questions
                                          if q.id not in REGISTRATION]})
        if (not isinstance(reply, dict) or set(reply) != {"facts", "other_requests"}
                or any(not isinstance(v, list) for v in reply.values())):
            out.failed = True
            if not (facts or limits or unsure):
                left()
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
    kept, lost = {}, []

    def check(item: Any, source: str, by_code: bool = False) -> None:
        try:
            q, values, quote = _checked(iv.catalog, item, source, text)
            if hits and not read_by_code(q, values, quote):
                raise ValueRejected("the message is flagged, and code cannot read this answer in it")
            around = _around(item["quote"], quote, source)
            if by_code or q.id in REGISTRATION:  # `source` is the owner's own text here, and may hold other numbers
                around = tuple(_HIDDEN.sub("…", hide_registration(getattr(port, "mask", str)(x), q.id)) for x in around)
        except (ValueRejected, OverflowError) as e:
            out.dropped += 1
            s.flag("ungrounded", None, f"fact dropped: {e}")
            lost.extend(x for x in LIMITS if isinstance(item, dict) and item.get("qid") == x)
            return
        kept.setdefault(q.id, []).append((q, values, quote, around))

    for item, source in facts:
        check(item, source)
    if limits_too:  # the AI's reading of a limit is one more reason to ask, unless code reads the same or it is the limit we have
        for qid in [x for x in LIMITS if x in kept and (x in unsure or x in doubted and x not in limits or any(v[x] != (limits[x][0] if x in limits else given.get(x)) for _, v, *_ in kept[x]))]:
            for _, values, quote, _ in kept.pop(qid):
                value = values[qid]
                if not any(p.value == value for w in unsure.get(qid, ()) for p in read(w)[1]):  # code has asked about that number already
                    unsure.setdefault(qid, {})[next((quote[p.start:p.end] for p in read(quote)[1] if p.value == value), quote)] = value
                for other in [x for x, (v, _) in limits.items() if x == qid or v == value]:
                    amount, words = limits.pop(other)
                    unsure.setdefault(other, {})[words] = amount
    for qid, (value, quote) in list(limits.items()):
        if qid not in kept:
            check({"qid": qid, "values": {qid: value}, "quote": quote}, text, by_code=True)
            if qid in kept:
                out.limits.append(quote)
            elif (value := limits.pop(qid)[0]) and qid != asked:  # refused ("AED90,000": no words of their own): it is on no list, so it is asked about
                unsure.setdefault(qid, {})[quote] = value  # at its own question that one comes back, and says how to write it
                out.dropped -= 1
    named, before = {v["country"] for _, v, *_ in kept.get("q_country", ())}, s.pending.get("q_country") or s.answers.get("q_country", {}).get("values")
    new = named.pop() if len(named) == 1 else None
    if new and before and before["country"] != new:  # the owner corrects the country: the VAT number beside it is one of the new country
        country = new
        typed, fits = kept.pop(REGISTRATION[1], None), registration(corrected=True)
        for f in fits:
            if f["qid"] == REGISTRATION[1]:
                check(f, text)
        digits = instantiate_module().vat_number_digits(new)
        if typed and digits and any(len(v["vat_number"]) != digits for _, v, *_ in typed):
            out.misfit, s.misfit = REGISTRATION[1] not in kept, s.misfit or "told"
    if limits_too:  # only the chat asks about them
        iv.amount_typed(s, *unsure, *lost)
    for qid, seen in unsure.items():
        if qid in listed:
            out.unplaced[qid] = _doubt(s, qid, seen)
        elif any(seen.values()) or not (unclear_number(text) or long_number(text)):  # "90.000" and a number too long to keep are asked about by themselves
            s.offers[qid] = _offer(iv.catalog.get(qid), seen, text, getattr(port, "mask", str), s.offers.get(qid))
            out.asked.append(qid)
    numbers = [x for x in REGISTRATION if x in listed]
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
    out.moved = [x for x in numbers if new and x not in out.understood + out.changed and x not in s.pending and s.answers.get(x, {}).get("status") != "proposed"]
    if limits_too:
        facts_now = [v for q in (*out.understood, *out.changed) if q not in LIMITS for v in (s.pending.get(q) or s.answers[q]["values"]).values()]
        words = [w for q in (*out.asked, *out.unplaced) for w in unsure[q]]
        placed = {*words, *(p.value for w in words for p in read(w)[1]), *(value for value, _ in limits.values()),
                  *(x for v in facts_now for x in (number_values(v) if isinstance(v, str) else v if isinstance(v, (list, tuple)) else (v,)))}
        left(placed)
    shown = (*out.limits, *(q for _, _, q, _ in kept.get(REGISTRATION[1], ())), *(w for rows in (*unsure.values(), *out.unplaced.values()) for w in rows))
    for quote in shown if out.hidden else ():  # an amount that we show was not left out
        heard = heard.replace(quote, " ")
        out.hidden = len(_HIDDEN_NUMBER.findall(hide_registration(getattr(port, "mask", str)(heard), about))) > len(_HIDDEN_NUMBER.findall(heard))
    iv.advance(s)
    return out
