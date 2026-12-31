"""What scripts/check_engine_rigid_list.py does not follow or cannot resolve in the engine source, each with its reason (BPL-047).

The search fails closed: a record that reaches a call the search cannot resolve is on the list. The entries here are the only
exceptions, so they are also its only stated limits. An entry of a single function ends with a digest of that function's text.
When the function changes, disappears, or no longer needs the entry, the script fails and says which entry to read again.

What the walk takes for granted beside them stands in tables too: what the framework's own readers give back (LOADS, COPIES, READS
and TEXT in engine_rigid_calls.py, PLAIN_NAMES in engine_rigid_source.py), and the libraries that only compute (LIBRARIES). A method
name that no class of the three apps has belongs to a library, and a library shows where it is called by its own name.
"""

# Functions that do nothing until a record or a field is set up. The script checks that the record is on the list, or that
# the field is in `switchFields`, so a mapping cannot set it up. Names with a semicolon between them are all checked.
GUARDED = {
    "Workflow": "frappe.workflow.doctype.workflow_action.workflow_action.process_workflow_actions=1744287d4d",
    "Assignment Rule": """frappe.automation.doctype.assignment_rule.assignment_rule.apply=ba2ecf6256
        frappe.automation.doctype.assignment_rule.assignment_rule.update_due_date=41df63d983""",
    "User Type": "frappe.core.doctype.user_type.user_type.apply_permissions_for_non_standard_user_type=95377e3d13",
    "Energy Point Settings": "frappe.social.doctype.energy_point_rule.energy_point_rule.process_energy_points=d82816432b",
    "Milestone Tracker": "frappe.automation.doctype.milestone_tracker.milestone_tracker.evaluate_milestone=9e30cfbae1",
    "Service Level Agreement": """erpnext.support.doctype.service_level_agreement.service_level_agreement.apply=7352735ab1
        erpnext.support.doctype.service_level_agreement.service_level_agreement.on_communication_update=00cda887ff""",
    "Currency Exchange Settings": "erpnext.setup.utils.get_exchange_rate=fbeeee2495",
    "Contact.sync_with_google_contacts": """frappe.integrations.doctype.google_contacts.google_contacts.insert_contacts_to_google_contacts=96bfbe1a8f
        frappe.integrations.doctype.google_contacts.google_contacts.update_contacts_to_google_contacts=84e9c5b3fa""",
    "Event.sync_with_google_calendar": """frappe.integrations.doctype.google_calendar.google_calendar.insert_event_in_google_calendar=78ed315cb9
        frappe.integrations.doctype.google_calendar.google_calendar.update_event_in_google_calendar=ef3517c843
        frappe.integrations.doctype.google_calendar.google_calendar.delete_event_from_google_calendar=75c248d6a4""",
    "Project.users": """erpnext.projects.doctype.project.project.Project.send_welcome_email=8bcc5d3cc6
        erpnext.projects.doctype.project.project.Project.control_access_for_project_users=e7b35fe0ae""",
    "Customer.portal_users; Supplier.portal_users": "erpnext.controllers.website_list_for_contact.add_role_for_portal_user=2a09738d60",
}

# Functions the search does not go into. A name that ends with a dot stands for everything below it and has no digest: that is the
# framework's own machinery, which does the same for every record.
NOT_FOLLOWED = {
    "the framework's record class, naming, renaming and copying: save, submit, cancel and delete go on in the record's own methods":
        "frappe.model.",
    "database access, queries and caches: they run no method of a record":
        "frappe.database. frappe.query_builder. frappe.utils.caching. frappe.cache_manager. frappe.clear_cache=fbf406e4cc frappe.local_cache=a89b6955ba",
    "the job queue: the function that a job runs is followed by its own name":
        "frappe.utils.background_jobs.",
    "error reports and warnings: they send only when the server's own configuration turns that on":
        "frappe.utils.error. frappe.get_traceback=64a68e46b1 frappe.utils.get_traceback=851cd9ce21 frappe.utils.deprecations.",
    "translation, defaults, permission checks and the names of users and apps: they read":
        """frappe.translate. frappe.defaults. frappe.permissions. frappe.get_installed_apps=8f03aaf1b5 frappe.utils.get_fullname=3bbe508c4c
        frappe.utils.get_email_address=6fbb1350c4 frappe.desk.reportview.""",
    "web pages, print formats, templates and the search index: they show or index a record":
        """frappe.website. frappe.utils.jinja. frappe.utils.safe_exec. frappe.utils.print_utils. frappe.utils.pdf. frappe.search.
        frappe.desk.notifications. frappe.modules.""",
    "a file that is attached: it is stored, and gets no reader it did not have":
        "frappe.core.doctype.file.",
    "it follows a record for the user who writes it, and only when that user chose to":
        "frappe.desk.form.document_follow.",
    "it calls the function of the country instead of this one: the search follows both":
        "erpnext.allow_regional=1fabceb545",
    "a message about a failed job, to the people that Stock Reposting Settings name":
        "erpnext.stock.doctype.repost_item_valuation.repost_item_valuation.notify_error_to_stock_managers=7830c07511",
    "the button of a credit limit message sends it, no save does":
        "erpnext.selling.doctype.customer.customer.send_emails=029c8e80bc",
    "ending an assignment tells the people it was between; it starts none, and only a user or a listed record makes one":
        "frappe.desk.form.assign_to.set_status=89fc3f0016",
}

# Calls that cannot be resolved, or that change a setting, and that leave the record usable. One line: function | calls | digest.
OPEN = {
    (
        "it writes an amount, a link, a date or a status on the voucher being posted, on its row, or on the record that the row refers to. "
        "The type is computed from the voucher type, and no method runs but the one that sets the status or the rate of that voucher"
    ): """
        erpnext.stock.stock_ledger.update_entries_after.update_outgoing_rate_on_transaction | frappe.get_doc(sle.voucher_type, sle.voucher_no).update_stock_item_rate | b6f9717876
        erpnext.controllers.subcontracting_controller.SubcontractingController.__update_consumed_qty_in_subcontract_order | frappe.db.bulk_update | 7b37754915
        erpnext.accounts.doctype.gl_entry.gl_entry.update_outstanding_amt | frappe.db.set_value | 801fe68294
        erpnext.accounts.utils.update_voucher_outstanding | frappe.db.set_value | e5d98442a6
        erpnext.accounts.utils.sync_payment_schedule_outstanding | term.db_set | b0b68cf8c0
        erpnext.controllers.sales_and_purchase_return.get_rate_for_return | frappe.db.set_value | d2df966489
        erpnext.controllers.status_updater.StatusUpdater._update_children | SQL on a computed table | 3f0f80e15a
        erpnext.controllers.status_updater.StatusUpdater._update_percent_field | SQL on a computed table; frappe.db.set_value | e22d9e8720
        erpnext.controllers.stock_controller.StockController.delete_auto_created_batches | row.db_set | 0342b60ae3
        erpnext.controllers.stock_controller.StockController.update_inventory_dimensions | row.db_set | 47023ea6a2
        erpnext.controllers.stock_controller.StockController.create_serial_batch_bundle | row.db_set | 4778d93d7d
        erpnext.stock.doctype.packed_item.packed_item.set_incoming_rate_from_bundle | row.db_set | 73781afe2a
        erpnext.stock.doctype.stock_entry.stock_entry.StockEntry.update_subcontract_order_supplied_items | frappe.db.set_value | 8227418119
        erpnext.stock.doctype.stock_entry.stock_entry.StockEntry.update_work_order | pro_doc.run_method | 386ab5ff90
        erpnext.stock.doctype.stock_reservation_entry.stock_reservation_entry.StockReservationEntry.update_reserved_qty_in_voucher | frappe.db.set_value | 9838d9b7d7
        erpnext.stock.doctype.serial_and_batch_bundle.serial_and_batch_bundle.SerialandBatchBundle.delink_refernce_from_voucher | frappe.db.set_value | 5a4096a9bd
        erpnext.stock.doctype.repost_item_valuation.repost_item_valuation.RepostItemValuation._recalculate_valuation_rate | item.db_set | 97e0d949be
        erpnext.stock.serial_batch_bundle.SerialBatchBundle.delink_serial_and_batch_bundle | frappe.db.set_value | 52cb95622a
        erpnext.stock.serial_batch_bundle.SerialBatchBundle.make_serial_batch_no_bundle | frappe.db.set_value | d713b7dd10
        erpnext.stock.serial_batch_bundle.SerialBatchBundle.make_serial_batch_no_bundle_for_material_transfer | self.sle.db_set | dcf5e75fe9
        erpnext.stock.serial_batch_bundle.SerialBatchBundle.set_serial_and_batch_bundle | frappe.db.set_value; self.sle.db_set | a8d79ea6bb
        erpnext.stock.serial_batch_bundle.SerialBatchCreation.make_serial_and_batch_bundle | self.sle.db_set | 9265490072
        erpnext.stock.stock_ledger.update_entries_after.get_incoming_outgoing_rate_from_transaction | frappe.db.set_value | 75ba83315a
        erpnext.stock.stock_ledger.update_entries_after.update_rate_on_delivery_and_sales_return | frappe.db.set_value | 4430a3c8fd
        erpnext.stock.stock_ledger.update_entries_after.update_rate_on_purchase_receipt | frappe.db.set_value | dbc1a32070
        erpnext.accounts.doctype.sales_invoice.sales_invoice.SalesInvoice.update_asset | asset.db_set | ce70f04abe
        erpnext.accounts.doctype.purchase_invoice.purchase_invoice.PurchaseInvoice.update_advance_tax_references | frappe.qb.update | f54ce584ab
        erpnext.stock.doctype.item.item.set_item_default | frappe.db.set_value | f49db4bcfb
        hrms.hr.doctype.full_and_final_statement.full_and_final_statement.FullandFinalStatement.update_reference_document_payment_status | doc.db_set | 42448aa084
        erpnext.accounts.doctype.bank_transaction.bank_transaction.BankTransaction.clear_linked_payment_entry | frappe.db.set_value | 68a0ecc042""",
    (
        "it posts entries of the ledger, or posts them again: the record is a GL Entry, a Payment Ledger Entry, a Stock Ledger Entry or "
        "one of the repost records, or the voucher they belong to. Rule 9 keeps all of those ledger records out of a mapping"
    ): """
        erpnext.accounts.general_ledger.make_entry | gle.submit | 3e36793ba9
        erpnext.accounts.utils.create_payment_ledger_entry | ple.submit | 82c9a333cc
        erpnext.accounts.utils.repost_advance_payment_ledger | adv.submit | be88c3772d
        erpnext.stock.stock_ledger.make_entry | sle.db_set; sle.submit | abc295956e
        erpnext.stock.stock_ledger.update_args_in_repost_item_valuation | doc.db_set | 02cce004f4
        erpnext.stock.stock_ledger.update_entries_after.update_data_in_repost | self.repost_doc.db_set | 6d05fb4b1b
        erpnext.accounts.doctype.repost_accounting_ledger.repost_accounting_ledger._enqueue_repost | frappe.enqueue | 9b7b1de2d5
        erpnext.accounts.doctype.repost_accounting_ledger.repost_accounting_ledger._repost_allowed_hook_doctypes | repost_doc.make_gl_entries | 2bca4753b3
        erpnext.accounts.doctype.repost_accounting_ledger.repost_accounting_ledger._repost_invoices | invoice_doc.make_gl_entries | 9676444904
        erpnext.accounts.doctype.repost_accounting_ledger.repost_accounting_ledger._repost_pe_je | entry_doc.make_gl_entries | 5bfd8637fb
        erpnext.accounts.doctype.repost_accounting_ledger.repost_accounting_ledger._repost_purchase_receipt | receipt_doc.make_gl_entries | 75a888a5fb
        erpnext.accounts.utils.repost_gle_for_stock_vouchers | voucher_obj.get_gl_entries; voucher_obj.make_gl_entries | b546c1c8ff
        erpnext.stock.doctype.repost_item_valuation.repost_item_valuation.RepostItemValuation.recreate_stock_ledger_entries | doc.db_set; doc.update_stock_ledger | cebfd68384
        erpnext.controllers.accounts_controller.AccountsController._remove_references_in_repost_doctypes | repost_doc.save | 32aad603e8""",
    (
        "it makes the next document of the same trade from this one, with get_mapped_doc or a function of the same app that names the "
        "type: a Subcontracting Order, a Sales Invoice, a Purchase Receipt or a reversing Journal Entry"
    ): """
        erpnext.buying.doctype.purchase_order.purchase_order.make_subcontracting_order | target_doc.save; target_doc.submit | 43afbf522b
        erpnext.stock.doctype.delivery_note.delivery_note.DeliveryNote.make_return_invoice | return_invoice.save; return_invoice.submit | bf8b218fe5
        erpnext.stock.doctype.delivery_note.delivery_note.make_sales_invoice | target.run_method | fb1b35f1fb
        erpnext.subcontracting.doctype.subcontracting_receipt.subcontracting_receipt.make_purchase_receipt | target.set_missing_values; target_doc.save; target_doc.submit | 7cb50bade1
        erpnext.assets.doctype.asset.depreciation.reverse_depreciation_entry_made_after_disposal | reverse_journal_entry.submit | 14771399aa""",
    (
        "it saves the Journal Entry or the Payment Entry that an invoice is matched with; the function takes no other type"
    ): """
        erpnext.accounts.utils.reconcile_against_document | doc.build_gl_map; doc.save | 35d20520ed
        erpnext.accounts.utils.update_reference_in_journal_entry | journal_entry.save | da04965118
        erpnext.accounts.utils.update_reference_in_payment_entry | payment_entry.save; payment_entry.set_missing_values | 714a6c91a4""",
    (
        "it runs a query, which has a method of the same name as a record of the apps"
    ): """
        erpnext.accounts.utils.QueryPaymentLedger.query_for_outstanding | self.cte_query_voucher_amount_and_outstanding.run | 32ec5eaf22
        erpnext.stock.doctype.serial_and_batch_bundle.serial_and_batch_bundle.get_reserved_batches_for_pos | pos_invoices.run | 6158fa5b0c
        erpnext.stock.doctype.stock_reservation_entry.stock_reservation_entry._get_stock_reservation_entries_for_voucher | query.run | 61673a2fe9
        erpnext.stock.utils.get_stock_value_on | query.run | 46184e5cf6""",
    (
        "it calls a function that its caller or the lines above it name: a function of the same file, a method of its own class, or the "
        "rate of a stock queue. The hook that get_item_taxable_base reads is set by none of the three apps"
    ): """
        erpnext.accounts.doctype.tax_rule.tax_rule.get_tax_template | get_parents | 9e1e06bf37
        erpnext.stock.doctype.item.item.Item.validate_attributes_in_variants | body | 05f1efe795
        erpnext.utilities.transaction_base.validate_item_stock_uom_is_integer | row_filter | d10b69be16
        erpnext.stock.valuation.FIFOValuation.remove_stock | rate_generator | 2a93f30757
        erpnext.stock.valuation.LIFOValuation.remove_stock | rate_generator | 29f1f1e7f5
        erpnext.stock.doctype.serial_and_batch_bundle.serial_and_batch_bundle.SerialandBatchBundle.set_valuation_rate_for_return_entry | row.db_set | b2a7ce52f1
        erpnext.stock.get_item_details.get_default_cost_center | frappe.get_attr(path) | b736590cc4
        erpnext.controllers.taxes_and_totals.calculate_taxes_and_totals.get_item_taxable_base | frappe.get_attr(method) | 95fff6d4ba
        erpnext.controllers.status_updater.StatusUpdater.set_status | getattr(self, s[1]) | 88d591b58c
        erpnext.controllers.accounts_controller.AccountsController.validate | self.set_tax_withholding | 2b9a84a6fc""",
    (
        "the record is named in the lines above the call: an Address or a Contact that gets a link to the new party, a Contact, a "
        "Comment, a Batch, or the tasks of a project"
    ): """
        erpnext.selling.doctype.customer.customer.Customer.link_address_and_contact | linked_doc.save | dc01884b10
        erpnext.crm.doctype.prospect.prospect.Prospect.link_with_lead_contact_and_address | linked_doc.save | e54c2e9680
        erpnext.selling.doctype.customer.customer.make_contact | contact.insert | 70e5a49ecf
        erpnext.crm.utils.copy_comments | comment.insert | a90fba1c61
        erpnext.stock.doctype.batch.batch.make_batch | frappe.get_doc(kwargs).insert | e279a59084""",
    (
        "it writes a response time, a status, a time stamp, or the list of comments or assigned users on the record that a message, a "
        "comment or a to-do refers to. The two methods it runs by name are in none of the three apps"
    ): """
        erpnext.crm.utils.update_modified_timestamp | frappe.db.set_value | f00e8941b9
        frappe.core.doctype.comment.comment.update_comments_in_parent | frappe.db.set_value | 0caf5866f5
        frappe.core.doctype.communication.communication.set_avg_response_time | parent.db_set | a1a05c78be
        frappe.core.doctype.communication.communication.update_first_response_time | parent.db_set | 3d6c06ca95
        erpnext.support.doctype.issue.issue.set_first_response_time | issue.db_set | 63daacc21b
        frappe.desk.doctype.todo.todo.ToDo.update_in_reference | frappe.db.set_single_value; frappe.db.set_value | a3157654ae
        frappe.core.doctype.communication.communication.update_parent_document_on_communication | parent.db_set; parent.run_method | bd22d48f1d""",
    (
        "it writes the place in the tree on records of its own type"
    ): """
        frappe.utils.nestedset.update_add_node | frappe.qb.update | 95d437c3d6
        frappe.utils.nestedset.update_move_node | frappe.qb.update | 38a4925af1
        frappe.utils.nestedset.update_nsm | frappe.db.set_value | 01bad2091f""",
    (
        "it changes a setting to a value that gives no access and sends nothing: the first price list becomes the default one and a "
        "deleted one stops to be it, the merge of two items puts a stock setting back, and only one BOM, manufacturer or tax template of "
        "its kind stays the default one"
    ): """
        erpnext.stock.doctype.price_list.price_list.PriceList.set_default_if_missing | Buying Settings; Selling Settings | 2064da0c98
        erpnext.stock.doctype.price_list.price_list.PriceList.on_trash | b.save | 9529240197
        erpnext.stock.doctype.item.item.Item.recalculate_bin_qty | Stock Settings | ad03965cff
        erpnext.manufacturing.doctype.bom.bom.BOM.manage_default_bom | configures | 3556d03322
        erpnext.stock.doctype.item_manufacturer.item_manufacturer.ItemManufacturer.manage_default_item_manufacturer | configures | a63c6ff447
        erpnext.accounts.doctype.sales_taxes_and_charges_template.sales_taxes_and_charges_template.valdiate_taxes_and_charges_template | SQL on a computed table | 6f77bea989""",
}
