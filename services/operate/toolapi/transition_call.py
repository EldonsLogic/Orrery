"""Per-transition rules for a workflow call (OPR-021): narrow a transition tool to the one move the call names.

A `<entity>.transition` tool carries every chat-allowed move of one workflow; its tool-level risk, roles and approval
are the union (contract section 1.1, `approval.per_transition`). The call service gates a move on its own entry, so
this module returns a copy of the tool holding only that entry, with the entry's risk class and approval and the tool's
roles narrowed to the entry's `allowed_roles`. Everything after it (authorizer, approval gate, engine, replay) sees only
the narrowed copy. All checks fail closed; nothing here can widen what the tool allows.

Refused in this slice (the call service has no record reader and no approval store):
- a move with any guard: guards are evaluated by code on the record, and this service has no record reader yet;
- approve and reject moves and Blueprint approval steps: they decide an approval, which needs the approval store.
"""
from __future__ import annotations

import copy

_RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "R4": 4}
_MOVES = ("advance", "cancel", "reversal", "cancel_draft")  # approve and reject decide an approval: refused here


def _strs(v) -> list | None:
    return v if isinstance(v, list) and all(isinstance(x, str) for x in v) else None


def narrow_transition(tool: dict, arguments: dict) -> tuple[dict | None, str | None]:
    """(narrowed tool, None), or (None, error code). A tool without `transitions` comes back unchanged."""
    if "transitions" not in tool:
        return tool, None
    tid = arguments.get("transition_id")
    if not isinstance(tid, str):
        return None, "invalid_arguments"
    appr = tool.get("approval")
    entries = tool.get("transitions")
    if not isinstance(appr, dict) or appr.get("per_transition") is not True or not isinstance(entries, list):
        return None, "approval_required"  # not a per-transition tool: the whole tool stays gated
    hits = [e for e in entries if isinstance(e, dict) and e.get("id") == tid]
    if len(hits) != 1 or not all(isinstance(e, dict) for e in entries):
        return None, "approval_required"
    e = hits[0]
    risk = e.get("risk_class")
    if risk not in _RANK or _RANK[risk] > _RANK.get(tool.get("risk_class"), -1):
        return None, "approval_required"  # an entry never rates above its tool; an unknown tool risk refuses
    if e.get("guards") != [] or e.get("kind") not in _MOVES or e.get("approval_step") is not False:
        return None, "approval_required"
    eappr = e.get("approval")
    if not isinstance(eappr, dict):
        return None, "approval_required"
    req = tool.get("requires")
    tool_roles, move_roles = _strs((req or {}).get("roles") if isinstance(req, dict) else None), _strs(e.get("allowed_roles"))
    if tool_roles is None or move_roles is None:
        return None, "permission_denied"
    roles = sorted(set(tool_roles) & set(move_roles))
    if not roles:
        return None, "permission_denied"
    out = copy.deepcopy(tool)
    out["transitions"] = [copy.deepcopy(e)]
    out["risk_class"] = risk
    out["agent_creatable"] = tool.get("agent_creatable") is True and e.get("agent_creatable") is True
    narrowed = copy.deepcopy(eappr)
    # stricter of the two (Q-918): the tool-level flag is always true on transition tools today, so agent moves stay gated
    narrowed["agent_required"] = not (appr.get("agent_required") is False and eappr.get("agent_required") is False)
    narrowed["per_transition"] = True
    out["approval"] = narrowed
    out["requires"]["roles"] = roles
    tid_schema = ((out.get("input_schema") or {}).get("properties") or {}).get("transition_id")
    if isinstance(tid_schema, dict) and "enum" in tid_schema:
        tid_schema["enum"] = [tid]  # the engine and authorizer see only this move
    sbr = out["requires"].get("scopes_by_role")
    if isinstance(sbr, dict):
        out["requires"]["scopes_by_role"] = {r: s for r, s in sbr.items() if r in roles}
    return out, None
