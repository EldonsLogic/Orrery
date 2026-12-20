"""Per-transition rules for a workflow call (OPR-021): narrow a transition tool to the one move the call names.

A `<entity>.transition` tool carries every chat-allowed move of one workflow; its tool-level risk, roles and approval
are the union (contract section 1.1, `approval.per_transition`). The call service gates a move on its own entry, so
this module returns a copy of the tool holding only that entry, with the entry's risk class and approval and the tool's
roles narrowed to the entry's `allowed_roles`. Everything after it (authorizer, approval gate, engine, replay) sees only
the narrowed copy. All checks fail closed; nothing here can widen what the tool allows.

Refused in this slice (the call service has no record reader and no approval store):
- a move with any guard: guards are evaluated by code on the record, and this service has no record reader yet;
- approve and reject moves and Blueprint approval steps: they decide an approval, which needs the approval store. A move
  counts as one when its `kind` or its Blueprint `declared_kind` is approve or reject, or when its id holds a deciding
  word (approve, approval, authorise, accept, confirm, release, sign off, reject, decline, deny, with their -s and -ing
  forms), because on a plain entity a cancel outranks an approve or reject and wins the kind. A move out of a state that
  an approve, reject or approval-step move of the same tool also leaves is refused whatever its name, because it decides
  that approval too (#882 item 33; it sees only the moves of one tool). Limit: a past-tense word (`approved`, `rejected`)
  names the state the move leaves, not a decision, so `reopen_rejected` is judged by its kind;
- a move of kind `cancel`: it cancels a document after its draft state (an approved sales order, an ordered purchase
  order), so it needs a person's approval (#882 M3, founder decision 2026-12-20). Draft discards (`cancel_draft`) still
  run; reversals are rated at least R3 by the generator, so the risk gate refuses them;
- a move that ends a document under another word (any form of cancel, revoke, abort, terminate, lose or lost, in its id
  or its `to` state) out of any state but the initial one: a model-drafted Blueprint may name a cancel that way, and the generator would class it
  an advance (#882 fix 2). From the initial state it is a draft discard and runs, as `cancel_draft` does;
- a cancel verb tool (`<entity>.cancel`, or permission action cancel), made for an entity with no workflow: the same
  rule as a cancel move (#882 fix 2, partner and Eldon 2026-12-20).

Order (contract section 4: the role check comes before approval): lookup and role narrowing first; a move refused for
its guard, kind or approval still comes back narrowed with the refusal, so the call service asks the authorizer before it
discloses that refusal.
"""
from __future__ import annotations

import copy

from .classify import tokens

_RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "R4": 4}
# approve and reject decide an approval; a cancel (leaving a state after the draft, such as approved or ordered) needs
# approval (#882 M3, Eldon 2026-12-20): all three are refused here until the approval store exists
_MOVES = ("advance", "reversal", "cancel_draft")
# base, -s and -ing forms (#882 item 26); `sign off` is matched as its two tokens in `deciding_words`
_DECIDING = {"approve", "approves", "approving", "approval", "approvals", "authorise", "authorises", "authorising",
             "authorize", "authorizes", "authorizing", "accept", "accepts", "accepting", "confirm", "confirms",
             "confirming", "release", "releases", "releasing", "signoff", "reject", "rejects", "rejecting", "decline",
             "declines", "declining", "deny", "denies", "denying"}
_SIGN_OFF = {("sign", "off"), ("signs", "off"), ("signing", "off")}
# words that end a document: every form of cancel (the generator knows only cancel, cancelled and canceled) and the
# other ending words (#882 fix 2, item 27); exact tokens, so `terminal`, `close` and `closeout` stay normal completions
_ENDING = {"cancel", "cancels", "cancelled", "canceled", "cancelling", "canceling", "cancellation", "cancellations",
           "cancelation", "cancelations", "revoke", "revokes", "revoked", "revoking", "revocation", "revocations",
           "abort", "aborts", "aborted", "aborting", "terminate", "terminates", "terminated", "terminating",
           "termination", "terminations", "lost", "lose", "loses", "losing"}


def _strs(v) -> list | None:
    return v if isinstance(v, list) and all(isinstance(x, str) for x in v) else None


def _rank(v) -> int | None:
    return _RANK.get(v) if isinstance(v, str) else None


def deciding_words(tid: str) -> bool:
    """True when a move id holds a word that decides an approval (verb forms; past tense names a state)."""
    toks = tokens(tid)
    return bool(set(toks) & _DECIDING) or any(pair in _SIGN_OFF for pair in zip(toks, toks[1:]))


def ends_document(tid: str, to) -> bool:
    """True when a move id or its `to` state holds an ending word; a `to` that is not text counts as one (fail closed)."""
    return not isinstance(to, str) or bool((set(tokens(tid)) | set(tokens(to))) & _ENDING)


def decides_from(entries: list, frm: str) -> bool:
    """True when a move of the tool out of state `frm` is an approve or reject (by kind or declared kind) or a Blueprint
    approval step (anything but `False`): every move out of that state then decides the approval (#882 item 33). Such
    a move whose `from` is not text counts as leaving every state (fail closed)."""
    return any((x.get("from") == frm or not isinstance(x.get("from"), str))
               and (x.get("kind") in ("approve", "reject") or x.get("declared_kind") in ("approve", "reject")
                    or x.get("approval_step") is not False or deciding_words(str(x.get("id")))) for x in entries)


def cancel_verb(tool: dict) -> bool:
    """True for a cancel verb tool: its name ends in `.cancel` or its permission action is cancel (either is enough)."""
    name = tool.get("name")
    req = tool.get("requires")
    perm = req.get("permission") if isinstance(req, dict) else None
    action = perm.get("action") if isinstance(perm, dict) else None
    return ((isinstance(name, str) and name.strip().lower().endswith(".cancel"))
            or (isinstance(action, str) and action.strip().lower() == "cancel"))


def narrow_transition(tool: dict, arguments: dict) -> tuple[dict | None, str | None]:
    """(narrowed tool, None) when the move may go on to the gate; (narrowed tool, "approval_required") when the move is
    refused for its guard, kind or approval (the authorizer still decides first); (None, error code) when the move
    cannot be found or narrowed. A tool without `transitions` comes back unchanged, refused when its approval says per-transition
    or it is a cancel verb."""
    appr = tool.get("approval")
    if "transitions" not in tool:
        if isinstance(appr, dict) and "per_transition" in appr and appr["per_transition"] is not False:
            return None, "approval_required"  # says per-transition but carries no moves: never judged at tool level
        return tool, ("approval_required" if cancel_verb(tool) else None)
    tid = arguments.get("transition_id")
    if not isinstance(tid, str):
        return None, "invalid_arguments"
    entries = tool.get("transitions")
    if not isinstance(appr, dict) or appr.get("per_transition") is not True or not isinstance(entries, list):
        return None, "approval_required"  # not a per-transition tool: the whole tool stays gated
    if not all(isinstance(e, dict) for e in entries):
        return None, "approval_required"
    hits = [e for e in entries if e.get("id") == tid]
    if len(hits) != 1:
        return None, "approval_required"
    e = hits[0]
    risk, tool_risk = _rank(e.get("risk_class")), _rank(tool.get("risk_class"))
    if risk is None or tool_risk is None or risk > tool_risk:
        return None, "approval_required"  # an entry never rates above its tool; an unknown risk refuses
    eappr = e.get("approval")
    frm = e.get("from")
    if not isinstance(eappr, dict) or not isinstance(frm, str) or not frm:
        return None, "approval_required"  # the engine port checks `from` (README, port duties): it must be there
    req = tool.get("requires")
    tool_roles, move_roles = _strs((req or {}).get("roles") if isinstance(req, dict) else None), _strs(e.get("allowed_roles"))
    if tool_roles is None or move_roles is None:
        return None, "permission_denied"
    roles = sorted(set(tool_roles) & set(move_roles))
    if not roles:
        return None, "permission_denied"
    sbr = req.get("scopes_by_role")
    if "scopes_by_role" in req and not isinstance(sbr, dict):
        return None, "permission_denied"  # a scope map that cannot be filtered is never passed on whole
    out = copy.deepcopy(tool)
    out["transitions"] = [copy.deepcopy(e)]
    out["risk_class"] = e["risk_class"]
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
    if isinstance(sbr, dict):
        out["requires"]["scopes_by_role"] = {r: s for r, s in sbr.items() if r in roles}
    if (e.get("guards") != [] or e.get("kind") not in _MOVES or e.get("approval_step") is not False
            or e.get("declared_kind") in ("approve", "reject") or deciding_words(tid) or decides_from(entries, frm)
            or (e.get("from_state_kind") != "initial" and ends_document(tid, e.get("to")))):
        return out, "approval_required"
    return out, None
