"""Vet the model's reply. The reply is untrusted text: a closed JSON shape, never repaired, every file checked for
hostile characters, injection phrases, secrets and forbidden scope before anything touches disk."""
from __future__ import annotations

import copy
import json
import unicodedata
from typing import Any

from component_request.text import injection, personal_data

from ..approval import Refused
from ..vet import _deny, _no_duplicates, _no_engine, _strings, unverified
from . import codes
from .gate import SAFE_PATH, check_approved

MAX_FILE_CHARS, MAX_REPLY_CHARS = 20_000, 120_000
TRANSLATIONS = "translations.json"
OPTIONAL_FILES = ("loader.py", "__init__.py", "tests/__init__.py")
_BAD = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}
_OK_CTRL = {"\n", "\t"}


def _hostile(text: str) -> bool:
    if any(unicodedata.category(c) in _BAD and c not in _OK_CTRL for c in text):
        return True
    return injection(text) or personal_data(text)


def _json(text: str, reason: str) -> Any:
    def constant(_):
        raise ValueError("NaN or Infinity")
    try:
        return json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=constant)
    except (ValueError, RecursionError):
        raise Refused(codes.MALFORMED_OUTPUT, reason) from None


def _translations(content: str, keys: set) -> dict:
    """Exactly {"ar": {...}, "en": {...}}, both locales holding exactly the declared keys."""
    t = _json(content, "translations_not_json")
    if not isinstance(t, dict) or set(t) != {"ar", "en"}:
        raise Refused(codes.MALFORMED_OUTPUT, "translations_locales")
    for v in t.values():
        if not isinstance(v, dict) or set(v) != keys or not all(isinstance(x, str) and x.strip() for x in v.values()):
            raise Refused(codes.MALFORMED_OUTPUT, "translations_keys")
    return t


def parse_files(text: str, tests: set, i18n_keys: set) -> dict:
    """-> {path: content}: every declared test, the translations and at most the optional files."""
    if len(text) > MAX_REPLY_CHARS:
        raise Refused(codes.MALFORMED_OUTPUT, "size")
    doc = _json(text, "not_json")
    items = doc.get("files") if isinstance(doc, dict) and set(doc) == {"files"} else None
    if not isinstance(items, list) or not items:
        raise Refused(codes.MALFORMED_OUTPUT, "shape")
    allowed, out = {*tests, TRANSLATIONS, *OPTIONAL_FILES}, {}
    for it in items:
        if not isinstance(it, dict) or set(it) != {"path", "content"} or not isinstance(it["path"], str) \
                or not isinstance(it["content"], str) or len(it["content"]) > MAX_FILE_CHARS:
            raise Refused(codes.MALFORMED_OUTPUT, "file_shape")
        p = it["path"]
        if not SAFE_PATH.fullmatch(p) or p in out or p not in allowed:
            raise Refused(codes.BAD_PATH, "path_not_allowed")
        out[p] = it["content"]
    if not {*tests, TRANSLATIONS} <= set(out):
        raise Refused(codes.INCOMPLETE, "file_missing")
    # Translations are scanned as decoded text too: an escape (\\u202e, Arabic as \\u0636...) cannot hide a word or a mark.
    texts = [*out, *out.values(), *_strings(_translations(out[TRANSLATIONS], i18n_keys))]
    if any(_hostile(t) for t in texts):          # hostile text first; the engine's name and scope second
        raise Refused(codes.HOSTILE_OUTPUT, "hostile_text")
    _no_engine(*texts)
    _deny(codes.FORBIDDEN_OUTPUT, *texts)
    return out


def vet(record: dict, text: str) -> tuple[dict, list]:
    """-> (the approved manifest, [(path, content)]). The model never writes the manifest: it is copied from the draft
    that people approved, without the claims nobody has checked (`unverified`, as for a component)."""
    d = check_approved(record)
    files = parse_files(text, {t["path"] for t in d["manifest"]["tests"]}, set(d["spec"]["i18n_keys"]))
    return unverified(copy.deepcopy(d["manifest"])), sorted(files.items())
