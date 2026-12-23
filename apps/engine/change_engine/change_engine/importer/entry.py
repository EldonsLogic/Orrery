"""Engine entry boundary (Q-303): the importer receives plain `json.loads` output only.

A future engine endpoint must pass the raw request body here, never a framework's
parsed form or attribute dict. Production wiring stays refused until the bench
evidence is recorded (Q-303, Q-554).
"""
from __future__ import annotations

import json

from .errors import ImportFailure
from .validation import MAX_BYTES

# Escaped JSON text can be longer than the decoded strings the importer bounds.
MAX_BODY_BYTES = 4 * MAX_BYTES
STAGES = frozenset({"validate", "preview", "confirm", "apply"})


def _unique_pairs(pairs):
    """Plain json.loads keeps the last of two equal keys; refuse instead."""
    out = {}
    for key, value in pairs:
        if key in out:
            raise ImportFailure("IMP-SCHEMA")
        out[key] = value
    return out


def _no_constant(_name):
    raise ImportFailure("IMP-NUMBER")


def load_batch(body) -> dict:
    """Parse a raw UTF-8 request body into exact built-in JSON types."""
    if type(body) is bytes:
        if len(body) > MAX_BODY_BYTES:
            raise ImportFailure("IMP-LIMIT")
        try:
            body = body.decode("utf-8")
        except UnicodeDecodeError:
            raise ImportFailure("IMP-SCHEMA") from None
    elif type(body) is str:
        if len(body.encode("utf-8", "surrogatepass")) > MAX_BODY_BYTES:
            raise ImportFailure("IMP-LIMIT")
    else:
        raise ImportFailure("IMP-SCHEMA")  # already parsed, e.g. a framework dict
    try:
        source = json.loads(body, object_pairs_hook=_unique_pairs, parse_constant=_no_constant)
    except ImportFailure:
        raise
    except RecursionError:
        raise ImportFailure("IMP-LIMIT") from None
    except ValueError:
        raise ImportFailure("IMP-SCHEMA") from None
    if type(source) is not dict:
        raise ImportFailure("IMP-SCHEMA")
    return source


def call(importer, stage: str, body, **kwargs):
    """Run one importer stage on a raw body. validate/preview return a refusal payload; others raise."""
    if stage not in STAGES:
        raise ValueError("unknown importer stage")
    try:
        source = load_batch(body)
    except ImportFailure as exc:
        if stage in {"validate", "preview"}:
            return {"ok": False, "errors": [exc.to_dict()], "errors_truncated": True}
        raise
    return getattr(importer, stage)(source, **kwargs)
