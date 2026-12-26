"""Gate: only a sealed, human-approved component request reaches the model. Fails closed; the model is never asked first.

The record comes from `ComponentRequests.get()`, which already re-checks the seal and the draft digest. This gate does
not trust that alone: it re-reads status, the human decision and the structural scope of the stored draft."""
from __future__ import annotations

import re
from typing import Any

from component_request import codes as C
from component_request import policy
from component_request.draft import MODEL_MANIFEST_KEYS, PERMISSION_ACTIONS
from component_request.pipeline import APPROVERS
from component_request.text import clean, personal_data, scope_hits

from . import codes
from .brief import facts
from .parse import _SAFE_PATH

_IDENT = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
# The stored manifest is the model-authored keys plus the pipeline's fixed ones (component_request.draft.validate_draft).
_MANIFEST_KEYS = frozenset(MODEL_MANIFEST_KEYS | {"owner", "licence", "origin", "certification"})
_CERTIFICATION = {"level": "draft", "touchesLedgerOrTax": False}


class GateRefused(Exception):
    def __init__(self, code: str, reason: str):
        super().__init__(f"{code}: {reason}")
        self.code, self.reason = code, reason


def _strings(node: Any, depth: int = 0):
    if depth > 10:
        raise GateRefused(codes.NOT_APPROVED, "draft nested too deep")
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield str(k)
            yield from _strings(v, depth + 1)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v, depth + 1)


def check_identifiers(draft: dict) -> None:
    """Every string that `brief.facts` will send to the model must be a plain identifier (test paths: a safe relative
    path). Free text, spaces, quotes or control characters refuse with FGN-014 before any model call."""
    try:
        f = facts(draft)
    except (KeyError, TypeError):
        raise GateRefused(codes.NOT_APPROVED, "draft shape") from None

    def walk(node: Any, key: str = "", depth: int = 0) -> None:
        if depth > 6:
            raise GateRefused(codes.BAD_IDENTIFIER, "identifier block nested too deep")
        if isinstance(node, str):
            ok = (_SAFE_PATH.fullmatch(node) and node.startswith("tests/")) if key == "path" else _IDENT.fullmatch(node)
            if not ok or personal_data(node):
                raise GateRefused(codes.BAD_IDENTIFIER, "an identifier in the approved draft is not plain")
        elif isinstance(node, dict):
            for k, v in node.items():
                walk(k, "", depth + 1)
                walk(v, k, depth + 1)
        elif isinstance(node, list):
            for v in node:
                walk(v, key, depth + 1)
        elif not isinstance(node, (bool, type(None))):     # numbers are not identifiers (a digit run can be personal data)
            raise GateRefused(codes.BAD_IDENTIFIER, "an identifier in the approved draft has an unexpected type")
    walk(f)


def check_approved(rec: Any) -> dict:
    """Return the approved draft (a copy of the parts the brief needs) or raise GateRefused."""
    def no(reason, code=codes.NOT_APPROVED):
        raise GateRefused(code, reason)
    if not isinstance(rec, dict) or rec.get("status") != C.APPROVED:
        no("request is not approved")
    dec, d = rec.get("decision"), rec.get("draft")
    if not isinstance(dec, dict) or dec.get("outcome") != "approved" or not isinstance(dec.get("by"), str) or not dec["by"]:
        no("no recorded human decision")
    given = [a.get("by") for a in rec.get("approvals") or []]
    if len(given) != APPROVERS or not all(isinstance(b, str) and b for b in given) or given[-1] != dec["by"] \
            or len({b.lower() for b in given}) != APPROVERS:
        no("two different people must approve (Q-420)")
    if not isinstance(d, dict) or dec.get("draft_digest") != rec.get("draft_digest"):
        no("approval does not cover the stored draft")
    if not isinstance(rec.get("id"), str):
        no("request has no id")
    m, s = d.get("manifest"), d.get("spec")
    if not isinstance(m, dict) or not isinstance(s, dict):
        no("draft shape")
    if not set(m) <= _MANIFEST_KEYS:
        no("the stored manifest has keys outside the drafted and fixed sets")
    if m.get("kind") != "configurable" or (m.get("certification") or {}).get("level") != "draft":
        no("only a configurable draft-level component can be built")
    if m.get("certification") != _CERTIFICATION:
        no("certification must be draft level and never touch ledger or tax", codes.FORBIDDEN_SCOPE)
    if (m.get("dataHandling") or {}).get("sendsDataToModels") is True:
        no("component sends tenant data to models")
    # model-authored parts only: the pipeline's own fixed fields (certification.touchesLedgerOrTax ...) are not scanned
    strings = list(_strings({"manifest": {k: v for k, v in m.items() if k in MODEL_MANIFEST_KEYS}, "spec": s,
                             "generalisation": d.get("generalisation")}))
    if scope_hits(*strings):
        no("draft reaches ledger, tax, e-invoicing, payroll or audit scope", codes.FORBIDDEN_SCOPE)
    for p in m.get("provides", []):
        for a in p.get("artifacts", []):
            if a.get("type") not in policy.ALLOWED_ARTIFACTS:
                no("artifact kind is not buildable by the factory", codes.FORBIDDEN_SCOPE)
            if policy.classify(a["type"], str(a.get("ref")).split("/")[-1])[0] == "refuse":
                no("artifact scope is refused by policy", codes.FORBIDDEN_SCOPE)
    for p in s.get("permissions", []):
        if p.get("action") not in PERMISSION_ACTIONS or policy.platform_role(str(p.get("role"))):
            no("permission outside the AI-draft allow-list", codes.FORBIDDEN_SCOPE)
    cls = (rec.get("classification") or {}).get("draft") or {}
    if not cls.get("proven"):
        if cls.get("has_money_field") or (rec.get("classification") or {}).get("draft_attested_digest") != rec.get("draft_digest"):
            no("draft is not provably plain and has no human attestation", codes.NOT_PLAIN)
    if any(clean(x) != x for x in strings):
        no("control or bidi characters in the stored draft")
    check_identifiers(d)
    return d
