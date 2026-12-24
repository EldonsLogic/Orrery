"""Engine entry boundary (Q-303): the importer receives plain `json.loads` output only.

A future engine endpoint must pass the raw request body here, never a framework's
parsed form or attribute dict. Production wiring stays refused until the bench
evidence is recorded (Q-303, Q-554).
"""
from __future__ import annotations

import json
import math

from .errors import ImportFailure
from .validation import MAX_BYTES

# Escaped JSON text can be longer than the decoded strings the importer bounds.
MAX_BODY_BYTES = 4 * MAX_BYTES
STAGES = frozenset({"validate", "preview", "confirm", "apply", "stage", "preview_part", "confirm_part",
                    "preview_parts", "apply_parts", "withdraw_parts"})
# A JSON number lexeme longer than this is refused before it is converted (no quadratic parse).
MAX_NUMBER_CHARS = 60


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


def _int(lexeme):
    if len(lexeme) > MAX_NUMBER_CHARS:
        raise ImportFailure("IMP-NUMBER")
    return int(lexeme)


def _float(lexeme):
    """Keep JSON floats as floats (the importer refuses them later); refuse huge or non-finite ones now."""
    if len(lexeme) > MAX_NUMBER_CHARS:
        raise ImportFailure("IMP-NUMBER")
    value = float(lexeme)
    if not math.isfinite(value):
        raise ImportFailure("IMP-NUMBER")  # e.g. 1e400 overflows to inf
    return value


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
        source = json.loads(body, object_pairs_hook=_unique_pairs, parse_constant=_no_constant,
                            parse_int=_int, parse_float=_float)
    except ImportFailure:
        raise
    except RecursionError:
        raise ImportFailure("IMP-LIMIT") from None
    except ValueError:
        raise ImportFailure("IMP-SCHEMA") from None
    if type(source) is not dict:
        raise ImportFailure("IMP-SCHEMA")
    try:
        # A lone surrogate (e.g. a JSON "\ud800" escape) cannot be encoded as UTF-8.
        json.dumps(source, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        raise ImportFailure("IMP-SCHEMA") from None
    return source


def _require_signed_in_human(importer) -> None:
    """ADR-0046 order: ask the backend's own identity before the body is read (IMP-AUTH otherwise).

    The stage still runs the importer's full tenant, company and capability checks afterwards.
    """
    try:
        identity = importer.backend.identity()
        ok = (isinstance(identity, dict) and identity.get("human") is True
              and isinstance(identity.get("user_id"), str) and bool(identity["user_id"])
              and isinstance(identity.get("capabilities"), (list, tuple, set, frozenset))
              and "opening_import" in identity["capabilities"])
    except Exception:
        ok = False
    if not ok:
        raise ImportFailure("IMP-AUTH")


def call(importer, stage: str, body, **kwargs):
    """Run one importer stage on a raw body. validate/preview return a refusal payload; others raise."""
    if stage not in STAGES:
        raise ValueError("unknown importer stage")
    try:
        _require_signed_in_human(importer)
        source = load_batch(body)
    except ImportFailure as exc:
        if stage in {"validate", "preview", "preview_part", "preview_parts"}:
            return {"ok": False, "errors": [exc.to_dict()], "errors_truncated": True}
        raise
    return getattr(importer, stage)(source, **kwargs)
