"""Small helpers shared by the generator modules (moved out of generate.py, Q-140 split)."""
from __future__ import annotations

import re

from . import policy as P
from .schema import object_schema

_ID = re.compile(r"^[a-z][a-z0-9_]{1,63}\Z")  # \Z: `$` would accept a trailing newline
MAX_NAME = 64  # tool name length cap (ADR-0128)
_RANK = {r: i for i, r in enumerate(P.RISK_ORDER)}


def filter_schema(fields: list[str]) -> dict:
    return {"type": "array", "maxItems": 10, "items": object_schema({
        "field": {"type": "string", "enum": fields},
        "op": {"type": "string", "enum": ["eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "is_set", "is_not_set"]},
        "value": {"type": ["string", "number", "boolean", "null"]}}, ["field", "op"])}


def _loc(labels) -> dict:
    return {k: v for k, v in sorted(labels.items()) if isinstance(v, str)} if isinstance(labels, dict) else {}


SPLIT_PREFIX = "transition_"


def split_name(eid: str, tid: str) -> str:
    """The tool of one R4 transition (Q-104, ADR-0128): `<entity>.transition_<transition id>`."""
    return f"{eid}.{SPLIT_PREFIX}{tid}"


def is_transition_tool(name) -> bool:
    """`<entity>.transition` or a split `<entity>.transition_<id>`: both carry `transitions[]`."""
    verb = str(name).partition(".")[2]
    return verb == "transition" or verb.startswith(SPLIT_PREFIX)
