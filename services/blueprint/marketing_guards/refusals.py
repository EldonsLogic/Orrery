"""The one refusal of this package and its texts (`labels.json`, en and ar). A text never holds a number, a name or a word of
the template."""
from __future__ import annotations

import functools
import json
from pathlib import Path

CODES = {
    "MKG-001": "not_for_role",
    "MKG-002": "approval_not_for_role",
    "MKG-003": "access_not_checked",
    "MKG-004": "people_not_readable",
    "MKG-005": "segment_changed",
    "MKG-006": "unknown_placeholder",
    "MKG-007": "content_not_readable",
    "MKG-008": "required_blocks_not_readable",
}
_LABELS = json.loads(Path(__file__).with_name("labels.json").read_text(encoding="utf-8"))
PARTS = {lang: {key[len("part."):]: text for key, text in texts.items() if key.startswith("part.")}
         for lang, texts in _LABELS.items()}


class MarketingRefused(Exception):
    """`labels`: {"en", "ar"}, for the person. `where`: for our log and to mark the place in the template: the path to a
    text (plain names and positions only), a failed colour pair, or the kind of an error. It never holds data."""

    def __init__(self, code: str, part: str = "other", where: str = ""):
        self.code, self.reason, self.where = code, CODES[code], where
        self.labels = {lang: texts[f"refusal.{code}"].replace("{part}", PARTS[lang][part]) for lang, texts in _LABELS.items()}
        super().__init__(f"{code} {self.reason}")


def closed(code: str):
    """A guard that fails refuses: any other error inside it becomes this refusal, without the error's text. It is raised after
    the `except` block, because an error raised inside one keeps the first error on `__context__`, also with `from None`."""
    def wrap(guard):
        @functools.wraps(guard)
        def guarded(*args, **kwargs):
            try:
                return guard(*args, **kwargs)
            except MarketingRefused:
                raise
            except Exception as exc:
                kind = type(exc).__name__
            raise MarketingRefused(code, where=kind)
        return guarded
    return wrap
