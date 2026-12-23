"""Try your plan (WEB-062): who must approve a sales order, a discount or a purchase order, read from the plan the owner approved.

Pure code: no model call, no network, no clock. It reads the plan's own approval rules and builds nothing. A rule it
cannot read is an error, never a "no approval needed"."""
from __future__ import annotations

import re
from decimal import Decimal
from typing import NamedTuple

# what can be asked: the document the plan's rules are about, the field the typed number stands for, and its key in the request
ASKS = {"sales_order": ("sales_order", "total_amount", "amount"), "discount": ("sales_order", "discount_percent", "percent"),
        "purchase_order": ("purchase_order", "total_amount", "amount")}
MAX_LENGTH = 24
# 80000, 80,000 or 80000.50, in Western or Arabic digits and separators; at most 12 digits before the point
_AMOUNT = re.compile(r"(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})(?:\.[0-9]{1,2})?")
_PERCENT = re.compile(r"((?:100(?:\.0{1,2})?)|(?:[0-9]{1,2}(?:\.[0-9]{1,2})?)) ?%?")  # 0 to 100, with or without the sign
_WESTERN = str.maketrans("٠١٢٣٤٥٦٧٨٩٬٫٪", "0123456789,.%")
_FIELDS = ("total_amount", "discount_percent")
_HOLDS = {"gt": lambda a, b: a > b, "gte": lambda a, b: a >= b, "lt": lambda a, b: a < b, "lte": lambda a, b: a <= b,
          "eq": lambda a, b: a == b, "neq": lambda a, b: a != b}


class Asked(NamedTuple):
    kind: str | None
    value: Decimal | None
    refused: str | None = None  # why the request is not answered, as the screen's error code


def _read(text, percent: bool) -> Decimal | None:
    """An amount above zero, or a percent from 0 to 100, with at most two decimals; None for anything else."""
    if type(text) is not str or len(text) > MAX_LENGTH:
        return None
    clean = text.strip().translate(_WESTERN)
    if percent:
        found = _PERCENT.fullmatch(clean)
        return Decimal(found.group(1)) if found else None
    return (Decimal(clean.replace(",", "")) or None) if _AMOUNT.fullmatch(clean) else None


def read_amount(body) -> Asked:
    """What a request asks. Only the known kinds and keys pass; only an amount means a sales order."""
    kind = body.get("kind", "sales_order") if type(body) is dict else None
    if type(kind) is not str or kind not in ASKS or set(body) - {"kind", ASKS[kind][2]}:
        return Asked(None, None, "invalid_request")
    key = ASKS[kind][2]
    value = _read(body.get(key), key == "percent")
    return Asked(kind, value, key if value is None else None)


def _number(value) -> Decimal:
    if type(value) not in (int, float):
        raise ValueError("a limit that is not a number")
    return Decimal(str(value))


def show(value: Decimal, percent: bool = False) -> str:
    if percent:
        return f"{value.normalize():f}"
    return f"{value:,.0f}" if value == value.to_integral_value() else f"{value:,.2f}"


def _names(item: dict) -> dict:
    return {lang: item["labels"][lang] for lang in ("en", "ar")}


def _step(bp: dict, step: dict) -> dict:
    def role(ident):
        return _names(next(r for r in bp["roles"] if r["id"] == ident))
    after = step.get("escalateToRole")
    passes = after and after != step["approverRole"] and step.get("timeoutHours")
    return {"role": role(step["approverRole"]), "hours": step["timeoutHours"] if passes else None,
            "then": role(after) if passes else None}


def _conditions(rule: dict) -> list:
    """Every condition as (field, test, limit), read before any is used: an unknown one stops the answer."""
    found = [(c["field"], c["op"], _number(c["value"])) for c in rule.get("conditions", [])]
    if any(field not in _FIELDS or op not in _HOLDS for field, op, _ in found) or not rule["steps"]:
        raise ValueError("a rule that cannot be read")
    return found


def try_order(bp: dict, asked: Asked) -> dict:
    """The approval steps the plan asks for, in order, its limit, and the rules that decide. A sales order has no discount.
    For a discount the amount is not known: rules on the amount alone are left out, and one that needs both is an error.
    No rules at all means that the plan has none on this."""
    entity, field, key = ASKS[asked.kind]
    known = {field: asked.value}
    if asked.kind == "sales_order":
        known["discount_percent"] = Decimal(0)
    steps, limits, about, applied = [], [], [], []
    for rule in bp["approvals"]:
        if (rule["appliesTo"]["entity"], rule["appliesTo"]["action"]) != (entity, "submit"):
            continue
        conditions = _conditions(rule)
        fields = {f for f, _, _ in conditions}
        if field in fields or not fields:
            about.append(_names(rule))
            if fields <= {field}:  # a rule on more than the number asked about has no limit of its own to show
                limits += [limit for _, op, limit in conditions if op == "gt"]
        elif not fields <= set(known):
            continue
        if not all(_HOLDS[op](known[f], limit) for f, op, limit in conditions if f in known):
            continue
        if not fields <= set(known):
            raise ValueError("a rule that needs more than was asked")
        applied.append(_names(rule))
        steps += [_step(bp, s) for s in sorted(rule["steps"], key=lambda s: s["order"])]
    percent = key == "percent"
    return {"kind": asked.kind, "amount": show(asked.value, percent), "currency": bp["company"]["locale"].get("currency"),
            "steps": steps, "limit": show(min(limits), percent) if limits else None, "rules": applied or about}
