"""Template rendering and outbound lint (OPR-015, design sections 4 and 7).

Text is a fixed catalog string plus a count and a deep link on the platform's own domain: no names, amounts or
document numbers. The text lives only in the web catalog under `channels.templates.<kind>`
(web/app/messages/{en,ar}.json) with ICU plural forms; this module renders it. Arabic is UNREVIEWED (ADR-0033). The
brand is written in Latin letters and, in Arabic, wrapped in bidi isolates together with the link (ADR-0066). Every
invisible character in this file is written as a \\u escape."""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from .errors import ChannelFailure
from .models import KINDS, LOCALES

# The consent texts that count, per channel; the last one is shown. The texts are in the web catalog under
# `channels.consent.<channel>.<version>` and a published one is never edited: a change is a new version. An older version
# stays in the row only when people who agreed to it need not be asked again (an open founder question).
CONSENT_VERSIONS = {"push": ("consent-v1",), "whatsapp": ("consent-v1",)}

FSI, PDI = "\u2068", "\u2069"  # FIRST STRONG ISOLATE, POP DIRECTIONAL ISOLATE
BRAND = "Seshna"
DEFAULT_CATALOG_DIR = Path(__file__).resolve().parents[3] / "web" / "app" / "messages"
_FORBIDDEN = re.compile(r"frappe|erpnext", re.I)  # engine invisibility (ADR-0016)
_KEPT = frozenset(("Ll", "Lu", "Lt", "Lo", "Nd"))  # what _flat keeps
_HIDDEN = frozenset(("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))  # control, format, surrogate, private, unassigned, separators
_JOINERS = frozenset("\u0640\u115f\u1160\u3164\uffa0")  # tatweel and the Hangul fillers: letters by category, but invisible
_URL = re.compile(r"(?:[a-z][a-z0-9+.-]*:(?=\S)|//|www\.)[^\s]*", re.I)  # no leading \b: a URL glued to a word counts
_DOMAIN_LIKE = re.compile(r"(?:[^\W_][\w-]*\.)+[^\W\d_]{2,}")  # bare host such as evil.example
_IPV4 = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?!\d|\.\d)")  # glued letters or a sentence-ending dot still count
_DOTS = str.maketrans({"\u3002": ".", "\uff0e": ".", "\uff61": ".", "\u00ad": None})  # ideographic, fullwidth, halfwidth; soft hyphen
_SECRET = re.compile(r"\b(?:sk|pk|rk|tok)[-_][A-Za-z0-9]{8,}|password", re.I)
_PLURAL = "{count, plural,"
_SELECTOR = re.compile(r"\s*(=\d+|zero|one|two|few|many|other)\s*\{([^{}]*)\}")


@lru_cache(maxsize=4)
def load_catalog(catalog_dir: str | None = None) -> dict:
    """Return {locale: catalog["channels"]} for every locale; any missing file, key or kind refuses."""
    base = Path(catalog_dir) if catalog_dir else DEFAULT_CATALOG_DIR
    try:
        out = {}
        for loc in LOCALES:
            section = json.loads((base / f"{loc}.json").read_text(encoding="utf-8"))["channels"]
            if not all(isinstance(section["templates"].get(k), str) for k in KINDS):
                raise KeyError("template")
            out[loc] = section
        return out
    except Exception:
        raise ChannelFailure("template_unavailable") from None


def _category(locale: str, n: int) -> str:
    """CLDR cardinal plural category for the two supported locales."""
    if locale == "ar":
        if n == 0:
            return "zero"
        if n == 1:
            return "one"
        if n == 2:
            return "two"
        if 3 <= n % 100 <= 10:
            return "few"
        if 11 <= n % 100 <= 99:
            return "many"
        return "other"
    return "one" if n == 1 else "other"


def _plural(message: str, locale: str, n: int) -> str:
    """Resolve the one `{count, plural, ...}` block (flat option bodies, `#` is the count); other ICU is refused."""
    start = message.find(_PLURAL)
    if start < 0:
        return message
    i, options = start + len(_PLURAL), {}
    while (m := _SELECTOR.match(message, i)) is not None:
        options[m.group(1)] = m.group(2)
        i = m.end()
    rest = message[i:].lstrip()
    if not rest.startswith("}") or "other" not in options:
        raise ChannelFailure("template_unavailable")
    body = options.get(f"={n}", options.get(_category(locale, n), options["other"]))
    return message[:start] + body.replace("#", str(n)) + rest[1:]


def render_template(kind: str, locale: str, count: int, link: str, catalog_dir: str | None = None) -> str:
    message = load_catalog(catalog_dir)[locale]["templates"][kind]
    text = _plural(message, locale, count)
    if locale == "ar":
        text = text.replace("{brand}", f"{FSI}{BRAND}{PDI}").replace("{link}", f"{FSI}{link}{PDI}")
    else:
        text = text.replace("{brand}", BRAND).replace("{link}", link)
    if "{" in text or "}" in text:
        raise ChannelFailure("template_unavailable")
    return text


def _fill(text: str, locale: str, **values: str) -> str:
    """Fixed text with our own values; in Arabic each value is a Latin run and gets its isolates."""
    for name, value in values.items():
        text = text.replace(f"{{{name}}}", f"{FSI}{value}{PDI}" if locale == "ar" else value)
    if "{" in text or "}" in text:
        raise ChannelFailure("template_unavailable")
    return text


def consent_text(channel: str, version: str, locale: str, catalog_dir: str | None = None) -> str:
    """The published text for exactly this channel, version and language, or a refusal."""
    try:
        if version not in CONSENT_VERSIONS[channel]:
            raise KeyError(version)
        text = load_catalog(catalog_dir)[locale]["consent"][channel][version]
    except (KeyError, TypeError):
        raise ChannelFailure("template_unavailable") from None
    return _fill(text, locale, brand=BRAND)


def render_code(locale: str, code: str, minutes: int, catalog_dir: str | None = None) -> str:
    try:
        text = load_catalog(catalog_dir)[locale]["code_message"]
    except KeyError:
        raise ChannelFailure("template_unavailable") from None
    return _fill(text, locale, code=code, brand=BRAND, minutes=str(minutes))


def _isolates_nest(text: str) -> bool:
    depth = 0
    for c in text:
        if c == FSI:
            depth += 1
        elif c == PDI:
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _has_hidden(text: str) -> bool:
    """True for any control, format, private-use, unassigned or line/paragraph-separator character other than our
    own isolates and the line feed. By Unicode category, so new invisible characters need no list."""
    return any(c not in (FSI, PDI, "\n") and unicodedata.category(c) in _HIDDEN for c in text)


def _flat(text: str) -> str:
    """NFKD text (so a mark never recomposes into one letter) reduced to its letters and decimal digits (Unicode
    categories Ll, Lu, Lt, Lo, Nd): what an engine name is searched in, whatever is placed between its letters."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if c not in _JOINERS and unicodedata.category(c) in _KEPT)


def lint_text(text: str, platform_domain: str, link: str | None = None) -> None:
    """Raise ChannelFailure('lint_failed') for an engine name (also split by spaces, joiners, combining marks or
    hidden characters; look-alike letters from other scripts are NOT covered), any hidden character (control,
    format, zero-width, bidi override, tag, private-use, unassigned, line or paragraph separator; tab included, line
    feed allowed), a URL off the platform domain (userinfo refused), or a secret shape. Our own isolates (U+2068, U+2069) must nest in order: reading left to right, the open-isolate depth never
    goes below zero and is zero at the end. With `link` (the rendered deep link), the text must hold it exactly once,
    followed by white space, the closing isolate or the end of the text (nothing glued to it), and, once it is removed and the rest NFKC-normalised (other dot forms mapped to ".", soft hyphens dropped), no
    bare IPv4 address and no other scheme (`x:` directly followed by a non-space), `//`, `www.` or domain-like
    token may remain, even glued to a word."""
    if link is not None:
        rest = unicodedata.normalize("NFKC", text.replace(link, " ")).translate(_DOTS)
        ends = re.search(re.escape(link) + r"(?=[\s\u2069]|$)", text)
        if text.count(link) != 1 or not ends or _URL.search(rest) or _DOMAIN_LIKE.search(rest) or _IPV4.search(rest):
            raise ChannelFailure("lint_failed")
    if _FORBIDDEN.search(_flat(text)) or _has_hidden(text) or not _isolates_nest(text):
        raise ChannelFailure("lint_failed")
    bare = _URL.sub(" ", text)
    if _SECRET.search(bare):
        raise ChannelFailure("lint_failed")
    for m in _URL.finditer(text):
        url = m.group(0).strip(FSI + PDI)
        try:
            parts = urlsplit(url)
            host, port = parts.hostname, parts.port
        except ValueError:
            raise ChannelFailure("lint_failed") from None
        if (parts.scheme != "https" or "@" in parts.netloc or port is not None
                or host != platform_domain.lower()):
            raise ChannelFailure("lint_failed")
