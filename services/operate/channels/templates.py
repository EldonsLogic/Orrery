"""Template registry and outbound lint (OPR-015, design sections 4 and 7).

Text is a fixed i18n string plus a count and a deep link on the platform's own domain: no names, amounts or document
numbers. Keys are `channels.templates.<kind>` for the web catalog. Arabic is UNREVIEWED (ADR-0033). The brand is
written in Latin letters and isolated for bidi (ADR-0066)."""
from __future__ import annotations

import re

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
_CONTROL = re.compile("[‪-‮⁦⁧‎‏\u0000-\u0008\u000b-\u001f\u007f]")
_URL = re.compile(r"\b(?:https?://|www\.)[^\s/?#]*[^\s]*", re.I)
_SECRET = re.compile(r"\b(?:sk|pk|rk|tok|key)[-_][A-Za-z0-9]{8,}|\b\d{6}\b(?=\D*$)|password|otp|\bcode\b", re.I)


def render_template(kind: str, locale: str, count: int, link: str) -> str:
    en, ar = TEMPLATES[kind]
    if locale == "ar":
        return ar.format(count=count, brand=f"{FSI}{BRAND}{PDI}", link=f"{FSI}{link}{PDI}")
    return en.format(count=count, brand=BRAND, link=link)


def lint_text(text: str, platform_domain: str) -> None:
    """Raise ChannelFailure('lint_failed') for an engine name, a control or bidi override character, a URL off the
    platform domain, or anything shaped like a secret. Our own isolates (U+2068, U+2069) are allowed."""
    if _FORBIDDEN.search(text) or _CONTROL.search(text) or _SECRET.search(text):
        raise ChannelFailure("lint_failed")
    for m in _URL.finditer(text):
        url = m.group(0).strip(FSI + PDI)
        host = re.match(r"(?:https?://)?([^/?#:]+)", url, re.I)
        if not host or host.group(1).lower() != platform_domain.lower() or not url.lower().startswith("https://"):
            raise ChannelFailure("lint_failed")
