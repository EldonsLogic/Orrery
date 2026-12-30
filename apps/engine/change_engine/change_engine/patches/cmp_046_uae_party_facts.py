"""CMP-046 (ADR-0142 point 8): add the hidden copy of the parties (``custom_uae_party_facts``) to sites that
already ran the earlier UAE tax invoice patches; the engine runs a patch only once per site.

It installs every UAE tax invoice field again, which changes nothing that is already there, and adds the
new column blank. Invoices posted before it hold no copy, and their UAE print is refused
(``uae_party_facts_missing``); nothing is copied for them afterwards. A fresh install runs the first patch
from ``after_install``, which installs this field too, and marks this one done. It is in
``never_skip_patches`` (hooks.py), and a failure names the repair, as the first patch does.
"""

from change_engine.patches.cmp_046_uae_invoice_facts import run

PATCH = "change_engine.patches.cmp_046_uae_party_facts"


def execute():
    """Safe to run again (``run-patch --force``)."""
    run(PATCH)
