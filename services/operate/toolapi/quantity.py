"""Quantity precision on input (Q-557, matching Q-514 (b)): the stock ledger keeps running quantities to 2 decimals,
so the Tool API refuses a quantity with more than 2 significant decimals before anything else runs. ERP-041 covers
the importer and the adapter. Pure, fail closed: a quantity that is not a plain decimal string or integer is refused."""
from __future__ import annotations

import re

MAX_DECIMALS = 2
_PLAIN = re.compile(r"-?[0-9]{1,18}(\.[0-9]{1,18})?")
EXTRA_NAMES = frozenset({"reorder_level"})  # stock thresholds compared with 2-decimal ledger quantities (not a generator change)
_TOKENS = re.compile(r"[^a-z0-9]+")


def is_quantity_name(name: str, schema) -> bool:
    if isinstance(schema, dict) and schema.get("x-quantity") is True:
        return True
    if str(name) in EXTRA_NAMES:
        return True
    return bool({"qty", "quantity", "quantities"} & set(_TOKENS.split(re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(name)).lower())))


def _ok(value) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if not isinstance(value, str) or not _PLAIN.fullmatch(value):
        return False  # floats, exponents, junk: refused
    frac = value.partition(".")[2].rstrip("0")  # 5.250 is two decimals
    return len(frac) <= MAX_DECIMALS


def quantity_violations(tool: dict, arguments) -> list[str]:
    """JSON pointers of quantity inputs with more than 2 decimals or an unusable form (top level and child rows)."""
    out: list[str] = []

    def walk(value, schema, ptr):
        sch = schema if isinstance(schema, dict) else {}
        if isinstance(value, dict):
            props = sch.get("properties") if isinstance(sch.get("properties"), dict) else {}
            for k, v in value.items():
                sub = props.get(k) if isinstance(props.get(k), dict) else {}
                if is_quantity_name(k, sub):  # an object under a quantity key is refused as a whole (fail closed)
                    for i, x in ([(None, v)] if not isinstance(v, list) else enumerate(v)):
                        if not _ok(x):
                            out.append(f"{ptr}/{k}" + ("" if i is None else f"/{i}"))
                else:
                    walk(v, sub, f"{ptr}/{k}")
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, sch.get("items"), f"{ptr}/{i}")

    walk(arguments, tool.get("input_schema"), "")
    return out
