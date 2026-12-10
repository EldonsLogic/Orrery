# ADR-0120: Agent run tokens: a separate signed token type, re-checked on every verify

Status: Proposed
Owner: eldon
Approved by: pending

## Context
Q-150 (answered 2026-11-26) says no agent may call a write tool until agent run tokens exist as a third principal kind. [agent-least-privilege](../security/agent-least-privilege.md) items ALP-001 to ALP-004 set what a run token carries (tenant, audience, agent id, grant id and version, run id, on-behalf-of; no roles) and that human and agent tokens are never interchangeable. [model-call.md](../../contracts/model-call.md) section 1 rule 2 also reads the thread id and the grant's data-class ceiling from the signed run token. Access tokens (ADR-0085) refuse `kind: agent` today. PLT-034 owns the identity side; the gateway consumer is partner work. This is not the opaque in-process run handle of ADR-0064 item 3; that one never leaves the runtime.

## Decision
1. **Own token type.** A run token is signed like an access token but has header `typ: agent_run` and its own closed claim set: `iss`, `aud`, `tid`, `kind` (always `agent`), `agt` (agent id), `gid` (grant id), `gver` (grant version), `rid` (run id), `obo` (on-behalf-of person), `thid` (thread id, or null for a scheduled or event run), `dcl` (grant data-class ceiling, C0 to C3), `iat`, `nbf`, `exp`, `jti`. No roles or permissions. Because `typ` and the claim set differ, `tokens.decode` refuses a run token (IDN-002) and `verify_run_token` refuses an access token (IDN-002) (ALP-004). Access tokens keep refusing `kind: agent`; ADR-0085 is unchanged.
2. **Tenant-bound.** The audience is `<run audience>/tenant/<tenant>`, and verify takes the expected tenant from the route, never from the token (ALP-003, IDN-007 or IDN-006).
3. **Short-lived.** Lifetime 60 to 300 seconds, default 300; a verify refuses a token whose `exp - iat` is above 300 (IDN-008). A longer run asks for a new token. This is a fail-closed default until Q-852 is answered.
4. **Live checks on every verify.** Verify takes the raw token string, never a claims object, trusts nothing in the payload before the signature checks, and then reads the grant (must exist, be active, belong to this tenant and agent, and have exactly the token's version and data class) and the on-behalf-of person (open tenant, active person, active membership) at that moment. A grant change, a removed member or a suspended tenant ends every token at once, with no cache. Rows are checked strictly (exact record types, the ids asked for, `active is True`); any lookup error or odd row refuses with IDN-078; a grant mismatch is IDN-077. Not yet checked here: grant expiry and the kill switch (see Consequences).
5. **Mint checks the same things** with the version the caller names, so a caller cannot mint for a stale grant.
6. **No route yet.** The module (`services/control-plane/identity/agent_tokens.py`) has an in-memory grant port only. Nothing calls `issue_run_token`, and no agent write tool is unblocked, until: this ADR is accepted, Q-853 (who may ask for a mint) is answered and built, a durable grant store exists (Q-151), and the gateway consumer (partner row) checks run tokens on agent routes.

## Alternatives rejected
- Reuse access tokens with `kind: agent`: one verifier would accept both kinds, so a missed `kind` check at any endpoint makes them interchangeable (breaks ALP-004).
- Trust the grant version in the token until expiry: a revoked or narrowed grant would keep working for up to the token lifetime (agent-least-privilege section 8 says invalid at once).
- Cache grant lookups: needs a maximum age (decision D-4); not caching is the safe default until that is set (Q-854).
- Return a registered claims object like `AccessClaims` (Q-152): verifying the raw string on every use is simpler and cannot be replayed from a kept object.

## Consequences
- Easier: the gateway can check agent identity with one call; the identity-library parts of ALP-002 to ALP-004 have tests in `services/control-plane/tests/identity/test_agent_run_tokens.py`. Still owed elsewhere: ALP-001's separate draft-only agent engine user (ERP-008) and the every-service and every-endpoint halves of ALP-003 and ALP-004 (gateway).
- Harder: every verify costs a grant read and three identity reads; a durable store must make these cheap (Q-854).
- Still owed in PLT-034 or other rows: the caller check on mint (Q-853), the durable grant store, the gateway consumer (partner), the audit fields of agent-least-privilege section 14, delegation chains (ALP-038), and contract changes for grant id and owner id (ALP-041). Grant expiry (agent-least-privilege section 7) and the kill switch (section 12, an unreachable store counts as engaged) are not checked by this module: the grant record has no expiry time yet. PLT-034 owes adding an expiry time to the grant record and refusing at `now >= expiry` in the grant read; the kill switch check belongs to the gateway consumer (partner) and the runtime (ALP-036). Both must exist before any route. No run token is minted for a delegated run until ALP-038 and ALP-041 are decided; adding a delegation chain is a new claim set under a new ADR. Residual: a token for a finished or stopped run works until `exp` (at most 300 s) while its grant and person are unchanged; before any route, verify reads the run state or the run service bumps the grant version on stop. Residual: a chat run's token is not bound to the human session that started it, so revoking that person's sessions does not end the run while their membership stays active (it ends within 300 s, or at once if the membership or grant changes). New error codes IDN-077 and IDN-078 have no public text yet; the gateway shows the generic line.

## Supersedes
none
