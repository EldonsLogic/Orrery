"""Try your plan (WEB-062): who must approve a sales order, a discount or a purchase order, read from the plan the owner approved.

Pure code: no model call, no network, no clock. It reads the plan's own approval rules and builds nothing. A rule it
cannot read is an error, never a "no approval needed". Amounts are exact decimals; no float is ever compared."""
from __future__ import annotations

import re
from decimal import Decimal
from typing import NamedTuple

# what can be asked: the document the plan's rules are about, the field the typed number stands for, and its key in the request
ASKS = {"sales_order": ("sales_order", "total_amount", "amount"), "discount": ("sales_order", "discount_percent", "percent"),
        "purchase_order": ("purchase_order", "total_amount", "amount")}
MAX_LENGTH = 24
# 80000, 80,000 or 80000.50, in Western, Arabic or Persian digits and separators; at most 12 digits before the point
_AMOUNT = re.compile(r"(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})(?:\.[0-9]{1,2})?")
_TYPED = re.compile(r"[0-9]{1,15}(?:\.[0-9]{1,6})?")  # the amount of the contract's typed money (ADR-0084), not below zero
_PERCENT = re.compile(r"((?:100(?:\.0{1,2})?)|(?:[0-9]{1,2}(?:\.[0-9]{1,2})?)) ?%?")  # 0 to 100, with or without the sign
_WESTERN = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٬،٫٪", "0123456789" * 2 + ",,.%")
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


def _limit(condition: dict, currency) -> Decimal:
    """The number a condition compares with. A plan holds whole numbers, and an amount with a fraction only as typed money,
    which is text and names its currency: one in another currency cannot be compared."""
    typed = condition.get("money")
    if typed is None:
        if type(condition["value"]) is not int:
            raise ValueError("a limit that is not a whole number")
        return Decimal(condition["value"])
    if condition["field"] != "total_amount" or "value" in condition or typed["currency"] != currency or not _TYPED.fullmatch(typed["amount"]):
        raise ValueError("a typed limit that cannot be compared")
    return Decimal(typed["amount"])


def show(value: Decimal, percent: bool = False) -> str:
    """Every digit that was compared, so that the number shown is the number that decides."""
    if percent:
        return f"{value.normalize():f}"
    places = -value.normalize().as_tuple().exponent
    return f"{value:,.{max(places, 2)}f}" if places > 0 else f"{value:,.0f}"


def _names(item: dict) -> dict:
    return {lang: item["labels"][lang] for lang in ("en", "ar")}


def _step(bp: dict, step: dict) -> dict:
    def role(ident):
        """The role's name, and its id only when another role has the same name: then the name does not say who decides."""
        found = next(r for r in bp["roles"] if r["id"] == ident)
        shared = any(r["id"] != ident and set(_names(r).items()) & set(_names(found).items()) for r in bp["roles"])
        return {**_names(found), **({"id": ident} if shared else {})}
    after = step.get("escalateToRole")
    passes = after and after != step["approverRole"] and step.get("timeoutHours")
    return {"role": role(step["approverRole"]), "hours": step["timeoutHours"] if passes else None,
            "then": role(after) if passes else None}


def _conditions(rule: dict, currency) -> list:
    """Every condition as (field, test, limit), read before any is used: an unknown one stops the answer."""
    found = [(c["field"], c["op"], _limit(c, currency)) for c in rule.get("conditions", [])]
    if any(field not in _FIELDS or op not in _HOLDS for field, op, _ in found) or not rule["steps"]:
        raise ValueError("a rule that cannot be read")
    return found


def try_order(bp: dict, asked: Asked) -> dict:
    """The approval steps the plan asks for, in order, its limit, and the rules that decide. A limit is given only when every
    rule is "above one number": then the smallest is the whole truth. A sales order has no discount.
    For a discount the amount is not known: rules on the amount alone are left out, and one that needs both is an error.
    No rules at all means that the plan has none on this."""
    entity, field, key = ASKS[asked.kind]
    currency = bp["company"]["locale"].get("currency")
    known = {field: asked.value}
    if asked.kind == "sales_order":
        known["discount_percent"] = Decimal(0)
    steps, limits, about, applied, one_number = [], [], [], [], True
    for rule in bp["approvals"]:
        if (rule["appliesTo"]["entity"], rule["appliesTo"]["action"]) != (entity, "submit"):
            continue
        conditions = _conditions(rule, currency)
        fields = {f for f, _, _ in conditions}
        if field in fields or not fields:
            about.append(_names(rule))
            limits += [limit for f, _, limit in conditions if f == field]
            one_number = one_number and [(f, op) for f, op, _ in conditions] == [(field, "gt")]
        elif not fields <= set(known):
            continue
        if not all(_HOLDS[op](known[f], limit) for f, op, limit in conditions if f in known):
            continue
        if not fields <= set(known):
            raise ValueError("a rule that needs more than was asked")
        applied.append(_names(rule))
        one_number = one_number and field in fields
        steps += [_step(bp, s) for s in sorted(rule["steps"], key=lambda s: s["order"])]
    percent = key == "percent"
    return {"kind": asked.kind, "amount": show(asked.value, percent), "currency": currency,
            "steps": steps, "limit": show(min(limits), percent) if limits and one_number else None, "rules": applied or about}
