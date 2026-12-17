"""The compiler refuses an operation whose `engineMethod` reaches a ledger record or a rigid engine field
(contracts/engine-mapping.schema.json `engineMethod`: "Never a raw ledger write"; engine-mapping.md "No operation
writes ledger entries directly" and rule 10; BPL-062, PR #747 review). CMP-MAP-009, from any mapping, in every
environment and status, with no exception. `engineMethod` is free text, so every unknown spelling fails closed."""
import glob
import json
from pathlib import Path

import pytest

from compiler.mapping import check_mapping

import cmp_helpers as H


def _method_issues(method, environment="sandbox", status=None):
    mp = H.mapping()
    if status:
        mp["status"] = status
    mp["operations"][0]["engineMethod"] = method
    issues = check_mapping(mp, H.blueprint(), {}, environment)
    return [i for i in issues if i.code == "CMP-MAP-009" and i.path == "/operations/0/engineMethod"]


@pytest.mark.parametrize("method", [
    "submit the GL Entry document",
    "insert a gl_entry row",
    "write Stock-Ledger-Entry rows directly",
    "insert a PaymentLedgerEntry",
    "post the ledger rows through the database",
    "set valuation_rate on the Item",
    "insert a draft Sales Order with doctype set to Journal Entry",
    "submit the GL Еntry document",  # Cyrillic E
    "submit the Sales Order\tdocument",
    "submit the Sales Order document​",
    # Sonnet security review of this fix: ledger writers naming no record, plurals, spellings, encodings, code.
    "call make_gl_entries",
    "insert GL Entries",
    "insert GLE rows",
    "set valuationRate",
    "set doc type to Journal Entry",
    "set parent_type",
    "insert tabGL%20Entry",
    "",
    "frappe.db.set_value",
    "update Bin stock_value",
    "cancel the Stock Ledger Entry document",
    "mapped document: make a GL Entry from the Sales Invoice",
    "submit the Sales Order document; then insert rows",
    # Advisor: a supported form around a record that only resembles a ledger record, or that the mapping does not map.
    "submit the GL Entries document",
    "insert a draft Stock Ledger Entries through the document API",
    "mapped document: make a GL Entry Row from the Sales Invoice",
    "submit the GLE document",
    "submit the Journal Entry document",
], ids=["ledger_record", "snake_case", "hyphens", "joined", "ledger_word", "rigid_field", "reserved_key",
        "cyrillic", "tab", "zero_width", "make_gl_entries", "plural", "abbreviation", "camel_case", "doc_type",
        "parent_type", "encoded", "empty", "code", "bin", "ledger_document", "mapped_to_ledger", "trailing_text",
        "form_plural", "form_plural_draft", "form_suffix", "form_abbreviation", "record_not_mapped"])
def test_a_method_reaching_a_ledger_record_or_rigid_field_is_refused(method):
    assert _method_issues(method)


@pytest.mark.parametrize("environment, status", [("sandbox", "draft"), ("production", "verified")])
def test_the_refusal_holds_in_every_environment_and_status(environment, status):
    assert _method_issues("submit the GL Entry document", environment, status)


def _all_mappings():
    repo = H.REPO
    files = sorted(glob.glob(str(repo / "contracts" / "examples" / "engine-mapping-*.json")))
    files.append(str(repo / "evals" / "tests" / "fixtures" / "engine-mapping-interview-template.json"))
    return [(Path(f).name, json.loads(Path(f).read_text(encoding="utf-8"))) for f in files]


@pytest.mark.parametrize("name, mapping", _all_mappings(), ids=[n for n, _ in _all_mappings()])
def test_every_example_method_passes_against_its_own_mapping(name, mapping):
    from compiler.rigid import check_operations
    assert mapping.get("operations") and check_operations(mapping) == []


# PR #747 line-by-line items 3 and 5 (Eldon): a method naming a refused record is refused even when the mapping maps it.

@pytest.mark.parametrize("record", ["Bin", "Advance Payment Ledger Entry", "Repost Item Valuation", "Ledger Merge",
                                    "Transaction Deletion Record", "Property Setter", "Server Script", "User"])
def test_a_method_on_a_refused_record_the_mapping_maps_is_refused(record):
    mp = H.mapping()
    mp["entities"].append({"blueprintEntity": "odd_row", "engineDocType": record, "kind": "master",
                           "submittable": True, "ledgerEffect": "none", "fields": []})
    mp["operations"][0]["engineMethod"] = f"submit the {record} document"
    from compiler.rigid import check_operations
    assert [i for i in check_operations(mp) if i.path == "/operations/0/engineMethod"]


def test_the_method_hint_names_both_articles_of_the_mapped_document_form():
    from compiler.rigid import METHOD_HINT
    assert "make a <Record>" in METHOD_HINT and "make an <Record>" in METHOD_HINT


# Rule 3 (ADR-0027; #747 delta-3 Fable check, open defect 1): every submit or cancel of an entry with a ledger effect
# carries humanFloor true. CMP-MAP-012, in every environment and status. The check trusts the declared ledgerEffect
# (Q-898 (2) stays open).

def _floor_issues(mp, environment="sandbox"):
    return [i.path for i in check_mapping(mp, H.blueprint(), {}, environment) if i.code == "CMP-MAP-012"]


def _op(mp, op_id):
    return next(k for k, o in enumerate(mp["operations"]) if o["id"] == op_id)


@pytest.mark.parametrize("op_id", ["submit_delivery", "post_invoice"])
@pytest.mark.parametrize("environment, status", [("sandbox", "draft"), ("production", "verified")])
def test_a_posting_submit_without_the_human_floor_is_refused(op_id, environment, status):
    mp = H.mapping()
    mp["status"] = status
    k = _op(mp, op_id)
    mp["operations"][k]["humanFloor"] = False
    assert _floor_issues(mp, environment) == [f"/operations/{k}/humanFloor"]


@pytest.mark.parametrize("op", [
    {"blueprintAction": "cancel", "engineMethod": "cancel the Sales Invoice document"},
    {"blueprintAction": "cancel", "toEntity": "sales_invoice", "engineMethod": "cancel"},
    {"blueprintAction": "submit", "toEntity": "delivery_note", "engineMethod": "submit"},
    {"blueprintAction": "post", "engineMethod": "submit the Delivery Note document"},
    {"blueprintAction": "approve", "toEntity": "sales_order", "engineMethod": "submit the Delivery Note document"},
    {"blueprintAction": "Submit", "toEntity": "sales_invoice", "engineMethod": "insert"},
    {"blueprintAction": "submit", "engineMethod": "submit"},
    {"blueprintAction": "cancel", "engineMethod": "cancel"},
    # Sonnet security review of this check: an unmapped entity, a child of a posting entry, the source entity.
    {"blueprintAction": "cancel", "toEntity": "purchase_invoice", "engineMethod": "cancel"},
    {"blueprintAction": "submit", "toEntity": "delivery_note_line", "engineMethod": "submit"},
    {"blueprintAction": "cancel", "fromEntity": "sales_invoice", "toEntity": "sales_order", "engineMethod": "cancel"},
    {"blueprintAction": "submit", "toEntity": "sales_order", "engineMethod": "submit the Delivery Note Item document"},
], ids=["cancel_by_method", "cancel_by_entity", "plain_submit_to_entity", "other_action_submits",
        "entity_and_method_differ", "action_case", "unresolved_submit", "unresolved_cancel", "unmapped_entity",
        "child_of_posting_entry", "from_posting_entity", "row_record_of_posting_entry"])
def test_a_posting_or_unresolved_submit_or_cancel_without_the_human_floor_is_refused(op):
    mp = H.mapping()
    mp["operations"].append(dict({"id": "extra", "idempotencyKeyParts": ["tenant"], "humanFloor": False}, **op))
    k = len(mp["operations"]) - 1
    assert _floor_issues(mp) == [f"/operations/{k}/humanFloor"]
    mp["operations"][k]["humanFloor"] = True
    assert _floor_issues(mp) == []


def test_an_entry_on_a_posting_record_that_declares_no_effect_still_needs_the_floor():
    """Sonnet security review: a second entry on Sales Invoice declaring ledgerEffect none, submitted by toEntity."""
    mp = H.mapping()
    invoice = next(em for em in mp["entities"] if em["blueprintEntity"] == "sales_invoice")
    mp["entities"].append(dict(invoice, blueprintEntity="credit_note", ledgerEffect="none"))
    mp["operations"].append({"id": "extra", "blueprintAction": "submit", "toEntity": "credit_note",
                             "engineMethod": "submit", "idempotencyKeyParts": ["tenant"], "humanFloor": False})
    assert _floor_issues(mp) == [f"/operations/{len(mp['operations']) - 1}/humanFloor"]


def test_a_parent_of_a_posting_child_entry_needs_the_floor():
    """Sonnet re-review: a child entry declaring a ledger effect makes its parent's submit a posting one."""
    mp = H.mapping()
    next(em for em in mp["entities"] if em["blueprintEntity"] == "sales_order_line")["ledgerEffect"] = "stock"
    k = _op(mp, "submit_sales_order")
    assert f"/operations/{k}/humanFloor" in _floor_issues(mp)


@pytest.mark.parametrize("op", [
    {"blueprintAction": "submit", "engineMethod": "submit the Sales Order document"},
    {"blueprintAction": "cancel", "toEntity": "sales_order", "engineMethod": "cancel"},
    {"blueprintAction": "create", "toEntity": "sales_invoice",
     "engineMethod": "mapped document: make a Sales Invoice from the Delivery Note, with stock update switched off"},
], ids=["no_ledger_effect", "no_ledger_effect_by_entity", "draft_of_a_posting_record"])
def test_an_operation_that_posts_nothing_needs_no_human_floor(op):
    mp = H.mapping()
    mp["operations"].append(dict({"id": "extra", "idempotencyKeyParts": ["tenant"], "humanFloor": False}, **op))
    assert _floor_issues(mp) == []


@pytest.mark.parametrize("name, mapping", _all_mappings(), ids=[n for n, _ in _all_mappings()])
def test_every_example_carries_the_human_floor_where_rule_3_asks(name, mapping):
    from compiler.mapping import _check_human_floor
    assert _check_human_floor(mapping) == []
