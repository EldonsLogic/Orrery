"""The company's name in an answer that no AI reads (WEB-062): the whole message, or the part of a sentence that gives the name. A sentence
about the business ("We are a trading company") gives none, so its question is asked again. By fixed rules, for English and Arabic."""
from __future__ import annotations

import re

from .talk import _plain_words

_HELLO = re.compile(r"^\s*(?:(?:hi|hello|hey|good (?:morning|evening))\b|(?:مرحب[اً]+|[أا]هل[اً]+|السلام عليكم)(?!\w))[\s,،.!]*(?=\S)", re.I)
# "Our company is called X", "the name is X". The words before the name stand in small letters: "The Named Group" is a name.
_CALLED = re.compile(r"^(?i:we|it|our|my|the|this)\b.{0,40}?\b(?:called|named|name is|name['’]s)\s+(?P<name>\S.*)$")
_CALLED_AR = re.compile(r"^و?(?:اسم (?:شركتنا|شركتي|الشركة|محلنا|المحل|مؤسستنا|المؤسسة)|(?:(?:شركتنا|شركتي|الشركة|محلنا|مؤسستنا|نحن) )?(?:اسمها|اسمه|اسمنا|تسمى))"
                        r"\s+(?:هو |هي )?(?P<name>\S.*)$")
_WE_ARE = re.compile(r"^(?i:(?:we|i|it|this|(?:our|my) (?:company|business|firm|shop|store|restaurant|factory))(?: are| am| is|['’]?(?:re|m)\b|['’]s))\s+(?P<name>\S.*)$")
_WE_DO = re.compile(r"^(?:(?i:we|i) [a-z]|(?i:our|my) \w+ [a-z]|(?i:an?) [a-z])")  # "We sell boats", "a trading company"
_REST = re.compile(r"\s+(?:in|based|with (?:\d|an?\b|one|two|three)|and (?:we|our|i)|في|ولدينا|وعندنا)\b.*$|\s*[.,،;!]+(?:\s.*)?$")
_KINDS = frozenset(_plain_words("شركة مؤسسة مجموعة مصنع مطعم متجر محل محلات مكتب مقهى").split())
_WE_AR = frozenset(_plain_words("نحن احنا نحنا").split())
_ABOUT_US = frozenset(_plain_words("انا عندنا لدينا عندي لدي شركتنا شركتي محلنا مؤسستنا نبيع ابيع نشتري نستورد نصدر نصنع نعمل نقدم ندير ادير نملك املك").split())


def name_in(text: str):
    """The company's name, or None when the message only says something about the business."""
    said = _HELLO.sub("", text.strip())
    if called := _CALLED.match(said) or _CALLED_AR.match(said):
        return _alone(called["name"])
    if (we := _WE_ARE.match(said)) and not said.istitle():
        return None if we["name"][0].islower() or said.isupper() else _alone(we["name"])
    if _WE_DO.match(said):
        return None
    words = said.split()
    plain = [_plain_words(w) for w in words]
    first = plain[0].removeprefix("و") if plain else ""
    if len(words) > 1 and first in _WE_AR:
        at = 2 if plain[1] in _KINDS else 1   # "نحن شركة النور للتجارة" gives a name, "نحن شركة تجارية" does not
        return _alone(" ".join(words[1:])) if plain[at:] and plain[at].startswith("ال") else None
    return None if len(words) > 1 and first in _ABOUT_US else text.strip()


def _alone(name: str) -> str:
    """The name without the rest of its sentence."""
    return _REST.sub("", name).strip() or name.strip()
