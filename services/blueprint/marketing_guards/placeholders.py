"""Placeholders in a template (contracts/blueprint-modules.md, "Rendering tenant text" and "Header-bound text and links").

The contract names no placeholder and no way to write one. Here a placeholder is written `{{name}}`, letter for letter one of
the closed list that the marketing component hands in. Everything else that looks like a placeholder is unknown: any other
brace, the ways other mail tools write them, and each of these written in percent codes, HTML codes or wide characters. A known
one written in codes is unknown too, because nothing would fill it. Not seen: a word with no such sign around it, such as
`[first name]` or `$name`."""
from __future__ import annotations

import html
import re
import unicodedata
from urllib.parse import unquote

from privacy.fields import field_class
from toolapi.classify import tokens

from .refusals import PARTS, MarketingRefused

_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
# The contract: "never an email address, phone number, contact id or token". `field_class` knows the first two.
_IDENTIFIER_WORDS = {"id", "ref", "token", "contact", "recipient"}
# U+FFFD: codes that are no character, as in `%date%`, where %da is not one.
_SIGNS = re.compile("[{}\ufffd]|\\*\\||\\|\\*|\\[\\[|\\]\\]|<%|%>")
_PERCENT = re.compile(r"%%|%[A-Za-z_][\w.-]*%")  # only on decoded text: `%D8%A7` is an Arabic letter in a link
_ROUNDS = 5


def closed_list(names) -> tuple:
    """The component's list, checked once. A mistake in it is a mistake in code: ValueError, before anything is sent."""
    names = (None,) if isinstance(names, (str, bytes)) or not hasattr(names, "__iter__") else tuple(names)
    for name in names:
        if not isinstance(name, str) or not _NAME.fullmatch(name) or field_class(name) or set(tokens(name)) & _IDENTIFIER_WORDS:
            raise ValueError("a placeholder list holds plain names, and none of an address, a phone number, an id or a token")
    return names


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
        for key, value in node.items():
            yield from _texts(value, (*path, key))
    elif isinstance(node, (list, tuple)):
        for i, value in enumerate(node, 1):
            name = value.get("id") if isinstance(value, dict) else None
            yield from _texts(value, (*path, name if isinstance(name, str) and _NAME.fullmatch(name) else str(i)))
    elif node is not None and not isinstance(node, (bool, int, float)):
        raise MarketingRefused("MKG-007", where="/".join(path))


def _unknown(text: str, known: tuple) -> bool:
    for name in known:
        text = text.replace("{{" + name + "}}", " ")
    for _ in range(_ROUNDS):
        seen = unicodedata.normalize("NFKC", text)
        if _SIGNS.search(seen):
            return True
        decoded = html.unescape(unquote(seen))
        if decoded == seen:
            return bool(_PERCENT.search(seen))
        text = decoded
    return True  # still not plain after this many rounds: nobody writes a link like that
