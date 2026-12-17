"""Loader for the transactional email copy catalogues (ERP-017): ``email_<template>.json`` here.

A catalogue holds, per string, the English and Arabic copy and a ``reviewed`` flag for the native
Arabic review (ADR-0033). The loader fails closed: an unknown or missing key, a non-text string, a
flag that is not a real boolean, or a ``$placeholder`` the caller does not allow for that key is
refused, so a catalogue edit cannot pull a slot value or a style token into the wrong place.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any, Mapping

CATALOGUE_DIR = Path(__file__).resolve().parent
LANGUAGES = ("ar", "en")
_ENTRY_KEYS = frozenset((*LANGUAGES, "reviewed"))
_PLACEHOLDER = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?", re.ASCII)


class EmailCopyError(ValueError):
    """The catalogue is malformed; the message names the key, never the copy."""


@dataclass(frozen=True)
class EmailCopy:
    words: dict[str, dict[str, str]]  # language -> key -> copy
    unreviewed_arabic: frozenset[str]


def catalogue_path(template_id: str) -> Path:
    if not re.fullmatch(r"[a-z][a-z0-9_]*", template_id):
        raise EmailCopyError("template id must be lower-case letters, digits and underscores")
    return CATALOGUE_DIR / f"email_{template_id}.json"


def load_catalogue(template_id: str) -> Any:
    return json.loads(catalogue_path(template_id).read_text(encoding="utf-8"))


def check_catalogue(data: Any, template_id: str,
                    placeholders: Mapping[str, frozenset[str]]) -> EmailCopy:
    """Check ``data`` against the keys and per-key placeholders the template allows."""
    if not isinstance(data, dict) or set(data) != {"about", "template_id", "strings"}:
        raise EmailCopyError("catalogue must hold exactly about, template_id and strings")
    if data["template_id"] != template_id:
        raise EmailCopyError("catalogue is for another template")
    strings = data["strings"]
    if not isinstance(strings, dict) or set(strings) != set(placeholders):
        raise EmailCopyError("catalogue keys do not match the template's keys")
    words: dict[str, dict[str, str]] = {lang: {} for lang in LANGUAGES}
    unreviewed = set()
    for key, entry in strings.items():
        if not isinstance(entry, dict) or set(entry) != _ENTRY_KEYS:
            raise EmailCopyError(f"{key} must hold exactly ar, en and reviewed")
        if not isinstance(entry["reviewed"], bool):
            raise EmailCopyError(f"{key}: reviewed must be true or false")
        if not entry["reviewed"]:
            unreviewed.add(key)
        for lang in LANGUAGES:
            text = entry[lang]
            if not isinstance(text, str) or not text.strip():
                raise EmailCopyError(f"{key}.{lang} must be non-empty text")
            # A bare '$', '$$' or '${' yields '', which no key allows.
            if not set(_PLACEHOLDER.findall(text)) <= placeholders[key]:
                raise EmailCopyError(f"{key}.{lang} uses a placeholder it may not use")
            words[lang][key] = text
    return EmailCopy(words, frozenset(unreviewed))
