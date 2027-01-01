# ADR-0159: Who sees the members, invites and roles of a company

Status: Proposed
Owner: eldon
Approved by: pending. Needs Eldon's line-by-line read (ADR-0031), a security review with another model (RULES 42) and the partner's read, because the routes are registered in the partner's lane.

## Context
The settings screen "Users and roles" (WEB-010, #927) runs on sample people. The control plane already holds the real answer: memberships and invites in the identity core (ADR-0007), and roles through the company's role store that identity reads on every request. No route gives it to the browser, and no decision says who may read it. Changing a role is a different matter: the store that would take the change does not exist (ADR-0060 item 15, ADR-0087 Proposed).

## Decision
1. **One reading route.** `GET /v1/members` answers with the people, the open invites and the roles of one company. Shape, refusals, limits and a worked example: [contracts/member-routes.json](../../contracts/member-routes.json), which the Python tests and the web tests both read. The code is `services/control-plane/members/`.
2. **Who.** An owner or an admin, by a role that holds for the whole company, as identity's `is_company_owner_or_admin` says from the company's own role store at that moment.
   - The store has to state the scope of each role (`RoleInfo.scope_type`, the `scope.type` of the Blueprint). A role for a branch, a warehouse, a department, own records or assigned records does not count, and neither does a role whose scope the store does not state. So an admin of one branch does not read the people and the invite addresses of the others.
   - One role has to be both. An admin of one branch who also holds a plain role for the whole company is refused.
   - This circle is narrower than the one that may end a member's access: ADR-0118 names the owner and the admins and says nothing about scope.
   - The caller is a person with a live sign-in and a second factor. Everybody else gets a refusal (`MBR-001`) and no name, address or count. Staff accounts, services and agents are refused.
3. **Which company.** The one the verified token names. The route takes no company, role or person from the request.
4. **What is shown is true, or nothing is shown.**
   - A person is `active`, `suspended`, or `closed` when their account is switched off or gone. Someone who has left has no membership row and is off the list at once.
   - An invite is shown while it still lets someone in: not used, not withdrawn and not ended, and sent by somebody who is still in the company, by the rule of `InviteService.accept` ("When an invite ends"). Owners and admins see the whole address, so that they notice an invite sent to a wrong one. Each hidden sign and each space in an address makes it another address, so it is shown as � (U+FFFD).
   - The roles come from the Blueprint that is applied now, with department and scope. A role that a person holds and the Blueprint does not have is shown as unknown.
   - If one part cannot be read, or a list is longer than the limit, the answer is `MBR-002`. A list is never cut.
   - Names and labels lose signs that hide or reorder text. A name, label or address over its limit ends in an ellipsis.
5. **What leaves.** No person id, company id or invite hash. `ref` (`m1`, `m2`) names a person inside one answer only.
6. **Log.** Each read and each refusal is one entry in identity's audit log (`member.list`), written before the answer. Without the entry there is no answer. A caller whose token is not verified is logged without a person or a company, so nobody writes into another company's log. A verified sign-in without the second factor is refused and logged with both, so the company sees the try. Entries hold no names and no addresses. If the entry of a refusal cannot be written, the refusal stands and our server log gets an error line. When a part cannot be read, our server log says which one (the people, the roles of a person or of the plan, the places, the invites) and no name.
7. **Changing a role is refused for everybody (`MBR-003`).** `POST /v1/members/role-changes` checks the right, writes the log entry and refuses. What is missing before it can do more:
   - the role store itself, the only place a role may be written (SEC-024; ADR-0087 must be accepted first);
   - the approval by two people (ADR-0060 item 6: an owner asks, a different owner or admin approves, nobody for themselves; Q-975);
   - the step-up, last-owner and log rules (`check_role_grant` and `check_role_removal` of ADR-0118, SEC-026, open in #1002, #1020 and #1046);
   - the sync to the engine user (ERP-008).
8. **The screen.** The real port is off unless the build sets `NEXT_PUBLIC_MEMBERS_LIVE=1`. With it the screen shows only what the server answered, and the server's refusals. The sample people stay for tests and the demo. On the sample people the menu entry is shown by the rule of item 2. With the real port everybody signed in finds it, and the server decides. The entry hides, it does not protect.

## What the gateway must do (partner's lane)
Register the two routes of the contract. For each request: match the host to the company, verify the session's token with `IdentityService.verify_customer_token(token, company)`, pass the claims to `MemberRoutes`, and return its status and body unchanged with the contract's `responseHeaders` (`Cache-Control: no-store`), which a test checks when the routes are registered. Browser header checks as for the other read routes (ADR-0126 item 4). Rate limits by the same limiter (ADR-0126 item 7) and lower, because one read asks the role store once per member. Proposed for each of the two routes: 10 calls per person and 60 per company in a minute. No plan row in the partner's lane carries this work yet.

## When an invite ends
Built in SEC-026, in identity; no route calls it yet.
- **Used, or its time is over,** as before.
- **Withdrawn.** Whoever may invite, and every owner or admin of the whole company, can withdraw any open invite of the company. It takes a sign-in and no ticket: it only takes away. Eldon's side said that an open invite can be withdrawn ("Yes to all 10", row 10, under the open questions below). **Open for the partner:** their answer of 2026-12-26 is general and does not name question 4.
- **The one who sent it is out:** left, removed, paused, or without an active account. The invites do not come back if that person joins again: a new membership starts with no invites.
- **The one who sent it was signed out as a stolen account:** an owner, an admin or the person ended the sessions with the reason `compromise`, or the person signed out everywhere (then in every company). The write that ends the sessions ends the invites. Each invite keeps the session version of its sender, and the write that stores one asks for it, so no invite slips in between. It counts only if that version is one the sender's row allows now: from the last such ending, or from joining, up to the version of today. Signing out everywhere also marks the time on the person, one row for all companies, and an invite counts only if its sender signed in after that. So the invites end also in a company where the sessions could not be ended, and when the companies could not be listed, and the stolen session can send no new one there. A sign-in in the very second of the mark cannot invite either (IDN-009); a new sign-in can. An ordinary sign-out leaves them.
- **The company was suspended** after it was sent, also when it is open again (below).
- **For somebody who left or was removed after it was sent,** it is no way back, whichever address of that account it went to. They need a new invite. For anybody else it still works, and that includes a second account of the same person, which identity cannot tell apart.
- Each of these is asked again in the write that uses the invite and stores the membership, which is one write. The write that stores or withdraws an invite asks whether the person who acts is still signed in.

**A new invite waits for the old roles.** Somebody who was in the company before cannot join while the role store still has roles of theirs (IDN-093), or while it cannot say (IDN-012). The invite is not used up by that, and the text says why and what to do. Both founders decided it: Eldon, 2026-12-30, by button, "Yes, it waits (Recommended)" to "Someone is removed from a company and then invited again. Should the new invite wait until their old roles are really gone?" ([8235369864](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235369864)); the partner, 2026-12-31, typed, "A as recommended for all", with this card in the list as 33 ([8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667)). Eldon was told the cost, in the words of that post: "normally a short wait (an estimate); if the person was removed while the role list was down, it lasts until the list is back; for a removed owner it can take days, with no end date, while the company is recovered from a thief." An invite lasts at most seven days, so a new one may be needed. The log of the company names who waits and for which invite, without the address; the list of open invites does not show it. Two things are left to the role store (SEC-024, [Q-1032](../open-questions.md)): it has to tell identity about roles that are held back too, and a change of roles that was approved before the removal must not be written after it. Identity asks right before its write; the two stores share no transaction.

**A suspended company.** A suspension ends every open invite of the company, and the lift brings none back: the company sends them again. Each invite keeps the company's count of suspensions and lifts (`suspension_seq`), which the store writes into it, and it counts only while that count stands. So the write that suspends the company ends them, also where a member's sessions could not be ended, and an invite used in that same moment lets nobody in. The company's own log says it in the line of the suspension (`open_invites=ended`). Support visits end in the same way ([ADR-0118](ADR-0118-session-revoke-member-removal-and-tenant-suspension-authority.md), "As built").

**What the founders answered.** The writer, a model, took these choices first and listed them in #1265. Eldon answered on 2027-01-01, by button; the posts say that these are clicks and "not a read of the code". **The partner's answers are open.**

| Question | Eldon's answer | Code |
|---|---|---|
| What happens to the open invites of a company that is suspended and reopened later | "End them (Recommended)" ([8284460867](https://github.com/EldonsLogic/Orrery/pull/1265#issuecomment-8284460867)) | changed for it: until then a lift brought them back |
| "should a person's open invites end when that person leaves the company, is removed or paused, or is signed out because the account was stolen?" | "Yes, they end (Recommended)" ([8284498537](https://github.com/EldonsLogic/Orrery/pull/1265#issuecomment-8284498537)) | as built |
| "someone left the company or was removed, and still has an older invite from before that. Should the older invite stop working?" | "Yes, it stops working (Recommended)" (the same post) | as built |
| "may any owner or admin, and anyone who may invite, cancel an open invite with just their normal sign-in, without the extra phone code?" | "Yes, no extra code (Recommended)" (the same post) | as built |

The price, as the questions named it: somebody has to send those invites again, and a person who left needs a new one. Two more answers of the same day are about signing out everywhere: ADR-0118, "Answers of 2027-01-01".

**What is left.** An invite is not ended when its sender only loses the right to invite, when a used refresh token shows up again (that ends one chain of sessions and not the account), or when a second factor is changed. That is a choice of the writer too, and no founder was asked about it yet: such an invite still lets somebody in until it ends by itself, after seven days at most, or is withdrawn. If a way to end a pause is built, it has to decide about the invites of the paused person, which are refused and not marked as ended. A removal that is refused in its last step changes nothing: the person, their sessions and their invites stay as they were ([ADR-0118](ADR-0118-session-revoke-member-removal-and-tenant-suspension-authority.md), "When an act stops halfway"). A former member who waits writes one line into the company's log with each try, until the invite ends; somebody without the invite and its address writes none. Whoever builds the route for using an invite limits the tries of one person. The list names no invite in a way that a browser could send back, so a button to withdraw needs a reference and a route of its own, with the gateway in the partner's lane.

## What the stores must do
- The identity store answers the open invites of one company (`invites`): not used, not withdrawn, not ended, and at most 1001 of them, so that an old company's ended invites are not loaded on each read. An answer of 1001 is refused, also when one of them has ended a moment ago: the store may hold more, and a list is never cut. The directory applies the rule of item 4 again. `Repository` has no such method yet; it belongs there once the open changes to that file (#1002, #1020, #1046) are merged.
- The applied Blueprint of one company (`blueprint`), the same reader the other read routes need (ADR-0126 item 2).
- A real role store (SEC-024). It has to state the scope of each role (item 2), or nobody sees the list. It should answer the roles of all members in one read.

## Open questions for both founders
These points came up on 2026-12-25. Each has a recommended option. The code follows it until both have answered; no gateway serves the route today.

**Eldon's side: the recommended option on all four, 2026-12-26 at about 23:14Z.** Both answers are "Yes to all 10", each to a table he was shown:
- "Do these ten points on email and invites stand as recommended?" ([PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8106048649)). Row 9, for questions 1 and 2: "Only owners and admins see the list of people in their company, including the full address of open invites." with "A manager who runs only one branch doesn't see it." Row 10, for question 4: "An open invite can be withdrawn, and that has to work before we send real invites." with "A wrong invite can be stopped."
- "Do these ten points stand as recommended?" ([PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8106020849)). Row 10, for question 3: "Changing someone's role takes two people." with "With one owner and no admin, nobody can change roles for now; that case is still open."

**Partner's side:** "yes for all as recommended", 2026-12-26 23:06:56Z ([PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8105856268)), a general answer that does not name these four points; their post on PR #1056 is awaited.

1. **Who reads the list?** Recommended: only owners and admins, by a role that holds for the whole company (item 2; the limit to the whole company came from the partner side's review of 2026-12-26 on PR #1056). Other option: more roles, or admins of one branch too.
2. **Do they see the whole address of an open invite?** Recommended: yes, so that they notice an invite sent to a wrong one (item 4). Other option: a part of it only.
3. **Does a role change take one person or two?** Recommended: two, as ADR-0060 item 6 says (Q-975). Other option: one owner or admin with a step-up. Nobody can change a role today (item 7).
4. **Can an open invite be withdrawn before any real invite is sent?** Recommended: yes, built in SEC-026. Other option: real invites start without it, and an invite ends by itself.

## Open: a company with one owner and no admin
With two people needed (ADR-0060 item 6), such a company can change no role at all, not even to name its first admin. Nothing is decided here. Recommended for SEC-024 to weigh, one of these:
- the owner alone, with the second factor and a waiting time;
- a second person at our support.

Both would change rules that are settled today: a sole owner never approves their own permission change (Q-41, and row AP-PERM-01 "no fallback" in the [action policy table](../security/action-policy-table.md)), and staff have no write access to roles (ADR-0060 item 6). So either needs a new answer from both founders.

## Before a company has an applied plan (WEB-011)
Roles come from the applied plan, so a new company has none until its plan is approved and applied.

**Asked, 2026-12-31:** "A new company has signed up, but its plan is not approved yet, so no roles exist. Who may open the interview, the plan and its approval?" Recommended: only the first owner, the person recorded at sign-up. Other options: everyone signed in; nobody until our team opens it.

**Eldon's side:** "Only the first owner (Recommended)", by button ([PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8263955427)). It is a click, not a read of the code. **Partner's side:** open.

What the web app does (`web/app/src/access/`): the first owner opens Home, Getting started, the chat, the plan and its approval. Everybody else in that company opens Home only, with a sentence that says why. The answer about the plan is the plan itself, or exactly `{ applied: false, firstOwner: true }` or `{ applied: false, firstOwner: false }`. Any other answer counts as failed and opens Home only. A role called `owner` in the session does not make somebody the first owner.

Built on sample companies only. No server gives this answer today, and `bootstrap_owner` ([ADR-0087](ADR-0087-regional-role-assignment-store-design.md)) is not built. The real sign-in has to bring, from the server and new for each session and each change of company:
- the verified person and company, as identity checked them;
- whether the company has an applied plan;
- whether this person is the one that `bootstrap_owner` recorded, with their second factor confirmed (`owner_enrolled`). An owner added later is not the first owner.

The servers behind the chat, the plan and the approval have to apply the same rule themselves. The menu and the pages only hide.

## Alternatives rejected
- **Let every member see the list.** Nobody asked for it, and invites carry addresses of people outside the company.
- **Leave out what cannot be read.** A list with a person missing would tell an owner that someone has no access who has it.
- **Show people who left.** The control plane keeps no such list, only log entries. A separate view on the log can come later.
- **Send person ids for a later role change.** The role store has its own references per company (ADR-0060 item 14); a global id would let someone match people across companies.

## Consequences
- A company whose owner and admin roles are all limited to a branch or a department has nobody who sees the list. No Blueprint rule asks for one such role for the whole company today.
- An open invite can be withdrawn in identity (`InviteService.withdraw`). The screen has no button for it yet ("When an invite ends").
- What each role may see and do is not on the real screen yet. It needs the applied Blueprint and its tools in the browser.
- Two reads a moment apart can differ: the parts are read one after the other, not in one snapshot.

## Supersedes
none
