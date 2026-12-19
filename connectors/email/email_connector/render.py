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
    r"\bsg\.[\w-]{16,256}\.[\w-]{16,}|\bkey-[0-9a-f]{32}\b|\bxox[abpr]-|\bgh[pousr]_[a-z0-9]{20,}|"
    r"\beyj[\w-]{8,256}\.[\w-]{8,}\.|\bbearer\s+[a-z0-9._~+/=-]{16,}|\basia[0-9a-z]{16}\b|\baiza[\w-]{35}|"
    r"\bsk-[\w-]{20,}")
# A found id is allowed only if it is exactly the sending tenant's; a hyphen or an underscore does not
# hide one (x-t_beta, ref_t_beta).
TENANT_ID = re.compile(r"(?<![a-z0-9])t_[a-z0-9_]{1,63}(?![a-z0-9_])")
# Links. A URL is found at its "://" by a loop (_urls), never by a regex; host runs are read by one pass over
# the characters (_host_runs), IPV6 has one quantifier over one character class, and SECRET bounds the runs
# that must be followed by a dot, so every check is linear in the field length (the old URL regex was
# quadratic on a long run like "a.a.a.").
SCHEME_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789+.-")
AUTHORITY_END = frozenset("/?#\\<>\"'`")
PATH_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789-._~!$&*+;=:@%/?#")
WORD = re.compile(r"\w")  # a letter or digit of any script, or an underscore
MARKS = ("Mn", "Mc")  # combining marks: part of a host run, never counted in a label's length
IPV6 = re.compile(r"\[[0-9a-f:.%]{2,}\]")
# Browsers read these as a dot in a host name (UTS 46); NFKC maps U+FF0E and U+FF61 but not U+3002.
DOTS = {"\u3002": ".", "\uff0e": ".", "\uff61": "."}
# Default-ignorable characters that are not Unicode format (Cf) characters: combining grapheme joiner, Hangul
# fillers, Khmer inherent vowels, Mongolian variation selectors, variation selectors (tags and VS17-256 by range).
IGNORABLE = frozenset("\u034f\u115f\u1160\u17b4\u17b5\u180b\u180c\u180d\u180e\u180f\u3164\uffa0"
                      + "".join(map(chr, range(0xFE00, 0xFE10))))
BLOB = re.compile(r"[a-z0-9+/=_-]{100,}")
# The same blob split by whitespace into pieces of 16 characters or more (prompt-injection-defence A30).
SPLIT_BLOB = re.compile(r"(?:[a-z0-9+/=_-]{16,}\s+)+[a-z0-9+/=_-]{16,}")
BLOB_SIZE = 100
# The contract caps no body length, so this is a documented constant: no rendered field is longer than 64 KiB
# of characters (a transactional or marketing email body is far shorter). It is checked before any scan, so
# no check runs on an oversized input; the checks themselves are linear.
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
    out, slots, has_unsubscribe, in_link = [], set(), False, False
    for part in parts:
        if not isinstance(part, dict) or len(part) != 1 or next(iter(part)) not in PART_KINDS:
            raise ContentRefused("EML-009")
        kind, value = next(iter(part.items()))
        if kind == "text" and isinstance(value, str):
            out.append(value)
            in_link = in_link and not any(ch.isspace() for ch in value)
        elif kind == "slot" and type(value) is int and 0 <= value < len(params):
            # A link target runs until whitespace: a param there would extend it (round-2 review M1).
            if in_link and params[value] and not params[value][0].isspace():
                raise ContentRefused("EML-009")
            in_link = in_link and not params[value]
            slots.add(value)
            out.append(params[value])
        elif kind == "link" and isinstance(value, str) and value.startswith("https://"):
            in_link = True
            out.append(value)
        elif kind == "unsubscribeLink" and value is True and purpose == "marketing":
            has_unsubscribe = in_link = True
            out.append(unsubscribe_url)
        else:
            raise ContentRefused("EML-009")
    if slots != set(range(len(params))):
        raise ContentRefused("invalid_request")
    if purpose == "marketing" and not has_unsubscribe:
        raise ContentRefused("EML-006")  # Gmail and Yahoo need the visible body link (section 4)
    return {"subject": subject, "body": "".join(out)}


def _ignorable(ch):
    """Unicode default-ignorable: format characters (zero-width, bidi marks, soft hyphen, tags) and IGNORABLE."""
    return unicodedata.category(ch) == "Cf" or ch in IGNORABLE or 0xE0000 <= ord(ch) <= 0xE0FFF


def _scan_form(raw):
    """Returns (text, where): ``raw`` NFKC-normalised and case-folded character by character, ignorable characters
    removed and dot look-alikes read as ".", and for each character of ``text`` the index of the raw character it
    came from (None when ``raw`` is ASCII and ``text`` is just ``raw`` lower-cased)."""
    if raw.isascii():
        return raw.lower(), None
    out, where = [], []
    for i, ch in enumerate(raw):
        for c in unicodedata.normalize("NFKC", ch).casefold():
            if not _ignorable(c):
                out.append(DOTS.get(c, c))
                where.append(i)
    return "".join(out), where


def _marker_form(raw):
    """Case-folded, NFKD, combining marks and ignorable characters dropped: ``Frappé`` and ``fra<U+3164>ppe``
    read as ``frappe``. Used for engine markers only, so a link host is never compared in an accent-folded form."""
    text = unicodedata.normalize("NFKD", raw.casefold())
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn" and not _ignorable(ch)).casefold()


def _urls(text):
    """(start, end, host) of each ``scheme://authority[path]`` in ``text``; host is None unless the scheme is
    exactly https. The whole URL is the span, path included, so its dotted file names are not read as hosts;
    the path stops at the first character outside PATH_CHARS (whitespace, a comma, a backslash, any non-ASCII
    character) and at the next "://", so whatever follows is scanned as text."""
    marks = [m.start() for m in re.finditer("://", text)]
    found = []
    for k, at in enumerate(marks):
        limit = marks[k + 1] if k + 1 < len(marks) else len(text)
        start = at
        while start > 0 and text[start - 1] in SCHEME_CHARS and at - start <= 32:
            start -= 1
        https = text[start:at] == "https" and (start == 0 or text[start - 1] not in SCHEME_CHARS)
        end = at + 3
        while end < limit and not text[end].isspace() and text[end] not in AUTHORITY_END:
            end += 1
        host = text[at + 3:end]
        if end < limit and text[end] in "/?#":
            while end < limit and text[end] in PATH_CHARS:
                end += 1
        elif end == limit or text[end] != "\\":
            host = host.rstrip(".,;:!)")  # sentence punctuation after a bare https://host
            end = at + 3 + len(host)
        found.append((start, end, host if https else None))
    return found


def _host_runs(text):
    """(start, run) of each run of letters or digits of any script, combining marks, underscores, dots and
    hyphens in ``text``, in one pass."""
    runs, start = [], None
    for i, ch in enumerate(text + " "):
        inside = ch in ".-" or WORD.match(ch) or unicodedata.category(ch) in MARKS
        if inside and start is None:
            start = i
        elif not inside and start is not None:
            runs.append((start, text[start:i]))
            start = None
    return runs


def _ending(label):
    """True if ``label`` can end a host name: it starts with a letter and has 2 or more characters besides
    combining marks (no top-level domain has one character, so "L.L.C.", "e.g." and "ص.ب" are not hosts)."""
    return label[:1].isalpha() and sum(unicodedata.category(ch) not in MARKS for ch in label) >= 2


def _bare_hosts(text):
    """(start, end, host) of each bare host in ``text``: a run of letters or digits of any script, combining
    marks, dots and hyphens (an underscore splits runs) with a label after a dot that can end a host
    (``_ending``), or four numeric labels in a row (IPv4), and each bracketed IPv6 literal. Leading and trailing
    dots and hyphens are not part of the host, and nothing before or after a run exempts it."""
    found = []
    for pos, run in _host_runs(text):
        for piece in run.split("_"):
            core = piece.strip(".-")
            labels = core.split(".")
            numeric = 0
            for label in labels:
                numeric = numeric + 1 if label.isdigit() and label.isascii() else 0
                if numeric == 4:
                    break
            if numeric == 4 or any(_ending(label) for label in labels[1:]):
                start = pos + len(piece) - len(piece.lstrip(".-"))
                found.append((start, start + len(core), core))
            pos += len(piece) + 1
    found.extend((m.start(), m.end(), m.group()) for m in IPV6.finditer(text) if ":" in m.group())
    return found


def _links(text):
    """Every URL, then every bare host in what is left once each URL is blanked out whole."""
    urls = _urls(text)
    rest = list(text)
    for start, end, _ in urls:
        rest[start:end] = " " * (end - start)
    return urls + _bare_hosts("".join(rest))


def _has_blob(text):
    if BLOB.search(text):
        return True
    return any(len(re.sub(r"\s+", "", m.group())) >= BLOB_SIZE for m in SPLIT_BLOB.finditer(text))


def outbound_filter(fields, tenant, link_hosts):
    """Raises ContentRefused("EML-009") on a control character (BODY_CONTROL for the body, CONTROL for every
    other field), an engine marker, a secret pattern, another tenant's id, a field over MAX_FIELD_CHARS, an
    encoded blob of 100 characters or more, a link or bare host (IPv4 and IPv6 included) whose host is not
    exactly in ``link_hosts`` over https, or a link whose raw text differs from the checked copy (an invisible
    character or a look-alike inside it).

    Checks run on the scan form (``_scan_form``). ``fields`` maps a header or part name to its rendered text;
    the From address is scanned for markers and secrets but not as a link (its domain is the verified sender
    domain, EML-003).
    """
    for raw in fields.values():
        if len(raw) > MAX_FIELD_CHARS:
            raise ContentRefused("EML-009")
    for name, raw in fields.items():
        if (BODY_CONTROL if name == "body" else CONTROL).search(raw):
            raise ContentRefused("EML-009")
        text, where = _scan_form(raw)
        if ENGINE.search(_marker_form(raw)) or SECRET.search(text) or _has_blob(text):
            raise ContentRefused("EML-009")
        if any(found != tenant.casefold() for found in TENANT_ID.findall(text)):
            raise ContentRefused("EML-009")
        if name == "from":
            continue
        for start, end, host in _links(text):
            if host not in link_hosts:
                raise ContentRefused("EML-009")
            if where is not None and raw[where[start]:where[end - 1] + 1].lower() != text[start:end]:
                raise ContentRefused("EML-009")  # normalising changed the link: the raw text sent differs
