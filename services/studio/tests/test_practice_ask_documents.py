"""WEB-062, the partner's first review of the questions: a document's number beside a question about money, two questions in one
text, who owes whom, and that nothing is read before the approved plan is checked."""
from __future__ import annotations

import json
import re
from decimal import Decimal

import pytest

from test_practice import digest_of, release
from test_practice_ask import MONTH, PLAN, Chooser, answer, ask, plans_validated_once, split, worked_out  # noqa: F401 - the fixture works here too
from test_practice_records import PLANS, company_records, sample_month
from services.studio.practice import PracticeError
from services.studio.practice import ask as A
from services.studio.practice import sides
from services.studio.practice.reminders import MONTHS
from services.studio.practice import reminders as reminders_module

HELD = [h["id"] for h in release(PLAN, MONTH, [])["held"]]
ROWS = company_records(PLAN, MONTH, HELD)["rows"]
RECORD = {r["id"]: r for kind in ("sales_invoice", "purchase_invoice") for r in ROWS[kind]}
TOTAL, OPEN = ({i: r[field]["value"] for i, r in RECORD.items()} for field in ("total_amount", "outstanding_amount"))

# INV-0003 is partly paid, by Al Sahab; INV-0004 is paid; BILL-0002 is open, from Al Mina Imports.
MONEY = {
    "INV-0003": "How much is left to pay on INV-0003|how much is still open on INV-0003|what remains on INV-0003|how much remains to be paid on INV-0003|what is the remaining amount of INV-0003|"
                "balance of INV-0003|INV-0003 balance|is INV-0003 paid|has INV-0003 been paid|was invoice 3 paid|is INV-0003 fully paid|is INV-0003 settled|INV-0003 unpaid|"
                "how much of INV-0003 is outstanding|how much do they still owe us on INV-0003|what is owed on INV-0003|how much is due on INV-0003|how much is due on INV-0003 to date|how much is due on INV-0003 and when|what is due on INV-0003 to date|amount due by date on INV-0003|"
                "how much money is left on INV-0003|payment status of INV-0003|did Al Sahab pay INV-0003|how much does Al Sahab owe us on INV-0003|"
                "has the customer paid invoice 3|how much is left on INV-0003 including VAT|did they pay INV-0003 in full|how much is left on invoice number 3|is sales invoice no. 3 paid|"
                "كم المتبقي على INV-0003|كم باقي على الفاتورة 3|كم بقي من INV-0003|هل دفعت INV-0003|هل تم دفع INV-0003|هل الفاتورة INV-0003 مدفوعة|هل سددت INV-0003|كم المبلغ المستحق على INV-0003|"
                "كم لنا في INV-0003|رصيد INV-0003|كم المبلغ المفتوح في INV-0003|هل دفع السحاب INV-0003|كم المتبقي على الفاتورة رقم 3|هل الفاتورة 3 مسددة بالكامل|المبلغ المتبقي من INV-٠٠٠٣",
    "INV-0004": "is INV-0004 paid|how much is left to pay on INV-0004|هل الفاتورة 4 مدفوعة|كم المتبقي على INV-0004",
    "BILL-0002": "how much do we still owe on BILL-0002|have we paid bill 2|is BILL-0002 paid|what do we owe Al Mina Imports on BILL-0002|how much is open on supplier invoice 2|is purchase invoice 2 paid|كم علينا في BILL-0002|كم المتبقي على BILL-0002",
}
ALL_MONEY = [(text, ident) for ident, texts in MONEY.items() for text in split(texts)]
# What was paid, not what is left. INV-0001 has no payment, INV-0006 has a credit note and no payment, INV-0004 is paid in full.
PAID = {
    "INV-0003": "how much was paid on INV-0003|how much did they pay on INV-0003|how much has been paid on INV-0003|how much of INV-0003 is paid|how much of INV-0003 has been settled|how much have we received on INV-0003|"
                "how much did we collect on INV-0003|amount paid on INV-0003|paid amount of INV-0003|payments on INV-0003|total paid on INV-0003|what was paid on INV-0003|what has the customer paid on INV-0003|"
                "how much did Al Sahab pay on INV-0003|how much money did they pay us on invoice 3|INV-0003: how much was paid?|how much was paid on INV-0003 including VAT|"
                "كم دفع العميل من INV-0003|كم دفعوا من INV-0003|كم تم دفعه من INV-0003|كم المدفوع من INV-0003|المبلغ المدفوع من INV-0003|كم سدد العميل من INV-0003|كم استلمنا من INV-0003|كم المسدد من INV-0003|"
                "الدفعات على INV-0003|كم قبضنا من INV-0003|كم حصلنا من INV-0003|كم دفع السحاب من INV-0003|كم دفع لنا العميل من INV-٠٠٠٣",
    "INV-0004": "how much was paid on INV-0004|كم دفع العميل من INV-0004", "INV-0001": "how much was paid on INV-0001|كم دفع العميل من INV-0001",
    "INV-0006": "how much was paid on INV-0006|كم المدفوع من INV-0006", "BILL-0002": "how much have we paid on BILL-0002|how much did we pay on supplier invoice 2|كم دفعنا على BILL-0002",
}
ALL_PAID = [(text, ident) for ident, texts in PAID.items() for text in split(texts)]
# Money that is still to come, a plain yes or no, or both amounts: the open amount stays the headline and the payments stand below it.
STILL = ("how much is to be paid on INV-0003|how much must be paid on INV-0003|how much should they pay on INV-0003|how much do they have to pay on INV-0003|how much do they need to pay on INV-0003|how much is not paid on INV-0003|"
         "how much is not yet paid on INV-0003|how much was not paid on INV-0003|how much of INV-0003 is unpaid|how much hasn't been paid on INV-0003|who paid INV-0003|when was INV-0003 paid|INV-0003 paid|how much was paid and how much is left on INV-0003|is the total of INV-0003 paid|did they pay the amount of INV-0003|"
         "كم لم يدفع من INV-0003|كم غير مدفوع من INV-0003|كم يجب دفعه على INV-0003|كم بقي دفعه من INV-0003|كم المدفوع والمتبقي من INV-0003|هل تم دفع مبلغ INV-0003")


def amounts(out) -> set:
    return {r["value"]["amount"] for r in out.get("rows", []) if r["value"]} | ({out["figure"]["amount"]} if "amount" in (out.get("figure") or {}) else set())


def test_there_are_at_least_thirty_phrasings_in_both_languages():
    arabic = [t for t, _ in ALL_MONEY if re.search("[\u0600-\u06ff]", t)]
    assert len(ALL_MONEY) - len(arabic) >= 25 and len(arabic) >= 15
    assert (TOTAL["INV-0003"], OPEN["INV-0003"], OPEN["INV-0004"]) == ("2676.68", "1070.68", "0.00") and Decimal(OPEN["BILL-0002"]) > 0


@pytest.mark.parametrize("text,ident", ALL_MONEY)
def test_a_question_about_money_on_a_document_gets_what_is_still_open(text, ident):
    for lang in ("en", "ar"):
        out, words = ask(text, PLAN, MONTH, HELD, lang), A.WORDS[lang]
        assert (out["kind"], out.get("question"), out["about"]["id"]) == ("answer", "record_state", ident), text
        assert out["figure"] == {"amount": OPEN[ident], "currency": "AED"}
        assert out["title"] == words["record_state.open_sales_vat" if ident.startswith("INV") else "record_state.open_purchase_vat"]
        total, paid = out["rows"]   # the total stands there too, and says that it is one
        assert (total["ref"], total["value"]["amount"], total["note"]) == (ident, TOTAL[ident], words["record_state.total"])
        assert paid["label"] == words["record_state.paid"] and Decimal(paid["value"]["amount"]) == Decimal(TOTAL[ident]) - Decimal(OPEN[ident])
        assert out["page"] == {"id": "records", "type": RECORD_TYPE[ident[:3]], "record": ident}


RECORD_TYPE = {"INV": "sales_invoice", "BIL": "purchase_invoice"}


@pytest.mark.parametrize("text,ident", ALL_PAID)
def test_a_question_about_what_was_paid_gets_the_payments_as_its_figure(text, ident):
    for lang in ("en", "ar"):
        out, words = ask(text, PLAN, MONTH, HELD, lang), A.WORDS[lang]
        assert (out["kind"], out.get("question"), out["about"]["id"]) == ("answer", "record_state", ident), text
        assert out["figure"] == {"amount": RECORD[ident]["paid_amount"]["value"], "currency": "AED"}
        assert (out["title"], out["how"]) == (words["record_state.paid_sales_vat" if ident.startswith("INV") else "record_state.paid_purchase_vat"], words["record_state.paid_how"])
        total, left = out["rows"]   # the other two amounts, each under its name
        assert (total["ref"], total["value"]["amount"], total["note"]) == (ident, TOTAL[ident], words["record_state.total"])
        assert (left["label"], left["value"]["amount"]) == (words["record_state.left"], OPEN[ident])


def test_the_payments_in_words_and_figures():
    assert [RECORD[i]["paid_amount"]["value"] for i in ("INV-0001", "INV-0003", "INV-0006")] == ["0.00", "1606.00", "0.00"] and MONTH["records"]["credit_note"][0]["against"] == "INV-0006"
    words = A.WORDS["en"]
    for ident, said in (("INV-0004", "record_state.open_full"), ("INV-0003", "record_state.open_part"), ("INV-0001", "record_state.open_none"), ("INV-0006", "record_state.open_none")):
        assert ask(f"how much was paid on {ident}", PLAN, MONTH, HELD, "en")["text"].startswith(words[said])
    waits = ask("how much was paid on INV-0003", PLAN, MONTH, [i for i in HELD if not i.startswith("PAY-")], "en")   # its payment waits for a person
    assert waits["figure"]["amount"] == "0.00" and words["record_state.open_waits"] in waits["text"]


def test_what_was_paid_is_the_amount_of_the_records_in_every_company():
    for name, plan in PLANS.items():
        month = sample_month(plan)
        held = [h["id"] for h in release(plan, month, [])["held"]]
        rows = company_records(plan, month, held)["rows"]
        for r in [*rows.get("sales_invoice", []), *rows.get("purchase_invoice", [])]:
            out = ask(f"how much was paid on {r['id']}", plan, month, held, "en")
            assert out["figure"]["amount"] == r["paid_amount"]["value"], (name, r["id"])


@pytest.mark.parametrize("text", split(STILL))
def test_money_that_is_still_to_come_keeps_the_open_amount_as_its_figure(text):
    out = ask(text, PLAN, MONTH, HELD, "en")
    assert (out["kind"], out["title"], out["figure"]["amount"]) == ("answer", A.WORDS["en"]["record_state.open_sales_vat"], OPEN["INV-0003"])
    assert out["rows"][1]["value"]["amount"] == "1606.00"


@pytest.mark.parametrize("text,ident", ALL_MONEY + ALL_PAID)
def test_an_invoice_that_waits_has_no_open_amount_so_the_buttons_come(text, ident):
    for choose in (None, Chooser("receivables"), Chooser("record_state")):
        out = ask(text, PLAN, MONTH, [], "en", choose)
        assert out["kind"] == "unsure" and "figure" not in out and "rows" not in out
        assert out["near"][0] == {"question": "record_state", "about": ident, "label": ident}


def test_what_is_paid_is_said_in_words():
    words = A.WORDS["en"]
    for ident, said in (("INV-0004", "record_state.open_full"), ("INV-0003", "record_state.open_part"), ("INV-0001", "record_state.open_none")):
        assert ask(f"is {ident} paid", PLAN, MONTH, HELD, "en")["text"].startswith(words[said])
    waits = ask("is INV-0003 paid", PLAN, MONTH, [i for i in HELD if not i.startswith("PAY-")], "en")   # its payment waits for a person
    assert waits["figure"]["amount"] == TOTAL["INV-0003"] and words["record_state.open_waits"] in waits["text"] and words["record_state.open_none"] in waits["text"]


def test_the_open_amount_is_the_one_of_the_records_in_every_company():
    for name, plan in PLANS.items():
        month = sample_month(plan)
        held = [h["id"] for h in release(plan, month, [])["held"]]
        rows = company_records(plan, month, held)["rows"]
        for r in [*rows.get("sales_invoice", []), *rows.get("purchase_invoice", [])]:
            out = ask(f"how much is left to pay on {r['id']}", plan, month, held, "ar")
            assert out["figure"]["amount"] == r["outstanding_amount"]["value"], (name, r["id"])


@pytest.mark.parametrize("text,ident", [("when is INV-0003 due", "INV-0003"), ("what is the due date of INV-0003", "INV-0003"), ("متى تستحق INV-0003", "INV-0003"), ("ما موعد استحقاق INV-0003", "INV-0003"),
                                        ("when is bill 2 due", "BILL-0002")])
def test_the_day_it_is_due_is_the_figure_and_the_amounts_stand_below(text, ident):
    due = {d["id"]: d["due_date"] for kind in ("sales_invoice", "purchase_invoice") for d in MONTH["documents"][kind]}[ident]
    out = ask(text, PLAN, MONTH, HELD, "en")
    assert (out["title"], out["figure"], out["about"]["id"]) == ("Due day of this invoice", {"text": f"{int(due[8:])} {MONTHS['en'][int(due[5:7]) - 1]} {due[:4]}"}, ident)
    assert out["rows"][0]["until"] == due and [r["value"]["amount"] for r in (out["rows"][0], out["rows"][2])] == [TOTAL[ident], OPEN[ident]]
    assert MONTHS["ar"][int(due[5:7]) - 1] in ask(text, PLAN, MONTH, HELD, "ar")["figure"]["text"]
    paid = ask("when is INV-0004 due", PLAN, MONTH, HELD, "en")   # nothing is due on it
    assert paid["figure"]["amount"] == "0.00" and A.WORDS["en"]["record_state.open_full"] in paid["text"]


# The document can't answer these, or somebody else is named: no figure, and its state is the first button.
NOT_SURE = ("Has Zebra paid INV-0001|did Al Khaima pay INV-0003|how much does Zebra owe on INV-0003|has Total paid INV-0001|did Best Buy pay INV-0003|هل دفع أحمد INV-0003|هل دفعت الخيمة INV-0003|"
            "what do we owe Al Shorouk Distribution on BILL-0002|how much is left to pay on SO-0012|is SO-0001 paid|is PO-0001 paid|كم المتبقي على SO-0012|how much is left of PAY-0001|"
            "how much was left on INV-0003 on 5 October|how much stock is left of INV-0003|how many Notebook A5 are on INV-0003|VAT on INV-0003|how much VAT is left on INV-0003|"
            "ضريبة INV-0003|INV-0003 Zebra|how much is outstandin on INV-0003 for Zebra|largest order SO-0012|best customer INV-0003|why is the payment of INV-0003 waiting")


@pytest.mark.parametrize("text", split(NOT_SURE))
def test_a_document_with_more_than_its_own_question_gets_buttons(text):
    for released in ([], HELD):
        for choose in (None, Chooser("receivables"), Chooser("vat_month")):
            out = ask(text, PLAN, MONTH, released, "en", choose)
            assert out["kind"] == "unsure" and "figure" not in out and "rows" not in out, (text, out.get("title"))
            assert any(n["question"] == "record_state" and n.get("about") for n in out["near"])


@pytest.mark.parametrize("text", split("what is INV-0003|how much is INV-0003|total of INV-0003|amount of INV-0003|total of INV-0003 before VAT|state of INV-0003|is INV-0003 late|ما حالة INV-0003|كم قيمة INV-0003|"
                                       "state of the leftover of INV-0003|INV-0003"))
def test_the_state_of_an_invoice_names_its_total_and_what_is_open(text):
    for lang in ("en", "ar"):
        out, words = ask(text, PLAN, MONTH, HELD, lang), A.WORDS[lang]
        assert (out["kind"], out["question"]) == ("answer", "record_state") and "text" in out["figure"]
        total, paid, left = out["rows"]
        assert (total["value"]["amount"], total["note"]) == (TOTAL["INV-0003"], words["record_state.total"])
        assert (paid["label"], left["label"], left["value"]["amount"]) == (words["record_state.paid"], words["record_state.left"], OPEN["INV-0003"])


def test_a_payment_is_not_asked_whether_it_is_paid():
    out = ask("status of payment PAY-0001", PLAN, MONTH, HELD, "en")
    assert (out["kind"], out["question"], out["about"]["id"]) == ("answer", "record_state", "PAY-0001") and len(out["rows"]) == 1


def test_two_documents_are_both_offered():
    for text in ("how much is left on INV-0003 and INV-0005", "state of INV-0003 and INV-0005"):
        out = ask(text, PLAN, MONTH, HELD, "en")
        assert (out["kind"], [o["about"] for o in out["options"]]) == ("which", ["INV-0003", "INV-0005"])
    out = ask("how much is left on INV-0003 and INV-9999", PLAN, MONTH, HELD, "en")   # one of them is not ours: it is said, not dropped
    assert (out["kind"], [o["about"] for o in out["options"]], out["text"]) == ("which", ["INV-0003"], A.WORDS["en"]["record_state.missing"])


@pytest.mark.parametrize("text,both", [
    ("State of invoice 1 and sales", ("record_state", "sales_month")), ("status of SO-0001 and what we owe", ("record_state", "payables")),
    ("how much is left to pay on INV-0003 and what do we owe", ("record_state", "payables")), ("ما حالة INV-0003 وكم المبيعات", ("record_state", "sales_month")),
    ("Is INV-0003 paid? What are our sales?", ("record_state", "sales_month")), ("status of INV-0003 and the sales of this month", ("record_state", "sales_month")),
    ("Who owes us? What are our sales?", ("receivables", "sales_month")), ("Who owes us?What are our sales?", ("receivables", "sales_month")),
    ("من مدين لنا؟ كم المبيعات؟", ("receivables", "sales_month")), ("who owes us; bank balance", ("receivables", "bank_balance")), ("who owes us؛ bank balance", ("receivables", "bank_balance")),
    ("who owes us\nwhat is in stock", ("receivables", "stock_on_hand")), ("who owes us\u2028what is in stock", ("receivables", "stock_on_hand")), ("What are our sales？Who owes us？", ("sales_month", "receivables")),
    ("Who owes us, what are our sales?", ("receivables", "sales_month")), ("من مدين لنا، كم رصيد البنك", ("receivables", "bank_balance")), ("sales & VAT", ("sales_month", "vat_month")), ("What are our sales. Who owes us", ("sales_month", "receivables")),
    ("How much does Al Sahab owe us? What are our sales?", ("receivables", "sales_month")),
    *((f"who owes us{sign}sales", ("receivables", "sales_month")) for sign in (": ", ":", " : ", " / ", "/", " | ", "|", " - ", " -", "- ", " – ", " — ", "—", " − ", "...", "…", " • ", " · ", " * ", " \\ ", " -> ", "\t")),
    *((f"من مدين لنا{sign}المبيعات", ("receivables", "sales_month")) for sign in (": ", " / ", "/", " | ", " - ", " — ")),
    ("sales/VAT", ("sales_month", "vat_month")), ("status of INV-0003 - sales", ("record_state", "sales_month")), ("how much was paid on INV-0003 / what do we owe", ("record_state", "payables"))])
def test_two_questions_are_both_offered_whatever_stands_between_them(text, both):
    for choose in (None, Chooser(both[0])):
        out = ask(text, PLAN, MONTH, HELD, "en", choose)
        assert out["kind"] == "unsure" and "figure" not in out, (text, out.get("title"))
        assert set(both) <= {n["question"] for n in out["near"]}


@pytest.mark.parametrize("text,question", [
    ("Who owes us? And how much?", "receivables"), ("Hello? What are our sales?", "sales_month"), ("Who approves an order of 80,000?", "who_approves"),
    ("Sales, please", "sales_month"), ("Sales excl. VAT", "sales_month"), ("sales ex. VAT", "sales_month"), ("sales - this month", "sales_month"), ("sales/revenue", "sales_month"), ("low-stock items", "low_stock"), ("best-customer", "best_customer"), ("INV-0003: how much is left?", "record_state"),
    ("INV-0003 - paid?", "record_state"), ("status: INV-0003", "record_state"), ("state of INV - 0003", "record_state"), ("state of INV–0003", "record_state"), ("why is SO-0012 waiting and who approves it", "record_state"), ("how much is left on INV-0003 and when must it be paid", "record_state"), ("What is waiting? And why?", "waiting")])
def test_one_question_with_a_sign_in_it_is_still_answered(text, question):
    out = ask(text, PLAN, MONTH, HELD, "en")
    assert (out["kind"], out["question"]) == ("answer", question)


@pytest.mark.parametrize("text", split("who owes Al Khaima|who owes money to Al Khaima|whom does Al Khaima owe|to whom does Al Khaima owe money|who does Al Khaima owe|who is owed by Al Khaima|"
                                       "how much is owed to Al Khaima|من مدين للخيمة|لمن يدين السحاب للمستلزمات المكتبية|كم الديون للخيمة"))
def test_who_owes_a_customer_is_not_what_the_customer_owes_us(text):
    for choose in (None, Chooser("receivables")):
        out = ask(text, PLAN, MONTH, HELD, "en", choose)
        assert out["kind"] in ("unsure", "cannot") and "figure" not in out, (text, out.get("title"))


@pytest.mark.parametrize("text", split("How much does Al Khaima owe us|what does Al Khaima owe|how much does Al Khaima owe to us|كم لنا عند الخيمة|كم يدين لنا السحاب للمستلزمات المكتبية"))
def test_what_a_customer_owes_us_is_still_answered(text):
    out = ask(text, PLAN, MONTH, HELD, "en")
    assert (out["kind"], out["question"]) == ("answer", "receivables") and out["about"]


# ----- the approved plan comes first --------------------------------------------------------------------------------
@pytest.mark.parametrize("text", split("Al Khaima stores owes us|hello|sales this month|what is our profit|sales to Al Khaima|how much money do we make|INV-9999|who owes us and what are our sales"))
@pytest.mark.parametrize("approved", [digest_of(PLANS["low limits"]), "bad", "", None], ids=["another plan", "bad", "empty", "none"])
def test_nothing_is_read_before_the_approved_plan_is_checked(text, approved, monkeypatch):
    chooser, read = Chooser("receivables"), []
    monkeypatch.setattr(A, "find", lambda *a: read.append(a))
    given = [{}] if approved is None else [{}, {"made": worked_out(PLAN, [])}]
    for more in given:
        with pytest.raises(PracticeError) as stopped:
            A.ask(text, PLAN, MONTH, [], "en", chooser, approved_digest=approved, **more)
        assert stopped.value.code == "PRACTICE-PLAN"
    with pytest.raises(PracticeError):
        A.open_words(text, PLAN, MONTH, approved_digest=approved)
    assert chooser.seen == [] and read == []


def test_the_words_for_an_ai_need_the_approved_plan():
    assert A.open_words("how much money do we make", PLAN, MONTH, approved_digest=digest_of(PLAN)) and A.open_words("sales", PLAN, MONTH, approved_digest=digest_of(PLAN)) == ""
    with pytest.raises(TypeError):
        A.open_words("sales", PLAN, MONTH)


@pytest.mark.parametrize("about", [["CUST-001"], {"id": "CUST-001"}, 5, True])
def test_an_about_that_is_no_text_is_refused_like_a_wrong_question(about):
    for question in ("customer_orders", "receivables", "record_state", "sales_month"):
        with pytest.raises(ValueError):
            answer(question, PLAN, MONTH, [], "en", about)


def test_a_company_with_a_part_missing_is_refused_with_a_practice_error():
    made, given = worked_out(PLAN, []), {"approved_digest": digest_of(PLAN)}
    broken = [{**made, "practice": {k: v for k, v in made["practice"].items() if k != key}} for key in ("approved", "planDigest", "held")]
    broken += [{**made, "records": {k: v for k, v in made["records"].items() if k != key}} for key in ("rows", "period", "planDigest")]
    broken += [{"practice": made["practice"]}, {"records": made["records"]}, {**made, "records": []}, {**made, "practice": None}, {**made, "records": {**made["records"], "rows": {"sales_invoice": 5}}}, "made", [1]]
    for wrong in broken:
        for call in (lambda: reminders_module.made_of(wrong, PLAN, MONTH, [], given["approved_digest"]), lambda: reminders_module.reminders(PLAN, MONTH, [], made=wrong, **given),
                     lambda: A.ask("sales", PLAN, MONTH, [], "en", made=wrong, **given), lambda: A.answer("sales_month", PLAN, MONTH, [], "en", made=wrong, **given)):
            with pytest.raises(PracticeError, match="PRACTICE-PLAN"):
                call()


def test_the_words_of_the_open_amount_hold_no_number_and_name_no_engine():
    for text, ident in ALL_MONEY[::5]:
        out = ask(text, PLAN, MONTH, HELD, "en")
        assert out["standIn"] is True and not any(re.search(r"\d", out[k]) for k in ("title", "text", "how")) and "json" not in json.dumps(out)


# ----- who pays the document ---------------------------------------------------------------------------------------
# Words that say who pays have to be a sentence of `sides.OF_DOCUMENT` on the side of that document: a customer pays INV, we pay BILL.
WHO_PAYS = {
    "INV-0003": "how much do they still owe us on INV-0003|does the customer owe on INV-0003|what does Al Sahab owe on INV-0003|did they pay us INV-0003|has the customer paid INV-0003 in full|have they paid INV-0003|"
                "how much did the customer pay on INV-0003|what has Al Sahab paid on INV-0003|how much should they pay on INV-0003|how much does the customer have to pay on INV-0003|how much have we received on INV-0003|"
                "have we received payment for INV-0003|when must the customer pay INV-0003|how much was paid by the customer on INV-0003|كم لنا في INV-0003|كم دفع لنا العميل من INV-0003|كم دفعوا من INV-0003|كم استلمنا من INV-0003|هل دفع العميل INV-0003",
    "BILL-0002": "how much do we still owe on BILL-0002|what do we owe Al Mina Imports on BILL-0002|have we paid BILL-0002|did we pay BILL-0002 in full|how much did we pay on BILL-0002|how much must we pay on BILL-0002|when do we have to pay BILL-0002|"
                 "when must we pay BILL-0002|how much was paid by us on BILL-0002|كم علينا في BILL-0002|كم دفعنا على BILL-0002|هل دفعنا BILL-0002|متى ندفع BILL-0002",
}
NO_SENTENCE = ("does the customer owe on INV-0003",)   # the table has it so that a near miss is seen to get the buttons


@pytest.mark.parametrize("ident,text", [(ident, text) for ident, texts in WHO_PAYS.items() for text in split(texts)])
def test_who_pays_a_document_has_to_fit_the_document(ident, text):
    found = A.find(text, MONTH)
    assert (found.question, bool(found.money)) == ((None, False) if text in NO_SENTENCE else ("record_state", True)), text
    other = text.replace(ident, "BILL-0002" if ident == "INV-0003" else "INV-0003")
    out = ask(other, PLAN, MONTH, HELD, "en", choose := Chooser("record_state"))
    assert out["kind"] != "answer" and "figure" not in out and out["near"][0]["question"] == "record_state", (other, choose.seen)


def test_every_form_about_a_document_is_heard_on_its_own_side_alone():
    for side, own, other in ((sides.IN, "INV-0003", "BILL-0002"), (sides.OUT, "BILL-0002", "INV-0003")):
        for sentence in A.OF_DOCUMENT[side]:
            named = sentence.replace("customer", "Al Sahab") if "the customer" not in sentence else sentence
            assert A.find(re.sub(r"\bdocument\b", own, named), MONTH).money, sentence
            assert not A.find(re.sub(r"\bdocument\b", other, sentence), MONTH).money, sentence


@pytest.mark.parametrize("text", split("how much do we owe on INV-0003|كم علينا في INV-0003|did we pay INV-0003|when must we pay INV-0003|how much does the supplier owe us on BILL-0002|كم لنا في BILL-0002|how much did we pay on INV-0003|"
                                       "how much did the customer pay on BILL-0002|when do we get paid for BILL-0002|how much did we receive for BILL-0002|what is due on me on INV-0003|كم المستحق علي على INV-0003|has the company paid INV-0003|"
                                       "how much do we not owe on BILL-0002|who do we owe on BILL-0002|كم لنا وعلينا في INV-0003"))
def test_the_money_of_a_document_is_not_turned_round(text):
    out = ask(text, PLAN, MONTH, HELD, "en", choose := Chooser("record_state"))
    assert "figure" not in out and out["kind"] != "answer" and out["near"][0]["question"] == "record_state", (text, choose.seen)


@pytest.mark.parametrize("text,money", [("when is INV-0003 due", "day"), ("when is the amount due on INV-0003", "day"), ("متى يستحق مبلغ INV-0003", "day"), ("what amount is due on INV-0003", "left"), ("how much is due on INV-0003 to date", "left"),
                                        ("كم المبلغ المستحق على INV-0003", "left"), ("how much is left to pay on BILL-0002", "left"), ("is bill INV-0003 paid", "left"), ("how much is open on supplier invoice 2", "left")])
def test_words_that_name_nobody_need_no_form(text, money):
    assert (A.find(text, MONTH).question, A.find(text, MONTH).money) == ("record_state", money)


def test_a_number_the_month_does_not_have_is_said_first():
    assert A.find("how much do we owe on BILL-0999", MONTH).missing and ask("how much do we owe on BILL-0999", PLAN, MONTH, HELD, "en")["text"] == A.WORDS["en"]["record_state.missing"]
