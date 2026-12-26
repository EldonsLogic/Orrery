"""CMP-046 (ADR-0142): install the UAE tax invoice facts on Sales Invoice, at install or migration time.

The engine runs a patch once per site and records it; a later change to the fields needs a new
patch entry. The rules stamp field (ADR-0177) came with the line ``... #rules-stamp`` in
``patches.txt``: the engine logs a patch by its whole line and runs and never skips it by its first
word, so this module runs again on sites that had it. It is in ``never_skip_patches`` (hooks.py): ``migrate --skip-failing`` stops at a
failure instead of passing over it. A failure after the field records were saved but before the
table change can leave every Sales Invoice save on that site failing, any company, until the
repair named in the error is run.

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
