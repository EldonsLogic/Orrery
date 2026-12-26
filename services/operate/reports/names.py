"""What a report may be called. Standard library only: the change path asks it too, when a report is renamed."""
from __future__ import annotations

import re
import unicodedata

WORDS = re.compile(r"[^\W\d_]+")
# Best-effort list; "one" alone is left out (too common). The guarantee is for digits; humans review prose.
NUMBER_WORDS = frozenset("""zero two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen
sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million
billion half double doubled triple tripled twice thrice dozen percent
صفر اثنان اثنين ثلاثة ثلاث اربعة أربعة اربع أربع خمسة خمس ستة ست سبعة سبع ثمانية ثماني تسعة تسع عشرة عشر مئة مائة
ألف الف آلاف مليون ملايين نصف ضعف أضعاف اضعاف بالمئة بالمائة""".split())
_NUMBER = re.compile(r"[0-9]+(?:[.,][0-9]+)*")


def digits(s: str) -> str:
    """Arabic-Indic digits and separators to ASCII. Signs and hyphens are left alone."""
    out = []
    for ch in s:
        if ch == "٫":
            out.append(".")
        elif ch == "٬":
            out.append(",")
        elif ch.isdigit() and unicodedata.digit(ch, None) is not None:
            out.append(str(unicodedata.digit(ch)))
        else:
            out.append(ch)
    return "".join(out)


def name_ok(v) -> bool:
    """A report's name: bounded, something to read, and no figures. Small whole numbers ("Top 10") are fine; anything
    larger, decimal, grouped or a percentage could pass for a computed figure and is refused."""
    if not (isinstance(v, str) and 1 <= len(v) <= 200 and any(ch.isalnum() for ch in v)):
        return False
    if any(w in NUMBER_WORDS for w in WORDS.findall(v.lower())):  # same number-word policy as narratives
        return False
    d = digits(v)
    for m in _NUMBER.finditer(d):
        t = m.group()
        if not t.isdigit() or len(t) > 2 or d[m.end():m.end() + 1] == "%":
            return False
    return "%" not in d and "٪" not in v
