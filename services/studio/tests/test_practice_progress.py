"""WEB-062: a document of the practice company has one state on every page, read from the records that exist at that moment."""
from __future__ import annotations

import copy
import json
from collections import Counter
from decimal import Decimal

import pytest

from studio_testlib import REPO

from services.studio.practice import ask, figures, progress, records
from test_practice import digest_of, plan as any_plan, practise, sample_month
from test_practice_figures import COMPANIES, made
from test_practice_stock import cut

WORDS = {lang: json.loads((REPO / f"web/app/messages/{lang}.json").read_text(encoding="utf-8"))["practiceHome"]["states"] for lang in ("en", "ar")}
KINDS = {"sales_order": "sales_order", "purchase_order": "purchase_order", "sales_invoice": "sales_invoice", "purchase_invoice": "purchase_invoice", "payment": "payment"}


def held_of(plan, month) -> list:
    return [h["id"] for h in practise(plan, month)["held"]]


def on_records(plan, month, released) -> dict:
    """document id -> its word on Records, in both languages."""
    out = records.company_records(plan, month, released, approved_digest=digest_of(plan))
    flows = {w["entity"]: {s["id"]: s["labels"] for s in w["states"]} for w in out["workflows"]}
    return {r["id"]: flows[kind][r["state"]] for kind in KINDS for r in out["rows"].get(kind, [])}


def everywhere(plan, month, released) -> dict:
    """(page, document id) -> the word a visitor reads there, in both languages."""
    given = {"approved_digest": digest_of(plan)}
    out, seen = figures.figures(plan, month, released, **given), {}
    for home in out["departments"]["homes"].values():
        for r in home["recent"]:
            assert r["state"] == r["state_key"]
            seen["departments", r["id"]] = {lang: WORDS[lang][r["state_key"]] for lang in WORDS}
    for table in (t for found in out["reports"]["tables"].values() for t in found if t["id"] == "orders"):
        columns = [c["id"] for c in table["columns"]]
        for row in table["rows"]:
            seen["reports", row[columns.index("document")]] = {lang: WORDS[lang][row[columns.index("state")]] for lang in WORDS}
    made_part = {"practice": {**ask.release(plan, month, released, **given), "approved": released}, "records": records.company_records(plan, month, released, **given)}
    for kind in KINDS:
        for d in month["documents"].get(kind, []):
            seen["ask", d["id"]] = {lang: ask.answer("record_state", plan, month, released, lang, d["id"], **given, made=made_part)["figure"]["text"] for lang in WORDS}
    for customer in month["customers"]:
        both = {lang: ask.answer("customer_orders", plan, month, released, lang, customer["id"], **given, made=made_part).get("rows", []) for lang in WORDS}
        for en, ar in zip(both["en"], both["ar"]):   # a waiting order says who decides after the word
            seen["ask, orders of a customer", en["ref"]] = {"en": en["note"].split(".")[0], "ar": ar["note"].split(".")[0]}
    return seen


def test_the_pages_have_the_words_of_the_states():
    assert WORDS == {lang: {state: words[lang] for state, words in progress.STATES.items()} for lang in ("en", "ar")}


@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_every_document_has_one_word_on_every_page_before_and_after_the_approvals(country, currency, vat):
    plan, month = made(country, currency, vat)
    held = held_of(plan, month)
    documents = {d["id"] for kind in KINDS for d in month["documents"][kind]}
    for released in ([], [i for i in held if i.startswith(("INV", "SO"))], held):
        mine, seen = on_records(plan, month, released), everywhere(plan, month, released)
        assert set(mine) == documents and {i for page, i in seen if page == "ask"} == documents
        assert {i for page, i in seen if page == "reports"} == {d["id"] for d in month["documents"]["sales_order"]} == {i for page, i in seen if page.startswith("ask,")}
        assert {page: words for page, words in seen.items() if words != mine[page[1]]} == {}
        waiting = set(held) - set(released)
        assert {i for i, words in mine.items() if words == progress.STATES["waiting"]} == waiting


def test_an_order_shows_how_far_it_is_from_its_own_records():
    plan, month = made("sa", "SAR", True)
    held = held_of(plan, month)

    def words(released):
        return {i: w["en"] for i, w in on_records(plan, month, released).items() if i.startswith(("SO", "PO"))}
    start = words([])
    assert start == {
        **{f"SO-000{n}": "Delivered" for n in (1, 2, 3, 4, 6, 7)}, "SO-0005": "Partly delivered",   # 12 of 20
        **{f"SO-00{n}": "No approval needed" for n in ("08", "09", "10", "11", "13")}, "SO-0012": "Waiting for a person", "SO-0014": "Waiting for a person",
        "PO-0001": "Waiting for a person", "PO-0002": "No approval needed", **{f"PO-000{n}": "Received" for n in (3, 4, 5)}}
    assert {i: w for i, w in words(["INV-0001"]).items() if w != start[i]} == {"SO-0001": "Invoiced"}
    done = words(held)
    assert done == {**start, **{f"SO-000{n}": "Invoiced" for n in (1, 2, 3, 4, 6, 7)}, **{f"PO-000{n}": "Invoiced" for n in (3, 4, 5)},
                    "SO-0012": "Approved", "SO-0014": "Approved", "PO-0001": "Approved"}
    assert words([]) == start   # the visitor starts again


@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_approved_stands_only_where_the_visitor_approved(country, currency, vat):
    plan, month = made(country, currency, vat)
    held = held_of(plan, month)
    for released in ([], held[:3], held):
        out = records.company_records(plan, month, released, approved_digest=digest_of(plan))
        rows = [r for kind in ("sales_order", "purchase_order") for r in out["rows"][kind]]
        for r in rows:
            said = [h.get("to") for h in r["history"]]
            assert ("approved" in said) is (r["id"] in released), r["id"]
            assert ("no_approval" in said) is (r["id"] not in held), r["id"]
            assert all(h["by"]["en"] == "You" for h in r["history"] if h.get("to") == "approved")


def test_the_history_gives_each_step_the_day_of_its_own_record():
    plan, month = made("sa", "SAR", True)
    out = records.company_records(plan, month, ["INV-0001"], approved_digest=digest_of(plan))
    order = next(r for r in out["rows"]["sales_order"] if r["id"] == "SO-0001")
    note, invoice = (next(r for r in out["rows"][kind] if r["sales_order"] == "SO-0001") for kind in ("delivery_note", "sales_invoice"))
    assert [(h["event"], h.get("to"), h["at"], h["by"]["en"]) for h in order["history"]] == [
        ("state", "invoiced", max(invoice["invoice_date"], note["delivery_date"]), "You"), ("state", "delivered", note["delivery_date"], "The sample month"),
        ("state", "no_approval", order["order_date"], "The sample month"), ("created", None, order["order_date"], "The sample month")]


def test_only_a_step_the_visitor_made_by_approving_another_document_names_that_document():
    """The pages say "You approved the invoice" there, so it stands on no other step."""
    plan, month = made("sa", "SAR", True)

    def named(released):
        rows = records.company_records(plan, month, released, approved_digest=digest_of(plan))["rows"]
        return {(r["id"], h["to"], h["approved"]) for found in rows.values() for r in found for h in r.get("history", ()) if "approved" in h}
    assert named([]) == set()
    assert named(["INV-0001"]) == {("SO-0001", "invoiced", "invoice")}   # its own page says that it was approved, without a name
    everything = named(held_of(plan, month))
    assert everything == {("INV-0004", "paid", "payment"), *((f"SO-000{n}", "invoiced", "invoice") for n in (1, 2, 3, 4, 6, 7)),
                          *((f"PO-000{n}", "invoiced", "invoice") for n in (3, 4, 5))}
    entered = [s for found in all_steps(plan, month).values() for s in found]   # nothing waits and nobody was asked
    assert {"invoiced", "paid"} <= {s.state for s in entered} and not any(s.approved or s.by_visitor for s in entered)


def steps(plan, month, released=(), waiting=()):
    return {i: [s.state for s in found] for i, found in all_steps(plan, month, released, waiting).items()}


def all_steps(plan, month, released=(), waiting=()):
    sample = progress_sample(plan, month)
    stock = figures.count_stock(month, sample, set(waiting), figures.make_tools(plan))
    return progress.progress(plan, sample, month, set(waiting), set(released), stock)


def progress_sample(plan, month):
    return figures.check_month(month, plan)


def test_a_company_without_stock_goes_from_the_order_to_the_invoice():
    plan, month = made("ae", "AED", False)
    month = {k: v for k, v in month.items() if k != "stock"}
    out = steps(plan, month)
    assert out["SO-0001"] == ["no_approval", "invoiced"] and out["SO-0005"] == ["no_approval", "part_invoiced"] and out["SO-0008"] == ["no_approval"]


def test_goods_that_did_not_all_move_keep_an_order_from_reading_invoiced():
    plan, month = made("ae", "AED", False)
    whole = copy.deepcopy(month)
    part = next(m for m in whole["stock"]["moves"] if m["order"] == "SO-0002")
    part["lines"][0]["quantity"] = "1"   # one of twelve is delivered, all are invoiced
    out = steps(plan, whole)
    assert out["SO-0002"] == ["no_approval", "part_delivered"] and out["SO-0001"] == ["no_approval", "delivered", "invoiced"]


def test_goods_that_move_with_an_invoice_wait_for_its_approval():
    """A plan without delivery notes: the invoice moves the goods, so a draft of it has delivered nothing yet."""
    plan = cut(any_plan(), "delivery_note")
    month = sample_month(plan)
    assert steps(plan, month, waiting=["INV-0001"])["SO-0001"] == ["no_approval"]
    assert steps(plan, month, released=["INV-0001"])["SO-0001"] == ["no_approval", "delivered", "invoiced"]


def test_two_deliveries_and_two_invoices_are_taken_together():
    plan, month = made("ae", "AED", False)
    month = copy.deepcopy(month)
    move = next(m for m in month["stock"]["moves"] if m["order"] == "SO-0002")
    move["lines"][0]["quantity"] = "5"
    month["stock"]["moves"].append({**copy.deepcopy(move), "id": "DN-0099", "date": "2026-10-20"})
    month["stock"]["moves"][-1]["lines"][0]["quantity"] = "7"
    out = steps(plan, month)
    assert out["SO-0002"] == ["no_approval", "delivered", "invoiced"]
    assert Counter({"ITEM-001": Decimal(12)}) == progress._pieces([{"lines": [{"item": "ITEM-001", "quantity": q}]} for q in ("5", "7")])
