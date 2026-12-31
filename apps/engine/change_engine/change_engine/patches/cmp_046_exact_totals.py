"""CMP-046 (ADR-0188): exact totals. Each currency our pages print gets its own smallest fraction, so an invoice total
is never rounded to whole units (AED 105.35 stays 105.35, not 105.00).

The engine rounds a total to a currency's ``smallest_currency_fraction_value``, and to whole units when it is blank or
0 (``frappe.utils.data.round_based_on_smallest_currency_fraction``, frappe 15.131.0). None of the four markets'
currencies has one as shipped. The global switch for rounded totals only sets the default of each invoice's own switch,
which a person can change on any invoice, so the setting is the fraction, not that switch: rounding to the currency's
own minor unit leaves an exact total as it is.

What the founders answered is exact totals at company set-up in the four countries (ADR-0188). This patch does more,
and each extra is a proposal, asked of both founders in issue 950, comment 8234330179, not answered: it also runs once
on each existing site at its next migration; the record is site-wide, so quotes, orders and purchase documents follow
it too; and KWD, BHD and OMR get 0.001. The minor units are ``CURRENCY_PLACES``, the list our pages print and check;
a currency of 0 places and any currency outside it are left as they are. A fraction already set (for example by a
person) is left too. Posted documents keep their stored totals; a draft takes the exact total at its next save or
posting, when the engine works its totals out again, so the patch prints how many open drafts carry a rounding
adjustment in a changed currency, per document type (a count only: a document's name can carry a customer's name). It
changes no draft. Nothing is computed here: this is a setting (ADR-0031).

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


def apply_exact_totals(f: Any) -> tuple[dict[str, str], list[str]]:
    """Set the fraction where it is blank or 0 and read it back; returns what was set and the codes skipped because
    the site has no record of them (nothing can be invoiced in such a currency). Safe to run again. Any failure is
    raised."""
    changed, skipped = {}, []
    for code, fraction in wanted_fractions().items():
        if not f.db.exists("Currency", code):
            skipped.append(code)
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
    return changed, skipped


# The engine's document types with a rounded total (erpnext 15.129.2, each with ``rounding_adjustment``).
ROUNDED_DOCTYPES = ("Quotation", "Sales Order", "Delivery Note", "Sales Invoice", "POS Invoice", "Supplier Quotation",
                    "Purchase Order", "Purchase Receipt", "Purchase Invoice")


def open_drafts_with_rounding(f: Any, codes) -> dict[str, int]:
    """How many drafts per document type carry a rounding adjustment in one of ``codes``: their total changes at their
    next save or posting. A count only, no names or amounts; nothing is changed."""
    if not codes:
        return {}
    counts = {}
    for doctype in ROUNDED_DOCTYPES:
        n = f.db.count(doctype, {"docstatus": 0, "rounding_adjustment": ["!=", 0], "currency": ["in", list(codes)]})
        if n:
            counts[doctype] = n
    return counts


def _repair(site: str, what: str, exc: BaseException) -> RuntimeError:
    """The error that stops the install or the migration: what failed, its cause and the repair."""
    cause = exc.__cause__ or exc
    # The engine lists the app as installed and every patch as done, and commits, before it runs the install
    # hooks (frappe 15.131.0 ``installer.install_app``, read, not run). After a failed install a migration runs
    # neither this patch nor the UAE invoice facts step after it, and the ERP-030 rule written just before it is
    # not yet committed (``apply_sales_discount_rule`` leaves that to its caller). So a new site is created again.
    return RuntimeError(
        f"CMP-046: {what} on {site}, so its totals may be rounded to whole units. Cause: {type(cause).__name__}: "
        f"{cause}. Correct the cause. If the site was just being created, delete it and create it again: after a "
        f"failed install, installing or migrating again succeeds without the fractions, the sales discount rule and "
        f"the UAE invoice fields. Otherwise run 'bench --site {site} run-patch --force {PATCH}' and then "
        f"'bench --site {site} migrate'."
    )


def execute():
    """Safe to run again (``run-patch --force``). A failure stops the install or the migration, naming the repair."""
    import frappe

    site = frappe.local.site
    try:
        changed, skipped = apply_exact_totals(frappe)
    except Exception as exc:
        raise _repair(site, "the smallest currency fractions could not be set", exc) from exc
    print(f"CMP-046: smallest fractions set on {site}: {', '.join(sorted(changed)) or 'none'}; "
          f"skipped, no currency record: {', '.join(sorted(skipped)) or 'none'}")
    try:
        drafts = open_drafts_with_rounding(frappe, changed)
    except Exception as exc:
        raise _repair(site, "the open drafts with a rounding adjustment could not be counted", exc) from exc
    if drafts:
        print(f"CMP-046: open drafts with a rounding adjustment on {site}, whose total changes at their next save or "
              f"posting: {', '.join(f'{doctype} {n}' for doctype, n in drafts.items())}")
