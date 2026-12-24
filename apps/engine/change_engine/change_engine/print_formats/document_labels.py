"""Bilingual labels for the branded quote, purchase order and delivery note templates.

Labels shared with the tax invoice stay in ``BILINGUAL_LABELS`` (ERP-007). The labels here are
new in ERP-016, ERP-025 or CMP-046; both sets live in the i18n catalogue
``i18n/document_labels.json`` (ERP-030). Their Arabic wording was drafted without a native-speaker
review and is UNREVIEWED under ADR-0033 (a native Arabic speaker must review the document set
before any customer sees it): every such key has ``"reviewed": false`` in the catalogue and is in
``UNREVIEWED_ARABIC_LABELS``; a reviewer sets the flag to true only after approving its wording.

Renderers read every label through ``label_pair``. Outside dev and test (``CHANGE_ENGINE_ENV`` not
``dev`` or ``test``; unset counts as production, as in ERP-027) a document that needs an
unreviewed Arabic label is refused with ``UnreviewedArabicLabelError`` (round 6, fail closed).
"""

from __future__ import annotations

import os

from change_engine.i18n import document_label_catalogue

from .bilingual_tax_invoice import BILINGUAL_LABELS

ENGINE_ENV_VAR = "CHANGE_ENGINE_ENV"
REVIEW_EXEMPT_ENVS = frozenset({"dev", "test"})


class UnreviewedArabicLabelError(RuntimeError):
    """A document needs an Arabic label no native speaker has approved yet (ADR-0033)."""

    code = "unreviewed_arabic_label"

    def __init__(self, key: str) -> None:
        super().__init__(f"{self.code}: label '{key}' needs a native Arabic review before it "
                         "can print outside dev and test")
        self.key = key

# ERP-030: the labels and their review flags are read from the i18n catalogue
# (i18n/document_labels.json, group "documents"), not written here. Approving a label is
# changing its "reviewed" flag there to true and naming its key in NATIVE_APPROVED in
# tests/test_erp_030_label_catalogue.py (ADR-0140).
DOCUMENT_LABELS: dict[str, tuple[str, str]] = document_label_catalogue.labels("documents")

UNREVIEWED_ARABIC_LABELS: frozenset[str] = document_label_catalogue.unreviewed("documents")

_overlap = set(DOCUMENT_LABELS) & set(BILINGUAL_LABELS)
if _overlap:  # pragma: no cover - import-time guard against silently shadowing reviewed copy
    raise RuntimeError(f"ERP-016 labels shadow reviewed ERP-007 labels: {sorted(_overlap)}")

ALL_LABELS: dict[str, tuple[str, str]] = {**BILINGUAL_LABELS, **DOCUMENT_LABELS}


def require_review_exempt_env(key: str) -> None:
    """Refuse unreviewed Arabic copy ``key`` outside dev and test (unset counts as production)."""
    if os.environ.get(ENGINE_ENV_VAR, "").strip().lower() not in REVIEW_EXEMPT_ENVS:
        raise UnreviewedArabicLabelError(key)


def label_pair(key: str) -> tuple[str, str]:
    """(Arabic, English) for ``key``; refuses an unreviewed Arabic label outside dev and test."""
    if key in UNREVIEWED_ARABIC_LABELS:
        require_review_exempt_env(key)
    return ALL_LABELS[key]

# Quote status -> (fixed status token, icon). Colour is never the only signal (rule 40).
QUOTE_STATUSES: dict[str, tuple[str, str, str]] = {
    "pending": ("warning", "!", "status_pending"),
    "accepted": ("success", "✓", "status_accepted"),
    "expired": ("danger", "×", "status_expired"),
}
