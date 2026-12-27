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
For each of the three: Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner: pending. The code follows these answers (see "As built").

- **Leaving on one's own.** A member who is neither owner nor admin may leave a company on their own, with a single-use ticket. The last owner may never leave.
- **Short emergency hold.** It needs two staff admins too, so there is no hold by one admin.
- **Reason for a suspension.** A suspension carries a written reason of 10 to 500 characters. It has its own field, because the audit detail is cut at 200 characters. It is part of both ticket digests (request and approval), so the approver sees and signs it. It appears in the platform log only, never in the tenant's.

## Three more questions (asked in #1046)
For all three: Eldon, 2026-12-26, about 23:09Z, asked "Do these nine points stand as they are?", answered "Yes to all 9" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8105903731)). Point 3 of that table: "One of our admins can take a staff role away or switch off a person's account, but never the last owner's. Taking away the top admin role needs two people. In a customer's company, an admin can make others admins." What it means: "An owner can undo that last one. The two-person way and switching off accounts aren't built yet." The table does not name, so open for Eldon: in A and B, the ticket; in A, that at least two active `platform_admin`s stay; in B, the company that is suspended, the end of the person's sessions and the way back; in C, that such an admin may also give themselves any role except the owner role. Partner: open.

- **A. Taking a staff role away.** One `platform_admin` with a ticket. For `platform_admin` itself two people are needed, and at least two active `platform_admin`s stay: with fewer, no suspension could ever be lifted. Built: one person for every other role; `platform_admin` is refused until the two-person way exists.
- **B. Switching off a person's account.** One `platform_admin` with a ticket, never the account of the last owner of any company, a suspended one included. Not built. Whoever builds it decides the owner rule inside the write, across all companies of that person, ends their sessions, and adds the way back: today nothing switches an account on again.
- **C. Making someone an admin.** An admin who is not an owner may do it, as built. Such an admin may also give themselves any role except the owner role. An owner can take it back.

## Before anything writes roles
`check_role_grant` and `check_role_removal` answer before the tenant's role store is written, so until that write an owner who steps down still looks like an owner there. By the role store alone, one owner could step down and the other then leave, or both could step down, at any distance in time. The company would then have no owner, and would stay so: only an owner gives the owner role, and break-glass (ADR-0047 F3) is not built.

The store therefore marks the member in the same write that asks for the owner who stays (`owner_role_ending`). A marked member no longer counts as that owner, for any removal, suspension or step down, until the owner role is given to them again.

The mark does not help when the role store is written without asking, when two role writes for one person land in another order than their checks, or when the role store answers with old roles. So this must hold before any code writes roles: every write of a tenant's roles asks one of the two checks first, and the check, the mark and the role write are one transaction (ADR-0129).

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
- Item 3: the store refuses, inside the write, to suspend or remove an owner unless another owner is active and has a second factor, because an owner cannot sign in without one. Who is an owner comes from the tenant's role store, which is not part of that transaction. Two more ways to lose the last owner are closed: `check_role_removal` asks the same rule before the owner role is taken and marks the member (see "Before anything writes roles"), and the store lets no import change or replace an existing membership or switch off a person's account or second factor.
- Item 4: request and approval by two `platform_admin`s, also for the lift. The founder role alone does not count, linked accounts count as one person, and the person who asked must still be an admin at approval, with an active account and no session ended since they asked. A request lives 24 hours and is void after any suspension or lift. The lift goes back to the status before (trial or active). The tenant's own audit shows the role only. A result record that could not be written stays noted on the request, and the next approve call writes it and answers that the request is already done (IDN-088). `waiting_tenant_changes` shows a platform admin the requests that can still be approved, with their reason, and the carried-out ones whose record is missing.
- One gap stays in item 4 until a real store exists: the staff role lives in a store of its own, so a role taken away after the last question and before the write is not seen. That is normally milliseconds, but nothing limits the time, and for a lift it includes ending every member's session. For the approver the same holds for account and sessions. For the person who asked it closes when `platform_admin` is only taken away in the two-person way of answer A and that also ends their sessions, because the write asks for those. For the approver the real store must ask inside the write too (ADR-0129).
- The three questions above: any member may leave with a single-use ticket and their own id, which needs a second factor; the last owner may not. There is no hold by one admin. A suspension takes a reason; a lift takes none.
- Roles in a tenant, beyond the text of this ADR (Proposed with it): `check_role_grant` and `check_role_removal` follow items 2 and 3, with a ticket for each change, and only an owner gives or takes the owner role. Taking a role ends the person's sessions in that tenant. Nothing writes a tenant's role store yet; what must hold first is above.
- Taking a staff role away, also beyond the text (answer A): `remove_staff_role` needs one `platform_admin` with a ticket, refuses `platform_admin` itself, and ends that person's sessions. The log gets the intent first; if the result is incomplete it says whether the role is left and the sessions are ended. No role store in the product offers the removal, so it refuses today; the staff-role ADR (Q-225 (b)) brings one.
- Refused until decided: any staff role other than `platform_admin` (Q-225 (b)); taking `platform_admin` away (answer A); switching off a person's account (answer B).

## Supersedes
None. Extends [ADR-0007](ADR-0007-identity.md) (Accepted). Depends on [ADR-0047](ADR-0047-mfa-design.md) F2.
