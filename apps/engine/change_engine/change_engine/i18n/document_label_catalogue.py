"""Loader for the document label catalogue (ERP-030): ``document_labels.json`` here.

The labels of the bilingual tax invoice (ERP-007) and of the branded documents (ERP-016) used to be
Python dicts; they now live in one catalogue with a ``reviewed`` flag per label for the native
Arabic review (ADR-0033). ``print_formats.bilingual_tax_invoice`` and
``print_formats.document_labels`` build their dicts from it under the same names as before.

Fails closed at import: a missing or extra group or field, a duplicate key, a non-text or blank
label, a label holding an invisible format or control character (Unicode Cf or Cc, such as a bidi
override), a flag that is not a real boolean, a key in both label groups, ``reviewed: false`` in a
group the invoice prints without the review gate, or a key set of such a group that differs from
the pinned one below (a renamed title, a missing VAT category) is refused, never repaired.

What a bad file does (read in a local engine image running Frappe 15.126.0; that CI and
production run the same version is UNVERIFIED): ``hooks.py`` names
``print_formats.bilingual_tax_invoice.render_frappe_sales_invoice_html`` as a Jinja method.
``frappe.utils.jinja.get_jinja_hooks`` imports it with ``importlib.import_module`` and catches
only ``ModuleNotFoundError``, so ``DocumentLabelCatalogueError`` from the import escapes
``get_jenv``, which keeps an environment only once it is built. Every Jinja render on the site
then fails (print view, web pages, e-mail templates), on every request, until the file is fixed:
nothing prints, and no invoice prints with a wrong word. A broken label dict in the old Python
module failed the same way. ``change_engine`` and ``hooks`` do not import this module and still
load. CMP-046 does, through ``bilingual_tax_invoice``: its install patch (in ``never_skip_patches``,
so a bad file stops the install or the migration) and its two Sales Invoice hooks (so a bad file
also stops every Sales Invoice save and posting on the site, any company). Whether
``bench migrate`` renders a template is not checked.
Any edit of the file is a legal-wording change: Tier 3, ADR-0140.
"""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Any
import unicodedata

CATALOGUE_PATH = Path(__file__).resolve().parent / "document_labels.json"
# Printed by ERP-007 directly, without ``label_pair``'s review gate, so the flag must be true; it
# records how the code has treated them since ERP-007, not a native review (ADR-0033, Q-933).
UNGATED_GROUPS = ("invoice", "invoice_titles", "invoice_fallbacks", "vat_categories")
# The exact keys, in order, of each ungated group: the code reads them by name, so a renamed or
# missing key would print a fallback title or a bare VAT code instead of the legal wording.
UNGATED_KEYS: dict[str, tuple[str, ...]] = {
    "invoice": (
        "seller", "customer", "invoice_number", "issue_date", "issue_time", "hijri_date",
        "currency", "vat_number", "cr_number", "address", "invoice_type", "preceding_invoice",
        "amendment_reason", "line_no", "item_code", "description", "quantity", "unit_price",
        "discount", "vat_rate", "vat_category", "line_amount", "total_taxable_amount",
        "total_vat_amount", "grand_total", "notes", "qr_caption", "standard_badge",
        "simplified_badge", "neutral_badge"),
    # "mode.transaction_type", read as (mode, transaction_type) by bilingual_tax_invoice
    "invoice_titles": (
        "zatca_sa.tax_invoice", "zatca_sa.simplified_tax_invoice", "zatca_sa.credit_note",
        "zatca_sa.debit_note", "neutral.credit_note", "neutral.debit_note"),
    "invoice_fallbacks": ("invoice_title", "party_unspecified"),
    "vat_categories": ("S", "Z", "E", "O"),
}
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
        if group in UNGATED_KEYS and tuple(entries) != UNGATED_KEYS[group]:
            raise DocumentLabelCatalogueError(f"{group} must hold exactly the pinned keys, in order "
                                              "(Tier 3: change the pin in the same reviewed PR)")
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
                if any(unicodedata.category(ch) in ("Cf", "Cc") for ch in entry[lang]):
                    raise DocumentLabelCatalogueError(f"{where}.{lang} holds an invisible format "
                                                      "or control character")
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
