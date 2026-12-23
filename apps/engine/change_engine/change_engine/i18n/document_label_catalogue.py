"""Loader for the document label catalogue (ERP-030): ``document_labels.json`` here.

The labels of the bilingual tax invoice (ERP-007) and of the branded documents (ERP-016) used to be
Python dicts; they now live in one catalogue with a ``reviewed`` flag per label for the native
Arabic review (ADR-0033). ``print_formats.bilingual_tax_invoice`` and
``print_formats.document_labels`` build their dicts from it under the same names as before.

Fails closed at import: a missing or extra group or field, a duplicate key, a non-text or blank
label, a flag that is not a real boolean, a key in both label groups, or ``reviewed: false`` in a
group the invoice prints without the review gate is refused, never repaired.
"""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Any

CATALOGUE_PATH = Path(__file__).resolve().parent / "document_labels.json"
# Printed by ERP-007 directly, without ``label_pair``'s review gate: only reviewed labels.
UNGATED_GROUPS = ("invoice", "invoice_titles", "invoice_fallbacks", "vat_categories")
# Read through ``label_pair``: an unreviewed label prints in dev and test only.
GATED_GROUPS = ("documents",)
GROUPS = (*UNGATED_GROUPS, *GATED_GROUPS)
_ENTRY_KEYS = frozenset(("ar", "en", "reviewed"))

Pair = tuple[str, str]


class DocumentLabelCatalogueError(ValueError):
    """The catalogue is malformed; the message names the group and key, never the copy."""


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [k for k, _ in pairs]
    repeated = sorted({k for k in keys if keys.count(k) > 1})
    if repeated:
        raise DocumentLabelCatalogueError(f"duplicate key {repeated}")
    return dict(pairs)


def check_catalogue(data: Any) -> dict[str, dict[str, tuple[Pair, bool]]]:
    """Group -> key -> ((Arabic, English), reviewed), after every check above."""
    if not isinstance(data, dict) or set(data) != {"about", "groups"}:
        raise DocumentLabelCatalogueError("catalogue must hold exactly about and groups")
    groups = data["groups"]
    if not isinstance(groups, dict) or tuple(groups) != GROUPS:
        raise DocumentLabelCatalogueError(f"groups must be exactly {', '.join(GROUPS)}, in order")
    checked: dict[str, dict[str, tuple[Pair, bool]]] = {}
    for group, entries in groups.items():
        if not isinstance(entries, dict) or not entries:
            raise DocumentLabelCatalogueError(f"{group} must hold labels")
        checked[group] = {}
        for key, entry in entries.items():
            where = f"{group}.{key}"
            if not isinstance(entry, dict) or set(entry) != _ENTRY_KEYS:
                raise DocumentLabelCatalogueError(f"{where} must hold exactly ar, en and reviewed")
            if not isinstance(entry["reviewed"], bool):
                raise DocumentLabelCatalogueError(f"{where}: reviewed must be true or false")
            if not entry["reviewed"] and group in UNGATED_GROUPS:
                raise DocumentLabelCatalogueError(f"{where}: this group prints without the review "
                                                  "gate; an unreviewed label belongs in documents")
            for lang in ("ar", "en"):
                if not isinstance(entry[lang], str) or not entry[lang].strip():
                    raise DocumentLabelCatalogueError(f"{where}.{lang} must be non-empty text")
            checked[group][key] = ((entry["ar"], entry["en"]), entry["reviewed"])
    shared = set(checked["invoice"]) & set(checked["documents"])
    if shared:  # label_pair reads both groups by key; one must never shadow the other
        raise DocumentLabelCatalogueError(f"keys in both invoice and documents: {sorted(shared)}")
    return checked


@lru_cache(maxsize=1)
def load_catalogue() -> dict[str, dict[str, tuple[Pair, bool]]]:
    raw = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicates)
    return check_catalogue(raw)


def labels(group: str) -> dict[str, Pair]:
    """Key -> (Arabic, English) of ``group``, in catalogue order (a new dict on every call)."""
    return {key: pair for key, (pair, _) in load_catalogue()[group].items()}


def unreviewed(group: str) -> frozenset[str]:
    """Keys of ``group`` whose Arabic no native reader has approved yet (ADR-0033)."""
    return frozenset(key for key, (_, reviewed) in load_catalogue()[group].items() if not reviewed)
