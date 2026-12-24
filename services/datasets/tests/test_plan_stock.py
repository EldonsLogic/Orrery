"""WEB-062: the stock of the sample month (services/datasets/plan_stock.py). Every sum is worked out here, not with the code under test."""
from __future__ import annotations

import json
from collections import Counter

import pytest

from test_plan_month import COUNTRIES, plan
from services.datasets import plan_month
from services.datasets.loader import load_market
from services.datasets.plan_month import sample_month

WAREHOUSES = {"W1": "wh_main", "W2": "wh_2"}   # the dataset's two, and the plan's first two


def opening(month):
    return {(r["warehouse"], r["item"]): int(r["quantity"]) for r in month["stock"]["opening"]}


def moved(month, kind):
    out = Counter()
    for m in month["stock"]["moves"]:
        for ln in m["lines"] if m["kind"] == kind else []:
            out[m["warehouse"], ln["item"]] += int(ln["quantity"])
    return out


def without(blueprint, *kinds):
    blueprint["entities"] = [e for e in blueprint["entities"] if e["id"] not in kinds]
    return blueprint


@pytest.mark.parametrize("country", COUNTRIES)
def test_the_opening_stock_is_the_datasets_own(country):
    """Opening stock less the dataset's own deliveries is what the dataset itself expects to be left."""
    market, month = load_market(country), sample_month(plan(country, country != "QA", branches=2))
    left = Counter(opening(month))
    for note in market["delivery_notes"]:
        for ln in note["lines"]:
            left[WAREHOUSES[note["warehouse"]], ln["item"]] -= ln["quantity"]
    expected = {(WAREHOUSES[r["warehouse"]], r["item"]): r["quantity"] for r in market["expected"]["stock_balances"]}
    assert {k: left[k] for k in expected} == expected
    assert set(left) - set(expected) == {("wh_2", "ITEM-001")}   # the dataset has none there: it takes the first list's
    assert left["wh_2", "ITEM-001"] == opening(month)["wh_main", "ITEM-001"] == 100


@pytest.mark.parametrize("branches", [1, 2, 3, 5, 50])
@pytest.mark.parametrize("country", COUNTRIES)
def test_no_warehouse_delivers_more_than_it_opened_with(country, branches):
    month = sample_month(plan(country, country != "QA", branches=branches))
    start, out = opening(month), moved(month, "delivery")
    assert out and all(start[cell] >= n for cell, n in out.items())
    assert min(start[cell] - out[cell] for cell in start) >= 20   # so none is below its reorder level either
    assert set(moved(month, "receipt")) <= set(start)
    items = len(month["items"])
    in_place = Counter(place for place, _ in start)
    assert [in_place[w["id"]] for w in month["stock"]["warehouses"][:2]] == [items] * min(branches, 2)
    named = {(d["warehouse"], ln["item"]) for k in ("sales_order", "purchase_order") for d in month["documents"][k] for ln in d["lines"]}
    later = {w["id"] for w in month["stock"]["warehouses"][2:]}
    assert {c for c in start if c[0] in later} == {c for c in named | set(moved(month, "receipt")) if c[0] in later}


@pytest.mark.parametrize("country", COUNTRIES)
def test_every_move_follows_its_document(country):
    month = sample_month(plan(country, country != "QA", branches=2))
    docs = {d["id"]: d for ds in month["documents"].values() for d in ds}
    assert month["stock"]["made_up"] is True
    assert [w["id"] for w in month["stock"]["warehouses"]] == ["wh_main", "wh_2"]
    assert month["stock"]["warehouses"][1]["name"] == {"ar": "مستودع الفرع 2", "en": "Branch 2 warehouse"}
    deliveries = [m for m in month["stock"]["moves"] if m["kind"] == "delivery"]
    assert [(m["id"], m["order"], m["invoice"]) for m in deliveries] == [(f"DN-{n:04d}", f"SO-{n:04d}", f"INV-{n:04d}") for n in range(1, 8)]
    for m in month["stock"]["moves"]:
        invoice = docs[m["invoice"]]
        assert [(ln["item"], ln["quantity"]) for ln in m["lines"]] == [(ln["item"], ln["quantity"]) for ln in invoice["lines"]]
        assert docs[m["order"]]["date"] <= m["date"] <= invoice["date"] and m["order"] == invoice["against"]
        assert m["warehouse"] == docs[m["order"]]["warehouse"]
    assert [(m["id"], m["invoice"]) for m in month["stock"]["moves"] if m["kind"] == "receipt"] == [(f"GR-{n:04d}", f"BILL-{n:04d}") for n in (1, 2, 3)]


@pytest.mark.parametrize("country", COUNTRIES)
def test_one_made_up_purchase_order_stands_behind_each_supplier_invoice(country):
    month = sample_month(plan(country, country != "QA", branches=2))
    orders = month["documents"]["purchase_order"]
    made = [o for o in orders if o.get("made_up")]
    assert [o["id"] for o in orders] == [f"PO-{n:04d}" for n in range(1, len(orders) + 1)] and orders[-3:] == made   # the ids there were stay
    for bill, order in zip(month["documents"]["purchase_invoice"], made):
        assert (bill["against"], bill["party"], bill["lines"]) == (order["id"], order["party"], order["lines"]) and order["date"] <= bill["date"]


@pytest.mark.parametrize("branches,lists", [(1, 2), (10, 2), (11, 1), (50, 1)])
def test_the_records_beside_the_months_documents(branches, lists):
    month = sample_month(plan("AE", branches=branches))
    beside = month["records"]
    assert {k: len(v) for k, v in beside.items()} == {"price_list": lists, "sales_quote": 2, "credit_note": 1, **({"stock_transfer": 1} if branches > 1 else {})}
    assert all(r["made_up"] is True for found in beside.values() for r in found) and beside["price_list"][0]["is_default"] is True
    first = json.dumps(month)
    beside["stock_transfer" if branches > 1 else "credit_note"][0]["lines"][0]["quantity"] = "999"
    assert json.dumps(sample_month(plan("AE", branches=branches))) == first   # each call has its own copy


def test_the_documents_are_only_read(monkeypatch):
    now = sample_month(plan("AE", branches=3))
    monkeypatch.setattr(plan_month, "sample_stock", lambda *a: None)
    monkeypatch.setattr(plan_month, "sample_records", lambda *a: None)
    before = sample_month(plan("AE", branches=3))
    assert "stock" not in before
    for item in (*now["items"], *before["items"]):   # the one value that follows the stock, in an item and in no document
        item.pop("reorder_level")
    assert json.dumps({k: v for k, v in now.items() if k not in ("stock", "records")}) == json.dumps(before)


def test_a_plan_that_keeps_no_stock_has_none():
    assert "stock" not in sample_month(without(plan("AE"), "stock_transfer", "delivery_note", "purchase_receipt"))
    blueprint = plan("AE")
    for e in blueprint["entities"]:
        e["fields"] = [f for f in e["fields"] if f["id"] != "warehouse"]
    assert "stock" not in sample_month(blueprint)


def test_a_plan_without_orders_or_supplier_invoices_still_has_its_other_moves():
    month = sample_month(without(plan("AE", branches=2), "sales_order"))
    assert [m["warehouse"] for m in month["stock"]["moves"] if m["kind"] == "delivery"] == ["wh_main", "wh_2"] * 3 + ["wh_main"]
    assert not any("order" in m for m in month["stock"]["moves"] if m["kind"] == "delivery") and "sales_quote" not in month["records"]
    assert not moved(sample_month(without(plan("AE"), "purchase_invoice")), "receipt")
