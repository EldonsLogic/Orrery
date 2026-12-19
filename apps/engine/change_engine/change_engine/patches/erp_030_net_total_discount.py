"""ERP-030 (ADR-0135): give a site the "discount before VAT only" default and rule, at install or migration time."""

from change_engine.adapter.frappe_backend import apply_sales_discount_rule


def execute():
    """Safe to run again: writes only what is missing or different. A failure stops the install or the migration."""
    import frappe

    try:
        apply_sales_discount_rule(frappe, frappe.local.site)
    except Exception as exc:
        cause = exc.__cause__ or exc
        raise RuntimeError(
            f"ERP-030: the rule 'sales discounts before VAT only' could not be set on {frappe.local.site}. "
            f"The site is not ready without it. Cause: {type(cause).__name__}: {cause}. "
            "Correct the cause, then run this step again."
        ) from exc
