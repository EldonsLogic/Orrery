"""What an approved draft must look like before its tests and translations are drafted, and what the model is told.

Who asks, the seal and the two approvals are checked by `factory/approval.py`, and the request's own text by
`drafting.check_request`, before this runs. This gate reads the stored draft itself again: closed shape, plain scope,
allow-listed access, identifiers only. Fails closed; the model is never asked first."""
from __future__ import annotations

import json
import re
from typing import Any

from component_request import policy
from component_request.draft import MODEL_MANIFEST_KEYS, PERMISSION_ACTIONS, classify_draft
from component_request.text import clean, personal_data

from ..approval import Refused, each
from ..vet import _deny, _no_engine, _strings
from . import codes

SAFE_PATH = re.compile(r"(?:[a-z0-9_]+/)*[a-z0-9_]+\.(?:py|json)")
_IDENT = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
# The stored manifest is the model-authored keys plus the pipeline's fixed ones (component_request.draft.validate_draft).
_MANIFEST_KEYS = frozenset(MODEL_MANIFEST_KEYS | {"owner", "licence", "origin", "certification"})
_CERTIFICATION = {"level": "draft", "touchesLedgerOrTax": False}


def facts(draft: dict) -> dict:
    """Identifiers only: capability ids, entity and field names, i18n keys, test ids and paths. No names or descriptions,
    so nothing a tenant or an earlier model wrote as prose reaches the model that writes the code. Roles and actions stay
    out too: access rules are written by people."""
    m, s = draft["manifest"], draft["spec"]
    return {
        "component_id": m["id"],
        "capabilities": [c["id"] for c in s["capabilities"]],
        "fields": [{k: f[k] for k in ("entity", "name", "type", "required", "options", "target") if k in f}
                   for f in s["fields"]],
        "i18n_keys": list(s["i18n_keys"]),
        "tests": [{"id": t["id"], "kind": t["kind"], "path": t["path"], "blocking": t["blocking"]} for t in m["tests"]],
    }


def check_identifiers(draft: dict) -> None:
    """Every string that `facts` sends to the model must be a plain identifier (test paths: a safe relative path). Free
    text, spaces, quotes or control characters refuse with FGN-014 before any model call."""
    def walk(node: Any, key: str = "") -> None:
        if isinstance(node, str):
            ok = (SAFE_PATH.fullmatch(node) and node.startswith("tests/")) if key == "path" else _IDENT.fullmatch(node)
            if not ok or personal_data(node):
                raise Refused(codes.BAD_IDENTIFIER, "not_a_plain_identifier")
        elif isinstance(node, dict):
            for k, v in node.items():
                walk(k)
                walk(v, k)
        elif isinstance(node, list):
            for v in node:
                walk(v, key)
        elif not isinstance(node, (bool, type(None))):     # numbers are not identifiers (a digit run can be personal data)
            raise Refused(codes.BAD_IDENTIFIER, "not_a_plain_identifier")
    walk(facts(draft))


def _values(node: Any):
    """The strings of `node` without its keys: the spec's own keys (`permissions`, `role`) are access words."""
    if isinstance(node, dict):
        for v in node.values():
            yield from _values(v)
    elif isinstance(node, list):
        for v in node:
            yield from _values(v)
    elif isinstance(node, str):
        yield node


def problems(rec: dict):
    """Every reason not to draft tests for the approved draft of `rec`, in order. `check_approved` stops at the first; a
    person who is asked to approve sees them all (`factory/foresee.py`)."""
    d = rec["draft"]
    try:
        m, s = d["manifest"], d["spec"]
        if not set(m) <= _MANIFEST_KEYS:
            yield Refused(codes.BAD_DRAFT, "manifest_keys")
        if m["kind"] != "configurable":
            yield Refused(codes.BAD_DRAFT, "not_configurable")
        if m["certification"] != _CERTIFICATION:
            yield Refused(codes.FORBIDDEN_SCOPE, "certification")
        if (m.get("dataHandling") or {}).get("sendsDataToModels"):
            yield Refused(codes.BAD_DRAFT, "sends_data_to_models")
        # model-authored parts only: the pipeline's own fixed fields (certification.touchesLedgerOrTax ...) are not scanned
        drafted = {k: v for k, v in m.items() if k in MODEL_MANIFEST_KEYS}
        strings = [*_strings(drafted), *_values([s, d["generalisation"]])]
        if any(clean(x) != x for x in strings):
            yield Refused(codes.BAD_DRAFT, "control_characters")
        # the manifest's `engineCompatibility` names the engine adapter by contract; everything else may not
        named = [*_strings({k: v for k, v in drafted.items() if k != "engineCompatibility"}), *_values([s, d["generalisation"]])]
        yield from each(lambda: _no_engine(*named), lambda: _deny(codes.FORBIDDEN_SCOPE, *strings))
        if any(a["type"] not in policy.ALLOWED_ARTIFACTS for p in m["provides"] for a in p["artifacts"]):
            yield Refused(codes.FORBIDDEN_SCOPE, "artifact_kind")
        if any(p["action"] not in PERMISSION_ACTIONS or policy.platform_role(str(p["role"])) for p in s["permissions"]):
            yield Refused(codes.FORBIDDEN_SCOPE, "permission")
        # Proven when it was drafted and proven by today's lists. A person's attestation of the draft is not enough here:
        # its manifest is kept. `draft` writes and checks fields of its own and refuses an attested need (FDR-004).
        if rec["classification"]["draft"]["proven"] is not True or not classify_draft(d)["proven"]:
            yield Refused(codes.NOT_PLAIN, "route_to_human")
        yield from each(lambda: check_identifiers(d))
    except (KeyError, TypeError, AttributeError):
        yield Refused(codes.BAD_DRAFT, "draft_shape")


def check_approved(rec: dict) -> dict:
    """The approved draft of a record that `approval.approved_record` returned, or Refused."""
    for problem in problems(rec):
        raise problem
    return rec["draft"]


def block(record: dict) -> dict:
    """The one untrusted block for the model, or Refused before the model is asked."""
    return {"content_id": "component_facts", "trust": "untrusted", "role": "tool", "turn": 0, "data_class": "C1",
            # `pd_none` (contract 0.3.0) is truthful only because check_identifiers holds every string in facts() to a
            # plain-identifier pattern first: no name, no free text, no personal data.
            "flags": ["pd_none"], "source": f"component_request:{record['id']}",
            "text": json.dumps(facts(check_approved(record)), sort_keys=True, ensure_ascii=False)}
