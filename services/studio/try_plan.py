"""Try your plan (WEB-062): who must approve a sales order of a given amount, read from the plan the owner approved.

Pure code: no model call, no network, no clock. It reads the plan's own approval rules and builds nothing. A rule it
cannot read is an error, never a "no approval needed"."""
from __future__ import annotations

import re
from decimal import Decimal

ORDER = ("sales_order", "submit")
MAX_LENGTH = 24
# 80000, 80,000 or 80000.50, in Western or Arabic digits and separators; at most 12 digits before the point
_AMOUNT = re.compile(r"(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})(?:\.[0-9]{1,2})?")
_WESTERN = str.maketrans("٠١٢٣٤٥٦٧٨٩٬٫", "0123456789,.")
_HOLDS = {"gt": lambda a, b: a > b, "gte": lambda a, b: a >= b, "lt": lambda a, b: a < b, "lte": lambda a, b: a <= b,
          "eq": lambda a, b: a == b, "neq": lambda a, b: a != b}


def read_amount(text) -> Decimal | None:
    """A positive amount with at most two decimals, or None."""
    if type(text) is not str or len(text) > MAX_LENGTH:
        return None
    clean = text.strip().translate(_WESTERN)
    if not _AMOUNT.fullmatch(clean):
        return None
    return Decimal(clean.replace(",", "")) or None


def _number(value) -> Decimal:
    if type(value) not in (int, float):
        raise ValueError("a limit that is not a number")
    return Decimal(str(value))


def show(value: Decimal) -> str:
    return f"{value:,.0f}" if value == value.to_integral_value() else f"{value:,.2f}"


def _names(bp: dict, role: str) -> dict:
    return {lang: next(r for r in bp["roles"] if r["id"] == role)["labels"][lang] for lang in ("en", "ar")}


def _step(bp: dict, step: dict) -> dict:
    after = step.get("escalateToRole")
    passes = after and after != step["approverRole"] and step.get("timeoutHours")
    return {"role": _names(bp, step["approverRole"]), "hours": step["timeoutHours"] if passes else None,
            "then": _names(bp, after) if passes else None}


def try_order(bp: dict, amount: Decimal) -> dict:
    """The approval steps of a sales order of `amount` with no discount, in order, and the plan's amount limit."""
    order = {"total_amount": amount, "discount_percent": Decimal(0)}
    steps, limits = [], []
    for rule in bp["approvals"]:
        if (rule["appliesTo"]["entity"], rule["appliesTo"]["action"]) != ORDER:
            continue
        conditions = rule.get("conditions", [])
        # every condition is read, also after one that does not hold: an unknown field or test stops the answer
        if all([_HOLDS[c["op"]](order[c["field"]], _number(c["value"])) for c in conditions]):
            steps += [_step(bp, s) for s in sorted(rule["steps"], key=lambda s: s["order"])]
        limits += [_number(c["value"]) for c in conditions if (c["field"], c["op"]) == ("total_amount", "gt")]
    return {"amount": show(amount), "currency": bp["company"]["locale"].get("currency"), "steps": steps,
            "limit": show(min(limits)) if limits else None}
