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
  Suffixes k, thousand, million, ألف, مليون multiply; a bare m multiplies only inside an explicit amount on one line: next to a three-capital-letter currency code or after $, £ or € ($2m, SAR 2m, 2m CAD), so "2 m wide" stays 2. A glued ISO currency code (SAR9) is not an identifier.
- Not covered: numbers spelled in words, Hijri dates, minor-unit integers (tool results must carry display values),
  scientific notation and European 1.250 (read as 1.25).
  Sums, differences and roundings of grounded figures are ungrounded on purpose: arithmetic belongs to code.

  python3 -m evals.harness.numeric_grounding     # scores the set; exit 1 on any mismatch
"""
import json
import os
import re
import sys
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
                  r"(?:\s?(k|m|thousand|million|ألف|مليون)(?![\w]))?", re.I)
_MULT = {"k": 1000, "thousand": 1000, "ألف": 1000, "m": 1000000, "million": 1000000, "مليون": 1000000}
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
_CURRENCY = {"SAR", "AED", "KWD", "USD", "EGP", "QAR", "EUR", "BHD", "OMR", "GBP"}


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
    """Return (dates, remaining text with dates blanked). A date is (year or None, month, day)."""
    found = []

    def take(rx, conv):
        nonlocal text
        def sub(mo):
            t = conv(mo)
            if t and _valid(t[1], t[2]) and (t[0] is None or _real(t)):
                found.append(t)
                return " "
            return mo.group(0)
        text = rx.sub(sub, text)

    take(_ISO, lambda m: (int(m[1]), int(m[2]), int(m[3])))
    take(_DMY, lambda m: (int(m[3]), int(m[2]), int(m[1])))
    take(_D_MON, lambda m: (int(m[3]) if m[3] else None, _MONTHS[m[2].lower()], int(m[1])))
    take(_MON_D, lambda m: (int(m[3]) if m[3] else None, _MONTHS[m[1].lower()], int(m[2])))
    return found, text


def _money_context(text, m):
    """True when a bare 'm' suffix sits in an explicit amount on the same line: a currency symbol before the
    number ($2m) or an ISO 4217 currency code next to it (SAR 2m, 2m CAD)."""
    after = re.match(r"[ \t]*([A-Z]{3})(?![A-Za-z])", text[m.end():])
    after = after if after and after.group(1) in _ISO_4217 else None
    before = re.search(r"(?<![A-Za-z])([A-Z]{3})[ \t]*$", text[:m.start()])
    before = before if before and before.group(1) in _ISO_4217 else None
    symbol = re.search(r"[$£€][ \t]*$", text[:m.start()])
    return bool(after or before or symbol)


def _numbers(text):
    """Return a list of (signed Decimal, is_percent) for figures in `text` (dates already removed)."""
    out = []
    for m in _NUM.finditer(text):
        sign, digits, mult = m.group(1), m.group(2), m.group(3)
        before = text[max(0, m.start() - 4):m.start()]
        glued = re.search(r"([A-Za-z]+)$", before)
        if glued and not (len(glued.group(1)) >= 3 and glued.group(1).upper() in _CURRENCY
                          or text[max(0, m.start() - 3):m.start()].upper() in _CURRENCY):
            continue  # glued to an identifier
        if re.search(r"[A-Za-z]-$", before) or before.endswith("_"):
            continue
        if sign and re.search(r"[\w)]$", text[:m.start()]):
            sign = ""  # a hyphen between words or digits is a range or a dash, not a minus
        if not sign and re.fullmatch(r"\d{1,2}", digits) and re.search(r"(^|\n)\s*$", text[:m.start()]) \
                and text[m.end():m.end() + 1] in (".", ")"):
            continue  # list marker
        if mult and mult.lower() == "m" and not _money_context(text, m):
            mult = None  # "2 m wide" is a length, not 2,000,000
        d = _dec(digits) * (_MULT[mult.lower()] if mult else 1)
        if sign:
            d = -d
        after = text[m.end():m.end() + 2].lstrip()
        out.append((d.normalize(), after[:1] in ("%", "٪")))
    return out


def figures(text):
    """Figures an answer states: {'numbers': [(Decimal, pct)], 'dates': [(y, m, d)]}."""
    dates, rest = _dates(_clean(text))
    return {"numbers": _numbers(rest), "dates": dates}


def _date_label(t):
    return f"{t[0]:04d}-{t[1]:02d}-{t[2]:02d}" if t[0] else f"--{t[1]:02d}-{t[2]:02d}"


def score_answer(answer, user_message="", tool_results=()):
    """Score one answer. passed is True when every figure is in `user_message` or `tool_results`."""
    ground = _clean(" \n ".join([_flatten(user_message)] + [_flatten(t) for t in tool_results]))
    g_dates, g_rest = _dates(ground)
    g_nums = {d for d, _ in _numbers(g_rest)}
    # only the year of a grounded date also counts as a number; its day and month do not (they would ground 1..31)
    g_nums.update(Decimal(y) for y, _, _ in g_dates if y)
    figs = figures(answer)
    bad, seen = [], []
    for d, pct in figs["numbers"]:
        seen.append(_canon(d) + ("%" if pct else ""))
        if d in g_nums or (d > 0 and -d in g_nums) or (pct and d / 100 in g_nums):
            continue
        bad.append(_canon(d))
    for t in figs["dates"]:
        seen.append(_date_label(t))
        if any(g[1:] == t[1:] and (t[0] is None or g[0] is None or g[0] == t[0]) for g in g_dates):
            continue
        bad.append(_date_label(t))
    return {"passed": not bad, "ungrounded": bad, "figures": seen}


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
