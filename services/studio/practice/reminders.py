"""Payment reminder drafts of the practice company (WEB-062, the idea of OPR-016): fixed texts filled by code, no AI, and nothing here
can send. Only a sales invoice that is entered, not fully paid and past its due date on the month's last day gets a draft: the rule of the
table of open invoices in Reports. The amount is the open amount of its record. A payment that still waits for a person is named beside the draft: the customer may have paid.
With the usual payment days nothing is late yet when the month ends, so `on` asks for a look ahead: the same drafts as they would be on
a later day if nobody paid until then. It changes nothing, and the answer says that it is a look ahead.
The caller is somebody who may see the whole practice company. Any use outside the demo has to leave out what the person's role may
not see before it calls this module."""
from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal

from ..letters import in_letters_of, name_for
from .build import STAND_IN, PracticeError, checked_output, content_digest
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
AHEAD_DAYS = 90   # how far after the month's last day a look ahead may go
FIRST_LATE = 3    # the day offered has the first this many open invoices late
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
DATE_ERROR = {"en": f"That day can't be shown. Choose a day after the practice month ends, at most {AHEAD_DAYS} days later, written as year-month-day.",
              "ar": f"لا يمكن عرض هذا اليوم. اختر يومًا بعد انتهاء الشهر التجريبي، خلال {AHEAD_DAYS} يومًا على الأكثر، بصيغة سنة-شهر-يوم."}


class LookAheadError(PracticeError):
    """A refused `on`: the same kind of refusal as the package's others, with a message of its own."""

    def body(self) -> dict:
        return {"ok": False, "error": {"code": self.code, "message": dict(DATE_ERROR)}}


def _look_day(on, last: date) -> date:
    if isinstance(on, str) and DAY.fullmatch(on):
        try:
            day = date.fromisoformat(on)
        except ValueError:   # no such day, such as 31 November
            day = None
        if day is not None and 0 < (day - last).days <= AHEAD_DAYS:
            return day
    raise LookAheadError("PRACTICE-DATE", "on")


def _due_dates(plan: dict, month: dict) -> dict:
    """Sales invoice -> its due date, as Reports reads it: the invoice's own, when the plan has the field. No other invoice is ever late."""
    if not any(f["id"] == "due_date" for e in plan["entities"] if e["id"] == "sales_invoice" for f in e["fields"]):
        return {}
    return {d["id"]: date.fromisoformat(d["due_date"]) for d in month["documents"]["sales_invoice"] if d.get("due_date")}


def made_of(made: dict, plan: dict, month: dict, released, approved_digest: str) -> dict:
    """`made`, the parts `practice` (from release, with the ids that were `approved`) and `records` worked out before, when both are of
    exactly this plan and month with exactly these approvals. The records name no approvals, so what waits in them has to be what waits
    in the other part. Raises PracticeError for any other."""
    try:
        done, records = made["practice"], made["records"]
        documents = {kind: [d["id"] for d in docs] for kind, docs in month["documents"].items()}
        rows = {kind: [r["id"] for r in records["rows"].get(kind, [])] for kind in documents}
        waiting = {r["id"] for kind in documents for r in records["rows"].get(kind, []) if "waiting" in r}
        same = (len({approved_digest, content_digest(plan), done["planDigest"], records["planDigest"]}) == 1 and done["approved"] == list(released)
                and records["period"] == list(month["period"]) and rows == documents and waiting == {h["id"] for h in done["held"]})
    except (AttributeError, LookupError, TypeError):   # a part is missing or of another shape
        same = False
    if not same:
        raise PracticeError("PRACTICE-PLAN", "made: of another plan, month or approvals")
    return made


def reminders(plan: dict, month: dict, released=(), on=None, *, approved_digest: str, made=None) -> dict:
    """`month` is the sample month of the plan, `released` the ids a person approved so far and `approved_digest` the digest of the
    plan the owner approved, as for `release`. `on` is a day after the month's last
    day, as "YYYY-MM-DD" and at most AHEAD_DAYS later: the drafts of that day, if nobody paid until then. Without `on`, when nothing
    is late yet, `ahead` names such a day, if one has drafts. `made` are the same records worked out before (see `made_of`). Raises
    PracticeError."""
    records = made_of(made, plan, month, released, approved_digest)["records"] if made else \
        company_records(plan, month, list(released), approved_digest=approved_digest)   # checks all four
    last = date.fromisoformat(records["period"][1])
    day = last if on is None else _look_day(on, last)
    customers = {c["id"]: c for c in month["customers"]}
    dates = _due_dates(plan, month)
    rows = records["rows"].get("sales_invoice", [])
    entered = [r for r in rows if "waiting" not in r]
    unpaid = [(dates[r["id"]], r) for r in entered if r["id"] in dates and Decimal(r["outstanding_amount"]["value"]) > 0]
    main, given = plan["company"].get("languages", {}).get("primary"), plan["company"]["legalName"]
    signed = {lang: name_for(given, lang) for lang in ("en", "ar")}
    ours = [lang for lang in signed if in_letters_of(signed[lang], lang)]   # one: the owner gave a single name
    unpaid.sort(key=lambda pair: (pair[0], pair[1]["id"]))
    drafts = []
    for due, row in unpaid:
        if due >= day:
            continue
        customer, amount = customers[row["customer"]], row["outstanding_amount"]
        filled = {lang: {"customer": customer["name"][lang], "invoice": row["id"], "amount": f"{amount['currency']} {Decimal(amount['value']):,}",
                         "due": f"{due.day} {MONTHS[lang][due.month - 1]} {due.year}", "company": signed[lang]} for lang in ("en", "ar")}
        # the sample customers name no language of their own: then the one the company has its name in counts, else the one it writes in
        lang = next((x for x in (customer.get("language"), ours[0] if len(ours) == 1 else None, main) if x in ("en", "ar")), "en")
        drafts.append({"invoice": row["id"], "customer": row["customer"], "partyName": dict(customer["name"]), "amount": amount["value"], "currency": amount["currency"],
                       "dueDate": due.isoformat(), "lang": lang, "subject": {x: SUBJECT[x].format(**filled[x]) for x in filled},
                       "text": {x: TEXT[x].format(**filled[x]) for x in filled},
                       "paymentsWaiting": [{"id": p["id"], "amount": p["amount"]["value"]} for p in records["rows"].get("payment", [])
                                           if "waiting" in p and p.get("sales_invoice") == row["id"]]})
    empty = None
    if not drafts:
        first = unpaid[0] if unpaid else None
        empty = {"reason": "none_late" if entered else "none_entered", "waiting": len(rows) - len(entered),
                 "next": {"invoice": first[1]["id"], "dueDate": first[0].isoformat()} if first else None}
    out = {**STAND_IN, "planDigest": records["planDigest"], "asOf": records["period"][1], "label": LABEL, "drafts": drafts, "empty": empty}
    if on is not None:
        out.update(on=on, lookAhead=True)
    elif not drafts:
        near = [due for due, _ in unpaid if (due - last).days < AHEAD_DAYS][:FIRST_LATE]   # late on the day after its due date
        if near:
            out["ahead"] = (near[-1] + timedelta(days=1)).isoformat()
    return checked_output(out)
