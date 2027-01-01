"""What scripts/check_engine_rigid_list.py does not follow or cannot resolve in the engine source, each with its reason (BPL-047).

The search fails closed: a record that reaches a call the search cannot resolve is on the list. An entry of a single function ends
with a digest of that function's text. When the function changes, disappears, or no longer needs the entry, the script fails and
says which entry to read again.

The limits of the search are the entries below and these:
- What the walk takes for granted stands in tables: what the framework's own readers give back (LOADS, COPIES, READS and TEXT in
  engine_rigid_calls.py, PLAIN_NAMES in engine_rigid_source.py), and the libraries that only compute (LIBRARIES).
- A whole part of the framework, a name below that ends with a dot, has no digest. Its reason is read again by hand when a pin moves.
- A method called on an object that the framework keeps on `flags` or `local` is not followed, and neither is an operator or an
  iterator of a class. A method name that no class of the three apps has belongs to a library, and a library shows where it is called by
  its own name.
- Ledger records are no reason to list the record that writes them: rule 10 refuses them by themselves, and every voucher writes them.
  A record of LEFT_OUT, which a mapping may name itself, is no reason either.
- A text that the engine evaluates is followed back from the functions of erpnext and hrms (engine_rigid_text.py). A function of the
  framework that evaluates a field of a record of these two apps is not searched; a field made for code counts in any case.
- Code in the browser and the buttons of a form are no part of what happens when a record is written.
"""

# Functions that a record or a field steers. The script checks that the record is on the list, or that the field is in
# `switchFields`, so a mapping cannot set it up or change it. Names with a semicolon between them are all checked. They do nothing
# until it is set up, except for the records of INSTALLED.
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

# Records of GUARDED that installing the apps sets up already, with what their functions do from then on. The script looks at what an
# installation writes and fails when a record of GUARDED is missing here.
INSTALLED = {
    "Currency Exchange Settings":
        "when no rate is stored for a day, it asks the service that the engine is installed with. The request holds two currency codes and a "
        "date, and nothing of the record. The list keeps a mapping from naming another service",
    "User Type":
        "hrms installs one for employees. Its function runs when an Employee or a User is saved, and both are on the list",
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
    "translation, defaults, permission checks and the names of users and apps: each of these only reads, and one that writes is followed":
        """frappe.get_installed_apps=8f03aaf1b5 frappe.utils.get_fullname=3bbe508c4c frappe.utils.get_email_address=6fbb1350c4
        frappe.defaults.get_defaults=1ad464b140 frappe.defaults.get_global_default=a73b602768 frappe.defaults.get_user_default=c48477c82a
        frappe.defaults.get_user_default_as_list=44a14cd005 frappe.desk.reportview.append_totals_row=9fca216bc0
        frappe.desk.reportview.build_match_conditions=5c018c1737 frappe.desk.reportview.get_filters_cond=efb22945ba
        frappe.desk.reportview.validate_args=526ae659c8 frappe.permissions.get_allowed_docs_for_doctype=90122a9bf0
        frappe.permissions.get_role_permissions=d85adf4c45 frappe.permissions.get_roles=05b02148c4
        frappe.permissions.get_user_permissions=a6ece0e521 frappe.permissions.get_valid_perms=8d54357978
        frappe.permissions.has_permission=4fa76b64d0 frappe.permissions.has_user_permission=880a504073
        frappe.permissions.is_system_user=cbb4b8960b frappe.translate.clear_cache=65c086b824
        frappe.translate.get_all_translations=01e69b58e7 frappe.translate.get_user_lang=1aabd71dd6
        frappe.translate.print_language=5036e955dc""",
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

# Fields that are made for code, or that share their name with an evaluated one, and hold plain data. Anything else counts.
TEXT_IS_DATA = {
    "tax rates and amounts per item, which the engine writes and reads as JSON":
        """Purchase Invoice Item.item_tax_rate; Purchase Order Item.item_tax_rate; Purchase Receipt Item.item_tax_rate;
        Quotation Item.item_tax_rate; Sales Order Item.item_tax_rate; Supplier Quotation Item.item_tax_rate;
        Purchase Taxes and Charges.item_wise_tax_detail; Sales Taxes and Charges.item_wise_tax_detail""",
    "the names of the tasks that a task waits for, which its own save writes, with commas between them": "Task.depends_on_tasks",
    "the text of a message or a note. The evaluated field of this name is the one of a Letter Head, which is on the list":
        "Communication.content; Note.content",
    "the plain text of a received mail, which the engine shows and searches": "Communication.text_content",
}

# Functions that evaluate a text which the search cannot follow back to a text field, with where the text comes from.
TEXT_NOT_TRACED = {
    "the subject and the answer of an Email Template, which is on the list. The answer is read through a property of the record":
        """erpnext.crm.doctype.email_campaign.email_campaign.send_mail=6c68ea4730
        hrms.hr.doctype.leave_application.leave_application.LeaveApplication.notify_employee=842d82150f
        hrms.hr.doctype.leave_application.leave_application.LeaveApplication.notify_leave_approver=ca8e24f2bb""",
    "the weighing formula that its caller gives, which comes from a Supplier Scorecard, which is on the list. The score put into it is a number":
        """erpnext.buying.doctype.supplier_scorecard_period.supplier_scorecard_period.SupplierScorecardPeriod.calculate_weighted_score=a76475f6e3""",
    "the template of an Address Template, which is on the list":
        """erpnext.accounts.custom.address.get_shipping_address=84a74069e7""",
    "a template file of the apps, or a Print Format, which is on the list. The letter head in the same function is followed":
        """erpnext.accounts.doctype.process_statement_of_accounts.process_statement_of_accounts.get_html=1bcec1f723""",
    "the conditions that the source itself holds for each status":
        """erpnext.controllers.status_updater.StatusUpdater.set_status=88d591b58c""",
    "a card that the same function put into the cache before":
        """erpnext.setup.doctype.email_digest.email_digest.EmailDigest._set_accounting_cards=8403d52e88""",
    "an item and a warehouse that the engine wrote as the key of its own reposting data":
        """erpnext.stock.stock_ledger.get_item_wh_reposted_till_from_reposting_data=9fd9a302ce
        erpnext.stock.stock_ledger.update_entries_after.get_item_wh_wise_last_posted_sle=16fa900850""",
}

# Calls that cannot be resolved, or that change a setting, and that leave the record usable. One line: function | calls | digest.
OPEN = {
    (
        "it writes an amount, a quantity, a link, a date or a status on the voucher being posted, on its row, or on the record that the row "
        "refers to. The type is computed from the voucher type, read from the row, or named in the function (an Asset, a Work Order). The "
        "only methods that run are those that set the status, the rate, the dates or the quantities of that record"
    ): """
        erpnext.stock.stock_ledger.update_entries_after.update_outgoing_rate_on_transaction | frappe.get_doc(sle.voucher_type, sle.voucher_no).update_stock_item_rate | b6f9717876
        erpnext.controllers.subcontracting_controller.SubcontractingController.__update_consumed_qty_in_subcontract_order | frappe.db.bulk_update | 7b37754915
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
        erpnext.stock.doctype.serial_and_batch_bundle.serial_and_batch_bundle.SerialandBatchBundle.delink_refernce_from_voucher | frappe.db.set_value | 5a4096a9bd
        erpnext.stock.serial_batch_bundle.SerialBatchCreation.make_serial_and_batch_bundle | self.sle.db_set | 9265490072
        erpnext.stock.stock_ledger.update_entries_after.get_incoming_outgoing_rate_from_transaction | frappe.db.set_value | 75ba83315a
        erpnext.stock.stock_ledger.update_entries_after.update_rate_on_delivery_and_sales_return | frappe.db.set_value | 4430a3c8fd
        erpnext.stock.stock_ledger.update_entries_after.update_rate_on_purchase_receipt | frappe.db.set_value | dbc1a32070
        erpnext.accounts.doctype.sales_invoice.sales_invoice.SalesInvoice.update_asset | asset.db_set | ce70f04abe
        erpnext.accounts.doctype.purchase_invoice.purchase_invoice.PurchaseInvoice.update_advance_tax_references | frappe.qb.update | f54ce584ab
        erpnext.stock.doctype.item.item.set_item_default | frappe.db.set_value | f49db4bcfb
        erpnext.accounts.doctype.bank_transaction.bank_transaction.BankTransaction.clear_linked_payment_entry | frappe.db.set_value | 68a0ecc042""",
    (
        "it posts entries of the ledger, or posts them again: the record is a GL Entry, a Payment Ledger Entry, a Stock Ledger Entry or "
        "one of the repost records, or the voucher they belong to. Rule 10 keeps all of those ledger records out of a mapping"
    ): """
        erpnext.accounts.general_ledger.make_entry | gle.submit | 3e36793ba9
        erpnext.accounts.utils.create_payment_ledger_entry | ple.submit | 82c9a333cc
        erpnext.accounts.utils.repost_advance_payment_ledger | adv.submit | be88c3772d
        erpnext.stock.stock_ledger.make_entry | sle.db_set; sle.submit | abc295956e
        erpnext.stock.stock_ledger.update_args_in_repost_item_valuation | doc.db_set | 02cce004f4
        erpnext.stock.stock_ledger.update_entries_after.update_data_in_repost | self.repost_doc.db_set | 6d05fb4b1b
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
        erpnext.accounts.utils.reconcile_against_document | doc.save | 35d20520ed
        erpnext.accounts.utils.update_reference_in_journal_entry | journal_entry.save | da04965118
        erpnext.accounts.utils.update_reference_in_payment_entry | payment_entry.save; payment_entry.set_missing_values | 714a6c91a4""",
    (
        "it runs a query, which has a method of the same name as a record of the apps"
    ): """
        erpnext.accounts.utils.QueryPaymentLedger.query_for_outstanding | self.cte_query_voucher_amount_and_outstanding.run | 32ec5eaf22
        erpnext.stock.doctype.serial_and_batch_bundle.serial_and_batch_bundle.get_reserved_batches_for_pos | pos_invoices.run | 6158fa5b0c
        erpnext.stock.doctype.stock_reservation_entry.stock_reservation_entry._get_stock_reservation_entries_for_voucher | query.run | 61673a2fe9""",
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
    (
        "it writes a status, a date, a link, a quantity or an amount on a listed record that belongs to this document, field by field: the "
        "asset, the request, the pick list, the reservation or the claim that it settles, or the company's sales total. Of that "
        "record's own methods only the one that works out its status or its paid amount runs"
    ): """
        erpnext.accounts.doctype.dunning.dunning.set_dunning_status | Dunning | b90b0d18f0
        erpnext.accounts.doctype.invoice_discounting.invoice_discounting.InvoiceDiscounting.set_status | Invoice Discounting | 44dc1b90df
        erpnext.accounts.doctype.payment_request.payment_request.update_payment_requests_as_per_pe_references | Payment Request | d03d8a5d5b
        erpnext.accounts.doctype.purchase_invoice.purchase_invoice.PurchaseInvoice.update_gross_purchase_amount_for_linked_assets | Asset | 719e022438
        erpnext.accounts.doctype.sales_invoice.sales_invoice.SalesInvoice.update_asset | asset.set_status | ce70f04abe
        erpnext.accounts.utils.update_voucher_outstanding | ref_doc.set_status; ref_doc.set_total_advance_paid | e5d98442a6
        erpnext.assets.doctype.asset.asset.Asset.set_status | Asset | 6d8729a46a
        erpnext.assets.doctype.asset.depreciation._make_depreciation_entry | Asset | 554e1f8854
        erpnext.buying.doctype.supplier_quotation.supplier_quotation.SupplierQuotation.update_rfq_supplier_status | Request for Quotation Supplier | cd63d5e232
        erpnext.controllers.status_updater.StatusUpdater._update_percent_field | target.set_status | e22d9e8720
        erpnext.controllers.status_updater.StatusUpdater.set_status | Pick List | 88d591b58c
        erpnext.setup.doctype.company.company.update_company_current_month_sales | Company | 7e1b7f9947
        erpnext.stock.doctype.material_request.material_request.MaterialRequest.update_completed_qty | Material Request Item | 611e096f1d
        erpnext.stock.doctype.pick_list.pick_list.PickList._set_delivery_status_from_items | Pick List | 49679c0c3d
        erpnext.stock.doctype.pick_list.pick_list.PickList.update_bundle_delivered_qty | Pick List Item | 58982c8d3a
        erpnext.stock.doctype.pick_list.pick_list.PickList.update_status | Pick List | 9a116d7ed6
        erpnext.stock.doctype.purchase_receipt.purchase_receipt.PurchaseReceipt.update_assets | Asset | db8abc2ec2
        erpnext.stock.doctype.stock_entry.stock_entry.StockEntry.set_material_request_transfer_status | Material Request | dd854e8086
        erpnext.stock.doctype.stock_entry.stock_entry.StockEntry.update_quality_inspection | Quality Inspection | 747986ad8c
        erpnext.stock.doctype.stock_reservation_entry.stock_reservation_entry.StockReservationEntry.update_status | Stock Reservation Entry | 14becedec4
        hrms.controllers.employee_boarding_controller.update_employee_boarding_status | Employee Onboarding; Employee Separation | 2cea2fdbde
        hrms.hr.doctype.attendance.attendance.Attendance.unlink_attendance_from_checkins | Employee Checkin | f7462607c4
        hrms.hr.doctype.expense_claim.expense_claim.ExpenseClaim.set_status | Expense Claim | 8f8d516344
        hrms.hr.doctype.expense_claim.expense_claim.update_reimbursed_amount | Expense Claim | 64d674cb25
        hrms.payroll.doctype.salary_withholding.salary_withholding.SalaryWithholding.set_status | Salary Withholding | 060fe3291f""",
    (
        "a purchase, a sale or a return of a fixed asset makes, changes, depreciates or removes that asset and its schedule. It does so for an "
        "item that is marked as a fixed asset, and for the assets of that same document"
    ): """
        erpnext.assets.doctype.asset.depreciation.depreciate_asset | Asset | eb9de0c3bb
        erpnext.assets.doctype.asset.depreciation.reset_depreciation_schedule | Asset | 1fe381fe9d
        erpnext.assets.doctype.asset.depreciation.reverse_depreciation_entry_made_after_disposal | Asset; Asset Depreciation Schedule | 14771399aa
        erpnext.assets.doctype.asset_depreciation_schedule.asset_depreciation_schedule.make_new_active_asset_depr_schedules_and_cancel_current_ones | Asset Depreciation Schedule | 22cc730916
        erpnext.controllers.buying_controller.BuyingController.delete_linked_asset | Asset Movement | 3d98c0c879
        erpnext.controllers.buying_controller.BuyingController.make_asset | Asset | bc6e1c415f
        erpnext.controllers.buying_controller.BuyingController.update_fixed_asset | Asset; Asset Movement | 3a994157bb""",
    (
        "it reserves stock for the order in hand, or gives the reservation back. Stock Settings, which turns reservations on, is on the list"
    ): """
        erpnext.controllers.selling_controller.SellingController.update_stock_reservation_entries | Stock Reservation Entry | 7b1b4f91e4
        erpnext.controllers.selling_controller.give_back_stock_reservations | Stock Reservation Entry | c2eb79fcb7
        erpnext.stock.doctype.stock_reservation_entry.stock_reservation_entry.cancel_stock_reservation_entries | Stock Reservation Entry | 3d2e28718f
        erpnext.stock.doctype.stock_reservation_entry.stock_reservation_entry.create_stock_reservation_entries_for_so_items | Stock Reservation Entry | 13268af551""",
    (
        "the engine makes, submits, cancels, deletes or unlinks the Journal Entry that belongs to this voucher: an exchange difference, an advance, or "
        "the depreciation of an asset that it sells. What is in the entry comes from the engine"
    ): """
        erpnext.accounts.doctype.journal_entry.journal_entry.JournalEntry.cancel | Journal Entry | a043b790a0
        erpnext.accounts.doctype.journal_entry.journal_entry.JournalEntry.submit | Journal Entry | 95e59e288c
        erpnext.accounts.utils.create_gain_loss_journal | Journal Entry | a43703910b
        erpnext.accounts.utils.delete_exchange_gain_loss_journal | Journal Entry | 3a74dfc1ee
        erpnext.accounts.utils.remove_ref_doc_link_from_jv | Journal Entry Account | cdb5586ce2
        erpnext.assets.doctype.asset.depreciation._make_journal_entry_for_depreciation | Journal Entry | 4a0a443478
        erpnext.controllers.accounts_controller.AccountsController.create_advance_and_reconcile | Journal Entry | 816e00ef73""",
    (
        "a Work Order tells the Production Plan it comes from how much is ordered. The plan then works out its status again, and the quantity "
        "that it reserves of each raw material"
    ): """
        erpnext.manufacturing.doctype.production_plan.production_plan.ProductionPlan.set_status | Production Plan | 6d6b139c0d
        erpnext.manufacturing.doctype.production_plan.production_plan.ProductionPlan.update_status_and_bin_qty | Production Plan | 52a4891801
        erpnext.manufacturing.doctype.work_order.work_order.WorkOrder.update_ordered_qty | Production Plan Item; Production Plan Sub Assembly Item | 0089198fa4""",
}
