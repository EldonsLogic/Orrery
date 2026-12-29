"""CMP-046 (ADR-0142 point 7): add the profit margin answer (``custom_uae_profit_margin_scheme``) to sites
that already ran ``cmp_046_uae_invoice_facts``; the engine runs a patch only once per site.

It installs every UAE tax invoice field again, which changes nothing that is already there, and adds the
new column blank: invoices posted before it keep a blank answer, which the UAE print refuses
(``uae_special_cases_missing``); a draft gets ``No`` suggested at its next save. A fresh install runs the
first patch from ``after_install``, which installs this field too, and marks this one done. It is in
``never_skip_patches`` (hooks.py), and a failure names the repair, as the first patch does.
"""

from change_engine.patches.cmp_046_uae_invoice_facts import run

PATCH = "change_engine.patches.cmp_046_uae_profit_margin"


def execute():
    """Safe to run again (``run-patch --force``)."""
    run(PATCH)
