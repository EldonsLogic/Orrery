"""CMP-046 (ADR-0142): install the UAE tax invoice facts on Sales Invoice, at install or migration time.

The engine runs a patch once per site and records it; a later change to the fields needs a new
patch entry. ``migrate --skip-failing`` records a failure as skipped and runs it again at the next
migration; meanwhile a UAE company cannot post (fail closed).

Installed on every site: outside a UAE company the fields stay blank and nothing reads them. A site
where the patch did not run refuses posting a UAE company's invoice (``uae_invoice_facts_not_installed``).
"""

from change_engine.print_formats.uae_invoice_facts import install_fields

PATCH = "change_engine.patches.cmp_046_uae_invoice_facts"


def execute():
    """Safe to run again (``run-patch --force``). A failure stops the install or the migration, naming
    the repair."""
    import frappe

    try:
        install_fields(frappe)
    except Exception as exc:
        cause = exc.__cause__ or exc
        site = frappe.local.site
        raise RuntimeError(
            f"CMP-046: the UAE tax invoice fields could not be installed on {site}. "
            f"Cause: {type(cause).__name__}: {cause}. Correct the cause, then run "
            f"'bench --site {site} run-patch --force {PATCH}' and 'bench --site {site} migrate'."
        ) from exc
