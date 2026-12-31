"""Engine entry boundary (Q-303): the importer receives plain `json.loads` output only.

A future engine endpoint must pass the raw request body here, never a framework's
parsed form or attribute dict. Production wiring stays refused until the bench
evidence is recorded (Q-303, Q-554); no web route calls this module yet.

Switch-on point 10: the business (tenant), the company and the person come from the
trusted session only. A body or argument that names any of them is refused, even when
it names the session's own value (IMP-SESSION), so no caller can choose them.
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
PREVIEWS = frozenset({"validate", "preview", "preview_part", "preview_parts"})
# Point 10: what only the session may say. The body never carries them; the entry fills them in.
SESSION_FIELDS = ("tenant_id", "company", "confirmed_by", "user_id")
# The only arguments a caller may give each stage; the person who confirms is the session's user, never an argument.
STAGE_ARGUMENTS = {"confirm": frozenset({"owner_confirmed_distinct", "plan_hash"}),
                   "apply": frozenset({"plan_hash"}),
                   "confirm_part": frozenset({"owner_confirmed_distinct", "part_hash"}),
                   "apply_parts": frozenset({"plan_hash"})}
CONFIRMS = frozenset(STAGE_ARGUMENTS)  # these stages record who confirmed: the signed-in user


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


def _require_signed_in_human(importer) -> dict:
    """ADR-0046 order: ask the backend's own identity before the body is read (IMP-AUTH otherwise).

    Returns the session's tenant, its one company and its user. A session with no company or with several gives
    nothing to fill in, so it is refused too (fail closed); choosing among several companies is the session's job.
    The stage still runs the importer's full tenant, company and capability checks afterwards.
    """
    try:
        identity = importer.backend.identity()
        companies = identity.get("companies") if isinstance(identity, dict) else None
        ok = (isinstance(identity, dict) and identity.get("human") is True
              and isinstance(identity.get("user_id"), str) and bool(identity["user_id"])
              and isinstance(identity.get("tenant_id"), str) and bool(identity["tenant_id"])
              and isinstance(companies, (list, tuple)) and len(companies) == 1
              and isinstance(companies[0], str) and bool(companies[0])
              and isinstance(identity.get("capabilities"), (list, tuple, set, frozenset))
              and "opening_import" in identity["capabilities"])
    except Exception:
        ok = False
    if not ok:
        raise ImportFailure("IMP-AUTH")
    return {"tenant_id": identity["tenant_id"], "company": companies[0], "user_id": identity["user_id"]}


def _from_session(stage, source, kwargs, session):
    """Point 10: refuse any session field the caller sent, then fill tenant and company from the session."""
    for field in SESSION_FIELDS:
        if field in source:
            raise ImportFailure("IMP-SESSION", where={"field": field})
    for field in sorted(kwargs):
        if field in SESSION_FIELDS:
            raise ImportFailure("IMP-SESSION", where={"field": field})
        if field not in STAGE_ARGUMENTS.get(stage, ()):  # a name the caller sent is never echoed (validation.py)
            raise ImportFailure("IMP-SCHEMA")
    filled = {"tenant_id": session["tenant_id"], "company": session["company"], **source}
    arguments = dict(kwargs, confirmed_by=session["user_id"]) if stage in CONFIRMS else dict(kwargs)
    return filled, arguments


def call(importer, stage: str, body, **kwargs):
    """Run one importer stage on a raw body. validate/preview return a refusal payload; others raise."""
    if stage not in STAGES:
        raise ValueError("unknown importer stage")
    try:
        session = _require_signed_in_human(importer)
        source, arguments = _from_session(stage, load_batch(body), kwargs, session)
    except ImportFailure as exc:
        if stage in PREVIEWS:
            return {"ok": False, "errors": [exc.to_dict()], "errors_truncated": True}
        raise
    return getattr(importer, stage)(source, **arguments)
