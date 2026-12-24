"""The one-click unsubscribe endpoint, ``https://<unsubscribe host>/u/<token>`` (RFC 8058, contract section 8).

``handle`` answers one request with (status, headers, page). A POST whose only field is
``List-Unsubscribe=One-Click`` (form or multipart, RFC 8058 section 3.2) stops marketing for the one recipient the
token names, before the 200. No login, no cookie, never a redirect (RFC 8058 section 3.1). Opening the link (GET) shows
the button only, as mail scanners open links by themselves. https://www.rfc-editor.org/rfc/rfc8058.html (2026-12-24).
"""

import hashlib
import json
import re
from email.parser import BytesParser
from email.policy import HTTP
from html import escape
from pathlib import Path
from urllib.parse import parse_qsl

from .gate import sha256_of
from .webhook import apply_event

LABELS = json.loads((Path(__file__).parent / "unsubscribe_labels.json").read_text(encoding="utf-8"))
TOKEN = re.compile(r"[0-9a-f]{32}")
MAX_BODY = 4096
UNKNOWN_PER_MINUTE = 60  # unknown tokens from one address; a known token is never counted or turned away
HEADERS = {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
           "X-Content-Type-Options": "nosniff", "X-Robots-Tag": "noindex",
           "Content-Security-Policy": "default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"}
FORM = ('<form method="post"><button name="List-Unsubscribe" value="One-Click">%s</button></form>')


def _page(status, *keys, form=False, **headers):
    """Both languages on one page: the request does not say which one the reader knows."""
    parts = []
    for language, direction in (("ar", "rtl"), ("en", "ltr")):
        words = LABELS[language]
        text = "".join("<p>%s</p>" % escape(words[k]) for k in keys) + (FORM % escape(words["button"]) if form else "")
        parts.append('<section lang="%s" dir="%s">%s</section>' % (language, direction, text))
    html = ('<!doctype html><html lang="ar"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<meta name="color-scheme" content="light dark"><title>%s</title></head><body><main>%s</main></body></html>'
            % (escape(" | ".join(LABELS[language]["button"] for language in ("ar", "en"))), "".join(parts)))
    return status, dict(HEADERS, **{k.replace("_", "-"): v for k, v in headers.items()}), html


def _one_click(request):
    """Whether the body is exactly the one field of RFC 8058 section 3.1."""
    kind = {str(k).lower(): v for k, v in (request.get("headers") or {}).items()}.get("content-type") or ""
    body = request.get("body") or b""
    try:
        if not kind.lower().startswith("multipart/form-data"):
            return parse_qsl(body.decode("ascii").strip(), keep_blank_values=True, max_num_fields=2) == [("List-Unsubscribe", "One-Click")]
        if "\r" in kind or "\n" in kind:
            return False
        parts = BytesParser(policy=HTTP).parsebytes(b"Content-Type: " + kind.encode("ascii") + b"\r\n\r\n" + body)
        [part] = parts.get_payload() if parts.is_multipart() else []
        return (part.get_param("name", header="content-disposition"), part.get_payload(decode=True).strip()) \
            == ("List-Unsubscribe", b"One-Click")
    except (ValueError, AttributeError, TypeError):
        return False


def handle(store, token, request, now):
    method = request.get("method")
    if method in ("GET", "HEAD"):
        return _page(200, "confirm", "kept", form=True)
    if method != "POST":
        return _page(405, "method", Allow="GET, HEAD, POST")
    if not isinstance(token, str) or not TOKEN.fullmatch(token):
        return _page(404, "unknown")
    if len(request.get("body") or b"") > MAX_BODY:
        return _page(413, "unreadable")
    if not _one_click(request):
        return _page(400, "unreadable")
    try:
        row = store.get("unsubscribe_tokens", sha256_of(token))
        if row is None:
            tries = store.count_recent(("unsubscribe_unknown", str(request.get("sourceIp"))), 60, now)
            return _page(404, "unknown") if tries <= UNKNOWN_PER_MINUTE else _page(429, "busy", Retry_After="60")
        _apply(store, row, now)
        return _page(200, "done")
    except Exception:  # never a false "done"
        return _page(503, "failed", Retry_After="60")


def _apply(store, row, now):
    """Write the suppression, the revoke and the event through the webhook's own path, once per opt-in of the person.

    The event id holds the person's own opt-ins: a repeat changes nothing, and the same link works again after a new
    opt-in. Everything comes from the token's row, so an old link works after the connection or the contact is gone.
    """
    opt_ins = sorted(str(c.get("id")) for c in store.rows("consents")
                     if (c.get("tenantId"), c.get("contactRef"), c.get("channel"), c.get("purpose"), c.get("status"),
                         c.get("capturedBy")) == (row["tenantId"], row["contactRef"], "email", "marketing", "granted", "contact"))
    event_id = "unsub_" + hashlib.sha256(json.dumps([row["tokenHash"], opt_ins]).encode()).hexdigest()[:32]
    claim = store.get("recipient_claims", (row["tenantId"], row["idempotencyKey"], row["contactRef"])) or {}
    apply_event({"store": store, "tenant": row["tenantId"], "connection": row["connectionRef"], "scheme": "one_click_token",
                 "cap": {"connectorId": row["connectorId"], "webhook": {"dedupRetentionHours": 192, "maxEventAgeHours": 168}},
                 "now": now, "sent": row, "source": "one_click_post"},
                {"providerEventId": event_id, "providerMessageId": claim.get("providerMessageId"), "type": "unsubscribed",
                 "occurred": None, "bounceType": None, "smtpStatus": None, "recipients": []})
