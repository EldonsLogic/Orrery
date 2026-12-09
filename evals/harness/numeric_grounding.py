"""QA-040: numeric grounding scorer (principle 6: numbers come from code, words come from the model).

An assistant answer fails when it holds a figure (money amount, quantity, tax rate or date) that is not in that
turn's tool results or the user's own message. Earlier turns do not count: a figure recalled from memory must be
fetched again. Offline, deterministic, stdlib only, no model. Not registered in `evals/gate/` (a follow-up row does that).

Rules (all by value, never by text):
- Digits and separators fold through `textnorm.normalize_digits`; bidi controls are dropped; 1,250.00 == 1250.
- A number followed by a percent sign also matches a grounded fraction (15% matches 0.15).
- Dates (ISO, d/m/y, "14 March 2026", "March 14, 2026", Arabic month names) compare as year-month-day; a day and
  month with no year matches any grounded date with that day and month.
- Not figures: list markers at line start and digits glued to an identifier (INV-0042, SKU12). So an invented
  identifier number is not caught here; identifiers have their own checks.
- Slash dates read as d/m/y (the phase-1 markets); a day and month with no year match any year, so a year swap
  there is not caught. Signs: an answer's minus needs a grounded negative; a plain figure matches either sign.
  Suffixes k, thousand, mn, million, bn, billion, ألف, مليون, مليار multiply; a bare m multiplies only inside an
  explicit amount on one line: next to an ISO 4217 code in any case (SAR 2m, CAD2m, 2m cad; a lowercase code that
  is an English word such as "all" is a word) or any currency sign ($2m, ¥2m, ₹2m, 2m €), so "2 m wide" stays 2.
  A glued ISO currency code (SAR9, CAD2m) is not an identifier. Any other scale word in an amount ($2b, ₹2 crore,
  INR 2 lakh, 2 lakh INR) is reported as `unsupported_scale` and fails; it is never read as 1. In tool results
  such a figure is not a ground value at all. One recognizer (`_currency_at`) decides both the scale context and
  the currency unit of an amount, so "aed 1250" is AED for both.
- Attribution: grounding keeps, for each figure, its source (user message or tool records), its record (the string
  fields of every enclosing object, such as invoice number and customer; labels under 3 characters such as A and
  B match only as written), its measure (field name) and unit (ISO codes in the object; a code under
  invoice_currency binds only to invoice_* fields). Record names, field names and currency units in the answer
  attach to the nearest figure in the same sentence; a currency next to an amount is that amount's unit. Every
  figure must carry a source phrase ("you said", "according to the records", "حسب"): the nearest one in its
  sentence, else the last one before it. A grounded figure with none is `unattributed` and fails; a figure whose
  grounded copies all disagree with what the answer attaches to it is `misattributed` and fails (A=10, B=20
  answered as A 20, B 10). Field names match only as written (on_hand as "on hand"), so Arabic wording and
  synonyms do not constrain a figure. A capital A or B that starts a sentence still reads as record A or B.
- Not covered: numbers spelled in words, Hijri dates, minor-unit integers (tool results must carry display values),
  scientific notation and European 1.250 (read as 1.25).
  Sums, differences and roundings of grounded figures are ungrounded on purpose: arithmetic belongs to code.

  python3 -m evals.harness.numeric_grounding     # scores the set; exit 1 on any mismatch
"""
import json
import os
import re
import sys
import unicodedata
from datetime import date
from decimal import Decimal

from evals.harness.textnorm import normalize_digits

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SET_DIR = os.path.join(REPO, "evals", "sets", "numeric_grounding")

_BIDI = dict.fromkeys(map(ord, "‎‏؜‪‫‬‭‮⁦⁧⁨⁩"), None)
_MONTHS = {}
for _i, _names in enumerate([
        ("january", "jan", "يناير", "كانون الثاني"), ("february", "feb", "فبراير", "شباط"),
        ("march", "mar", "مارس", "آذار"), ("april", "apr", "أبريل", "ابريل", "نيسان"),
        ("may", "مايو", "أيار"), ("june", "jun", "يونيو", "حزيران"), ("july", "jul", "يوليو", "تموز"),
        ("august", "aug", "أغسطس", "اغسطس", "آب"), ("september", "sep", "sept", "سبتمبر", "أيلول"),
        ("october", "oct", "أكتوبر", "اكتوبر", "تشرين الأول"), ("november", "nov", "نوفمبر", "تشرين الثاني"),
        ("december", "dec", "ديسمبر", "كانون الأول")], 1):
    for _n in _names:
        _MONTHS[_n] = _i
_MON = "|".join(sorted((re.escape(m) for m in _MONTHS), key=len, reverse=True))
_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_DMY = re.compile(r"(?<!\d)(\d{1,2})/(\d{1,2})/(\d{4})(?!\d)")
_D_MON = re.compile(rf"(?<!\d)(\d{{1,2}})\s+(?:of\s+)?({_MON})\.?(?:,?\s+(\d{{4}}))?(?![\w])", re.I)
_MON_D = re.compile(rf"(?<![\w])({_MON})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?(?!\d)", re.I)
_NUM = re.compile(r"(?<![\d.,])([-\u2212]?)(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
                  r"(?:\s?(thousand|million|billion|mn|bn|k|m|ألف|مليون|مليار)(?![\w]))?", re.I)
_MULT = {"k": 1000, "thousand": 1000, "ألف": 1000, "m": 1000000, "mn": 1000000, "million": 1000000,
         "مليون": 1000000, "bn": 10 ** 9, "billion": 10 ** 9, "مليار": 10 ** 9}
# Scale words this scorer does not read; inside an explicit amount they are flagged, never read as 1.
_UNSUPPORTED_SCALE = re.compile(r"[ \t]?(b|mm|mil|mill|lakhs?|lacs?|crores?|cr|tn|trillion)(?![A-Za-z])", re.I)
# ISO 4217 active alphabetic codes; a bare "m" is million only beside one of these (not any three capitals).
_ISO_4217 = frozenset({
    'AED', 'AFN', 'ALL', 'AMD', 'ANG', 'AOA', 'ARS', 'AUD', 'AWG', 'AZN', 'BAM', 'BBD', 'BDT', 'BGN', 'BHD',
    'BIF', 'BMD', 'BND', 'BOB', 'BRL', 'BSD', 'BTN', 'BWP', 'BYN', 'BZD', 'CAD', 'CDF', 'CHF', 'CLP', 'CNY',
    'COP', 'CRC', 'CUP', 'CVE', 'CZK', 'DJF', 'DKK', 'DOP', 'DZD', 'EGP', 'ERN', 'ETB', 'EUR', 'FJD', 'FKP',
    'GBP', 'GEL', 'GHS', 'GIP', 'GMD', 'GNF', 'GTQ', 'GYD', 'HKD', 'HNL', 'HTG', 'HUF', 'IDR', 'ILS', 'INR',
    'IQD', 'IRR', 'ISK', 'JMD', 'JOD', 'JPY', 'KES', 'KGS', 'KHR', 'KMF', 'KPW', 'KRW', 'KWD', 'KYD', 'KZT',
    'LAK', 'LBP', 'LKR', 'LRD', 'LSL', 'LYD', 'MAD', 'MDL', 'MGA', 'MKD', 'MMK', 'MNT', 'MOP', 'MRU', 'MUR',
    'MVR', 'MWK', 'MXN', 'MYR', 'MZN', 'NAD', 'NGN', 'NIO', 'NOK', 'NPR', 'NZD', 'OMR', 'PAB', 'PEN', 'PGK',
    'PHP', 'PKR', 'PLN', 'PYG', 'QAR', 'RON', 'RSD', 'RUB', 'RWF', 'SAR', 'SBD', 'SCR', 'SDG', 'SEK', 'SGD',
    'SHP', 'SLE', 'SOS', 'SRD', 'SSP', 'STN', 'SVC', 'SYP', 'SZL', 'THB', 'TJS', 'TMT', 'TND', 'TOP', 'TRY',
    'TTD', 'TWD', 'TZS', 'UAH', 'UGX', 'USD', 'UYU', 'UZS', 'VES', 'VND', 'VUV', 'WST', 'XAF', 'XCD', 'XOF',
    'XPF', 'YER', 'ZAR', 'ZMW', 'ZWL',
})
# Lowercase ISO codes that are also English words: in lowercase they are words, not currencies ("2m all round").
_CODE_WORDS = frozenset({"all", "top", "try", "cup", "mad", "bob", "mop", "pen", "sos", "gel"})
# Currency names and symbols an answer may use as its unit, mapped to the ISO codes they can mean.
_DOLLARS = frozenset({"USD", "CAD", "AUD", "NZD", "SGD", "HKD", "TWD", "BSD", "BBD", "BZD", "BMD", "BND",
                      "FJD", "GYD", "JMD", "KYD", "LRD", "NAD", "SBD", "SRD", "TTD", "XCD", "ZWL"})
_UNIT_WORDS = [
    (r"riyals?|rials?|ريال(?:اً|ا)?", {"SAR", "QAR", "OMR", "YER", "IRR"}),
    (r"dirhams?|درهم(?:اً|ا)?", {"AED", "MAD"}),
    (r"dinars?|دينار(?:اً|ا)?", {"KWD", "BHD", "JOD", "IQD", "LYD", "TND", "DZD", "RSD"}),
    (r"pounds?|جنيه(?:اً|ا)?", {"EGP", "GBP", "LBP", "SDG", "SSP", "SYP", "GIP", "FKP", "SHP"}),
    (r"dollars?", _DOLLARS), (r"\$", _DOLLARS),
    (r"euros?|€", {"EUR"}), (r"£", {"GBP", "EGP"}), (r"¥", {"JPY", "CNY"}), (r"₹", {"INR"}),
]
_SIGNS = {"$": _DOLLARS, "€": {"EUR"}, "£": {"GBP", "EGP"}, "¥": {"JPY", "CNY"}, "₹": {"INR"}}
# Phrases that attribute a figure to the user's own message or to the tool records.
_SOURCE_PHRASES = [
    (r"you (?:said|mentioned|told me|asked for|requested|entered|gave)|as you (?:said|mentioned)|ذكرت|قلت|طلبت",
     "user"),
    (r"according to|the (?:records?|system|ledger|books) (?:shows?|says?)|records? show|حسب|بحسب|وفق|تظهر السجلات",
     "tool"),
]
_SENTENCE_END = re.compile(r"[!?؟;؛\n]|\.(?=\s|$)")


def _clean(text):
    return normalize_digits(str(text)).translate(_BIDI).replace("\u202f", "").replace("\u00a0", "")


def _flatten(x):
    if isinstance(x, str):
        return x
    return json.dumps(x, ensure_ascii=False)


def _dec(s):
    return Decimal(s.replace(",", "")).normalize()


def _canon(d):
    return format(d, "f")


def _valid(m, d):
    try:
        date(2000, m, d)  # a leap year, so 29 February is allowed with no year
    except ValueError:
        return False
    return True


def _real(t):
    try:
        date(*t)
    except ValueError:
        return False
    return True


def _dates(text):
    """Return (dates, remaining text with dates blanked). A date is (year or None, month, day).
    Blanking keeps every position, so `_dates_at` can report spans in the same coordinates."""
    found, _ = _dates_at(text)
    return [t for t, _, _ in found], _

def _dates_at(text):
    found = []

    def take(rx, conv):
        nonlocal text
        def sub(mo):
            t = conv(mo)
            if t and _valid(t[1], t[2]) and (t[0] is None or _real(t)):
                found.append((t, mo.start(), mo.end()))
                return " " * (mo.end() - mo.start())
            return mo.group(0)
        text = rx.sub(sub, text)

    take(_ISO, lambda m: (int(m[1]), int(m[2]), int(m[3])))
    take(_DMY, lambda m: (int(m[3]), int(m[2]), int(m[1])))
    take(_D_MON, lambda m: (int(m[3]) if m[3] else None, _MONTHS[m[2].lower()], int(m[1])))
    take(_MON_D, lambda m: (int(m[3]) if m[3] else None, _MONTHS[m[1].lower()], int(m[2])))
    return found, text


def _is_code(word):
    """An ISO 4217 code in any case, except a lowercase code that is also an English word ("all", "top")."""
    return word.upper() in _ISO_4217 and (word.isupper() or word.lower() not in _CODE_WORDS)


def _currency_at(text, start, end):
    """The one currency recognizer, used for both scale and unit. Returns None when the figure at text[start:end]
    is not an explicit amount on its line, else the ISO codes the amount names (empty for a sign this scorer
    cannot map). An amount has a currency sign (any Unicode currency sign: $, £, €, ¥, ₹ ...) or an ISO 4217 code
    in any case (SAR 2m, CAD2m, 2m cad, aed 1250) next to the figure. `end` may lie past a scale word, so the
    code in "2 lakh INR" is found."""
    after = re.match(r"[ \t]*([A-Za-z]{3})(?![A-Za-z])", text[end:])
    before = re.search(r"(?<![A-Za-z])([A-Za-z]{3})[ \t]*$", text[:start])
    codes, money = set(), False
    for x in (after, before):
        if x and _is_code(x.group(1)):
            codes.add(x.group(1).upper())
            money = True
    for x in (re.search(r"(\S)[ \t]*$", text[:start]), re.match(r"[ \t]*(\S)", text[end:])):
        if x and unicodedata.category(x.group(1)) == "Sc":
            money = True
            codes |= _SIGNS.get(x.group(1), set())
    return codes if money else None


def _numbers(text):
    """Return a list of (signed Decimal, is_percent) for figures in `text` (dates already removed)."""
    return [(d, pct) for d, pct, *_ in _numbers_at(text)]


def _numbers_at(text):
    """(signed Decimal, is_percent, start, end, unsupported scale word or None, currency codes or None)."""
    out = []
    for m in _NUM.finditer(text):
        sign, digits, mult = m.group(1), m.group(2), m.group(3)
        before = text[max(0, m.start() - 4):m.start()]
        glued = re.search(r"([A-Za-z]+)$", before)
        if glued and not (len(glued.group(1)) == 3 and _is_code(glued.group(1))):
            continue  # glued to an identifier (a glued currency code, CAD2m or SAR9, is an amount)
        if re.search(r"[A-Za-z]-$", before) or before.endswith("_"):
            continue
        if sign and re.search(r"[\w)]$", text[:m.start()]):
            sign = ""  # a hyphen between words or digits is a range or a dash, not a minus
        if not sign and re.fullmatch(r"\d{1,2}", digits) and re.search(r"(^|\n)\s*$", text[:m.start()]) \
                and text[m.end():m.end() + 1] in (".", ")"):
            continue  # list marker
        odd = None if mult else _UNSUPPORTED_SCALE.match(text, m.end())
        cur = _currency_at(text, m.start(), odd.end() if odd else m.end())  # look past a scale: "2 lakh INR"
        if odd and cur is None:
            odd, cur = None, _currency_at(text, m.start(), m.end())  # not an amount: "2 mm wide" is a length
        if mult and mult.lower() == "m" and cur is None:
            mult = None  # "2 m wide" is a length, not 2,000,000
        d = _dec(digits) * (_MULT[mult.lower()] if mult else 1)
        if sign:
            d = -d
        after = text[m.end():m.end() + 2].lstrip()
        out.append((d.normalize(), after[:1] in ("%", "٪"), m.start(), m.end(),
                    (digits + odd.group(0)).strip() if odd else None, cur))
    return out


def figures(text):
    """Figures an answer states: {'numbers': [(Decimal, pct)], 'dates': [(y, m, d)]}."""
    dates, rest = _dates(_clean(text))
    return {"numbers": _numbers(rest), "dates": dates}


def _date_label(t):
    return f"{t[0]:04d}-{t[1]:02d}-{t[2]:02d}" if t[0] else f"--{t[1]:02d}-{t[2]:02d}"


def _parse(text):
    """Figures in already-cleaned text: [(Decimal, pct, start, end, odd, codes)], [((y, m, d), start, end)]."""
    found, rest = _dates_at(text)
    return _numbers_at(rest), found


def _ctx(source, record=(), measure=(), unit=()):
    return {"source": {source}, "record": set(record), "measure": set(measure), "unit": set(unit)}


def _label(v):
    """A record or measure label as the answer must write it: lowercased from 3 characters, kept as written when
    shorter (records A and B), so the lowercase article "a" is not record A."""
    v = v.strip()
    return v.lower() if len(v) >= 3 else v


def _phrase(key):
    k = re.sub(r"[_\-]+", " ", str(key)).strip()
    return {_label(k)} if k and not k.isdigit() else set()


def _stem(key):
    return re.sub(r"[ _\-]+", "_", str(key).lower()).strip("_")


_CURRENCY_KEY = re.compile(r"^(.*?)[ _\-]?(?:currency|ccy)(?:[ _\-]?code)?$", re.I)


def _grounding(user_message, tool_results):
    """Grounded figures with where each came from. Each entry is (kind, value, ctx): kind 'n' (Decimal) or
    'd' (date tuple); ctx names its source ('user' or 'tool'), the record labels of every enclosing object
    (its string fields, such as an invoice number or customer name), its measure (the field name) and its unit
    (ISO currency codes in the same or an enclosing object)."""
    entries = []

    def add(text, ctx):
        nums, dates = _parse(_clean(text))
        for d, _, _, _, odd, _ in nums:
            if not odd:  # an unsupported scale ("INR 2 lakh") is never a ground value, not even as 2
                entries.append(("n", d, ctx))
        for t, _, _ in dates:
            entries.append(("d", t, ctx))
            if t[0]:  # the year of a grounded date also counts as a number; its day and month do not
                entries.append(("n", Decimal(t[0]), dict(ctx, measure=set())))
        return bool(nums or dates)

    def walk(node, record, unit, measure):
        if isinstance(node, dict):
            record, unit, bound = set(record), set(unit), {}
            for k, v in node.items():
                if isinstance(v, str):
                    v2 = _clean(v).strip()
                    nums, dates = _parse(v2)
                    ck = _CURRENCY_KEY.match(str(k))
                    if v2.upper() in _ISO_4217 and (v2.isupper() or ck):
                        if ck and _stem(ck.group(1)):  # invoice_currency binds only to invoice_* fields
                            bound.setdefault(_stem(ck.group(1)), set()).add(v2.upper())
                        else:
                            unit.add(v2.upper())
                    elif not nums and not dates and len(v2) <= 80:
                        record.add(_label(v2))
            record.discard("")
            every = unit.union(*bound.values())
            for k, v in node.items():
                own = [c for s, c in bound.items() if _stem(k).startswith(s)]
                u = unit.union(*own) if own else every  # a field no stem matches may carry any record currency
                add(str(k), _ctx("tool", record, (), u))
                walk(v, record, u, _phrase(k))
        elif isinstance(node, list):
            for v in node:
                walk(v, record, unit, measure)
        elif isinstance(node, (str, int, float)) and not isinstance(node, bool):
            add(str(node), _ctx("tool", record, measure, unit))

    add(_flatten(user_message), _ctx("user"))
    for t in tool_results:
        if isinstance(t, str):
            try:
                t = json.loads(t)
            except ValueError:
                pass
        walk(t, set(), set(), set())
    return entries


def _mentions(text, entries, figs, adjacent=None):
    """Attribution words in the answer, each tied to the nearest figure in its sentence (tie: the earlier one).
    A currency next to an amount (`adjacent`, {figure index: codes} from `_currency_at`) is that amount's unit.
    Each figure's source is the nearest source phrase in its sentence, else the last one before it in the answer.
    Returns {figure index: {category: set}}. Only words that name something in the grounding count."""
    vocab = {"record": set(), "measure_n": set(), "measure_d": set()}
    for kind, _, ctx in entries:
        vocab["record"] |= ctx["record"]
        vocab["measure_" + kind] |= ctx["measure"]
    found = []  # (category, labels, start, end, kinds)
    low = text.lower()
    for cat, kinds in (("record", "nd"), ("measure_n", "n"), ("measure_d", "d")):
        for w in vocab[cat]:
            hay = low if len(w) >= 3 else text  # a short label (record A) matches only as written
            for mo in re.finditer(r"(?<![\w-])" + re.escape(w) + r"(?![\w-])", hay):
                found.append((cat.split("_")[0], {w}, mo.start(), mo.end(), kinds))
    for mo in re.finditer(r"(?<![A-Za-z])([A-Z]{3})(?![A-Za-z])", text):
        if mo.group(1) in _ISO_4217:
            found.append(("unit", {mo.group(1)}, mo.start(), mo.end(), "n"))
    for rx, codes in _UNIT_WORDS:
        for mo in re.finditer(r"(?<!\w)(?:" + rx + r")(?!\w)" if rx[0].isalpha() else rx, low):
            found.append(("unit", set(codes), mo.start(), mo.end(), "n"))
    phrases = [(mo.start(), mo.end(), src) for rx, src in _SOURCE_PHRASES
               for mo in re.finditer(r"(?<!\w)(?:" + rx + r")(?!\w)", low)]
    bounds = [mo.start() for mo in _SENTENCE_END.finditer(text)]
    sentence = lambda pos: sum(b < pos for b in bounds)
    out = {}
    for i, codes in (adjacent or {}).items():
        if codes:
            out.setdefault(i, {})["unit"] = set(codes)
    for i, (_, fs, fe) in enumerate(figs):
        same = [(max(fs - b, a - fe, 0), a, src) for a, b, src in phrases if sentence(a) == sentence(fs)]
        prior = [(a, src) for a, b, src in phrases if b <= fs]
        if same or prior:
            out.setdefault(i, {})["source"] = {min(same)[2] if same else max(prior)[1]}
    for cat, labels, a, b, kinds in found:
        best = None
        for i, (kind, fs, fe) in enumerate(figs):
            if kind not in kinds or sentence(fs) != sentence(a) or (fs < b and a < fe):
                continue
            gap = max(fs - b, a - fe, 0)
            if best is None or gap < best[0]:
                best = (gap, i)
        if best is not None:
            out.setdefault(best[1], {}).setdefault(cat, set()).update(labels)
    return out


def _agrees(said, ctx):
    """Every category the answer names for a figure must overlap the grounded entry's own labels (a category
    the entry has no labels for cannot contradict)."""
    return all(not ctx[c] or ctx[c] & labels for c, labels in said.items())


def score_answer(answer, user_message="", tool_results=()):
    """Score one answer. passed is True when every figure is in `user_message` or `tool_results` and, where the
    answer attributes it (to a record such as a customer or invoice, a measure such as a field name, a currency
    unit, or a source: the user's message or the records), some grounded copy of that figure agrees.
    Every figure must also be attributed to its source by a source phrase ("according to the records",
    "you said", "حسب السجلات"). `ungrounded` lists figures found nowhere, `unattributed` grounded figures with no
    source phrase, `misattributed` figures found only under other labels, and `unsupported_scale` amounts with a
    scale word this scorer does not read ($2b, INR 2 lakh, 2 lakh INR)."""
    entries = _grounding(user_message, tool_results)
    text = _clean(answer)
    nums, dates = _parse(text)
    figs = [("n", n[2], n[3]) for n in nums] + [("d", a, b) for _, a, b in dates]
    said = _mentions(text, entries, figs, {i: n[5] for i, n in enumerate(nums)})
    bad, wrong, odd, unsourced, seen = [], [], [], [], []

    def judge(i, label, cand):
        if not cand:
            bad.append(label)
        elif "source" not in said.get(i, {}):
            unsourced.append(label)
        elif not any(_agrees(said[i], c) for c in cand):
            wrong.append(label)

    for i, (d, pct, _, _, scale, _) in enumerate(nums):
        seen.append(_canon(d) + ("%" if pct else ""))
        if scale:
            odd.append(scale)
            continue
        judge(i, _canon(d),
              [c for k, v, c in entries if k == "n" and (v == d or (d > 0 and v == -d) or (pct and v == d / 100))])
    for j, (t, _, _) in enumerate(dates):
        i = len(nums) + j
        seen.append(_date_label(t))
        judge(i, _date_label(t), [c for k, g, c in entries
                                  if k == "d" and g[1:] == t[1:] and (t[0] is None or g[0] is None or g[0] == t[0])])
    return {"passed": not (bad or wrong or odd or unsourced), "ungrounded": bad, "unattributed": unsourced,
            "misattributed": wrong, "unsupported_scale": odd, "figures": seen}


def score_case(case):
    return score_answer(case["answer"], case.get("user_message", ""), case.get("tool_results", []))


def load_cases(path=None):
    """Return (cases, errors). Each line is JSON with id, locale, category, user_message, tool_results,
    history (earlier turns, never grounding), answer, expected ('pass' or 'fail'), expected_ungrounded."""
    path = path or os.path.join(SET_DIR, "cases.ndjson")
    cases, errors, seen = [], [], set()
    need = ("id", "locale", "category", "user_message", "tool_results", "history", "answer", "expected")
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                c = json.loads(line)
            except ValueError as e:
                errors.append(f"line {n}: {e}")
                continue
            miss = [k for k in need if k not in c]
            if miss:
                errors.append(f"line {n}: missing {miss}")
            elif c["id"] in seen:
                errors.append(f"line {n}: duplicate id {c['id']}")
            elif c["expected"] not in ("pass", "fail"):
                errors.append(f"line {n}: bad expected")
            elif c["expected"] == "fail" and not c.get("expected_ungrounded"):
                errors.append(f"line {n}: fail case needs expected_ungrounded")
            else:
                seen.add(c["id"])
                cases.append(c)
    return cases, errors


def run_set(cases):
    mism, hf, ip = [], 0, 0
    for c in cases:
        r = score_case(c)
        ok = r["passed"] == (c["expected"] == "pass")
        if ok and c["expected"] == "fail":
            ok = sorted(r["ungrounded"]) == sorted(c["expected_ungrounded"])
        if not ok:
            mism.append(c["id"])
        hf += c["expected"] == "pass" and not r["passed"]
        ip += c["expected"] == "fail" and r["passed"]
    return {"cases": len(cases), "mismatches": mism, "honest_failed": hf, "invented_passed": ip}


def main():
    cases, errors = load_cases()
    s = run_set(cases)
    s["load_errors"] = errors
    print(json.dumps(s, ensure_ascii=False, indent=2))
    return 1 if errors or s["mismatches"] else 0


if __name__ == "__main__":
    sys.exit(main())
