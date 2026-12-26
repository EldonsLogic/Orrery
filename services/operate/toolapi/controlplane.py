"""The control plane's answers for one tool call (OPR-004): who is calling, is the path on, may this agent run.

Uses the code that is there: `identity.IdentityService.caller_roles` (sealed token claims, tenant open, member active,
session version current, roles from the assignment store through the injected resolver, ADR-0060 and ADR-0062) and
`featureflags.FlagEvaluator`. Asked on every call; nothing is kept. One session that was ended by itself is not looked up:
ending all sessions of a member raises the version, else a token works until it expires. No resolver over a real store
exists yet, so no live tenant can pass this. Register the flag as `FlagDef(FLAG, category="agent_authority")`: off by default, and
switching it on takes two people. An agent also needs its kill switch released, an active grant behind that switch
(`runtime.kill_switch.RunGate`, the scheduler's own check: revoked, expired, another agent's or unreadable denies) and an
exact yes of its grant for the tool and the move. No grant source is built (ADR-0062), so every agent call is denied."""
from __future__ import annotations

from .authorize import Denied

FLAG = "operate.tool_calls"
# token refused, ended or for another tenant; member or person no longer active: signing in again is the way out
_SIGN_IN = frozenset({"IDN-004", "IDN-005", "IDN-006", "IDN-009", "IDN-010"})


class ControlPlaneAccess:
    def __init__(self, identity, flags, *, kill_switch=None, agent_may=None):
        """`kill_switch`: `runtime.kill_switch.KillSwitch`. `agent_may(tenant_id, agent_id, user_id, tool, move)` reads
        what the grant allows; `move` is the transition the call names, else None."""
        self._identity, self._flags, self._kill, self._agent_may = identity, flags, kill_switch, agent_may

    def role_ids(self, req) -> tuple:
        from featureflags import EvalContext  # control-plane package; the host puts services/control-plane on the path
        try:
            roles = self._identity.caller_roles(req.claims, req.tenant_id)
        except Exception as e:
            code = getattr(e, "code", None)
            raise Denied("caller", "unauthenticated" if code in _SIGN_IN else "permission_denied") from None
        if req.claims.subject != req.user_id:
            raise Denied("caller", "unauthenticated")
        held = tuple(sorted({r.name for r in roles}))
        try:
            if self._flags.is_enabled(EvalContext.from_claims(req.claims, self._identity.now()), FLAG) is not True:
                raise Denied("switched_off")
            if req.agent_class is not False:
                self._agent(req)
            elif req.agent_id != "":
                raise Denied("agent_unclear")  # a person's call that names an agent: one of the two words is wrong
        except Denied as d:
            d.role_ids = held
            raise
        except Exception:
            raise Denied("check_failed", role_ids=held) from None
        return held

    def _agent(self, req) -> None:
        if not isinstance(req.agent_id, str) or not req.agent_id:
            raise Denied("agent_unknown")
        from runtime.kill_switch import RunGate  # here, not above: the runtime package imports this one
        if RunGate(self._kill, req.tenant_id, req.agent_id).check(self._identity.now()) is not None:
            raise Denied("agent_stopped")  # also without a kill switch: it cannot be read, so the agent stops
        move = req.arguments.get("transition_id")
        if self._agent_may is None or \
                self._agent_may(req.tenant_id, req.agent_id, req.user_id, req.tool, move) is not True:
            raise Denied("agent_not_granted")
