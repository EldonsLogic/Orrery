"""Parse and vet the model's reply. The reply is untrusted text: a closed JSON shape, never repaired, every file
checked for hostile characters, injection phrases, secrets and forbidden scope before anything touches disk."""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

from component_request.text import injection, personal_data, scope_hits

from . import codes

MAX_FILES, MAX_FILE_CHARS, MAX_REPLY_CHARS = 12, 20_000, 120_000
_BAD = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}
_OK_CTRL = {"\n", "\t"}
_SAFE_PATH = re.compile(r"^(?:[a-z0-9_]+/)*[a-z0-9_]+\.(?:py|json)$")


class OutputRefused(Exception):
    def __init__(self, code: str, reason: str):
        super().__init__(f"{code}: {reason}")
        self.code, self.reason = code, reason


def _hostile(text: str) -> bool:
    if any(unicodedata.category(c) in _BAD and c not in _OK_CTRL for c in text):
        return True
    return injection(text) or personal_data(text)


def parse_files(text: Any, allowed: frozenset, required: frozenset) -> dict:
    """-> {path: content}. Raises OutputRefused. `required` paths must all be present."""
    if not isinstance(text, str) or not text or len(text) > MAX_REPLY_CHARS:
        raise OutputRefused(codes.MALFORMED_OUTPUT, "reply is empty or too large")
    try:
        doc = json.loads(text, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (ValueError, RecursionError):
        raise OutputRefused(codes.MALFORMED_OUTPUT, "reply is not JSON") from None
    items = doc.get("files") if isinstance(doc, dict) and set(doc) == {"files"} else None
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_FILES:
        raise OutputRefused(codes.MALFORMED_OUTPUT, "reply must be {\"files\": [...]} with 1 to 12 files")
    out: dict = {}
    for it in items:
        if not isinstance(it, dict) or set(it) != {"path", "content"} or not isinstance(it["path"], str) \
                or not isinstance(it["content"], str) or len(it["content"]) > MAX_FILE_CHARS:
            raise OutputRefused(codes.MALFORMED_OUTPUT, "each file is exactly {path, content} within size limits")
        p = it["path"]
        if not _SAFE_PATH.match(p) or ".." in p.split("/") or p in out or p not in allowed:
            raise OutputRefused(codes.BAD_PATH, "a file path is unsafe, repeated or not on the allow-list")
        out[p] = it["content"]
    if not required <= set(out):
        raise OutputRefused(codes.INCOMPLETE, "a declared test file or the translations are missing")
    for p, c in out.items():                     # hostile text first; scope second
        if _hostile(c) or _hostile(p):
            raise OutputRefused(codes.HOSTILE_OUTPUT, "control or bidi characters, an instruction, personal data or a secret")
    for p, c in out.items():
        if scope_hits(c, p):
            raise OutputRefused(codes.FORBIDDEN_OUTPUT, "generated text reaches ledger, tax, e-invoicing, payroll or audit scope")
    return out
