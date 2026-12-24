"""The bank and the cash box of the practice company (WEB-062): the month's made-up opening balance, plus the payments received, less
the payments made. Only a payment that a person approved counts; what waits is given beside it, never added in. Minor units only."""
from __future__ import annotations

from collections import Counter
from decimal import Decimal
from types import SimpleNamespace

from .month import KIND_LABELS, MONEY, _need, _number, to_minor

ACCOUNTS = ("bank", "cash")
CASH = "cash"   # the one method that goes through the cash box
SIDE = {"payment_in": "in", "payment_out": "out"}
OPENING = {"opening_balance": {"en": "Opening balance (made up)", "ar": "الرصيد الافتتاحي (افتراضي)"}}
WORDS = {**OPENING, **{kind: KIND_LABELS[kind] for kind in SIDE}}


def count_money(plan: dict, month: dict, sample, waiting):
    """`sample` is the checked month (month.check_month), `waiting` the ids that wait for a person. None when the month has no bank,
    or: opening and balance (account -> minor units), waits ("in", "out" -> minor units) and moves (the entered payments by day,
    each (id, document, the balance of both accounts after it))."""
    bank = month.get("bank")
    if bank is None:
        return None
    opening = {r["account"]: to_minor(Decimal(_number(r["amount"], MONEY, "opening balance", zero=True)), sample.currency) for r in bank["opening"]}
    _need(sorted(opening) == sorted(ACCOUNTS) and len(bank["opening"]) == len(ACCOUNTS), "opening balance")
    fields = next(e["fields"] for e in plan["entities"] if e["id"] == "payment")
    known = {o["value"] for f in fields if f["id"] == "method" for o in f.get("options", [])}
    balance, waits, moves = dict(opening), Counter(), []
    for paid in sorted(month["documents"]["payment"], key=lambda d: (d["date"], d["id"])):
        doc, method = sample.docs[paid["id"]], paid.get("method")
        _need(not known or method in known, f"payment {paid['id']} method")   # a plan without the field keeps all of it in the bank
        if paid["id"] in waiting:
            waits[SIDE[doc["kind"]]] += doc["total"]
            continue
        balance[CASH if method == CASH else "bank"] += doc["total"] if doc["kind"] == "payment_in" else -doc["total"]
        _need(min(balance.values()) >= 0, "balance below zero")
        moves.append((paid["id"], doc, sum(balance.values())))
    return SimpleNamespace(opening=opening, balance=balance, waits=waits, moves=moves)


def money_table(money, first_day: str, text) -> dict:
    """Every entered payment with the balance after it. The first line is the opening balance, the last balance is the figure shown.
    `text` writes minor units as an exact decimal."""
    columns = {"day": "day", "what": "name", "document": "text", "party": "name", "in": "money", "out": "money", "balance": "money"}
    rows = [[first_day, *OPENING, None, None, None, None, text(sum(money.opening.values()))]]
    for ident, doc, after in money.moves:
        sides = [text(doc["total"]) if SIDE[doc["kind"]] == side else None for side in ("in", "out")]
        rows.append([doc["date"], doc["kind"], ident, doc["party"], *sides, text(after)])
    return {"id": "money_moves", "columns": [{"id": c, "unit": u} for c, u in columns.items()], "rows": rows, "madeUp": True}
