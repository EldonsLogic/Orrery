# ADR-0091: AdminClaims trust boundary for tenant-admin and operator memory calls

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: auth and tenancy; needs Eldon's line-by-line review, the partner's review and a security review per AGENTS.md)

## Context
PR #472 (OPR-022) adds three privileged calls to the memory service (`services/operate/memory/service.py` on branch `opr-022`):
- `admin_list(tenant_id, claims, offset)`: every unexpired memory entry of a tenant across users, text withheld (Q-394).
- `admin_reveal(tenant_id, claims, user_id, entry_id, reason)`: the text of one entry; reason required, 20 reveals per admin per hour, audited before return.
- `allow_one_purge(tenant_id, claims, reason)`: a platform operator lets the next purge run of one tenant skip the deletion cap (Q-395); the clock checks still apply.

Each takes an `AdminClaims(tenant_id, actor_user_id, step_up_at, role)` object, `role` being `admin` or `operator`. The service (`_admin_scope`) accepts it only if it is an `AdminClaims`, its tenant equals the call's tenant, its role is allowed for that method (`admin` for list and reveal, `operator` for the override) and `step_up_at` is finite, not in the future and at most `admin_stepup_max_age_s` (300 s) old; anything else is `not_admin`. The docstring says the host builds it "from the human session after step-up (never from a request field)", but nothing enforces that, and the route that builds it (OPR-023, proposed in #472) is not built.

The service therefore trusts whoever constructs the object. Sam's review of #472 (round 2, point 5) asks for an ADR on this boundary before OPR-023 builds the route (RULES 42; AGENTS.md: auth and tenancy changes need an ADR and security review). Eldon decided on 2026-12-04 to record it as its own small PR with this ADR Proposed.

Frame already set by other ADRs:
- [ADR-0007](ADR-0007-identity.md) (Accepted): one token per tenant, tenant re-derived from the token only (item 3); tokens never carry roles, roles are read from the tenant's assignment store at request time and fail closed (items 2, 9); session version checked on every call (item 10); staff are a separate realm and reach a tenant only through a JIT support grant approved by the tenant's owner or an admin, and until PLT-019 exists staff have no access to tenant data (item 7).
- [ADR-0038](ADR-0038-secrets-management.md) item 6 (Proposed): break-glass refinement of ADR-0007 item 7, limited to platform-incident repair with zero tenant-data read; both founders, hardware-key MFA, written reason, 1-hour box, off-box log, every affected tenant notified.
- [ADR-0039](ADR-0039-role-and-permission-mapping.md) (Proposed): roles never come from the caller; `isAdmin` is a platform right enforced by us, never an engine role.
- [ADR-0047](ADR-0047-mfa-design.md) (Proposed) item 4: step-up is an MFA sign-in within 300 s, carried as `mfa` and `auth_time` on the token; a refresh keeps the old `auth_time`; action-bound single-use step-up is follow-up F2.

## Decision
PROPOSED. Items marked "founder decision" have options in the linked open question; the text states the recommended option, which takes effect only when that question is answered.

1. **Who may create AdminClaims: one minting function in the gateway, nothing else.** `AdminClaims` are built only by a single minting function in the gateway's auth layer that OPR-023 adds. Its only inputs are the verified token and server-side lookups. No other module (memory service, agent runtime, Tool API handlers, tests excepted) constructs one. How that is enforced is a founder decision (Q-751); recommended: the memory service accepts only claims carrying an in-process capability that the minting module alone holds (an unexported sentinel checked by `_admin_scope`), plus a CI check that no other module constructs `AdminClaims`. A signed claim is rejected for now (no network hop between the gateway and the memory service yet; revisit if they split).
2. **How the tenant-admin claim (`role="admin"`) is minted.** All of these, in order, each failing closed:
   - a customer-realm access token, validated for issuer, audience, signature, expiry and session version (ADR-0007 items 3 and 10); a staff-realm token is never accepted here;
   - `tenant_id` from the token's tenant claim, which must equal the subdomain tenant; never from the URL path, body, query or a header (ADR-0007 item 3);
   - `actor_user_id` from the token subject's per-tenant member reference (Q-672 (a));
   - the role read at request time from the tenant's assignment store (ADR-0007 item 9, ADR-0060): the actor must hold a role with `isAdmin` or the owner function (Q-394: "tenant owner or admin"); a lookup error refuses;
   - `step_up_at` is the token's `auth_time` and the token must carry `mfa=true` (ADR-0047 items 1 and 4); a refreshed session keeps its old `auth_time`, so it cannot pass.
3. **How the operator claim (`role="operator"`) is minted: founder decision (Q-752).** It comes only from a staff-realm token (separate issuer and audience, ADR-0007 item 7) with staff MFA and step-up, never from a customer token, and it never reaches `admin_list` or `admin_reveal`. Which further authority it needs is the open part; recommended option B in Q-752: the override is a platform operation with zero tenant-data read (no entry text, ids or counts beyond the halt reason are returned), allowed to a staff member holding a platform `memory-operator` permission with step-up, audited to the platform security stream and to the tenant's own audit, and the tenant owner notified; precedent Q-676 and Q-678 (staff operator with step-up for a platform repair). Until Q-752 is answered OPR-023 does not expose `allow_one_purge`; a cap halt then stands until no expired row is waiting (current behaviour).
4. **Two types, not one string.** Recommended for OPR-023: split `AdminClaims` into `TenantAdminClaims` and `OperatorClaims`, each accepted only by its own methods, so a realm mix-up cannot be made by setting `role`. Until then the service's per-method role allow-list (round-2 fix 3 on #472) stays.
5. **Tenancy scope.** A claim names exactly one tenant: no list, no wildcard, no `platform` tenant, no cross-tenant admin. An outside accountant who is admin in ten tenants needs ten tokens and ten claims (ADR-0007 item 3). The service rechecks `claims.tenant_id == tenant_id` and reads the store only by that tenant. A claim is held for one request and never stored, cached, logged whole or passed to another tenant's call.
6. **No caller-supplied roles or identity.** Role, tenant, actor and step-up time never come from the request. A request that carries `role`, `tenant_id`, `actor` or `step_up_at` in its body or query is refused (as `tenant_in_payload`, Q-673), not ignored. Tokens carry no roles (ADR-0007 item 2).
7. **Humans only.** AdminClaims are never minted for an agent, a chat tool call, Sesh, a scheduled job or a service identity. Memory admin routes are not Tool API tools and not chat actions (Q-391; ADR-0048: the agent proposes, never acts).
8. **Verified in two places.** The gateway checks everything in items 2 and 3 when minting. The memory service checks again, on every call: type (and, under item 1, the capability), tenant equality, role allowed for that method, `step_up_at` finite, not in the future and within `admin_stepup_max_age_s`. Both use the server clock; a bad clock reading refuses.
9. **Fail closed.** Any failure gives one refusal code (`not_admin` for claims, the existing closed codes otherwise) and returns nothing: invalid or missing token, tenant mismatch, assignment-store error, missing MFA, stale or future step-up, wrong role, audit write failure, store failure, clock fault. A refusal never says which check failed; the audit record does.
10. **Audit every use, and every refusal.** Each successful call is audited before its result is returned (`memory.admin_listed`, `memory.admin_revealed` with reason, `memory.admin_reveal_limited`, `memory.purge_override` with reason); an audit write failure refuses the call (reveal and override already do this; list must too). Each refused mint or `not_admin` is audited by the gateway to the security stream with tenant, actor, realm, failed check and request id. Records hold ids, counts, lengths and reasons, never entry text. Admin actions are visible in the tenant's own audit; operator actions go also to the platform security stream. The sink is strict and refuses when the append fails (PLT-036, #472 point 4).
11. **Step-up strength for reveal: founder decision (Q-753).** Recommended: the 300 s time-window step-up (ADR-0047 item 4) is enough for `admin_list` and pilots; `admin_reveal` moves to action-bound single-use step-up when ADR-0047 F2 exists, and the tenant's owner (if the revealer is not the owner) gets a notice for each reveal.
12. **Break-glass relation.** None of these calls is a break-glass path. Break-glass under ADR-0038 item 6 stays limited to platform-incident repair with zero tenant-data read and never mints AdminClaims. A staff member who needs memory text for support goes through a PLT-019 grant approved by the tenant, and only once PLT-019 exists; this ADR adds no staff read path. The operator override (item 3) touches no tenant data read; whether it also needs the tenant's approval is Q-752.

## Tests the implementation must have
OPR-023 (gateway) and the memory service, before the route is merged:
- Minting: a request with `role`, `tenant_id`, `actor` or `step_up_at` in body, query or header is refused and does not change the claim; a staff token on a tenant-admin route and a customer token on the operator route are refused; a token for tenant X with subdomain Y is refused; a member without `isAdmin` or the owner function is refused; an assignment-store error refuses; a token without `mfa`, a refreshed token whose `auth_time` is over 300 s old, and an `auth_time` in the future are refused; a revoked session version is refused.
- Single minting point: CI fails if any module other than the minting module (tests excepted) constructs `AdminClaims` (or the split types); under item 1 a hand-built claim without the capability is `not_admin`.
- Service: wrong type, other tenant, wrong role per method (operator on list and reveal, admin on override), NaN, infinite, bool, string, future and stale `step_up_at` are all `not_admin` (most exist in #472; keep them).
- Tenancy: two tenants with entries; an admin of tenant A sees and reveals nothing of tenant B through any parameter, including a B `user_id` and `entry_id` on an A claim.
- Humans only: no Tool API tool, chat action or agent grant can reach the admin routes (route table test).
- Audit: every success writes its record before returning; an audit failure refuses list, reveal and override; every refusal writes a gateway security record without entry text; the reveal limit audits and alerts.
- Fail closed: clock fault, store fault and sink fault each refuse with a closed code and return no data.

## Alternatives rejected
- **Keep the plain dataclass trusted by convention (today in #472).** Any module that imports `memory` can build an admin claim for any tenant; one bug or one injected tool handler bypasses every check above.
- **A boolean `admin_verified=True` from the host.** The first version of #472; it carries no tenant, actor or step-up time, so nothing can be rechecked. Replaced by AdminClaims in round 1.
- **The memory service validates the raw token itself.** Puts token, assignment-store and realm logic in every service; one verifier in the gateway is easier to test and review. The service still rechecks the claim (item 8).
- **Roles carried in the token.** Rejected by ADR-0007 (stale after a role change, invites caller-supplied roles).
- **A platform or cross-tenant admin claim.** Contradicts one token per tenant (ADR-0007 item 3) and the per-tenant memory model; a cross-tenant bug would expose every tenant's memory.
- **Letting operators list or reveal under break-glass.** ADR-0038 item 6 allows zero tenant-data read under break-glass; memory text is tenant data.

## Consequences
- Easier: one place to review who can become a memory admin; the service's checks become defence in depth instead of the only check; refusals are traceable.
- Harder: OPR-023 must build the minting module, the capability (if Q-751 takes it), the request-field refusal and the gateway refusal audit; tests above are its acceptance criteria.
- Must be done: OPR-023 implements items 1 to 10 and the tests; PLT-036 (strict sink) before OPR-023 (already a dependency on #472); ADR-0047 F2 before reveal goes beyond pilots if Q-753 takes the recommendation; PLT-019 before any staff read of memory. `admin_list` must refuse on an audit failure (service change, OPR-022 or OPR-023).
- Open: Q-751 (minting enforcement), Q-752 (operator override authority), Q-753 (step-up strength and notice for reveal).
- Security review required before Accepted (AGENTS.md security rules).

## Supersedes
None. Applies ADR-0007 items 2, 3, 7, 9 and 10, ADR-0038 item 6, ADR-0039 and ADR-0047 item 4 to the memory admin calls of OPR-022 and OPR-023.
