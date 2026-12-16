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
