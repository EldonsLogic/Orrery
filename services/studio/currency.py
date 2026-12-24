"""The currency of an amount the owner typed (WEB-062). An amount is the company's only when what stands beside it is known: the
company's own currency, an ordinary word or nothing. Anything that looks like another currency is asked about; nothing is converted."""
from __future__ import annotations

import re
import unicodedata

from interview.extract import number_copy, number_spans
from interview.free_text import MULTIPLIERS, number_values
from quote.pricebook import MARKET_CURRENCY

# The usual spellings of a currency: names, then codes and signs. A name may belong to two ("riyal").
_NAMES = {"SAR": "riyal rial ريال", "QAR": "riyal rial ريال", "AED": "dirham درهم دراهم", "EGP": "pound جنيه", "USD": "dollar دولار",
          "EUR": "euro يورو", "GBP": "pound sterling جنيه استرليني"}
_CODES = {"SAR": "sar sr ر.س", "QAR": "qar qr ر.ق", "AED": "aed dh dhs د.ا", "EGP": "egp le ج.م e£ £e", "USD": "usd us$ $ us", "EUR": "eur €",
          "GBP": "gbp £"}
_NATIONS = {"SAR": "saudi ksa سعودي", "QAR": "qatari قطري", "AED": "emirati uae اماراتي", "EGP": "egyptian مصري", "USD": "us american امريكي",
            "GBP": "british sterling بريطاني استرليني", "-": "omani عماني yemeni يمني iranian ايراني syrian سوري lebanese لبناني sudanese سوداني "
            "moroccan مغربي canadian كندي australian استرالي singapore turkish تركي"}
# Names of more currencies, and the codes with a vowel: those without one ("pkr") are seen by their shape.
_OTHER = set("""dinar دينار دنانير rupee روبيه lira ليره yuan يوان yen franc فرنك shekel شيكل rupiah baht ringgit peso krona krone rand
    shilling birr naira cedi taka ruble rouble روبل usdt aud cny eur idr ils inr iqd irr isk jod omr sek uah ugx kes etb yer zar""".split())
_ORDINARY = set("""ceo cfo coo gm md fm hod hr it vat cr crm po lpo pos so erp sku ok am pm eg ie mr mrs ms dr vs pls ltd all any and or not max min the for per
    to of is if in by at on up we my me no yes its are has was must only need over who may can""".split())
_BETWEEN = r"\s\d\"'“”‘’«»()\[\]{},:*%٪~=<>+/\\|_…،\-‐-―"  # stands between an amount and the word beside it
_WORD = re.compile(rf"[^{_BETWEEN};!?؛؟]+")
_END = re.compile(r"[;!?؛؟]|(?:^|(?<=[^\W\d_]{4}))\.\s")  # a full stop after a short word may be "Rs."


def _forms(word: str) -> set:
    """`word` as the lists have it: "L.E." as "le", and also without an Arabic "بال" in front or a plural ending."""
    w = number_copy(word).strip(".").replace("ة", "ه").replace("ی", "ي")
    w = w.replace(".", "") if w.isascii() else w  # "د.ا" is the dirham and "دا" is "this"
    return {re.sub(end, "", re.sub(front, "", w)) for front in ("^$", r"^و?(?:بال|لل|ال|ب)") for end in ("^$", "s$|(?:ات|ا|ه)$")}


def _strange(word: str, loud: bool) -> bool:
    """Not an ordinary word by its shape: a currency sign, "L.E.", "PKR" (unless all is in capitals), "Rs"."""
    forms, letters = _forms(word), word.replace(".", "")
    return any(unicodedata.category(c) == "Sc" for c in word) or not forms & _ORDINARY and bool(
        re.fullmatch(r"(?:[^\W\d_]\.)+[^\W\d_]?\.?", word) or re.fullmatch("[A-Z]{2,3}", letters) and not loud
        or re.fullmatch("[b-df-hj-np-tv-xz]{2,4}", letters.lower()))


def another(said: dict, own, value) -> bool:
    """The owner's words (`quote`, and `around` it the rest of the sentence) may state `value` in another currency than `own`."""
    if not own or not said.get("quote"):
        return False
    before, after = said.get("around") or ("", "")
    text, first = before + said["quote"] + after, len(before)
    ours = {*(_NAMES.get(own, "") + " " + _CODES.get(own, "")).split(), own.lower()}
    names = {*" ".join(_NAMES.values()).split(), *_OTHER}
    others = {*names, *" ".join(v for k, v in _CODES.items() if k != "USD").split(), "usd", "$", "us$"} - ours
    nations = {*" ".join(v for k, v in _NATIONS.items() if k != own).split()} - ours
    known = {*ours, *_NATIONS.get(own, "").split()}
    words = [w for w in _WORD.findall(text) if len(w.strip(".")) > 2 or not w.isalpha()]  # "Sr" is a currency only beside the amount
    loud = sum(w.isupper() for w in words) > 3 and not any(w.islower() for w in words)

    def foreign(words: list) -> bool:
        kinds = [_forms(w) for w in words]
        return any(k & others and not k & ours or k & nations and any(x & names for x in kinds[max(i - 1, 0):i + 2]) for i, k in enumerate(kinds))

    found = False
    for a, b in _amounts(text, value):
        if first <= a < first + len(said["quote"]):
            left, right = _WORD.findall(_END.split(text[:a])[-1])[-2:], _WORD.findall(_END.split(text[b:] + " ")[0])[:2]
            beside = [w for w in (*left[-1:], *right[:1], *(right[1:] if right and right[0].lower() == "in" else ())) if not _forms(w) & known]
            mine = any(_forms(w) & ours for w in (*left, *right))
            if foreign(left) or foreign(right) or any(_strange(w, loud) for w in beside) or not mine and foreign(words):
                return True
            found = True
    return not found


def _amounts(text: str, value) -> list:
    """(start, end) of each place where `text` states `value`, in digits or words, with its "thousand"."""
    tokens = sorted([*number_spans(text), *(m.span() for m in re.finditer(r"[^\W\d_]+", text))])
    runs = []
    for a, b in tokens:
        if not (number_values(text[a:b]) or _forms(text[a:b]) & MULTIPLIERS.keys()):
            continue
        if runs and not text[runs[-1][1]:a].strip(" -"):
            runs[-1][1] = b
        else:
            runs.append([a, b])
    return [(a, b) for a, b in runs if float(value) in number_values(text[a:b])]


def of_company(answers: dict):
    """The currency of the company's books: the one the owner named, else the country's, or None while nobody knows."""
    named, country = answers.get("q_currency", {}), answers.get("q_country", {}).get("values", {}).get("country")
    if named and named["status"] != "default":  # the usual setting is the country's
        return named["values"]["currency"]
    return MARKET_CURRENCY.get(str(country).upper())
