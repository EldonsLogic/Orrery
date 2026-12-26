"""The `tool_sets` port's answer: what the machine accepts and seals (OPR-021; ADR-0116 items 6 to 8, Proposed).

A release names one checked plan revision by digest: `{revision, blueprintHash, artifactHash, inputsHash, setDigest}`
(`inputsHash`: the registry and the manifests the tools were made with). The machine seals it in `apply_started`, before anything is applied. So the record that says which tool set is live lies in a log that
whoever can write the store of tool sets cannot write (ADR-0116 item 5)."""
from __future__ import annotations

import copy
import hashlib
import re

from .canon import canonical, ident
from .errors import BuildStateError

REFUSALS = {"assistant_tools": "BS-019", "assistant_instructions": "BS-020", "tools": "BS-021", "stored": "BS-022"}
_HASHES = ("blueprintHash", "artifactHash", "inputsHash", "setDigest")
_HASH = re.compile(r"sha256:[0-9a-f]{64}")
_ANSWER = {"tenantId", "blueprintId", "kind", "refusal", "items", "release"}
_MAX_ITEMS = 32  # a Blueprint holds at most 32 assistants


def check_release(v, revision) -> dict:
    if type(v) is not dict or set(v) != {"revision", *_HASHES} or type(v["revision"]) is not int or v["revision"] != revision \
            or not all(type(v[k]) is str and _HASH.fullmatch(v[k]) for k in _HASHES):
        raise BuildStateError("BS-021", "release")
    return dict(v)


def plan_hash(content) -> str:
    """The hash that the compiler and the publisher give a plan (`bpdiff.model.blueprint_hash`)."""
    return "sha256:" + hashlib.sha256(canonical(content).encode("utf-8")).hexdigest()


def _names(items) -> tuple:
    """Ids only; one that is no id gives none, and the message then speaks of "some assistants"."""
    try:
        return tuple(ident(i) for i in items) if type(items) is list and len(items) <= _MAX_ITEMS else ()
    except BuildStateError:
        return ()


def ask(port, t, bp, kind, content, revision, sealed=None) -> dict:
    """Publish the plan's tool set or, with the `sealed` release of an apply that is sent again, check the stored one.
    No port, an error, an answer that cannot be read or is about another plan, and a refusal all raise: nothing is applied."""
    if port is None:
        raise BuildStateError("BS-021", "not_wired")
    try:
        plan = copy.deepcopy(content)
        out = port.publish(t, kind, plan) if sealed is None else port.verify(t, kind, plan, dict(sealed))
    except Exception:
        raise BuildStateError("BS-021", "port") from None
    if type(out) is not dict or set(out) != _ANSWER or (out["tenantId"], out["blueprintId"], out["kind"]) != (t, bp, kind):
        raise BuildStateError("BS-021", "answer")
    why = out["refusal"]
    if why is not None:
        code = REFUSALS.get(why, "BS-021") if type(why) is str else "BS-021"
        raise BuildStateError(code, "refused", _names(out["items"]))
    release = check_release(out["release"], revision)
    if sealed is not None and release != sealed:
        raise BuildStateError("BS-022", "release")
    if release["blueprintHash"] != plan_hash(content):
        raise BuildStateError("BS-021", "other_plan")
    return release
