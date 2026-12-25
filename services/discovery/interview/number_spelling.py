"""Words beside a number that tell what it is, and misspelt number words (WEB-062). "fifty thousnd" is not 50: a word that is
nearly "thousand" beside a number makes the whole wording unread, and the question is asked again. Nothing is corrected here."""
from __future__ import annotations

from functools import lru_cache


def cuts(words, times: int = 1) -> set:
    """`words`, and each of them without any one letter (`times` letters)."""
    out = set(words)
    for _ in range(times):
        out |= {w[:i] + w[i + 1:] for w in out for i in range(len(w))}
    return out


_SCALES = (cuts(("thousand", "million", "billion"), 2) | cuts(("hundred", "مليون", "مليار", "ملايين"))
           | {"افل", "تالاف", "الفف", "ءالاف", "الالاف"})
_WORDS = {"billing", "milling", "husband", "minion", "محليا", "ماليا", "ليكون"}  # ordinary words that are as near


@lru_cache(maxsize=2048)
def near_scale(word: str) -> bool:
    """`word` is one letter off "thousand", "million" and the like: a letter too many, missing, wrong or in the wrong place."""
    if word.startswith(("thousand", "million", "hundred")):  # "thousandish"
        return True
    return (4 if word.isascii() else 3) < len(word) < 12 and word not in _WORDS and not _SCALES.isdisjoint(cuts((word,)))


# Ordinary words that are one letter off "fifty", "ثمانون" and the like.
ORDINARY = set("""nifty forth thirsty weighty mighty height weight unity elven eileen ائتمان تحسين تعاين تعينه تسميها تسميهم ثلاثيه عشريه
               تكون ستكون ياتي ميزان مرتين سنتين شهرين بعدين تعيين تسعير تسعيره بعينه تشرين تسميه رسميه""".split())
# A lone "thousand" is 1,000 behind these words. Behind another one it may be counted: "a few thousand", "fivty thousand", "fifty odd thousand".
BEFORE_ONE = set("""a an above over than exceed exceeds exceeding beyond below under within to from at is are be about around approx approximately nearly almost
    least most upto up reach reaches hits by with pay pays only just exactly till until if when sar aed egp qar usd eur sr qr le dh dhs riyal riyals rial rials dirham dirhams
    pound pounds dollar dollars limit limits amount amounts value total sum worth order orders sales purchases
    for the this and or not my our your give live line fine mine nice hour there these then""".split()) | ORDINARY
COUNTS = {"few", "couple", "several", "some", "many", "of", "per", "every", "each", "dozens", "كام", "كم", "بضع", "بضعه", "عده", "كل", "كذا"}
# Nobody has hundreds of these: "above five hundred 2 managers sign".
SIGNERS = set("manager managers director directors partner partners owner owners accountant accountants signature signatures approval approvals approver approvers"
               " signer signers exception exceptions time times level levels step steps مدير مدراء مديرين شريك شركاء محاسب محاسبين توقيع تواقيع توقيعات موافقه موافقات مره مرات".split())
