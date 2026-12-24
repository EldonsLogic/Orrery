"""Payment reminder drafts of the practice company (WEB-062, the idea of OPR-016): fixed texts filled by code, no AI, and nothing here
can send. Only a sales invoice that is entered, not fully paid and past its due date on the month's last day gets a draft. The amount
is the open amount of its record. A payment that still waits for a person is named beside the draft: the customer may have paid."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from .build import STAND_IN, checked_output
from .records import company_records

LABEL = {"en": "Draft. Nothing is sent.", "ar": "مسودة. لا يُرسل أي شيء."}
MONTHS = {"en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"),
          "ar": ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")}
SUBJECT = {"en": "Reminder: invoice {invoice}", "ar": "تذكير بالفاتورة {invoice}"}
TEXT = {
    "en": "Dear {customer},\n\nThis is a friendly reminder about invoice {invoice}. The open amount is {amount}. It was due on {due}.\n\n"
          "Please arrange the payment. If you have already paid, please let us know.\n\nThank you,\n{company}",
    "ar": "السادة {customer}،\n\nنود تذكيركم بالفاتورة {invoice}. المبلغ المتبقي هو {amount}، وكان موعد سداده {due}.\n\n"
          "نرجو منكم ترتيب السداد. وإذا كنتم قد سددتم المبلغ، فنرجو إبلاغنا بذلك.\n\nمع الشكر،\n{company}",
}


def _due(invoice: dict, customer: dict, plan: dict):
    """The invoice's own due date. A month without one: the invoice date plus the customer's payment days, or else the plan's
    usual ones. None when there is no payment term either, and then the invoice is never called late."""
    if invoice.get("due_date"):
        return date.fromisoformat(invoice["due_date"])
    usual = (f.get("default") for e in plan["entities"] if e["id"] in ("customer", "sales_invoice") for f in e["fields"] if f["id"] == "payment_terms_days")
    days = customer.get("payment_terms_days", next((d for d in usual if d is not None), None))
    return None if days is None else date.fromisoformat(invoice["date"]) + timedelta(days=int(days))


def reminders(plan: dict, month: dict, released=()) -> dict:
    """`month` is the sample month of the plan, `released` the ids a person approved so far. Raises PracticeError."""
    records = company_records(plan, month, list(released))   # checks the plan, the month and the ids
    last = date.fromisoformat(records["period"][1])
    customers = {c["id"]: c for c in month["customers"]}
    invoices = {d["id"]: d for d in month["documents"]["sales_invoice"]}
    rows = records["rows"].get("sales_invoice", [])
    entered = [r for r in rows if "waiting" not in r]
    unpaid = [(due, r) for r in entered if Decimal(r["outstanding_amount"]["value"]) > 0
              and (due := _due(invoices[r["id"]], customers[r["customer"]], plan)) is not None]
    main = plan["company"].get("languages", {}).get("primary")
    drafts = []
    for due, row in sorted(unpaid, key=lambda pair: (pair[0], pair[1]["id"])):
        if due >= last:
            continue
        customer, amount = customers[row["customer"]], row["outstanding_amount"]
        filled = {lang: {"customer": customer["name"][lang], "invoice": row["id"], "amount": f"{amount['currency']} {Decimal(amount['value']):,}",
                         "due": f"{due.day} {MONTHS[lang][due.month - 1]} {due.year}", "company": plan["company"]["legalName"][lang]} for lang in ("en", "ar")}
        # the sample customers name no language of their own: then the language the company writes in counts
        lang = next((x for x in (customer.get("language"), main) if x in ("en", "ar")), "en")
        drafts.append({"invoice": row["id"], "customer": row["customer"], "partyName": dict(customer["name"]), "amount": amount["value"], "currency": amount["currency"],
                       "dueDate": due.isoformat(), "lang": lang, "subject": {x: SUBJECT[x].format(**filled[x]) for x in filled},
                       "text": {x: TEXT[x].format(**filled[x]) for x in filled},
                       "paymentsWaiting": [{"id": p["id"], "amount": p["amount"]["value"]} for p in records["rows"].get("payment", [])
                                           if "waiting" in p and p.get("sales_invoice") == row["id"]]})
    empty = None
    if not drafts:
        first = min(unpaid, key=lambda pair: (pair[0], pair[1]["id"]), default=None)
        empty = {"reason": "none_late" if entered else "none_entered", "waiting": len(rows) - len(entered),
                 "next": {"invoice": first[1]["id"], "dueDate": first[0].isoformat()} if first else None}
    return checked_output({**STAND_IN, "planDigest": records["planDigest"], "asOf": records["period"][1], "label": LABEL, "drafts": drafts, "empty": empty})
