"""What a person reads for each outcome of the factory (`labels.json`, en and ar, same keys)."""
from __future__ import annotations

import json
from pathlib import Path

from .vet import ENGINE_NAMED

LABELS = json.loads(Path(__file__).with_name("labels.json").read_text(encoding="utf-8"))


def labels_for(status: str, code: str | None, reason: str | None = None) -> dict:
    """{"en": ..., "ar": ...}. The text for this reason where the way out differs, else the text of the code."""
    if code is None:
        key = f"status.{status}"
    else:
        key = f"reason.{code}.{'engine_named' if reason == ENGINE_NAMED else reason}"
        if key not in LABELS["en"]:
            key = f"reason.{code}"
    return {lang: LABELS[lang][key] for lang in ("en", "ar")}


def warning_labels(code: str, reason: str, way_out: str) -> dict:
    """{"en": ..., "ar": ...} for a person who has not approved yet: what is wrong, then the way out (`foresee.py`)."""
    key = f"warning.{code}{'.engine_named' if reason == ENGINE_NAMED else ''}"
    if key not in LABELS["en"]:
        key = f"warning.{code}"
    return {lang: f"{LABELS[lang][key]} {LABELS[lang][f'way.{way_out}']}" for lang in ("en", "ar")}
