"""Template registry and outbound lint (OPR-015, design sections 4 and 7).

Text is a fixed i18n string plus a count and a deep link on the platform's own domain: no names, amounts or document
numbers. Keys are `channels.templates.<kind>` for the web catalog. Arabic is UNREVIEWED (ADR-0033). The brand is
written in Latin letters and isolated for bidi (ADR-0066)."""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

from .errors import ChannelFailure

FSI, PDI = "⁨", "⁩"
# kind -> (en, ar)
TEMPLATES = {
    "approval_waiting": ("You have {count} item(s) waiting for you in {brand}. Open the app to review: {link}",
                         "لديك {count} عنصر بانتظارك في {brand}. افتح التطبيق للمراجعة: {link}"),
    "report_ready": ("{count} report(s) are ready in {brand}. Open the app to view: {link}",
                     "{count} تقرير جاهز في {brand}. افتح التطبيق للاطلاع: {link}"),
    "run_failed": ("{count} task(s) in {brand} did not finish. Open the app for details: {link}",
                   "{count} مهمة في {brand} لم تكتمل. افتح التطبيق للتفاصيل: {link}"),
}
BRAND = "Seshna"
_FORBIDDEN = re.compile(r"frappe|erpnext", re.I)  # engine invisibility (ADR-0016)
_CONTROL = re.compile("[\u202a-\u202e\u2066\u2067\u200b-\u200f\u2060\ufeff\u061c\u0000-\u0008\u000b-\u001f\u007f]")
_INVISIBLE = re.compile("[\u200b-\u200f\u2060\ufeff\u061c\u00ad\u202a-\u202e\u2066-\u2069\\s_.\\-]")
_URL = re.compile(r"\b(?:https?://|www\.)[^\s/?#]*[^\s]*", re.I)
_SECRET = re.compile(r"\b(?:sk|pk|rk|tok)[-_][A-Za-z0-9]{8,}|password", re.I)


def render_template(kind: str, locale: str, count: int, link: str) -> str:
    en, ar = TEMPLATES[kind]
    if locale == "ar":
        return ar.format(count=count, brand=f"{FSI}{BRAND}{PDI}", link=f"{FSI}{link}{PDI}")
    return en.format(count=count, brand=BRAND, link=link)


def lint_text(text: str, platform_domain: str) -> None:
    """Raise ChannelFailure('lint_failed') for an engine name (also split by spaces or invisible characters), a
    control, zero-width or bidi override character, a URL off the platform domain (userinfo refused), or a secret
    shape. Our own isolates (U+2068, U+2069) are allowed only balanced and around our brand and link."""
    flat = _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))
    if _FORBIDDEN.search(flat) or _CONTROL.search(text) or text.count(FSI) != text.count(PDI):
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
