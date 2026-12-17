"""The `<entity>.transition` tool (moved out of generate.py, Q-140 split). Mixed into the generator class."""
from __future__ import annotations

import copy

from . import classify as C
from . import policy as P
from .gen_util import _ID, _RANK, _loc, split_name
from .schema import object_schema


class TransitionTools:
    def transition_tool(self, eid, record, labels, en, cls, comp) -> None:
        wf = self.workflows[eid]
        wptr = f"/workflows/{wf.get('id')}"
        states = {s.get("id"): s for s in wf.get("states") or []}
        ts, seen = [], set()
        for k, t in enumerate(wf.get("transitions") or []):
            tid, ptr = t.get("id"), f"{wptr}/transitions/{k}"
            if not isinstance(tid, str) or not _ID.match(tid) or tid in seen:
                self.err("TAPI-NAME-004", ptr + "/id", f"transition id {tid!r} is malformed or duplicated")
                continue
            seen.add(tid)
            if t.get("from") not in states or t.get("to") not in states:
                self.err("TAPI-REF-001", ptr, "transition names a state that does not exist")
                continue
            bad = [r for r in t.get("allowedRoles") or [] if r not in self.roles]
            if bad:
                self.err("TAPI-REF-001", ptr + "/allowedRoles", f"unknown role(s) {bad}")
                continue
            declared = t.get("kind")
            if declared is not None and declared not in P.TRANSITION_KINDS:
                self.err("TAPI-TRANS-001", ptr + "/kind", f"transition kind {declared!r} is not one of {list(P.TRANSITION_KINDS)}")
                continue
            fk, tk = states[t["from"]].get("kind"), states[t["to"]].get("kind")
            kind, forbidden = C.transition_kind(tid, cls, fk, t["to"], tk, bool(t.get("approval")), declared)
            eff = self.effects(eid, True)
            risk = C.transition_risk(cls, kind, eff["ledger"], tid, t["to"], self.policy.discard_evidence(eid))
            roles = sorted(set(t.get("allowedRoles") or []) & self.chat_roles)
            if not roles:
                continue
            # a rule on submit/cancel/update/delete gates a transition whose id names that action, and also, by kind,
            # every move out of the initial state (submit) and every cancel or reversal (cancel)
            verbs = set(C.tokens(tid)) & {"submit", "cancel", "update", "delete"}
            if fk == "initial" and kind in ("advance", "approve"):
                verbs.add("submit")
            if kind in ("cancel", "reversal", "cancel_draft"):
                verbs.add("cancel")
            appr = self.approval_for(eid, ("transition", *sorted(verbs)), t.get("approval"), risk, eff)
            ts.append({
                "id": tid, "from": t["from"], "to": t["to"], "kind": kind, "labels": _loc(t.get("actionLabels")),
                "risk_class": risk,
                "agent_creatable": _RANK[risk] <= _RANK[P.MAX_AGENT_RISK] and not forbidden,
                "allowed_roles": roles, "approval": appr, "guards": copy.deepcopy(t.get("guards") or []),
                "from_state_kind": fk, "to_state_kind": tk, "approval_step": bool(t.get("approval")),
                "declared_kind": declared,
            })
        # Q-104 (ADR-0128): each R4 move is its own tool, so it never raises the shared tool's risk
        shared = [t for t in ts if t["risk_class"] != "R4"]
        if shared:
            self._transition_tool(f"{eid}.transition", eid, shared, record, labels, en, cls, comp,
                                  f"Move a {en} through its workflow. Each transition has its own roles, risk class "
                                  "and approval; code checks them.")
        for t in ts:
            if t["risk_class"] == "R4":
                self._transition_tool(split_name(eid, t["id"]), eid, [t], record, labels, en, cls, comp,
                                      f"Move a {en} through the {t['id']} transition. It always needs a person's "
                                      "approval; code checks its roles.")

    def _transition_tool(self, name, eid, ts, record, labels, en, cls, comp, desc) -> None:
        risk = max((t["risk_class"] for t in ts), key=_RANK.get)
        eff = self.effects(eid, True)
        roles = sorted({r for t in ts for r in t["allowed_roles"]})
        agent = _RANK[risk] <= _RANK[P.MAX_AGENT_RISK] and any(t["agent_creatable"] for t in ts)
        appr = {"required": any(t["approval"]["required"] for t in ts),
                "rule": None, "rules": sorted({r for t in ts for r in t["approval"]["rules"]}),
                "conditional": any(t["approval"]["conditional"] for t in ts),
                "approver_roles": sorted({r for t in ts for r in t["approval"]["approver_roles"]}),
                "self_approval": any(t["approval"]["self_approval"] for t in ts),
                "agent_required": True, "per_transition": True}
        appr["rule"] = appr["rules"][0] if appr["rules"] else None
        self.add(name, "write", eid, roles, {"entity": eid, "action": "transition"}, risk, eff, appr,
                 object_schema({"id": {"type": "string", "pattern": P.ID_PATTERN},
                                "transition_id": {"type": "string", "enum": [t["id"] for t in ts]},
                                "expected_version": {"type": "integer", "minimum": 1},
                                "reason": {"type": "string", "maxLength": 500}},
                               ["id", "transition_id", "expected_version"]),
                 record, self.labels_for("transition", labels), desc,
                 "transition", {"entity_class": cls, "transitions": ts, "field_access": self.field_access(eid, roles)}, comp)
        # the tool-level flag must agree with the per-transition flags
        self.tools[-1]["agent_creatable"] = agent
