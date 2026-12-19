"""ERP-030 (ADR-0135): give a site the "discount before VAT only" default and rule, at install or migration time."""

from change_engine.adapter.frappe_backend import apply_sales_discount_rule

PATCH = "change_engine.patches.erp_030_net_total_discount"


def execute():
    """Safe to run again: writes only what is missing or different. A failure stops the install or the migration."""
    import frappe

    try:
        apply_sales_discount_rule(frappe, frappe.local.site)
    except Exception as exc:
        cause = exc.__cause__ or exc
        site = frappe.local.site
        # The engine lists the app as installed and this patch as done before it runs the install hooks. After a failed
        # install, a second install or a migration alone would succeed without the rule, so the text names the repair.
        # `run-patch --force` runs it whatever is recorded; the migration then does the rest of the stopped step.
        raise RuntimeError(
            f"ERP-030: the rule 'sales discounts before VAT only' could not be set on {site}. "
            f"The site is not ready without it. Cause: {type(cause).__name__}: {cause}. "
            "Correct the cause. If the site was just being created, delete it and create it again. Otherwise run "
            f"'bench --site {site} run-patch --force {PATCH}' and then 'bench --site {site} migrate'. "
            "After a failed install, do not only install or migrate again: that succeeds without setting the rule."
        ) from exc
