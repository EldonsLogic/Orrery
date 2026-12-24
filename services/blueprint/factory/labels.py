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
