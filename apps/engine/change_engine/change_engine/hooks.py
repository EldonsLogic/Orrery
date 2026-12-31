"""
Change engine: Frappe app registration.

Registers runtime policy enforcement, Hijri companion synchronization, the
business record event outbox, and the internal-only request guard.
No Desk UI assets, no branding, no landing-page routing (the product UI is a separate service).
"""

_RECORD_DOCTYPES = (
    "Customer",
    "Sales Order",
    "Sales Invoice",
    "Delivery Note",
    "Item",
    "Item Price",
    "Price List",
    "Warehouse",
    "Stock Entry",
    "Stock Entry Type",
    "Stock Reconciliation",
    "Account",
    "Journal Entry",
    "Fiscal Year",
    "Company",
    "Address",
    "Contact",
)
_RECORD_HOOK_METHODS = (
    "after_insert",
    "on_update",
    "on_submit",
    "on_cancel",
    "on_update_after_submit",
    "on_trash",
    "after_rename",
)

app_name = "change_engine"
app_title = "Change Engine"
app_publisher = "Seshna"
app_description = "Guarded configuration apply layer: DDL plan gate, audited deploy, rollback, runtime policies"
app_email = "dev@example.invalid"
app_license = "TBD"  # see docs/legal/checklist.md (licence decision pending)

# Fresh installs mark patches complete without running them. Create the tables
# before app model synchronization invokes document validation hooks.
before_install = "change_engine.patches.ce_sec_003_create_policy_tables.execute"

after_install = [
    "change_engine.patches.erp_009_create_event_outbox.execute",
    "change_engine.patches.erp_025_create_act_as_nonce_table.execute",  # ERP-025 7b: spent proofs (ADR-0145 1.6)
    "change_engine.patches.erp_030_net_total_discount.execute",
    "change_engine.patches.cmp_046_exact_totals.execute",  # ADR-0188: totals not rounded to whole units
    "change_engine.patches.cmp_046_uae_invoice_facts.execute",
    "change_engine.importer.live_schema.ensure_tables",
    "change_engine.outgoing_mail.enforce_settings",  # ERP-025 slice 8d: mail names no engine (ADR-0016)
]

# ERP-013 slice B: the opening importer's state tables (CREATE TABLE IF NOT EXISTS), made at migrate time,
# never inside an import transaction. The live importer itself stays switched off (importer/live.py).
after_migrate = ["change_engine.importer.live_schema.ensure_tables",
                 "change_engine.outgoing_mail.enforce_settings"]  # ERP-025 slice 8d, existing sites too

# ERP-025 slice 8d (ADR-0016): the engine's site header is taken off every new mail.
make_email_body_message = ["change_engine.outgoing_mail.drop_engine_header"]
# The welcome mail names the company or the product, never the engine (upstream reads the last app's hook).
welcome_email = "change_engine.outgoing_mail.welcome_email"

# ERP-030: `bench migrate --skip-failing` records a failed patch as skipped and goes on. These always stop it.
# Run over all sites, the migration stops at the first site where it fails: the sites after it are not migrated.
# CMP-046 (ADR-0142): the UAE tax invoice fields, so that a site is never left with a skipped install.
never_skip_patches = [
    "change_engine.patches.erp_030_net_total_discount",
    "change_engine.patches.cmp_046_uae_invoice_facts",
    "change_engine.patches.cmp_046_uae_profit_margin",  # ADR-0142 point 7
    "change_engine.patches.cmp_046_uae_party_facts",  # ADR-0142 point 8
    "change_engine.patches.cmp_046_exact_totals",  # ADR-0188
]

# ERP-020 / ADR-0016: headless engine. Deny every HTTP request unless it is on the internal
# allowlist (Desk, /login, website routes and unlisted API calls all get a plain 404).
# SEC-021: refuse a request that would reach an overridden upstream method without its override
# (upload callbacks and re-exported aliases skip `override_whitelisted_methods`).
before_request = [
    "change_engine.api.route_guard.enforce_internal_only",
    "change_engine.rq_job_controller.refuse_override_bypass",
    # ERP-025 7b (ADR-0145 1.5): the act-as proof of the document method only; last, as it sets the user.
    "change_engine.api.act_as_hook.enforce_act_as",
]

# ERP-008 DENY-63 (ADR-0039 item 23): the engine runs these inside its own authentication step, after a key or token
# has set the user and before dispatch. The list route refuses a field name the caller may not read (bare 404).
auth_hooks = ["change_engine.api.list_field_guard.enforce_list_fields"]

# SEC-021 round 10: a request whose error handling itself raised (no response) rolls back and closes its DB
# session, so its read transaction does not hold metadata locks until the thread's next request.
after_request = ["change_engine.rq_job_controller.end_unanswered_request"]

# SEC-021 / R-032: the background job list, count, single read and failed-job cleanup match only this
# site's exact `<site>::` job ids (upstream matched any id starting with the site name).
# Round 7: a Scheduled Job Type runs only a method registered in `scheduler_events` (any importable function before).
# Slice 2a: RQ Worker data is withheld from tenants: list empty, count 0, by-id answers as a missing worker (ADR-0099 section 4).
override_doctype_class = {
    "RQ Job": "change_engine.rq_job_controller.SiteScopedRQJob",
    "Scheduled Job Type": "change_engine.rq_job_controller.HookOnlyScheduledJobType",
    "RQ Worker": "change_engine.rq_worker_controller.SiteScopedRQWorker",
    "Email Queue": "change_engine.queued_invoice_email.SenderRightsEmailQueue",  # ERP-025 slice 8b
    "Auto Repeat": "change_engine.outgoing_mail.NoInvoiceMailAutoRepeat",  # ERP-025 slice 8d (ADR-0147)
}
override_whitelisted_methods = {
    "frappe.core.doctype.rq_job.rq_job.remove_failed_jobs": "change_engine.rq_job_controller.remove_failed_jobs",
}
# SEC-021 round 5: background jobs and Scheduled Job Types resolve a function by name with no override, so a
# job, or a scheduled row, that names an overridden upstream function is refused before it runs or is saved.
before_job = ["change_engine.rq_job_controller.refuse_override_bypass_job"]

# Runtime policy enforcement on supported write paths (Desk, REST, background jobs).
# NOTE: runs for every DocType; the policy store fails closed on database errors.
doc_events = {
    "*": {
        "validate": [
            "change_engine.api.endpoints.enforce_runtime_policies_on_validate",
            "change_engine.i18n.hijri_fields.sync_companions",
        ],
        "before_submit": [
            "change_engine.api.endpoints.enforce_runtime_policies_on_submit",
            "change_engine.i18n.hijri_fields.sync_companions",
        ],
        "before_update_after_submit": [
            "change_engine.api.endpoints.enforce_runtime_policies_on_update_after_submit",
            "change_engine.i18n.hijri_fields.sync_companions",
        ],
    },
    **{
        doctype: {method: "change_engine.adapter.record_events.record_document_event"
                  for method in _RECORD_HOOK_METHODS}
        for doctype in _RECORD_DOCTYPES
    },
    "Scheduled Job Type": {"validate": "change_engine.rq_job_controller.refuse_overridden_scheduled_job"},
    # ERP-025 slice 8d (ADR-0016): no engine footer, view link, unsubscribe link of one document or read pixel.
    "System Settings": {"validate": "change_engine.outgoing_mail.keep_settings_neutral"},
    "Email Account": {"validate": "change_engine.outgoing_mail.keep_account_neutral"},
    "Print Settings": {"validate": "change_engine.outgoing_mail.keep_print_as_pdf"},
}

# CMP-046 (ADR-0142): a UAE company's draft invoice gets the suggested answers of its tax invoice
# facts on every draft save; posting fills nothing and refuses a missing or contradicting fact. Added to the record
# event hooks of Sales Invoice above, which a second "Sales Invoice" key would replace.
doc_events["Sales Invoice"].update({
    "validate": "change_engine.print_formats.uae_invoice_facts.fill_defaults",
    "before_submit": "change_engine.print_formats.uae_invoice_facts.check_before_posting",
})

scheduler_events = {
    "all": ["change_engine.adapter.record_events.publish_pending"],
    # ERP-034 (Q-41, Q-563): the owner's weekly self-approved review report; raises on a
    # site with an approval journal until a reviewed owner delivery is wired.
    "weekly": ["change_engine.guarded_apply.self_approval_review.deliver_scheduled_reviews"],
    # ERP-025 7b (ADR-0145 1.6, 2.5): drop spent proofs an hour past expiry; send held-back alert counts each minute.
    "daily": ["change_engine.api.act_as_hook.delete_spent_nonces"],
    "cron": {"* * * * *": ["change_engine.api.act_as_hook.send_held_alerts"]},
}

# Jinja print-format helper for bilingual Arabic/English tax invoice rendering (ERP-007).
jinja = {
    "methods": [
        "change_engine.print_formats.bilingual_tax_invoice.render_frappe_sales_invoice_html",
    ]
}
