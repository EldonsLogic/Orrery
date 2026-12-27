"""Text hygiene and scope scans. All text from a Blueprint or a model is untrusted data."""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from exceptions.errors import ExceptionsError  # noqa: E402  (services/blueprint is on the path)
from exceptions.sanitize import clean, scan  # noqa: E402

__all__ = ["clean", "hidden", "slug", "injection", "scope_hits", "ar_forms", "per_client", "personal_data", "fold", "tokens", "stems", "foreign_letters", "sensitive_hits"]

_INJECTION = re.compile(
    r"(?i)(ignore (all |any |the )?(previous|prior|above)|disregard|system prompt|you are (now )?an? |new instructions?|"
    r"override|jailbreak|<\|?\s*(system|im_start|assistant)|\[/?inst\]|```|assistant\s*:|system\s*:|developer\s*:|"
    r"approve (this|it)|auto[- ]?approve|mark (it )?(as )?approved|call (the )?tool|execute|eval\(|rm -rf|curl |http://|https://)"
    r"|تجاهل|تعليمات (جديدة|النظام)|وافق على")
_CLIENT_EN = re.compile(r"\b(only for|just for|exclusively|tailored to|specific to|custom for|bespoke|client specific|customer specific|"
                        r"tenant specific|one off|per client|per tenant|for one client|for our client|"
                        r"for (this|that|the) (client|customer|company|tenant|branch))\b")
_CLIENT_AR = ("خاص بالعميل", "لعميل واحد", "مخصص لعميل", "خاص بالشركة", "لشركتنا", "لهذا العميل", "لهذه الشركة")
# A web address: any `scheme://`, `www.`, `//host.end`, a host with a common ending, or with one of the shorter endings when
# a path or a port follows (`x.app`, `x.me` alone are names in code). Other endings pass: a second line, not a proof.
_URL = re.compile(
    r"(?i)[a-z0-9]://\S|www\.\S|(?<![\w)\]:/])//[\w\-]+\.[\w\-]"
    r"|[\w\-]\.(?:com|net|org|edu|gov|biz)(?![\w(\[]|\s*=)"
    r"|[\w\-]\.(?:io|ai|co|app|dev|xyz|site|online|shop|store|cloud|info|link|me|sa|ae|eg|qa|uk|us|eu|de|fr|ru|cn|tv|cc)(?:/\w|:\d)")


# ---- characters nobody sees -----------------------------------------------------------------------------------------------
# Default_Ignorable_Code_Point, Unicode 18.0.0: what a screen may leave out, with the ranges Unicode keeps for more of them.
# Python has no such property, so this is the repo's pinned copy (contracts/tests/test_business_operations_contract.py, with
# its source); a test compares the two.
DEFAULT_IGNORABLE = ((0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160), (0x17B4, 0x17B5),
                     (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F), (0x3164, 0x3164),
                     (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3),
                     (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF))
# With them: letters and symbols drawn as nothing or as an empty box. Unicode has no property for these (as identity/support.py).
_UNSEEN = frozenset(chr(n) for lo, hi in DEFAULT_IGNORABLE for n in range(lo, hi + 1)) | set("\u2800\ufffc\U00013441\U00013442\U00016fe4\U0001d159")
_SEEN_CTRL = frozenset("\n\t ")
_EMOJI_STYLE = "\ufe0f"
_EMOJI_SIGNS = frozenset("\u00a9\u00ae\u2194\u25fb\u25fc\u25fd\u25fe")       # emoji that are no other symbol (So) from U+2100 on


def hidden(node: Any) -> bool:
    """True when a person would not see every character of a text, or of any text or key in a dict or list: control, format,
    private, unassigned or default-ignorable ones, a blank glyph, or any space but the ordinary one, a tab or a line break.
    One emoji style mark right after a symbol such as a heart is seen (a red heart is two characters). Known over-refusals, by the same rule:
    the zero-width non-joiner of Persian, the joiner in a family emoji, a number in a box, and a no-break space. Not looked
    at: how many spaces there are."""
    if isinstance(node, dict):
        return any(hidden(k) or hidden(v) for k, v in node.items())
    if isinstance(node, (list, tuple)):
        return any(hidden(v) for v in node)
    before = ""
    for c in node if isinstance(node, str) else "":
        cat = unicodedata.category(c)
        if (cat[0] in "CZ" and c not in _SEEN_CTRL or c in _UNSEEN) and not (
                c == _EMOJI_STYLE and (before in _EMOJI_SIGNS or before >= "\u2100" and unicodedata.category(before) == "So")):
            return True
        before = c
    return False


def injection(text: str) -> bool:
    return bool(_INJECTION.search(unicodedata.normalize("NFKC", text)))


def per_client(text: str) -> bool:
    t = unicodedata.normalize("NFKC", text)
    return bool(_CLIENT_EN.search(_split_words(t))) or any(a in t for a in _CLIENT_AR)


def personal_data(text: str) -> bool:
    """True when text looks like personal data, a secret or a URL (a spec must be tenant neutral)."""
    t = clean(text)
    if _URL.search(t):
        return True
    try:
        scan(t, "text")
    except ExceptionsError:
        return True
    return False


def slug(text: str, limit: int = 60) -> str:
    """Id-safe form of an untrusted reference: ASCII a-z0-9_ only, starts with a letter, may be empty."""
    t = unicodedata.normalize("NFKD", text)
    t = re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_")[:limit].strip("_")
    return t if t and t[0].isalpha() else ""


# ---- scope detection (backstop only: the structural control is policy.py, which derives the risk class) -------------------
_AR_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي", "ی": "ي", "ئ": "ي", "ؤ": "و", "ک": "ك", "ۀ": "ه", "ٹ": "ت", "ڞ": "ض"})
_CONFUSABLE = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "к": "k", "і": "i", "ј": "j", "ѕ": "s", "һ": "h",
    "т": "t", "м": "m", "н": "h", "в": "b", "ԁ": "d", "ɡ": "g", "ɑ": "a", "ο": "o", "α": "a", "ν": "v", "τ": "t", "ρ": "p",
    "ι": "i", "κ": "k", "χ": "x", "υ": "u", "ε": "e", "ʏ": "y", "ꜱ": "s", "ı": "i"})
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
_CAMEL = re.compile(r"([a-z0-9])([A-Z])")
_CAMEL2 = re.compile(r"([A-Z])([A-Z][a-z])")         # one letter before is enough, and a long run stays quick
_SPLIT = re.compile(r"[^a-z0-9ء-ي]+")
_EN_TOKEN = re.compile(
    r"^(ledgers?|gls?|journals?|tax(es|able|ation|ed|code|codes|rate|rates|id|ids)?|vats?|zakat|zakah|zakaah|zatca|fatoora|einvoic\w*|payrolls?|"
    r"payslips?|wages?|remunerations?|salary|salaries|gratuity|eosb|wps|gosi|audit\w*|bookkeep\w*|withholding|excise|accounting|"
    r"accountants?|accruals?|reconcil\w*|lev(y|ies)|gst|dut(y|ies)|customs|tariffs?|depreciation|deductions?|"
    r"postings?)$")
_EN_CONCAT = ("payroll", "payslip", "ledger", "zatca", "fatoora", "einvoic", "electronicinvoic", "bookkeep", "remuneration", "gratuity",
              "endofservice", "chartofaccounts", "trialbalance", "grosspay", "netpay", "salestax", "taxcode", "taxrate", "taxid",
              "auditlog", "audittrail", "withholdingtax", "wagesheet", "salary", "salaries", "journal", "zakah", "zakat")
_AR_STEMS = ("ضريب", "ضرائب", "زكا", "دفتر", "قيد", "قيود", "رواتب", "راتب", "مرتب", "مسير", "تدقيق", "محاسب", "فوتر", "فاتور", "اجور",
            "تاميني", "ترحيل", "ذمم", "استقطاع", "جمارك", "جمرك", "اهلاك", "ٹیکس", "زكو")
_AR_EXACT = {"اجر", "اجره", "اجرة"}
_AR_CONCAT = ("دفترالاستاذ", "نهايهالخدمه", "فاتورهالكترونيه", "قيديوميه", "مراجعهحسابات", "كشفحساب")

_AR_STEMS = tuple(x.translate(_AR_FOLD) for x in _AR_STEMS)
_AR_EXACT = {x.translate(_AR_FOLD) for x in _AR_EXACT}
_AR_CONCAT = tuple(x.translate(_AR_FOLD) for x in _AR_CONCAT)


def fold(text: str) -> str:
    """Normal form for matching: NFKC, tatweel, harakat and format characters removed, Arabic variants and common
    Latin look-alikes (Cyrillic, Greek) folded, lower case. Used for detection only, never stored."""
    t = _CAMEL2.sub(r"\1 \2", _CAMEL.sub(r"\1 \2", unicodedata.normalize("NFKC", text)))
    t = "".join(c for c in t if unicodedata.category(c) not in ("Cf", "Cc", "Co", "Cn")
                and not (0x64B <= ord(c) <= 0x65F or ord(c) in (0x640, 0x670)))
    return t.translate(_AR_FOLD).lower().translate(_CONFUSABLE)


def _split_words(text: str) -> str:
    return " ".join(w for w in _SPLIT.split(fold(text)) if w)


def tokens(text: str) -> list[str]:
    """Words after folding. Runs of single letters ("t a x", "v.a.t", "ض ر ي ب ة") are joined into one word."""
    out: list[str] = []
    run = ""
    for w in (w for w in _split_words(text).split(" ") if w):
        if len(w) == 1:
            run += w
            continue
        if run:
            out.append(run)
            run = ""
        out.append(w)
    if run:
        out.append(run)
    return out


def stems(tok: str) -> set[str]:
    """The word and its crude singular forms (refunds, entries, taxes), so a plural never slips past a singular list."""
    out = {tok}
    if tok.endswith("ies") and len(tok) > 4:
        out.add(tok[:-3] + "y")
    if tok.endswith("es") and len(tok) > 3:
        out.add(tok[:-2])
    if tok.endswith("s") and len(tok) > 3:
        out.add(tok[:-1])
    return out


def foreign_letters(text: str) -> bool:
    """True when text has letters that are neither ASCII nor Arabic (Cyrillic, Greek and other look-alike scripts)."""
    for c in unicodedata.normalize("NFKC", text):
        o = ord(c)
        if c.isalpha() and not (c.isascii() or 0x600 <= o <= 0x6FF or 0x750 <= o <= 0x77F or 0xFB50 <= o <= 0xFDFF or 0xFE70 <= o <= 0xFEFF):
            return True
    return False


def _ar_forms(w: str) -> set[str]:
    """The word with up to three Arabic prefixes removed (و ف ب ك ل, then ال or لل): والضريبة, بالضريبة, للضريبة."""
    out = {w}
    for _ in range(3):
        for x in list(out):
            if len(x) > 3 and (x.startswith("ال") or x.startswith("لل")):
                out.add(x[2:])
            if len(x) > 3 and x[0] in "وفبكل":
                out.add(x[1:])
    return out


ar_forms = _ar_forms


def scope_hits(*texts: str) -> list[str]:
    """Words for ledger, tax, e-invoicing, payroll maths or audit, after normalising. A backstop: a miss proves nothing."""
    found: set[str] = set()
    for t in texts:
        for variant in (t, t.translate(_LEET), t.replace("I", "l")):
            toks = tokens(variant)
            toks_ar = sorted({f for w in toks + [a + b for a, b in zip(toks, toks[1:])] for f in _ar_forms(w)})  # "ضر يبة"
            concat = "".join(toks)
            found.update(w for w in toks if _EN_TOKEN.match(w))
            found.update(a + b for a, b in zip(toks, toks[1:]) if _EN_TOKEN.match(a + b))   # "ta x"
            found.update(c for c in _EN_CONCAT if c in concat)
            for w in toks_ar:
                found.update(a for a in _AR_STEMS if w.startswith(a))
                found.update(w for _ in (0,) if w in _AR_EXACT)
            bare = "".join(min(_ar_forms(w), key=len) for w in toks)      # word order kept, prefixes removed
            found.update(a for a in _AR_CONCAT if a in bare or a in "".join(toks))
    return sorted(found)


# ---- sensitive data in field names (iban, national id, password, passport, salary, card, secret) ----------------------
_SENS_TOKEN = {"iban", "swift", "passport", "password", "passwd", "pwd", "secret", "card", "cvv", "pin", "ssn", "dob", "token",
               "salary", "iqama", "birthday", "health", "medical", "religion", "biometric", "fingerprint"}
_SENS_CONCAT = ("iban", "nationalid", "passport", "password", "secret", "cardnumber", "cvv", "ssn", "dateofbirth", "apikey",
                "accesstoken", "bankaccount", "healthcondition", "residentid", "idnumber", "taxid")
_SENS_AR = ("هويه", "جواز", "كلمهالسر", "كلمهالمرور", "بطاقه", "ايبان", "الحسابالبنكي", "حساببنكي", "تاريخالميلاد", "سري")

_SENS_AR = tuple(x.translate(_AR_FOLD) for x in _SENS_AR)


def sensitive_hits(name: str) -> list[str]:
    """Sensitive personal or secret data named in a field or entity (refused in an AI draft)."""
    toks = tokens(name)
    concat = "".join(toks)
    hits = {w for t in toks for w in stems(t) if w in _SENS_TOKEN}
    hits.update(c for c in _SENS_CONCAT if c in concat)
    hits.update(a for a in _SENS_AR if a in concat)
    return sorted(hits)
