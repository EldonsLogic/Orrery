"""ERP-013 offline answers Q-551, Q-556 and the Q-303 entry boundary (synthetic data, Tier 3)."""
import json
from decimal import Decimal

import pytest

from change_engine.importer import ImportFailure, OpeningImporter
from change_engine.importer.entry import MAX_BODY_BYTES, call, load_batch
from change_engine.importer.validation import business_key, derived_rate
from change_engine.tests.test_erp_013_opening_importer import apply, backend, batch, refuses  # noqa: F401


def session_body(source):
    """Point 10: a raw body never names the tenant, company or person; the entry takes them from the session."""
    return json.dumps({k: v for k, v in source.items() if k not in ("tenant_id", "company")},
                      ensure_ascii=False).encode()


def stock_batch(qty="3", amount="100.00", **changes):
    datasets = {
        "Account": [{"account_number": "1300", "account_type": "Stock"},
                    {"account_number": "3000", "account_type": "Other"}],
        "TrialBalance": [{"account": "1300", "account_type": "Stock", "debit": "100.00", "credit": "0"},
                         {"account": "3000", "account_type": "Other", "debit": "0", "credit": "100.00"}],
        "Item": [{"item_code": "I1"}], "Warehouse": [{"warehouse_name": "W1"}],
        "Stock": [{"item_code": "I1", "warehouse": "W1", "qty": qty, "amount": amount}],
    }
    return batch(datasets, **changes)


# Q-551: the stated line value at currency precision is authoritative.

def test_stated_line_value_reconciles_when_unit_rate_is_not_exact(backend):
    importer, source = OpeningImporter(backend), stock_batch()
    preview = importer.preview(source)
    assert preview["ok"], preview
    assert preview["totals"]["stock"] == "100.00"
    assert apply(importer, source)["status"] == "applied"
    stored = [r["row"] for r in backend.records("tenant-a", "Synthetic Trading") if r["entity"] == "Stock"]
    assert (stored[0]["qty"], stored[0]["amount"]) == ("3", "100.00")


@pytest.mark.parametrize("amount", ["33.333", "100.001", "100.000"])
def test_line_value_off_the_currency_grid_is_refused(backend, amount):
    refuses(OpeningImporter(backend), stock_batch(amount=amount), "IMP-PRECISION")


def test_unit_rate_is_not_an_input(backend):
    source = stock_batch()
    source["datasets"]["Stock"][0]["valuation_rate"] = "33.33"
    refuses(OpeningImporter(backend), source, "IMP-SCHEMA")


def test_line_value_is_required(backend):
    source = stock_batch()
    del source["datasets"]["Stock"][0]["amount"]
    refuses(OpeningImporter(backend), source, "IMP-SCHEMA")


def test_line_value_not_rounded_from_quantity(backend):
    refuses(OpeningImporter(backend), stock_batch(amount="99.99"), "IMP-RECONCILE")


def test_derived_rate_uses_the_given_rate_precision():
    assert derived_rate(Decimal("3"), Decimal("100.00"), 9, currency_precision=2) == Decimal("33.333333333")
    assert derived_rate(Decimal("4"), Decimal("0"), 2, currency_precision=2) == Decimal("0.00")
    # Eldon's review, change 1: 66.67 for 200.00 / 3 books 200.01, so it is refused.
    with pytest.raises(ImportFailure) as exc:
        derived_rate(Decimal("3"), Decimal("200.00"), 2, currency_precision=2)
    assert exc.value.code == "IMP-PRECISION"


def test_derived_rate_refuses_a_rate_that_rounds_to_zero():
    with pytest.raises(ImportFailure) as exc:
        derived_rate(Decimal("1000"), Decimal("0.01"), 2, currency_precision=2)
    assert exc.value.code == "IMP-PRECISION"


@pytest.mark.parametrize("precision", [-1, 19, "9", True])
def test_derived_rate_refuses_a_bad_precision(precision):
    with pytest.raises(ValueError):
        derived_rate(Decimal("1"), Decimal("1.00"), precision, currency_precision=2)


# Q-556: twins and blank-rendering symbols are refused on input.

CODE_TWINS = [("C1", "c1"), ("X Y", "X  Y"), ("C12", "C\u0661\u0662")]


@pytest.mark.parametrize("first,twin", CODE_TWINS)
@pytest.mark.parametrize("entity,field,extra", [
    ("Customer", "customer_code", {}), ("Supplier", "supplier_code", {}), ("Item", "item_code", {}),
    ("Warehouse", "warehouse_name", {}), ("Account", "account_number", {"account_type": "Other"}),
])
def test_code_twins_in_one_batch_are_refused(backend, entity, field, extra, first, twin):
    source = batch({entity: [dict(extra, **{field: first}), dict(extra, **{field: twin})]})
    refuses(OpeningImporter(backend), source, "IMP-DUPLICATE")
    assert backend.records("tenant-a", "Synthetic Trading") == []


@pytest.mark.parametrize("first,twin", CODE_TWINS)
def test_code_twin_of_a_stored_master_is_refused_not_merged(backend, first, twin):
    importer = OpeningImporter(backend)
    apply(importer, batch({"Customer": [{"customer_code": first, "customer_name": "Alpha"}]}, batch_id="m1"))
    before = backend.records("tenant-a", "Synthetic Trading")
    refuses(importer, batch({"Customer": [{"customer_code": twin, "customer_name": "Beta"}]}, batch_id="m2"),
            "IMP-DUPLICATE")
    assert backend.records("tenant-a", "Synthetic Trading") == before


def test_link_must_spell_the_code_exactly(backend):
    importer = OpeningImporter(backend)
    apply(importer, batch({"Customer": [{"customer_code": "C1", "customer_name": "Alpha"}]}, batch_id="m1"))
    source = batch({
        "Account": [{"account_number": "1100", "account_type": "Receivable"},
                    {"account_number": "3000", "account_type": "Other"}],
        "TrialBalance": [{"account": "1100", "account_type": "Receivable", "debit": "5.00", "credit": "0"},
                         {"account": "3000", "account_type": "Other", "debit": "0", "credit": "5.00"}],
        "AR": [{"customer": "c1", "amount": "5.00", "due_date": "2026-03-31"}],
    }, batch_id="o1")
    refuses(importer, source, "IMP-REFERENCE")
    source["datasets"]["AR"][0]["customer"] = "C1"
    source["prevalidation"] = batch(source["datasets"])["prevalidation"]
    assert apply(importer, source)["status"] == "applied"


def test_same_code_spelling_still_updates_a_stored_master(backend):
    importer = OpeningImporter(backend)
    apply(importer, batch({"Customer": [{"customer_code": "C1", "customer_name": "Alpha"}]}, batch_id="m1"))
    assert apply(importer, batch({"Customer": [{"customer_code": "C1", "territory": "Riyadh"}]},
                                 batch_id="m2"))["status"] == "applied"


def test_names_equal_under_nfkc_are_refused(backend):
    refuses(OpeningImporter(backend), batch({"Account": [
        {"account_name": "Cash", "account_type": "Other"},
        {"account_name": "\uff23\uff41\uff53\uff48", "account_type": "Other"},
    ]}), "IMP-DUPLICATE")


def test_stored_name_refuses_an_nfkc_twin(backend):
    importer = OpeningImporter(backend)
    apply(importer, batch({"Customer": [{"customer_name": "\ufeb7\ufeae\ufedb\ufe94"}]}, batch_id="m1"))
    refuses(importer, batch({"Customer": [{"customer_name": "شركة"}]}, batch_id="m2"), "IMP-DUPLICATE")


def test_names_are_not_case_folded_but_codes_are():
    assert business_key("Customer", {"customer_name": "Cash"}) != business_key("Customer", {"customer_name": "cash"})
    assert business_key("Customer", {"customer_code": "Cash"}) == business_key("Customer", {"customer_code": "cash"})


@pytest.mark.parametrize("ch", ["\U0001d159", "\ufffc", "\ue000", "\U000f0000", "\u0378"])
@pytest.mark.parametrize("entity,field", [("Customer", "customer_code"), ("Customer", "customer_name")])
def test_blank_rendering_symbols_are_refused(backend, entity, field, ch):
    refuses(OpeningImporter(backend), batch({entity: [{field: f"Cash{ch}"}]}), "IMP-SCHEMA")


# Q-303: the entry point hands the importer plain json.loads output.

class FrameworkDict(dict):
    """Stands in for a web framework's attribute dict."""


def test_entry_hands_the_importer_an_exact_dict(backend):
    seen = []

    class Spy(OpeningImporter):
        def preview(self, source):
            seen.append(type(source))
            return super().preview(source)

    result = call(Spy(backend), "preview", session_body(batch()))
    assert result["ok"], result
    assert seen == [dict]


@pytest.mark.parametrize("body", [FrameworkDict(batch()), batch(), None, bytearray(b"{}")])
def test_entry_refuses_anything_already_parsed(body):
    with pytest.raises(ImportFailure) as exc:
        load_batch(body)
    assert exc.value.code == "IMP-SCHEMA"


@pytest.mark.parametrize("body,code", [
    (b'{"a": 1, "a": 2}', "IMP-SCHEMA"), (b'[1]', "IMP-SCHEMA"), (b"\xef\xbb\xbf{}", "IMP-SCHEMA"),
    (b"\xff{}", "IMP-SCHEMA"), (b'{"a": NaN}', "IMP-NUMBER"), (b"[" * 100_000, "IMP-LIMIT"),
])
def test_entry_refuses_bad_bodies(body, code):
    with pytest.raises(ImportFailure) as exc:
        load_batch(body)
    assert exc.value.code == code


def test_entry_caps_the_body_before_parsing():
    with pytest.raises(ImportFailure) as exc:
        load_batch(b" " * (MAX_BODY_BYTES + 1))
    assert exc.value.code == "IMP-LIMIT"


def test_entry_json_floats_stay_refused(backend):
    body = session_body(batch()).decode().replace('"0.1"', "0.1", 1)
    result = call(OpeningImporter(backend), "validate", body)
    assert [e["code"] for e in result["errors"]] == ["IMP-NUMBER"]


def test_entry_preview_returns_a_refusal_payload_and_apply_raises(backend):
    assert call(OpeningImporter(backend), "preview", b"{")["errors"][0]["code"] == "IMP-SCHEMA"
    with pytest.raises(ImportFailure):
        call(OpeningImporter(backend), "apply", b"{", confirmed_by="reviewer", plan_hash="0" * 64)
    with pytest.raises(ValueError):
        call(OpeningImporter(backend), "write", b"{}")


def test_entry_refuses_a_lone_surrogate_as_a_domain_error(backend):
    source = batch({"Customer": [{"customer_code": "C1"}]})
    body = json.dumps(source).replace('"C1"', '"\\ud800"', 1)
    assert "\\ud800" in body
    assert call(OpeningImporter(backend), "preview", body)["errors"][0]["code"] == "IMP-SCHEMA"
    with pytest.raises(ImportFailure) as exc:
        call(OpeningImporter(backend), "apply", body, confirmed_by="reviewer", plan_hash="0" * 64)
    assert exc.value.code == "IMP-SCHEMA"
    assert backend.records("tenant-a", "Synthetic Trading") == []
