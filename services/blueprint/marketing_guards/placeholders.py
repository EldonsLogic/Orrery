"""Placeholders in a template (contracts/blueprint-modules.md, "Rendering tenant text" and "Header-bound text and links").

The contract names no placeholder and no way to write one. Here a placeholder is written `{{name}}`, letter for letter one of
the closed list that the marketing component hands in. Everything else that looks like a placeholder is unknown: any other
brace, the ways other mail tools write them, and each of these written in percent codes, HTML codes or wide characters. A known
one written in codes is unknown too, because nothing would fill it. Signs that ordinary text uses as well, such as `[ ]`, count
when what is inside reads like a field. Signs nobody sees are looked through. So `[ghost]` is not seen: this check is safe only
with a renderer that fills nothing but `{{name}}` (README)."""
from __future__ import annotations

import html
import re
import unicodedata

from privacy.fields import field_class

from .refusals import PARTS, MarketingRefused

_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
# The contract: "never an email address, phone number, contact id or token". `field_class` knows some of them as whole words.
# These are the parts of a word that give one away: `emailaddress`, `userid`, `unsubscribe_link`.
_IDENTIFIER = re.compile(r"mail|phone|(?<!auto)mobile|whatsapp|telegram|contact|recipient|subscri|token|session|auth(?!ors?$|entic$)"
                         r"|login|username|inbox|identifier|^(?:tel|telno|wa|jwt|gsm|cell|sms)$|(?:id|ref|link|ur[il])s?$")
_ORDINARY = {"paid", "prepaid", "unpaid", "valid", "kid", "kids"}  # words that only end like one
# `subscription_price`, `eid_offer`. `eid` can also be the Emirates ID, so only in front of a word of the feast.
_HARMLESS = re.compile(r"(?:^|_)(?:subscription(?=_[a-z])|eid(?=_(?:offer|sale|discount|gift|greeting|holiday)))")
# On the whole name: `customer_number`, but `number_of_guests`; `to_address`, but `branch_address`, a place of our customer.
_WHOLE = re.compile(r"number$|user_name$|(?:^|_)(?:no|nr|num|key)$|(?<!^branch_)(?<!^store_)address")

# U+FFFD: codes that are no character. The braces of the second line are not folded by NFKC.
_SIGNS = re.compile("[{}\ufffd]|\\*\\||\\|\\*|\\[\\[|\\]\\]|<%"
                    "|[\u2774\u2775\u2983\u2984\u27e6\u27e7\u301a\u301b]|\u3010\u3010|\u3011\u3011"
                    r"|(?<![A-Za-z0-9])\$(?!USD?\b)[^\W\d]"  # `$name`; a price has a digit there, or is `$USD`
                    r"|@[^\W\d][\w.-]*@(?![A-Za-z0-9])")  # `@name@`; an address goes on after its last `@`
_PERCENT = re.compile(r"%%|%[A-Za-z_][\w.-]*%")  # only on decoded text: `%D8%A7` is an Arabic letter in a link
# `[x]`, `<x>`, `<<x>>`, `__x__` and `||x||` are used in ordinary text too, so `_reads_like_a_field` looks at x. A `[` right after
# a letter is a parameter of a link: `?filter[name]=`.
_LOOSE = re.compile("(?:(?:(?<![A-Za-z0-9_\\]])\\[|\u3010|<<?)[ +]?|__|\\|\\|)"
                    r"([^\W_](?:[\w .+-]{0,62}?[^\W_])??)"
                    "(?=[ +]?[\\]\u3011>]|__|\\|\\|)")
_FIELD = re.compile(
    r"(?:[a-z]+_)?(?:first|last|full|user|sur|nick)?_?[fl]?name"
    r"|(?:(?:your|customer|client|user|contact|recipient|member)_?)?(?:(?:e_?)?mail|phone|mobile)(?:_?(?:address|number|no))?"
    r"|(?:unsubscribe_?)?(?:link|url)"
    r"|(?:الاسم|اسم|اسمك)(?:_(?:الأول|الأخير|الكامل|العميل|الشركة))?|(?:البريد|بريدك)_الإلكتروني|رقم_(?:الهاتف|الجوال|الموبايل)")
# Signs nobody sees, after NFKC: Unicode's Default_Ignorable_Code_Point, U+FFF9 to U+FFFB, and control characters that are no
# white space.
_UNSEEN = re.compile("[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f\xad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u206f"
                     "\ufe00-\ufe0f\ufeff\ufff0-\ufffb\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]")
_CODES = re.compile("(?:%[0-9A-Fa-f]{2})+")
_ROUNDS = 5


def closed_list(names) -> tuple:
    """The component's list, checked once. A mistake in it is a mistake in code: ValueError, before anything is sent."""
    names = (None,) if isinstance(names, (str, bytes)) or not hasattr(names, "__iter__") else tuple(names)
    for name in names:
        if not isinstance(name, str) or not _NAME.fullmatch(name) or _identifies(name):
            raise ValueError("a placeholder list holds plain names, and none of an address, a phone number, an id or a token")
    return names


def _identifies(name: str) -> bool:
    name = _HARMLESS.sub("", name)
    letters = re.sub(r"\d", "", name)
    return bool(field_class(name) or _WHOLE.search(letters)) \
        or any(_IDENTIFIER.search(word) for word in letters.split("_") if word not in _ORDINARY)


def check(content, known: tuple) -> None:
    """Refuse content with an unknown placeholder in any of its texts, and content with no text or with a part nobody can read."""
    read = False
    for path, text in _texts(content):
        read = True
        if _unknown(text, known):
            raise MarketingRefused("MKG-006", next((p for p in reversed(path) if p in PARTS["en"]), "other"), "/".join(path))
    if not read:
        raise MarketingRefused("MKG-007")


def _texts(node, path: tuple = ()):
    """(path, text) of every string. A saved block that is only named would go out unread, so it is refused."""
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        if node.get("type") == "saved" or not all(isinstance(key, str) for key in node):
            raise MarketingRefused("MKG-007", where="/".join(path))
        for i, (key, value) in enumerate(node.items(), 1):
            yield from _texts(value, (*path, _step(key, i)))
    elif isinstance(node, (list, tuple)):
        for i, value in enumerate(node, 1):
            yield from _texts(value, (*path, _step(value.get("id") if isinstance(value, dict) else None, i)))
    elif node is not None and not isinstance(node, (bool, int, float)):
        raise MarketingRefused("MKG-007", where="/".join(path))


def _step(name, position: int) -> str:
    """One step of the path. It goes to our log, so a key or an id that is no plain name is given by its position."""
    return name if isinstance(name, str) and (name in PARTS["en"] or _NAME.fullmatch(name)) else str(position)


def _unknown(text: str, known: tuple) -> bool:
    for name in known:
        text = text.replace("{{" + name + "}}", " ")
    for _ in range(_ROUNDS):
        seen = unicodedata.normalize("NFKC", text)
        bare = _UNSEEN.sub("", seen)
        if any(_SIGNS.search(view) or any(_reads_like_a_field(found[1], known) for found in _LOOSE.finditer(view)) for view in (seen, bare)):
            return True
        decoded = html.unescape(_CODES.sub(_decoded, seen))
        if decoded == seen:
            return bool(_PERCENT.search(bare))
        text = decoded
    return True  # still not plain after this many rounds: nobody writes a link like that


def _decoded(codes: re.Match) -> str:
    """The text of `%D8%A7`. A byte that is no character stays as it is written when both its signs are letters, as in
    `20%Cashback`: such a byte is never part of a sign of a placeholder. Any other one gives U+FFFD."""
    signs = bytes.fromhex(codes[0].replace("%", "")).decode("utf-8", "surrogateescape")
    broken = {sign: f"{ord(sign) - 0xDC00:02X}" for sign in signs if "\udc80" <= sign <= "\udcff"}
    return "".join(sign if sign not in broken else "%" + broken[sign] if broken[sign].isalpha() else "\ufffd" for sign in signs)


def _reads_like_a_field(inside: str, known: tuple) -> bool:
    """A name of the list, a word with `_` in it, or one of the usual fields, such as `first name`."""
    name = re.sub(r"[ .+-]+", "_", inside.lower())
    return "_" in inside or name in known or bool(_FIELD.fullmatch(name))
