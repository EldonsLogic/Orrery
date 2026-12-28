# ADR-0118: Who may revoke sessions, remove members and suspend a tenant (extends ADR-0007)

Status: Proposed
Owner: eldon
Approved by: Eldon accepted it on 2026-12-10, including the recommended answers under "Open questions before Accepted" ("Accept", said in chat to his coordinator; recorded in [the session log](../log/2026-12-10-eldon-claude-code-record-decisions.md)). Pending: the partner's review and a security review per AGENTS.md (Tier 3 auth ADR); status stays Proposed until then.

## Context
The identity core (`services/control-plane/identity/service.py`) can revoke a membership's sessions, end every session of a person, suspend or remove a membership and suspend a tenant. Each method says "callers authorise first", and nothing in the core checks the caller (Q-155 LOW-14). [ADR-0007](ADR-0007-identity.md) does not say who may call them (Q-149). Q-149 was answered on 2026-11-26 (Eldon, delegated, safest option) and asked for a new ADR that extends ADR-0007 rather than an edit. This record writes that answer down. SEC-026 (this PR) adds the single-use, action-bound step-up grant (ADR-0047 F2) that the rules below depend on.

## Decision
1. **Own sessions.** Any signed-in person may end their own sessions (logout, or "sign out everywhere") without step-up. Ending one's own sessions only lowers access.
2. **Other people's sessions in a tenant.** Only a member whose roles in that tenant include the owner role or an `is_admin` role may revoke another member's sessions. Each call needs a single-use step-up grant bound to the action, the target person and tenant and the request digest (ADR-0047 F2, `MfaService.step_up_for` and `redeem_step_up`). The time-window step-up alone is not enough.
3. **Member removal and membership suspension.** These follow the same rule as item 2: an owner or `is_admin` member of that tenant, with an action-bound step-up grant. Added by this ADR, beyond the Q-149 answer: nobody may remove or suspend the tenant's last active owner. That needs the owner-transfer flow (not built) or break-glass recovery (ADR-0047 F3).
4. **Tenant suspension.** Only staff may suspend a tenant, never a customer. A suspension needs two different staff admins: one requests and a second approves. They must be two people, not two accounts of one human; the same-person check from PLT-047 and ADR-0110 applies. Each staff admin needs an action-bound step-up grant for their own step. Added by this ADR, beyond the Q-149 answer: lifting a suspension follows the same two-person rule, and the tenant's own audit also records it, with staff shown only as a role label (as Q-455 does for flag changes). Each request, approval, refusal and lift is recorded in the platform security audit stream.
5. **Staff sessions.** Staff get access tokens only, never refresh tokens (as built). A support session is the staff token plus a grant check on every request (as built, ADR-0007 item 7). Added by this ADR: revoking another staff member's sessions is a staff-admin action with an action-bound step-up. A staff member may always end their own sessions.
6. **Linked accounts.** A staff member's customer accounts are linked by ids that a staff admin records. Self-approval is refused on any match, as built for support grants and staff changes.
7. **Fail closed.** If the caller cannot be checked, the action is denied: roles not resolved, step-up grant missing or spent, audit write failed, or the same-person check unanswered. Every denial is audited, as every identity decision is today.
8. **Where it is enforced.** The checks live in the identity core next to the methods they guard, not only at the gateway, so that every caller gets them. Until that code lands, these methods stay internal. No route may call them (Q-155).

## Open questions before Accepted, with Eldon's recommended answers (line-by-line on #651, 2026-12-09; the partner has not answered)
Eldon accepted all four answers below on 2026-12-10. The partner has not answered.

- **Acting on an owner.** Only an owner may revoke an owner's sessions, or suspend or remove an owner. An `is_admin` member who is not an owner may act only on non-owners. This narrows items 2 and 3.
- **Last-owner guard.** The guard in item 3 is one atomic check in the store (count the active owners and write in one transaction or conditional write), so two owners removing each other at the same moment cannot both pass.
- **Urgent suspension.** Keep two staff admins for every tenant suspension, as item 4 says. Whether a short emergency hold by one admin, confirmed later by a second, is wanted is a separate decision; until it is made, there is none.
- **Direction.** Accept the direction of this record. It adds no enforcement; item 8 keeps the methods internal until the code lands.

## Three questions this record left open (asked in #1020)
For each of the three: Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner: pending. Written down here only; the code for them is the next slice of SEC-026.

- **Leaving on one's own.** A member who is neither owner nor admin may leave a company on their own, with a single-use ticket. The last owner may never leave.
- **Short emergency hold.** It needs two staff admins too, so there is no hold by one admin.
- **Reason for a suspension.** A suspension carries a written reason of 10 to 500 characters. It has its own field, because the audit detail is cut at 200 characters. It is part of both ticket digests (request and approval), so the approver sees and signs it. It appears in the platform log only, never in the tenant's.

## Alternatives rejected
- Any tenant member may revoke any session in the tenant: a compromised low-privilege account could log out the owner during an incident.
- Time-window step-up for these actions: a stolen live session could act for five minutes (ADR-0047 Alternatives rejected).
- One staff admin may suspend a tenant: suspension stops a customer's business, so one compromised or mistaken staff account must not be able to do it alone.
- A tenant owner may suspend their own tenant: closing or pausing a tenant is a commercial and data-retention flow (offboarding), not an identity switch.

## Consequences
- Easier: reviewers can check each revoke, remove and suspend path against one list, and the gateway has a rule to enforce.
- Harder: each of these paths must take a step-up grant. Tenant suspension becomes a request-and-approve flow like staff changes (PLT-047, PLT-048).
- To build (follow-ups for the SEC-026 owner; no plan rows added here): caller checks in `revoke_sessions`, `suspend_membership`, `remove_membership` and `suspend_tenant`; the last-owner guard; the two-staff-admin tenant suspension flow; the staff-role ADR (Q-225 (b)).

## As built (SEC-026)
`services/control-plane/identity/revocation.py`, with the digests in `bindings.py`. No route calls it yet.
- Items 1 to 5 and 7: the methods check their caller, spend a ticket for everything but one's own sessions, and check again after it.
- Built, and a proposal for both founders: acting on another member (items 2 and 3), approving a support visit ([ADR-0007](ADR-0007-identity.md) item 7) and switching the second factor on or off for everybody take an owner or admin role, for the switch an owner role, that holds for the whole company (`RoleInfo.scope_type`). A role for a branch, a warehouse or a department, or of no stated scope, does not count. A member with a role of no stated scope is not touched, and only an owner of the whole company counts as the owner who stays. Eldon, 2026-12-28: "Yes, whole company", for acting on another member and for letting support in ([question and answer](https://github.com/EldonsLogic/Orrery/pull/1020#issuecomment-8152648688)). He was not asked about the switch, about ending a visit (next point) or about a member with a role of no stated scope. Partner: pending.
- Ending a support visit early stays open to an owner or admin of any part of the company, with a ticket: it only takes access away and changes nothing else.
- Built, and a proposal for both founders: a suspension ends every support visit of the company and every request for one, for good. The lift brings none back: support asks again, and an owner or admin of the whole company says yes again. While the company is suspended nobody in it can sign in to end a visit, so an old yes must not count afterwards. Each request keeps the company's count of suspensions and lifts (`suspension_seq`), and the approval and every use compare it, so there is no clean-up that could fail. After the lift an owner or admin can still mark such a visit as ended.
- [ADR-0159](ADR-0159-who-sees-the-members-of-a-company.md) item 2 says that this record names no scope and that its circle is wider than the one that sees the list of members. With the rule above both name the same circle, and for an owner it takes an owner.
- Item 3: the store refuses, inside the write, to suspend or remove an owner unless another owner is active and has a second factor, because an owner cannot sign in without one. Who is an owner comes from the tenant's role store, which is not part of that transaction. Taking the owner role away there is not guarded: the role-change path, when it is built, must ask the same rule.
- Items 2 and 3: the same write also asks whether the person who acts is still signed in: the company is open, their account and membership are active and no session of theirs has ended. If not, the membership row is not written (IDN-009). For a removal the refresh tokens of the other person are already revoked then, as with a late IDN-082: that person signs in again. A role taken away in that moment is not seen, because the role store is not part of the write.
- Item 7, where a refusal is recorded: in the log of the caller's own company, as the sealed sign-in names it, and in the platform log for staff and for a sign-in that identity did not issue. So nobody writes text of their own into another company's log. The other acts of the identity core follow the same rule. Those that stay in the log of the company that was asked for (a token, a refresh, a support request or visit) carry no text of the caller. The README of the control plane lists them.
- Item 4: request and approval by two `platform_admin`s, also for the lift. The founder role alone does not count, linked accounts count as one person, and the person who asked must still be an admin at approval, with an active account and no session ended since they asked. A request lives 24 hours and is void after any suspension or lift. The lift goes back to the status before (trial or active). The tenant's own audit shows the role only. A result record that could not be written stays noted on the request, and the next approve call writes it and answers that the request is already done (IDN-088). Nothing lists such requests yet.
- One gap stays in item 4 until a real store exists: the staff role lives in a store of its own, so a role taken away after the last question and before the write is not seen. That is normally milliseconds, but nothing limits the time, and for a lift it includes ending every member's session. For the approver the same holds for account and sessions. Two things close it: taking a staff role away must also end that person's sessions, which the write already asks for about the person who asked; and the real store must ask for both people inside the write (ADR-0129).
- `check_role_grant` still trusts its caller; this ADR does not name it.
- Not built yet (see the three questions above): a member who is neither owner nor admin leaving on their own is refused, and a suspension records no reason.
- Refused until decided: any staff role other than `platform_admin` (Q-225 (b)).

## Supersedes
None. Extends [ADR-0007](ADR-0007-identity.md) (Accepted). Depends on [ADR-0047](ADR-0047-mfa-design.md) F2.
