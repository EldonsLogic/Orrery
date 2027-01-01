"""The fields of allowed records that no mapping writes (contracts/engine-rigid-fields.json `switchFields`, ADR-0199 point 7,
BPL-047), by group, as scripts/check_engine_field_list.py brought them up. The names are written out here a second time, so a
field that leaves the list turns a test red. The 52 fields of the first reading stand in test_cmp_rigid_list.py."""
import json

import pytest

import module_samples as M
import test_cmp_rigid_list as T
from compiler import rigid

GROUPS = {
    "checks": """
BOM: inspection_required;
Customer: dn_required so_required;
Delivery Note: ignore_pricing_rule posting_time set_posting_time;
Delivery Note Item: is_free_item;
Item: delivered_by_supplier inspection_required_before_delivery inspection_required_before_purchase;
Purchase Invoice: ignore_pricing_rule is_opening posting_time set_posting_time;
Purchase Invoice Item: delivered_by_supplier is_free_item;
Purchase Order: has_unit_price_items ignore_pricing_rule;
Purchase Order Item: against_blanket_order delivered_by_supplier is_free_item;
Purchase Receipt: ignore_pricing_rule posting_time set_posting_time;
Purchase Receipt Item: is_free_item;
Sales Invoice: ignore_pricing_rule is_consolidated is_debit_note is_discounted is_opening posting_time set_posting_time;
Sales Invoice Item: delivered_by_supplier is_free_item;
Sales Order: has_unit_price_items ignore_pricing_rule skip_delivery_note;
Sales Order Item: against_blanket_order delivered_by_supplier ensure_delivery_based_on_produced_serial_no is_free_item;
""",
    "limits": """
Item: max_discount over_billing_allowance over_delivery_receipt_allowance;
Manufacturing Settings: job_card_excess_transfer overproduction_percentage_for_sales_order
overproduction_percentage_for_work_order;
""",
    "blocks": """
BOM: is_active;
Customer: disabled is_frozen;
Item: disabled end_of_life;
Price List: enabled;
Purchase Invoice: on_hold release_date;
Supplier: hold_type is_frozen on_hold prevent_pos prevent_rfqs release_date warn_pos warn_rfqs;
""",
    "manufacturing": """
BOM: process_loss_qty;
Job Card: is_corrective_job_card process_loss_qty;
Manufacturing Settings: allow_editing_of_items_and_quantities_in_work_order backflush_raw_materials_based_on enforce_time_logs
get_rm_cost_from_consumption_entry material_consumption set_op_cost_and_scrap_from_sub_assemblies
validate_components_quantities_per_bom;
Operation: is_corrective_operation;
Work Order: process_loss_qty;
""",
    "stock": """
Delivery Note: set_target_warehouse;
Delivery Note Item: incoming_rate;
Item: asset_naming_series has_batch_no has_serial_no is_customer_provided_item is_grouped_asset is_stock_item retain_sample
sample_quantity;
Purchase Invoice: is_old_subcontracting_flow is_subcontracted set_from_warehouse supplier_warehouse;
Purchase Invoice Item: is_fixed_asset item_tax_amount landed_cost_voucher_amount rm_supp_cost sales_incoming_rate
valuation_rate;
Purchase Order: is_old_subcontracting_flow set_from_warehouse set_reserve_warehouse supplier_warehouse;
Purchase Order Item: is_fixed_asset;
Purchase Receipt: apply_putaway_rule is_old_subcontracting_flow is_subcontracted set_from_warehouse supplier_warehouse;
Purchase Receipt Item: amount_difference_with_purchase_invoice is_fixed_asset item_tax_amount landed_cost_voucher_amount
retain_sample return_qty_from_rejected_warehouse rm_supp_cost sales_incoming_rate sample_quantity valuation_rate;
Sales Invoice: set_target_warehouse;
Sales Invoice Item: asset_gross_value asset_value_after_depreciation incoming_rate is_fixed_asset;
Sales Order Item: is_stock_item valuation_rate;
Subcontracting Order: set_reserve_warehouse;
Work Order: has_batch_no has_serial_no;
""",
    "payment": """
Delivery Note: return_against;
Purchase Invoice: base_paid_amount base_write_off_amount clearance_date only_include_allocated_payments outstanding_amount
return_against total_advance update_billed_amount_in_purchase_order update_billed_amount_in_purchase_receipt
update_outstanding_for_self;
Purchase Order: advance_paid;
Purchase Receipt: return_against;
Sales Invoice: base_change_amount base_paid_amount base_write_off_amount change_amount loyalty_amount loyalty_points
only_include_allocated_payments outstanding_amount paid_amount return_against total_advance
update_billed_amount_in_delivery_note update_billed_amount_in_sales_order update_outstanding_for_self;
Sales Order: advance_paid loyalty_amount loyalty_points;
Subcontracting Receipt: return_against;
""",
    "posting": """
Delivery Note: amount_eligible_for_commission base_rounding_adjustment commission_rate conversion_rate disable_rounded_total
inter_company_reference is_internal_customer plc_conversion_rate represents_company rounding_adjustment total_commission;
Delivery Note Item: grant_commission;
Item: grant_commission;
Purchase Invoice: apply_tds base_rounding_adjustment conversion_rate disable_rounded_total inter_company_invoice_reference
is_internal_supplier plc_conversion_rate represents_company rounding_adjustment use_company_roundoff_cost_center
use_transaction_date_exchange_rate;
Purchase Invoice Item: apply_tds item_tax_rate service_end_date service_start_date service_stop_date;
Purchase Order: apply_tds base_rounding_adjustment conversion_rate disable_rounded_total inter_company_order_reference
is_internal_supplier plc_conversion_rate represents_company rounding_adjustment;
Purchase Order Item: apply_tds item_tax_rate;
Purchase Receipt: base_rounding_adjustment conversion_rate disable_rounded_total inter_company_reference is_internal_supplier
plc_conversion_rate represents_company rounding_adjustment use_transaction_date_exchange_rate;
Purchase Receipt Item: apply_tds item_tax_rate;
Sales Invoice: amount_eligible_for_commission base_rounding_adjustment commission_rate conversion_rate disable_rounded_total
inter_company_invoice_reference is_cash_or_non_trade_discount is_internal_customer plc_conversion_rate represents_company
rounding_adjustment total_commission use_company_roundoff_cost_center;
Sales Invoice Item: grant_commission service_end_date service_start_date service_stop_date;
Sales Order: amount_eligible_for_commission base_rounding_adjustment commission_rate conversion_rate disable_rounded_total
inter_company_order_reference is_internal_customer plc_conversion_rate represents_company rounding_adjustment total_commission;
Sales Order Item: grant_commission item_tax_rate;
Subcontracting Receipt: represents_company;
Supplier: is_internal_supplier represents_company;
""",
    "progress": """
Delivery Note: installation_status per_billed per_installed per_returned;
Delivery Note Item: billed_amt installed_qty packed_qty returned_qty;
Job Card: requested_qty transferred_qty;
Purchase Invoice: per_received;
Purchase Invoice Item: received_qty;
Purchase Order: per_billed per_received;
Purchase Order Item: billed_amt received_qty returned_qty subcontracted_quantity;
Purchase Receipt: per_billed per_returned;
Purchase Receipt Item: billed_amt returned_qty;
Sales Invoice Item: delivered_qty;
Sales Order: billing_status delivery_status per_billed per_delivered per_picked;
Sales Order Item: billed_amt delivered_qty gross_profit ordered_qty picked_qty planned_qty produced_qty production_plan_qty
requested_qty returned_qty stock_reserved_qty subcontracted_qty work_order_qty;
Subcontracting Order: per_received;
Subcontracting Receipt: per_returned;
Timesheet: total_billed_hours;
Work Order: disassembled_qty material_transferred_for_manufacturing produced_qty;
""",
    "sending": """
Communication: bcc cc delivery_status email_status read_by_recipient read_by_recipient_on read_receipt recipients send_after uid
unread_notification_sent;
Contact: pulled_from_google_contacts;
Event: add_video_conferencing pulled_from_google_calendar;
Lead: blog_subscriber;
Project: daily_time_to_send day_to_send first_email frequency from_time second_email to_time weekly_time_to_send;
""",
    "links": """
BOM: company quality_inspection_template;
CRM Note: added_by;
Communication: email_account email_template user;
Contact: user;
Customer: account_manager customer_group loyalty_program;
Delivery Note: auto_repeat company cost_center customer_group letter_head shipping_rule tax_category taxes_and_charges tc_name;
Delivery Note Item: against_pick_list brand cost_center expense_account item_group item_tax_template material_request
quality_inspection;
Item: brand item_group quality_inspection_template;
Item Price: brand;
Job Card: company quality_inspection quality_inspection_template;
Lead: company lead_owner qualified_by;
Operation: quality_inspection_template;
Opportunity: customer_group opportunity_owner;
Purchase Invoice: auto_repeat company cost_center credit_to letter_head mode_of_payment shipping_rule subscription tax_category
tax_withholding_category taxes_and_charges tc_name unrealized_profit_loss_account write_off_account write_off_cost_center;
Purchase Invoice Item: asset_category brand cost_center deferred_expense_account expense_account item_group item_tax_template
material_request quality_inspection wip_composite_asset;
Purchase Order: auto_repeat company cost_center letter_head ref_sq shipping_rule tax_category tax_withholding_category
taxes_and_charges tc_name;
Purchase Order Item: brand cost_center expense_account item_group item_tax_template material_request supplier_quotation
wip_composite_asset;
Purchase Receipt: auto_repeat company cost_center letter_head shipping_rule tax_category taxes_and_charges tc_name;
Purchase Receipt Item: asset_category brand cost_center expense_account item_group item_tax_template material_request
provisional_expense_account quality_inspection wip_composite_asset;
Sales Invoice: account_for_change_amount additional_discount_account auto_repeat cash_bank_account company cost_center
customer_group debit_to letter_head loyalty_program loyalty_redemption_account loyalty_redemption_cost_center pos_profile
shipping_rule subscription tax_category taxes_and_charges tc_name unrealized_profit_loss_account write_off_account
write_off_cost_center;
Sales Invoice Item: asset cost_center deferred_revenue_account discount_account expense_account income_account item_group
item_tax_template pos_invoice quality_inspection;
Sales Order: auto_repeat company cost_center customer_group letter_head shipping_rule tax_category taxes_and_charges tc_name;
Sales Order Item: brand cost_center item_group item_tax_template material_request prevdoc_docname;
Subcontracting Order: company letter_head;
Subcontracting Receipt: auto_repeat company letter_head;
Supplier: default_bank_account tax_category tax_withholding_category;
Task: completed_by;
Timesheet: employee user;
ToDo: allocated_to assigned_by assignment_rule role;
Work Order: company material_request;
""",
}
GROUPS = {name: {record.strip(): fields.split() for record, fields in (part.split(":") for part in text.split(";") if part.strip())}
          for name, text in GROUPS.items()}
WRITERS = (("adapter", "projects.taskStatuses"), ("certified_component", "manufacturing.bom.multiLevel"))


def _pairs(group):
    return [(record, field) for record, fields in GROUPS[group].items() for field in fields]


def test_the_list_holds_these_fields_and_no_others():
    here = {*T.PAIRS, *(pair for group in GROUPS for pair in _pairs(group))}
    assert len(here) == len(T.PAIRS) + sum(len(_pairs(group)) for group in GROUPS)
    assert {(record, field) for record, fields in T.LIST["switchFields"].items() for field in fields} == here


@pytest.mark.parametrize("environment", T.ENVIRONMENTS)
@pytest.mark.parametrize("group", GROUPS)
def test_no_entry_writes_a_field_of_the_group(environment, group):
    """One mapping with every field of the group, as the field of an entry and through a via."""
    pairs, base = _pairs(group), len(T.H.mapping()["entities"])

    def change(mp):
        for i, (record, field) in enumerate(pairs):
            new = {"engineDocType": record, "kind": "master", "submittable": False, "ledgerEffect": "none"}
            mp["entities"] += [
                {**new, "blueprintEntity": f"own_{i}", "fields": [T._field("value", field)]},
                {**new, "blueprintEntity": f"via_{i}", "engineDocType": "Sales Order", "fields": [
                    T._field("value", None, via={"engineDocType": record, "engineField": field, "key": {}})]}]
    found = {p for c, p, m in T._found(change, environment) if c == "CMP-MAP-009" and rigid.SWITCH in m}
    assert found == {f"/entities/{base + k}/fields/0" for k in range(2 * len(pairs))}


@pytest.mark.parametrize("environment", T.ENVIRONMENTS)
@pytest.mark.parametrize("group", GROUPS)
def test_no_module_setting_reaches_a_field_of_the_group(environment, group):
    """Whoever writes the setting, the certified component included."""
    pairs, first = _pairs(group), len(M.mapping()["moduleSettings"])

    def change(mp):
        mp["moduleSettings"] += [{"setting": path, "setBy": writer, "notes": "Test.",
                                  "engineTargets": [{"engineDocType": record, "engineField": field}]}
                                 for record, field in pairs for writer, path in WRITERS]
    found = {p for c, p, m in T._found(change, environment, modules=True) if c == "CMP-MAP-011" and rigid.SWITCH in m}
    assert found == {f"/moduleSettings/{first + i}/engineTargets/0" for i in range(2 * len(pairs))}


@pytest.mark.parametrize("name", ["golden-path", "purchasing", "modules"])
def test_no_shipped_mapping_writes_a_closed_field(name):
    mapping = json.loads((rigid.CONTRACTS / f"examples/engine-mapping-{name}.json").read_text(encoding="utf-8"))
    settings = [(t["engineDocType"], t["engineField"]) for s in mapping.get("moduleSettings", []) for t in s["engineTargets"]]
    assert [i for i in rigid.check_rigid_targets(mapping, {}, "sandbox") if rigid.SWITCH in i.message] == []
    assert [t for t in settings if rigid.is_switch(*t)] == []
