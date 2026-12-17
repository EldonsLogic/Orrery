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

# ADR-0016: no customer-visible surface says the engine's name, so its names match anywhere, inside a
# word or next to digits (``erpnext15``, ``xfrappe``). The engine's generic terms keep word boundaries.
ENGINE = re.compile(r"frappe|erpnext|(?<![a-z0-9])(?:doctype|site_config|traceback)(?![a-z0-9])")
# C0 (CR and LF included), DEL, C1 (NEL included), U+2028, U+2029: never in any field but the body.
CONTROL = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029]")
# The plain-text body keeps tab, CR and LF and the Arabic direction marks (LRM, RLM, ALM, isolates);
# other controls and the bidi embeddings and overrides (U+202A to U+202E, display spoofing) are refused.
BODY_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e]")
SECRET = re.compile(
    r"secret://|-----begin [a-z ]*private key|\bakia[0-9a-z]{16}\b|\bsk_(?:live|test)_[0-9a-z]{8,}|"
    r"\bsg\.[\w-]{16,}\.[\w-]{16,}|\bkey-[0-9a-f]{32}\b|\bxox[abpr]-|\bgh[pousr]_[a-z0-9]{20,}|"
    r"\beyj[\w-]{8,}\.[\w-]{8,}\.|\bbearer\s+[a-z0-9._~+/=-]{16,}|\basia[0-9a-z]{16}\b|\baiza[\w-]{35}|"
    r"\bsk-[\w-]{20,}")
# A found id is allowed only if it is exactly the sending tenant's; a hyphen or an underscore does not
# hide one (x-t_beta, ref_t_beta).
TENANT_ID = re.compile(r"(?<![a-z0-9])t_[a-z0-9_]{1,63}(?![a-z0-9_])")
URL = re.compile(r"([a-z][a-z0-9+.-]*)://([^/\s<>\"'?#]*)")
BARE_HOST = re.compile(r"(?<![a-z0-9./-])(?:[a-z0-9-]{1,63}\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})(?![a-z0-9-])")
IPV4 = re.compile(r"(?<![0-9.])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![0-9]|\.[0-9])")
BLOB = re.compile(r"[a-z0-9+/=_-]{100,}")
# The same blob split by whitespace into pieces of 16 characters or more (prompt-injection-defence A30).
SPLIT_BLOB = re.compile(r"(?:[a-z0-9+/=_-]{16,}\s+)+[a-z0-9+/=_-]{16,}")
BLOB_SIZE = 100
# The contract caps no body length, so this is a documented constant: no rendered field is longer than 64 KiB
# of characters (a transactional or marketing email body is far shorter). It is checked before any scan, so
# the host regexes never run on an oversized input (a long dotted run is quadratic in BARE_HOST).
MAX_FIELD_CHARS = 64 * 1024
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
    if not isinstance(subject, str) or not isinstance(parts, list) or CONTROL.search(subject):
        raise ContentRefused("EML-009")  # the subject is a header: no CR, LF or other control character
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


def _marker_form(text):
    """The scan form with accents dropped (NFKD, combining marks removed): ``Frappé`` reads as ``frappe``.
    Used for engine markers only, so a link host is never compared in an accent-folded form."""
    text = unicodedata.normalize("NFKD", text)
    return _scan_form("".join(ch for ch in text if unicodedata.category(ch) != "Mn"))


def _has_blob(text):
    if BLOB.search(text):
        return True
    return any(len(re.sub(r"\s+", "", m.group())) >= BLOB_SIZE for m in SPLIT_BLOB.finditer(text))


def outbound_filter(fields, tenant, link_hosts):
    """Raises ContentRefused("EML-009") on a control character (BODY_CONTROL for the body, CONTROL for every
    other field), an engine marker, a secret pattern, another tenant's id, a field over MAX_FIELD_CHARS, an encoded blob of 100 characters
    or more, or a link, bare host or IPv4 address whose host is not exactly in ``link_hosts`` over https.

    ``fields`` maps a header or part name to its rendered text; the From address is scanned for markers
    and secrets but not as a link (its domain is the verified sender domain, EML-003).
    """
    for raw in fields.values():
        if len(raw) > MAX_FIELD_CHARS:
            raise ContentRefused("EML-009")
    for name, raw in fields.items():
        if (BODY_CONTROL if name == "body" else CONTROL).search(raw):
            raise ContentRefused("EML-009")
        text = _scan_form(raw)
        if ENGINE.search(_marker_form(raw)) or SECRET.search(text) or _has_blob(text):
            raise ContentRefused("EML-009")
        if any(found != tenant.casefold() for found in TENANT_ID.findall(text)):
            raise ContentRefused("EML-009")
        if name == "from":
            continue
        for scheme, host in URL.findall(text):
            if scheme != "https" or host not in link_hosts:
                raise ContentRefused("EML-009")
        bare = URL.sub(" ", text)
        for host in BARE_HOST.findall(bare) + IPV4.findall(bare):
            if host not in link_hosts:
                raise ContentRefused("EML-009")
