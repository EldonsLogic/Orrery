"""Per-transition rules for a workflow call (OPR-021): narrow a transition tool to the one move the call names.

A `<entity>.transition` tool carries every chat-allowed move of one workflow; its tool-level risk, roles and approval
are the union (contract section 1.1, `approval.per_transition`). The call service gates a move on its own entry, so
this module returns a copy of the tool holding only that entry, with the entry's risk class and approval and the tool's
roles narrowed to the entry's `allowed_roles`. Everything after it (authorizer, approval gate, engine, replay) sees only
the narrowed copy. All checks fail closed; nothing here can widen what the tool allows.

Refused in this slice (the call service has no record reader and no approval store):
- a move with any guard: guards are evaluated by code on the record, and this service has no record reader yet;
- approve and reject moves and Blueprint approval steps: they decide an approval, which needs the approval store. A
  move counts as one when its `kind` or its Blueprint `declared_kind` is approve, reject or a value the contract does
  not know, or when its id holds a deciding word (approve, authorise, accept, confirm, release, sign off, reject,
  decline, deny, with their -s, -ing and noun forms, also with a digit or another word glued on: `approve2`,
  `approveorder`), because on a plain entity a cancel outranks an approve or reject and wins the kind. A move out of a
  state that an approve, reject or approval-step move of the same tool also leaves is refused whatever its name,
  because it decides that approval too (#882 item 33). One exception (#882 M1): a draft discard withdraws the draft and
  decides nothing. It is a move of kind `cancel_draft` out of the initial state into a final state whose id is exactly
  `cancelled`, `canceled`, `discarded` or `deleted`, with the word cancel, discard, delete or withdraw in its own id.
  It then runs on its own risk, guards and approval like any other move (a `withdraw` id is rated R3 by the generator,
  so the risk gate still refuses it). Any other `cancel_draft` move beside such a deciding move is refused, and so is a
  draft discard when the `from` of a deciding move cannot be read. Limits: a past-tense word (`approved`, `rejected`)
  names the state the move leaves, not a decision, so `reopen_rejected` is judged by its kind; only the moves of one
  tool are seen, and the generator leaves out a move no chat role may run, so such an approve move does not mark its
  state (needs a contract field);
- a move of kind `cancel`: it cancels a document after its draft state (an approved sales order, an ordered purchase
  order), so it needs a person's approval (#882 M3, founder decision 2026-12-20). This rule leaves `cancel_draft` moves
  alone; reversals are rated at least R3 by the generator, so the risk gate refuses them;
- a move that ends a document under another word (any form of cancel, revoke, abort, terminate, rescind, annul, lose,
  lost or loss, in its id or its `to` state) out of any state but the initial one: a model-drafted Blueprint may name a
  cancel that way, and the generator would class it an advance (#882 fix 2). Out of the initial state this rule does
  not apply; the rules above still do. Words outside these lists still pass (Q-930);
- a cancel verb tool (`<entity>.cancel`, or permission action cancel), made for an entity with no workflow: the same
  rule as a cancel move (#882 fix 2, partner and Eldon 2026-12-20).

Order (contract section 4: the role check comes before approval): lookup and role narrowing first; a move refused for
its guard, kind or approval still comes back narrowed with the refusal, so the call service asks the authorizer before it
discloses that refusal.
"""
from __future__ import annotations

import copy
import re

from .classify import tokens

_RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "R4": 4}
# approve and reject decide an approval; a cancel (leaving a state after the draft, such as approved or ordered) needs
# approval (#882 M3, Eldon 2026-12-20): all three are refused here until the approval store exists
_MOVES = ("advance", "reversal", "cancel_draft")
_DECLARED = (None, "advance", "cancel", "reversal")  # exact values that decide nothing; anything else counts as deciding
# Both patterns run on the id's tokens joined with `_` and match inside a token, so a glued digit or word is caught
# (#882 L1). Deciding: only an exact past tense or agent noun (`approved`, `denied`, `approver`) is left out.
_DECIDING = re.compile(r"(?:approve|authori[sz]e|release|decline|denie)(?!(?:d|rs?)\d*(?:_|$))"
                       r"|(?:accept|confirm|reject)(?!ed\d*(?:_|$))"
                       r"|approv(?:al|ing)|authori[sz](?:ing|ation)|releasing|declining|deny|denial"
                       r"|sign(?:s|ing)?off|(?:^|_)sign(?:s|ing)?_offs?\d*(?:_|$)")
# words that end a document (#882 fix 2, item 27); `terminal`, `close` and `determination` stay normal completions
_ENDING = re.compile(r"cancel|revo[kc]|abort|(?<!de)terminat|rescind|resciss|annul|lost"
                     r"|(?:^|_)(?:loss|losses|lose|loses|losing)\d*(?:_|$)")
# A draft discard, exact words only: the generator's plain cancel-named states (shipped workflows use `cancelled`) and
# the words its id must hold one of
_DISCARD_STATES = frozenset({"cancelled", "canceled", "discarded", "deleted"})
_DISCARD_VERBS = frozenset({"cancel", "discard", "delete", "withdraw"})


def _strs(v) -> list | None:
    return v if isinstance(v, list) and all(isinstance(x, str) for x in v) else None


def _rank(v) -> int | None:
    return _RANK.get(v) if isinstance(v, str) else None


def _joined(name: str) -> str:
    return "_".join(tokens(name))


def deciding_words(tid: str) -> bool:
    """True when a move id holds a word that decides an approval (verb and noun forms; past tense names a state)."""
    return bool(_DECIDING.search(_joined(tid)))


def ends_document(tid: str, to) -> bool:
    """True when a move id or its `to` state holds an ending word; a `to` that is not text counts as one (fail closed)."""
    return not isinstance(to, str) or bool(_ENDING.search(_joined(tid)) or _ENDING.search(_joined(to)))


def discards_draft(e: dict) -> bool:
    """True for a draft discard: kind `cancel_draft`, out of the initial state, into a final state whose id is exactly one
    of `_DISCARD_STATES`, with a word of `_DISCARD_VERBS` in its own id. All five are checked on the stored tool entry, so
    a state that only contains such a word (`cancel_approved`, `uncancelled`) or a neutral id (`process_request`) is not
    a discard."""
    to = e.get("to")
    return (e.get("kind") == "cancel_draft" and e.get("from_state_kind") == "initial" and e.get("to_state_kind") == "final"
            and isinstance(to, str) and to in _DISCARD_STATES and bool(set(tokens(e.get("id"))) & _DISCARD_VERBS))


def decides(x: dict) -> bool:
    """True when a move is an approve or reject (by kind, declared kind or a word in its id) or a Blueprint approval step
    (anything but `False`). A kind or declared kind outside the known values counts as one (fail closed, #882 L2)."""
    return (x.get("kind") not in (*_MOVES, "cancel") or x.get("declared_kind") not in _DECLARED
            or x.get("approval_step") is not False or deciding_words(str(x.get("id"))))


def decides_from(entries: list, e: dict) -> bool:
    """True when a deciding move of the tool leaves the same state as `e`: `e` then decides the approval too (#882 item
    33), unless it discards a draft (#882 M1). A deciding move whose `from` is not text counts as leaving every state,
    for a draft discard as well (fail closed)."""
    discard = discards_draft(e)
    return any(decides(x) and (not isinstance(x.get("from"), str) or (x["from"] == e.get("from") and not discard))
               for x in entries)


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
    if (e.get("guards") != [] or e.get("kind") not in _MOVES or decides(e) or decides_from(entries, e)
            or (e.get("from_state_kind") != "initial" and ends_document(tid, e.get("to")))):
        return out, "approval_required"
    return out, None
