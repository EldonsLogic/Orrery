"""WEB-062: payment reminder drafts of the practice company. Amounts and due dates are those of the records; nothing is sent."""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

import pytest

from studio_testlib import REPO
from test_practice_records import PLANS, changed, sample_month
from services.studio.practice import PracticeError, release
from services.studio.practice.records import company_records
from services.studio.practice.reminders import LABEL, reminders
from services.studio.server import ENGINE_NAME

SHORT = {days: changed({"q_customer_terms": days}, vat_registered=True) for days in (0, 7, 14)}
CASES = {**PLANS, **{f"{days} days": plan for days, plan in SHORT.items()}}


def approved(plan, month, *kinds):
    return [h["id"] for h in release(plan, month, [])["held"] if not kinds or h["kind"] in kinds]


@pytest.mark.parametrize("name", CASES)
def test_only_entered_invoices_past_their_due_date_with_the_amounts_of_the_records(name):
    plan = CASES[name]
    month = sample_month(plan)
    for released in ([], approved(plan, month, "sales_invoice")[:3], approved(plan, month, "sales_invoice"), approved(plan, month)):
        out, rows = reminders(plan, month, released), company_records(plan, month, released)["rows"]["sales_invoice"]
        last = date.fromisoformat(month["period"][1])
        late = {r["id"]: r for r in rows if "waiting" not in r and Decimal(r["outstanding_amount"]["value"]) > 0 and date.fromisoformat(r["due_date"]) < last}
        assert {d["invoice"] for d in out["drafts"]} == set(late) and out["label"] == LABEL and out["asOf"] == month["period"][1]
        for d in out["drafts"]:
            row = late[d["invoice"]]
            assert (d["amount"], d["currency"], d["dueDate"], d["customer"]) == (row["outstanding_amount"]["value"], row["outstanding_amount"]["currency"], row["due_date"], row["customer"])
            for lang in ("en", "ar"):
                body = d["text"][lang]
                for part in (d["invoice"], f"{Decimal(d['amount']):,}", d["partyName"][lang], str(date.fromisoformat(d["dueDate"]).year), plan["company"]["legalName"][lang]):
                    assert part in body, (lang, part)
        assert [d["dueDate"] for d in out["drafts"]] == sorted(d["dueDate"] for d in out["drafts"])
        if out["drafts"]:
            assert out["empty"] is None
        elif not released:
            assert out["empty"] == {"reason": "none_entered", "waiting": len(rows), "next": None}
        else:
            open_ = [r for r in rows if "waiting" not in r and Decimal(r["outstanding_amount"]["value"]) > 0]
            first = min(open_, key=lambda r: (r["due_date"], r["id"]))
            assert out["empty"]["reason"] == "none_late" and out["empty"]["next"] == {"invoice": first["id"], "dueDate": first["due_date"]}
        assert out["standIn"] is True and out["realSystemBuilt"] is False and not ENGINE_NAME.search(json.dumps(out, ensure_ascii=False))


def test_the_language_is_the_customers_and_else_the_companys():
    plan, month = SHORT[7], sample_month(SHORT[7])
    ids = approved(plan, month, "sales_invoice")
    assert {d["lang"] for d in reminders(plan, month, ids)["drafts"]} == {"ar"} == {plan["company"]["languages"]["primary"]}
    for c in month["customers"]:
        c["language"] = {"CUST-001": "en", "CUST-002": "<b>"}.get(c["id"], "ar")
    assert {(d["customer"], d["lang"]) for d in reminders(plan, month, ids)["drafts"]} >= {("CUST-001", "en"), ("CUST-002", "ar")}


def test_a_payment_that_waits_is_named_beside_the_draft():
    plan, month = SHORT[0], sample_month(SHORT[0])
    drafts = {d["invoice"]: d for d in reminders(plan, month, approved(plan, month, "sales_invoice"))["drafts"]}
    payment = month["documents"]["payment"][0]
    assert drafts[payment["against"]]["paymentsWaiting"] == [{"id": payment["id"], "amount": payment["amount"]}]
    assert sum(len(d["paymentsWaiting"]) for d in drafts.values()) == len(month["documents"]["payment"])
    assert not any(d["paymentsWaiting"] for d in reminders(plan, month, approved(plan, month))["drafts"])


def test_without_a_due_date_the_plans_payment_days_count():
    plan, month = SHORT[7], sample_month(SHORT[7])
    ids = approved(plan, month, "sales_invoice")
    before = reminders(plan, month, ids)["drafts"]
    for invoice in month["documents"]["sales_invoice"]:
        del invoice["due_date"]
    assert reminders(plan, month, ids)["drafts"] == before and before
    for c in month["customers"]:
        c.pop("payment_terms_days")
    assert reminders(plan, month, ids)["drafts"] == before


def test_an_invoice_due_on_the_last_day_is_not_late():
    plan, month = SHORT[7], sample_month(SHORT[7])
    ids = approved(plan, month, "sales_invoice")
    for invoice in month["documents"]["sales_invoice"]:
        invoice["due_date"] = month["period"][1]
    assert reminders(plan, month, ids)["drafts"] == []


def test_names_stay_text_and_wrong_ids_are_refused():
    plan, month = SHORT[7], sample_month(SHORT[7])
    ids = approved(plan, month, "sales_invoice")
    mark = "<b>{amount}</b> {0} %s"   # a name is put in once and never read as a pattern
    next(c for c in month["customers"] if c["id"] == "CUST-001")["name"] = {"en": mark, "ar": mark}
    draft = next(d for d in reminders(plan, month, ids)["drafts"] if d["customer"] == "CUST-001")
    assert mark in draft["text"]["en"] and mark in draft["text"]["ar"]
    with pytest.raises(PracticeError):
        reminders(plan, month, ["INV-9999"])


def test_the_same_input_gives_the_same_drafts_and_changes_nothing():
    plan, month = SHORT[7], sample_month(SHORT[7])
    ids, before = approved(plan, month, "sales_invoice"), json.dumps([plan, month])
    assert reminders(plan, month, ids) == reminders(plan, month, ids)
    assert json.dumps([plan, month]) == before


def fixture():
    plan, month = SHORT[7], sample_month(SHORT[7])
    invoices, usual = approved(plan, month, "sales_invoice"), PLANS["ae, registered"]
    late = sample_month(usual)
    return {"drafts": reminders(plan, month, invoices), "none_entered": reminders(plan, month, []), "none_late": reminders(usual, late, approved(usual, late))}


def fixture_text() -> str:
    """To write web/app/src/components/practice/ReminderCard.fixture.json again."""
    return json.dumps(fixture(), ensure_ascii=False, indent=1) + "\n"


def test_the_fixture_of_the_web_tests_is_real_output():
    assert json.loads((REPO / "web/app/src/components/practice/ReminderCard.fixture.json").read_text(encoding="utf-8")) == json.loads(json.dumps(fixture()))
