# ADR-0159: Who sees the members, invites and roles of a company

Status: Proposed
Owner: eldon
Approved by: pending. Needs Eldon's line-by-line read (ADR-0031), a security review with another model (RULES 42) and the partner's read, because the routes are registered in the partner's lane.

## Context
The settings screen "Users and roles" (WEB-010, #927) runs on sample people. The control plane already holds the real answer: memberships and invites in the identity core (ADR-0007), and roles through the company's role store that identity reads on every request. No route gives it to the browser, and no decision says who may read it. Changing a role is a different matter: the store that would take the change does not exist (ADR-0060 item 15, ADR-0087 Proposed).

## Decision
1. **One reading route.** `GET /v1/members` answers with the people, the open invites and the roles of one company. Shape, refusals, limits and a worked example: [contracts/member-routes.json](../../contracts/member-routes.json), which the Python tests and the web tests both read. The code is `services/control-plane/members/`.
2. **Who.** An owner or an admin of that company, as identity's `is_owner_or_admin` says from the company's own role store at that moment. This is the same circle that may end a member's access (ADR-0118). It must be a live human sign-in with a second factor. Everybody else gets a refusal (`MBR-001`) and no name, address or count. Staff accounts, services and agents are refused.
3. **Which company.** The one the verified token names. The route takes no company, role or person from the request.
4. **What is shown is true, or nothing is shown.**
   - A person is `active`, `suspended`, or `closed` when their account is switched off or gone. Someone who has left has no membership row and is off the list at once.
   - An invite is shown while it still lets someone in: not used and not ended, by the rule of `InviteService.accept`. That includes invites whose sender has left, and the screen says so. Owners and admins see the whole address, so that they notice an invite sent to a wrong one. A hidden sign or an unusual space in an address makes it another address, so it is shown as � (U+FFFD).
   - The roles come from the Blueprint that is applied now, with department and scope. A role that a person holds and the Blueprint does not have is shown as unknown.
   - If one part cannot be read, or a list is longer than the limit, the answer is `MBR-002`. A list is never cut.
   - Names and labels lose signs that hide or reorder text. A name, label or address over its limit ends in an ellipsis.
5. **What leaves.** No person id, company id or invite hash. `ref` (`m1`, `m2`) names a person inside one answer only.
6. **Log.** Each read and each refusal is one entry in identity's audit log (`member.list`), written before the answer. Without the entry there is no answer. A caller whose token is not verified is logged without a person or a company, so nobody writes into another company's log. A verified sign-in without the second factor is refused and logged with both, so the company sees the try. Entries hold no names and no addresses.
7. **Changing a role is refused for everybody (`MBR-003`).** `POST /v1/members/role-changes` checks the right, writes the log entry and refuses. What is missing before it can do more:
   - the role store itself, the only place a role may be written (SEC-024; ADR-0087 must be accepted first);
   - the approval by two people (ADR-0060 item 6: an owner asks, a different owner or admin approves, nobody for themselves; Q-975);
   - the step-up, last-owner and log rules (`check_role_grant` and `check_role_removal` of ADR-0118, SEC-026, open in #1002, #1020 and #1046);
   - the sync to the engine user (ERP-008).
8. **The screen.** The real port is off unless the build sets `NEXT_PUBLIC_MEMBERS_LIVE=1`. With it the screen shows only what the server answered, and the server's refusals. The sample people stay for tests and the demo. The menu entry is shown to a role that is an admin or the owner. It hides, it does not protect.

## What the gateway must do (partner's lane)
Register the two routes of the contract. For each request: match the host to the company, verify the session's token with `IdentityService.verify_customer_token(token, company)`, pass the claims to `MemberRoutes`, and return its status and body unchanged with `Cache-Control: no-store`. Browser header checks and rate limits per person and per company as for the other read routes (ADR-0126 items 4 and 7); one read asks the role store once per member.

## What the stores must do
- The identity store answers every invite of one company (`invites`). `Repository` has no such method yet; it belongs there once the open changes to that file (#1002, #1020, #1046) are merged.
- The applied Blueprint of one company (`blueprint`), the same reader the other read routes need (ADR-0126 item 2).
- A real role store (SEC-024). It should answer the roles of all members in one read.

## Founder answers
On each of these four points: Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Recorded 2026-12-25, when the points came up. Partner: pending.
1. Only owners and admins read the list (item 2).
2. They see the whole address of an open invite (item 4).
3. A role change takes two people (ADR-0060 item 6). The details are settled in SEC-024 (Q-975).
4. Withdrawing an invite is there before any real invite is sent (SEC-026).

## Open: a company with one owner and no admin
With two people needed, such a company can change no role at all, not even to name its first admin. Nothing is decided here. Recommended for SEC-024 to weigh, one of these:
- the owner alone, with the second factor and a waiting time;
- a second person at our support.

Both would change rules that are settled today: a sole owner never approves their own permission change (Q-41, and row AP-PERM-01 "no fallback" in the [action policy table](../security/action-policy-table.md)), and staff have no write access to roles (ADR-0060 item 6). So either needs a new answer from both founders.

## Alternatives rejected
- **Let every member see the list.** Nobody asked for it, and invites carry addresses of people outside the company.
- **Leave out what cannot be read.** A list with a person missing would tell an owner that someone has no access who has it.
- **Show people who left.** The control plane keeps no such list, only log entries. A separate view on the log can come later.
- **Send person ids for a later role change.** The role store has its own references per company (ADR-0060 item 14); a global id would let someone match people across companies.

## Consequences
- An open invite cannot be withdrawn: identity has no method for it. The screen makes this visible. It needs one in SEC-026 before invites are sent for real.
- What each role may see and do is not on the real screen yet. It needs the applied Blueprint and its tools in the browser.
- Two reads a moment apart can differ: the parts are read one after the other, not in one snapshot.

## Supersedes
none
