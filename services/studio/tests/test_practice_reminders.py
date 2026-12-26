"""WEB-062: payment reminder drafts of the practice company. Amounts and due dates are those of the records; nothing is sent."""
from __future__ import annotations

import copy
import json
from datetime import date, timedelta
from decimal import Decimal

import pytest

from studio_testlib import REPO
from test_practice import digest_of, release
from test_practice_figures import figures
from test_practice_records import PLANS, changed, company_records, sample_month
from services.studio.practice import PracticeError, reminders as reminders_module
from services.studio.practice.build import STAND_IN
from services.studio.practice.reminders import LABEL, MONTHS
from services.studio.server import ENGINE_NAME

SHORT = {days: changed({"q_customer_terms": days}, vat_registered=True) for days in (0, 7, 14)}
CASES = {**PLANS, **{f"{days} days": plan for days, plan in SHORT.items()}}


def reminders(plan, month, released=(), on=None):
    return reminders_module.reminders(plan, month, released, on, approved_digest=digest_of(plan))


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


AR, EN = "النور للتجارة", "Al Noor Trading"


@pytest.mark.parametrize("given,signed,first", [
    ({"en": EN, "ar": AR}, {"en": EN, "ar": AR}, "ar"), ({"en": AR, "ar": EN}, {"en": EN, "ar": AR}, "ar"),   # typed the other way round
    ({"en": EN, "ar": EN}, {"en": EN, "ar": EN}, "en"), ({"en": AR, "ar": AR}, {"en": AR, "ar": AR}, "ar"),   # one name: the letter that comes first is in its language
    ({"en": "360", "ar": "360"}, {"en": "360", "ar": "360"}, "ar")])
def test_the_signature_is_the_companys_name_in_the_language_of_the_letter(given, signed, first):
    plan = json.loads(json.dumps(SHORT[7]))
    plan["company"]["legalName"] = given
    month = sample_month(plan)
    drafts = reminders(plan, month, approved(plan, month, "sales_invoice"))["drafts"]
    assert drafts and {d["lang"] for d in drafts} == {first}
    for d in drafts:
        assert {lang: d["text"][lang].split("\n")[-1] for lang in ("en", "ar")} == signed
        assert [d["text"][lang].split("\n")[-2] for lang in ("en", "ar")] == ["Thank you,", "مع الشكر،"]


def test_a_payment_that_waits_is_named_beside_the_draft():
    plan, month = SHORT[0], sample_month(SHORT[0])
    drafts = {d["invoice"]: d for d in reminders(plan, month, approved(plan, month, "sales_invoice"))["drafts"]}
    payment = month["documents"]["payment"][0]
    assert drafts[payment["against"]]["paymentsWaiting"] == [{"id": payment["id"], "amount": payment["amount"]}]
    ours = {d["id"] for d in month["documents"]["sales_invoice"]}   # the other payments go to suppliers
    assert sum(len(d["paymentsWaiting"]) for d in drafts.values()) == sum(p["against"] in ours for p in month["documents"]["payment"]) == 2
    assert not any(d["paymentsWaiting"] for d in reminders(plan, month, approved(plan, month))["drafts"])


def test_an_invoice_without_a_due_date_is_late_nowhere():
    """The rule of the reports: a due date is the plan's field and the invoice's own day. Without either no page calls the invoice late."""
    plan = copy.deepcopy(SHORT[7])
    entity = next(e for e in plan["entities"] if e["id"] == "sales_invoice")
    entity["fields"] = [f for f in entity["fields"] if f["id"] != "due_date"]
    without_field, month = (plan, sample_month(plan)), sample_month(SHORT[7])
    assert reminders(SHORT[7], month, approved(SHORT[7], month, "sales_invoice"))["drafts"]
    for invoice in month["documents"]["sales_invoice"]:
        del invoice["due_date"]
    for plan, month in (without_field, (SHORT[7], month)):
        ids = approved(plan, month, "sales_invoice")
        out, page = reminders(plan, month, ids), figures(plan, month, ids)
        assert out["drafts"] == [] and "ahead" not in out and out["empty"] == {"reason": "none_late", "waiting": 0, "next": None}
        assert reminders(plan, month, ids, day(month["period"][1], 90))["drafts"] == []
        by_invoice = next(t for t in page["reports"]["tables"]["receivables_aging"] if t["id"] == "by_invoice")
        assert by_invoice["rows"] and "days_late" not in [c["id"] for c in by_invoice["columns"]]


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


@pytest.mark.parametrize("approved", [digest_of(SHORT[0]), None, ""], ids=["another plan", "none", "empty"])
def test_drafts_of_a_plan_that_is_not_the_approved_one_are_refused(approved):
    plan, month = SHORT[7], sample_month(SHORT[7])
    with pytest.raises(PracticeError) as e:
        reminders_module.reminders(plan, month, [], approved_digest=approved)
    assert (e.value.code, e.value.where) == ("PRACTICE-PLAN", "plan: not the approved one")
    with pytest.raises(TypeError):
        reminders_module.reminders(plan, month, [])


def test_the_same_input_gives_the_same_drafts_and_changes_nothing():
    plan, month = SHORT[7], sample_month(SHORT[7])
    ids, before = approved(plan, month, "sales_invoice"), json.dumps([plan, month])
    assert reminders(plan, month, ids) == reminders(plan, month, ids)
    assert json.dumps([plan, month]) == before


def day(text, plus=0):
    return (date.fromisoformat(text) + timedelta(days=plus)).isoformat()


def open_rows(plan, month, released):
    """The entered sales invoices with something still open, as their records show them, the first to fall due first."""
    rows = company_records(plan, month, released)["rows"]["sales_invoice"]
    return sorted((r for r in rows if "waiting" not in r and Decimal(r["outstanding_amount"]["value"]) > 0), key=lambda r: (r["due_date"], r["id"]))


def assert_drafts_are(out, rows):
    assert [(d["invoice"], d["amount"], d["dueDate"]) for d in out["drafts"]] == [(r["id"], r["outstanding_amount"]["value"], r["due_date"]) for r in rows]


@pytest.mark.parametrize("name", CASES)
def test_a_look_ahead_drafts_what_is_still_open_and_due_before_that_day(name):
    plan = CASES[name]
    month = sample_month(plan)
    last = month["period"][1]
    for released in ([], approved(plan, month, "sales_invoice")[:3], approved(plan, month, "sales_invoice"), approved(plan, month)):
        out, rows = reminders(plan, month, released), open_rows(plan, month, released)
        late = [r for r in rows if r["due_date"] < last]
        near = [r for r in rows if r["due_date"] <= day(last, 89)]
        assert ("ahead" in out) == (not late and bool(near)) and "on" not in out and "lookAhead" not in out
        if "ahead" in out:
            assert out["ahead"] == day(near[:3][-1]["due_date"], 1) and day(last) < out["ahead"] <= day(last, 90)
            assert reminders(plan, month, released)["ahead"] == out["ahead"]
        for on in (day(last, 1), day(last, 30), day(last, 90), *([out["ahead"]] if "ahead" in out else [])):
            then = reminders(plan, month, released, on=on)
            assert (then["on"], then["lookAhead"], then["asOf"]) == (on, True, last) and "ahead" not in then
            assert_drafts_are(then, [r for r in rows if r["due_date"] < on])
            assert (then["empty"] is None) == bool(then["drafts"])
            for d in then["drafts"]:
                due = date.fromisoformat(d["dueDate"])
                assert f"{due.day} {MONTHS['en'][due.month - 1]} {due.year}" in d["text"]["en"]
                assert f"{due.day} {MONTHS['ar'][due.month - 1]} {due.year}" in d["text"]["ar"]


def test_usual_payment_days_leave_nothing_late_and_name_a_day_that_has_drafts():
    plan = PLANS["ae, registered"]
    month = sample_month(plan)
    ids = approved(plan, month, "sales_invoice")
    now = reminders(plan, month, ids)
    assert now["drafts"] == [] and now["empty"]["reason"] == "none_late"
    then = reminders(plan, month, ids, now["ahead"])
    assert len(then["drafts"]) >= 3 and then["empty"] is None


def test_short_payment_days_answer_as_before():
    plan, month = SHORT[7], sample_month(SHORT[7])
    now = reminders(plan, month, approved(plan, month, "sales_invoice"))
    assert now["drafts"] and set(now) == {*STAND_IN, "planDigest", "asOf", "label", "drafts", "empty"}


def test_a_payment_that_waits_is_named_in_a_look_ahead_too():
    plan = PLANS["ae, registered"]
    month = sample_month(plan)
    payment = month["documents"]["payment"][0]
    then = reminders(plan, month, approved(plan, month, "sales_invoice"), day(month["period"][1], 90))
    draft = next(d for d in then["drafts"] if d["invoice"] == payment["against"])
    assert draft["paymentsWaiting"] == [{"id": payment["id"], "amount": payment["amount"]}]


def test_a_partly_paid_invoice_is_reminded_of_the_rest_only():
    plan = PLANS["ae, registered"]
    month = sample_month(plan)
    payment = month["documents"]["payment"][0]
    payment["amount"] = "1.00"
    ids = approved(plan, month)
    row = next(r for r in open_rows(plan, month, ids) if r["id"] == payment["against"])
    assert Decimal(row["paid_amount"]["value"]) == 1
    draft = next(d for d in reminders(plan, month, ids, day(month["period"][1], 90))["drafts"] if d["invoice"] == row["id"])
    assert draft["amount"] == row["outstanding_amount"]["value"] and f"{Decimal(draft['amount']):,}" in draft["text"]["en"]


def test_nothing_entered_offers_no_look_ahead():
    plan = PLANS["ae, registered"]
    month = sample_month(plan)
    assert "ahead" not in reminders(plan, month, [])
    then = reminders(plan, month, [], day(month["period"][1], 40))
    assert then["drafts"] == [] and then["empty"]["reason"] == "none_entered" and then["lookAhead"] is True


def test_nothing_falling_due_within_90_days_offers_no_look_ahead():
    plan = PLANS["ae, registered"]
    month = sample_month(plan)
    ids = approved(plan, month, "sales_invoice")
    for invoice in month["documents"]["sales_invoice"]:
        invoice["due_date"] = day(month["period"][1], 90)
    assert "ahead" not in reminders(plan, month, ids)
    for invoice in month["documents"]["sales_invoice"]:
        invoice["due_date"] = day(month["period"][1], 89)
    assert reminders(plan, month, ids)["ahead"] == day(month["period"][1], 90)


@pytest.mark.parametrize("on", ["", "2026-10-31", "2026-10-01", "2027-01-30", "2026-11-31", "2026-11-5", "20261105", "2026-W45-4",
                                "2026-11-05T00:00:00", " 2026-11-05", "2026-11-05\n", "٢٠٢٦-١١-٠٥", "soon", True, False, 0, 30, 20261105,
                                1.5, date(2026, 11, 5), ["2026-11-05"]])
def test_any_other_day_is_refused(on):
    plan = PLANS["ae, registered"]
    month = sample_month(plan)
    with pytest.raises(PracticeError) as refused:
        reminders(plan, month, [], on)
    body = refused.value.body()
    assert body["ok"] is False and body["error"]["code"] == "PRACTICE-DATE" and set(body["error"]["message"]) == {"en", "ar"}


@pytest.mark.parametrize("plus", [0, 61])   # the sample month is October; 61 days later it is December
def test_a_look_ahead_crosses_the_end_of_a_month_and_of_a_year(plus):
    plan = PLANS["ae, registered"]
    month = sample_month(plan)
    month["period"] = [day(d, plus) for d in month["period"]]
    moves, records = month.get("stock", {}).get("moves", []), month.get("records", {})
    for docs in (*month["documents"].values(), moves, *(r for r in records.values() if isinstance(r, list))):
        for d in docs:
            d.update({k: day(d[k], plus) for k in ("date", "due_date", "valid_until") if k in d})
    ids = approved(plan, month, "sales_invoice")
    last = month["period"][1]
    now = reminders(plan, month, ids)
    assert now["ahead"][:7] == {0: "2026-11", 61: "2027-01"}[plus]
    assert_drafts_are(reminders(plan, month, ids, now["ahead"]), [r for r in open_rows(plan, month, ids) if r["due_date"] < now["ahead"]])
    assert reminders(plan, month, ids, day(last, 90))["on"] == day(last, 90)
    with pytest.raises(PracticeError):
        reminders(plan, month, ids, day(last, 91))


def fixture():
    plan, month = SHORT[7], sample_month(SHORT[7])
    invoices, usual = approved(plan, month, "sales_invoice"), PLANS["ae, registered"]
    late = sample_month(usual)
    none_late = reminders(usual, late, approved(usual, late))
    return {"drafts": reminders(plan, month, invoices), "none_entered": reminders(plan, month, []), "none_late": none_late,
            "look_ahead": reminders(usual, late, approved(usual, late), none_late["ahead"])}


def fixture_text() -> str:
    """To write web/app/src/components/practice/ReminderCard.fixture.json again."""
    return json.dumps(fixture(), ensure_ascii=False, indent=1) + "\n"


def test_the_fixture_of_the_web_tests_is_real_output():
    assert json.loads((REPO / "web/app/src/components/practice/ReminderCard.fixture.json").read_text(encoding="utf-8")) == json.loads(json.dumps(fixture()))
