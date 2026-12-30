"""CMP-046 (ADR-0188): exact totals. Each currency our pages print gets its own smallest fraction, so an invoice total
is never rounded to whole units (AED 105.35 stays 105.35, not 105.00).

The engine rounds a total to a currency's ``smallest_currency_fraction_value``, and to whole units when it is blank or
0 (``frappe.utils.data.round_based_on_smallest_currency_fraction``, frappe 15.131.0). None of the four markets'
currencies has one as shipped. The global switch for rounded totals only sets the default of each invoice's own switch,
which a person can change on any invoice, so the setting is the fraction, not that switch: rounding to the currency's own minor unit leaves an exact total as it is.

The minor units are ``CURRENCY_PLACES``, the list our pages print and check; a currency of 0 places and any currency
outside it are left as they are. A fraction already set (for example by a person) is left too. The record is site-wide:
quotes, orders and purchase documents of the site follow it as well. Posted documents keep their stored totals; a draft
takes the exact total at its next save or posting, when the engine works its totals out again. Nothing is computed
here: this is a setting (ADR-0031).

Run at install (``after_install``) and once on each existing site at migration (``patches.txt``); in
``never_skip_patches``, so a migration stops at a failure, which names the repair.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

PATCH = "change_engine.patches.cmp_046_exact_totals"
_FIELD = "smallest_currency_fraction_value"


def wanted_fractions() -> dict[str, str]:
    """The fraction for each currency of ``CURRENCY_PLACES`` with minor units: 0.01 for 2 places, 0.001 for 3."""
    from change_engine.print_formats.document_reconciliation import CURRENCY_PLACES

    return {code: str(Decimal(1).scaleb(-places)) for code, places in CURRENCY_PLACES.items() if places > 0}


def apply_exact_totals(f: Any) -> dict[str, str]:
    """Set the fraction where it is blank or 0 and read it back; returns what was set. Safe to run again. A currency
    the site has no record of is skipped (nothing can be invoiced in it). Any failure is raised."""
    changed = {}
    for code, fraction in wanted_fractions().items():
        if not f.db.exists("Currency", code):
            continue
        if Decimal(str(f.db.get_value("Currency", code, _FIELD) or 0)) == 0:
            f.db.set_value("Currency", code, _FIELD, fraction)
            changed[code] = fraction
    if changed:
        f.clear_cache(doctype="Currency")
        wrong = [code for code, fraction in changed.items()
                 if Decimal(str(f.db.get_value("Currency", code, _FIELD) or 0)) != Decimal(fraction)]
        if wrong:
            raise LookupError(f"the smallest fraction did not stick for {', '.join(wrong)}")
    return changed


def execute():
    """Safe to run again (``run-patch --force``). A failure stops the install or the migration, naming the repair."""
    import frappe

    try:
        apply_exact_totals(frappe)
    except Exception as exc:
        cause = exc.__cause__ or exc
        site = frappe.local.site
        raise RuntimeError(
            f"CMP-046: the smallest currency fractions could not be set on {site}, so its totals may be rounded to "
            f"whole units. Cause: {type(cause).__name__}: {cause}. Correct the cause, then run "
            f"'bench --site {site} run-patch --force {PATCH}' and 'bench --site {site} migrate'."
        ) from exc
