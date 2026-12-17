"""Rendering and the outbound filter of the email connector (DSC-026, contract section 5, EML-009).

A template revision is typed parts, never a string with placeholders: ``subject`` is literal text and
``body`` is a list of parts, each exactly one of ``text`` (template text), ``slot`` (index into
``params``), ``link`` (a fixed https URL from the template) or ``unsubscribeLink`` (the platform-built
one-click URL). So a param can fill a labelled body slot only, never a header or a link target.
The body is plain text; an HTML body (with escaping) is a later slice.

``outbound_filter`` is the prompt-injection-defence 5.3 filter plus the ADR-0016 engine-marker check,
run on the fully rendered message (subject, body, From, headers) before the provider sees it. A hit
refuses with ``EML-009``. Section 5.3's figures-against-tool-results check has no input here: an email
carries no model-computed figures in this slice.
"""

import re
import unicodedata

ENGINE = re.compile(r"(?<![a-z0-9])(?:frappe|erpnext|hrms|webshop|doctype|site_config|traceback)(?![a-z0-9])")
SECRET = re.compile(
    r"secret://|-----begin [a-z ]*private key|\bakia[0-9a-z]{16}\b|\bsk_(?:live|test)_[0-9a-z]{8,}|"
    r"\bsg\.[\w-]{16,}\.[\w-]{16,}|\bkey-[0-9a-f]{32}\b|\bxox[abpr]-|\bgh[pousr]_[a-z0-9]{20,}|"
    r"\beyj[\w-]{8,}\.[\w-]{8,}\.")
TENANT_ID = re.compile(r"(?<![a-z0-9_-])t_[a-z0-9_]{1,40}(?![a-z0-9_-])")
URL = re.compile(r"([a-z][a-z0-9+.-]*)://([^/\s<>\"'?#]*)")
BARE_HOST = re.compile(r"(?<![a-z0-9./-])(?:[a-z0-9-]{1,63}\.)+[a-z]{2,63}(?![a-z0-9-])")
BLOB = re.compile(r"[a-z0-9+/=_-]{100,}")
PART_KINDS = ("text", "slot", "link", "unsubscribeLink")


class ContentRefused(Exception):
    """Carries a refusal code only; never the content that caused it."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def template_hash(source):
    """sha256 of the canonical (JCS) source of one template revision (EML-017)."""
    from .gate import canonical_json, sha256_of
    return sha256_of(canonical_json(source))


def render(source, params, purpose, unsubscribe_url):
    """Returns {"subject", "body"}; raises ContentRefused. Every slot must be filled and every param used."""
    if not isinstance(source, dict) or set(source) != {"subject", "body"}:
        raise ContentRefused("EML-009")
    subject, parts = source["subject"], source["body"]
    if not isinstance(subject, str) or not isinstance(parts, list):
        raise ContentRefused("EML-009")
    out, slots, has_unsubscribe = [], set(), False
    for part in parts:
        if not isinstance(part, dict) or len(part) != 1 or next(iter(part)) not in PART_KINDS:
            raise ContentRefused("EML-009")
        kind, value = next(iter(part.items()))
        if kind == "text" and isinstance(value, str):
            out.append(value)
        elif kind == "slot" and type(value) is int and 0 <= value < len(params):
            slots.add(value)
            out.append(params[value])
        elif kind == "link" and isinstance(value, str) and value.startswith("https://"):
            out.append(value)
        elif kind == "unsubscribeLink" and value is True and purpose == "marketing":
            has_unsubscribe = True
            out.append(unsubscribe_url)
        else:
            raise ContentRefused("EML-009")
    if slots != set(range(len(params))):
        raise ContentRefused("invalid_request")
    if purpose == "marketing" and not has_unsubscribe:
        raise ContentRefused("EML-006")  # Gmail and Yahoo need the visible body link (section 4)
    return {"subject": subject, "body": "".join(out)}


def _scan_form(text):
    """NFKC, format characters (zero-width, bidi) removed, case-folded: look-alike forms match."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf").casefold()


def outbound_filter(fields, tenant, link_hosts):
    """Raises ContentRefused("EML-009") on an engine marker, secret pattern, another tenant's id, an
    encoded blob of 100 characters or more, or a link whose host is not exactly in ``link_hosts`` over https.

    ``fields`` maps a header or part name to its rendered text; the From address is scanned for markers
    and secrets but not as a link (its domain is the verified sender domain, EML-003).
    """
    for name, raw in fields.items():
        text = _scan_form(raw)
        if ENGINE.search(text) or SECRET.search(text) or BLOB.search(text):
            raise ContentRefused("EML-009")
        if any(found != tenant.casefold() for found in TENANT_ID.findall(text)):
            raise ContentRefused("EML-009")
        if name == "from":
            continue
        for scheme, host in URL.findall(text):
            if scheme != "https" or host not in link_hosts:
                raise ContentRefused("EML-009")
        for host in BARE_HOST.findall(URL.sub(" ", text)):
            if host not in link_hosts:
                raise ContentRefused("EML-009")
