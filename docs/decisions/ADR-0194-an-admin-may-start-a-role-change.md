# ADR-0194: An admin of the whole company may start a role change too (amends ADR-0060 item 6 and ADR-0087 section 3)

Status: Proposed
Owner: eldon
Approved by: the partner said yes to the whole record on 2026-12-31 ([8258661285](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8258661285)); pending: Eldon. Both founders answered the questions behind it on 2026-12-30 and 2026-12-31 (["What the founders answered"](#what-the-founders-answered)). Point 9 was written after the partner's yes: both founders answered its rule, and neither has read its text.

Plan ID: SEC-026. It touches auth and two Accepted records, so it is Tier 3: a security review by a different model or founder and both founders' yes to this text come before Accepted (RULES 42, ADR-0035).

## Context
- [ADR-0060](ADR-0060-role-assignments-in-regional-store.md) item 6 (Accepted): "Owner initiates, a second different Owner or admin approves, never self-targeted, payload bound by hash." [ADR-0087](ADR-0087-regional-role-assignment-store-design.md) section 3 (Accepted) has the role store check that the "initiator is a human Owner of that tenant" and the "approver is a different human Owner or admin".
- Row `AP-PERM-01` of the [action policy table](../security/action-policy-table.md) says today: started by "Owner"; approved by "A second Owner or admin", one approval; "SOD-DIFF, SOD-NOT-SELF; no fallback"; an agent drafts only, "never even for its own role"; it expires after one hour. The row also covers permissions, a tenant's limits and an agent's limits.
- The checks of [ADR-0118](ADR-0118-session-revoke-member-removal-and-tenant-suspension-authority.md) in identity let an admin of the whole company start a role change. Nothing uses that today: no route calls the checks, no store writes roles, and every grant is refused.

## Decision
1. **Who starts.** An owner or an admin of the whole company may start a change of another member's roles. For an owner role, and for any change about a member who is an owner, it stays an owner of the whole company.
2. **Who approves.** Still a second, different owner or admin, now with a role for the whole company (point 6). The one who approves may be an admin if an owner started, also for a change of an owner role: one owner and one admin can together make or remove an owner, as ADR-0060 item 6 already allows. Identity's checks ask the person who starts, with a single-use ticket. The approval is asked for and checked in the role store, inside its write (ADR-0087 section 3, steps 1 and 2). Identity does not see it, and its checks already change something before any approval: taking a role, and giving one that needs a second factor, ends that person's sessions in the company and writes on their member's row. What that means for the last owner is part of [Q-1032](../open-questions.md).
3. **What else stays.** Nobody changes their own roles. No agent or model starts or approves. The payload is bound by hash. A company with one owner and nobody else who may approve can change no role; what helps it is open ([Q-975](../open-questions.md)).
4. **What this amends.** Three things in ADR-0060 item 6 and ADR-0087 section 3, and only for the roles of a person: who starts; that the person who approves needs a role for the whole company (point 6), which neither of the two says; and that an owner approves when an admin starts a change of a role with admin rights (point 9). Permissions, a tenant's limits and an agent's limits under `AP-PERM-01` are still started by an owner. ADR-0087 section 3a stays as it is: binding an existing seat to a person needs an owner who starts and a second person who approves, never admins alone. The texts of the two records are not edited.

### Four member rules answered with it
5. **Taking access away works also while the roles cannot be read.** That is signing somebody else out, pausing or removing them, leaving, and ending a support visit of ours. ADR-0060 item 9 stays in force. For this, identity keeps a second list of owners and admins before the first real customer. What the list holds, how old it may be and how it protects the last owner is for a record of its own by both founders ([Q-1032](../open-questions.md)). The code does not do this yet: it refuses (IDN-012).
6. **Whole company only.** An owner or admin of one branch has no say in roles. As built for the person who starts. The person who approves needs a role for the whole company too; the role store has to ask for it.
7. **The owner of a branch may leave on their own** while an owner of the whole company stays, with the code from their authenticator app. The branch may then have no owner. As built; the one who stays has to be able to sign in.
8. **Giving up one's own role takes two others:** one starts, another approves. As built in identity, which refuses it for oneself (IDN-090).

### An owner takes part when admin rights move
9. **When a role with admin rights is given or taken, one of the two people is an owner of the whole company.** An admin may start it, and then only an owner approves. An owner may start it, and then an admin or another owner approves. Two admins together are refused. If it cannot be read whether one of the two is an owner, the change is refused.
   - **Which roles.** Every role with `isAdmin` and every owner role, of any scope, also one that the company made itself. The definition counts as it is when the role is written, and not as it was when somebody approved.
   - **What identity checks now, when somebody starts.** That this person is an owner or admin of the whole company, and that at least one owner of the whole company who can sign in is there to start or to approve (IDN-091). It asks before the ticket and again after it. If all owners are paused, or no owner's roles can be read, nobody can start a change of such a role, and the refusal ends no session. Identity does not see who approves.
   - **What the role store checks, in its write.** This amends the line "initiator is a human Owner of that tenant, approver is a different human Owner or admin, neither is the target" of ADR-0087 section 3, step 1. In its place: both are humans, two different people, neither is the target, and both hold an owner or admin role for the whole company; an owner started if it is about an owner or an owner role; and one of the two is an owner if the role has admin rights. The roles of both and of the target, and the definition of the role, are read in that write (step 2), and both people can still sign in. The rule is written as code with tests: `check_role_change_people` in `services/control-plane/identity/policy.py`. The store calls it or passes the same cases. A test that always runs in CI fails if a store says which roles a company has and nothing calls the rule.
   - **What the store needs for that and does not have in its design.** The table `tenant_blueprint_roles` (ADR-0087 section 2) keeps `role_id` and `scope_class`. It has to keep for each role as well whether it has admin rights and whether it is an owner role, from the same signed list.
   - **A role that gains admin rights later.** A new version of the company's Blueprint can give `isAdmin` to a role that people already hold. That is no change of a person's roles, so this point does not cover it. An owner has a part in it all the same: an owner starts and confirms a Blueprint change (row `AP-BPL-01`).
   - **A company with one owner.** That owner and an admin can do it together, whoever starts. With no admin there is no second person (Q-975, second question, open).

## What the founders answered
Points 1, 5, 6, 7 and 8 on 2026-12-30, point 9 on 2026-12-31. Eldon's answers are clicks on a button; each post says "It is a click, not a read of the code", the one of 2026-12-31 "Each is a click, not a read of the code". The partner typed one letter per question. Their list says: "In each line the letter is their word, and the text after it is what the question said A or B means." The post on #1046 calls the answers "the partner's own yes to the rules below, not an approval of this pull request".

| Point | Eldon | The partner ([8231591221](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221), named again in [8231861190](https://github.com/EldonsLogic/Orrery/pull/1046#issuecomment-8231861190)) |
|---|---|---|
| 1, who starts | "An admin too" ([8230264879](https://github.com/EldonsLogic/Orrery/pull/1046#issuecomment-8230264879)). Chosen against the advice given to him, "only an owner". The question said: "A second person approves either way." | "B": an admin too, also against the advice of "only an owner" |
| 5, roles cannot be read | "Yes, all of it must work (Recommended)" ([8230324320](https://github.com/EldonsLogic/Orrery/pull/1046#issuecomment-8230324320)) | "A", one letter for these four and for answers A and B of ADR-0118; on the second list: "needs a new record of both founders" |
| 6, whole company | "No, whole company only (Recommended)" ([8230339435](https://github.com/EldonsLogic/Orrery/pull/1046#issuecomment-8230339435)) to "May an owner or admin of only one branch have a say in roles?" | the same "A" |
| 7, a branch owner leaves | "Yes (Recommended)" ([8230346317](https://github.com/EldonsLogic/Orrery/pull/1046#issuecomment-8230346317)) | the same "A" |
| 8, one's own role | "Two others (Recommended)" ([8230355954](https://github.com/EldonsLogic/Orrery/pull/1046#issuecomment-8230355954)) | the same "A" |
| 9, an owner takes part | 2026-12-31, by button: "Yes, an owner (Recommended)" to "Making somebody an admin already takes two people. Must one of the two be an owner of the company?" ([8256932119](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8256932119)). The post says that this changes the answer of 2026-12-26 ("In a customer's company, an admin can make others admins", [8105903731](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8105903731)), and that Eldon was told the price: no new admin while all owners are away | 2026-12-31: "yes, the same as Eldon's answer", to "one of the two people must be an owner when admin rights are given or taken" ([8258661285](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8258661285)) |

The question that Eldon read speaks of making somebody an admin. Taking admin rights away is named in the line the partner answered and in [Q-975](../open-questions.md).

The partner's yes of 2026-12-31 is one typed line, "A for all cards as recommended". Their post lists it as "yes to both as whole records", for ADR-0118 with the additions of #1046 and for this record "with its two stricter points", and names what is still missing: Eldon's own yes to ADR-0118 as a whole. Eldon has not said yes to this record as a whole either.

### Two points that Eldon was not asked separately
Eldon's coordinator took them on 2026-12-31 on Eldon's general word of 2026-12-30, for security. Eldon has not read or answered them and can change them. The partner's yes to the whole record names them ("its two stricter points").

- **Only an owner starts** a change of an owner role or about an owner (point 1): yes. As built.
- **The person who approves needs a role for the whole company** (point 6): yes. A role record says "branch" and not which one. Not built: there is no role store.

### Taken by the writer of point 9, for both founders to change
- An admin cannot even start while no owner who can sign in is there. The answer asks only that an owner is one of the two.
- An owner role counts as a role with admin rights whether or not it has `isAdmin`, and a role for a part of the company counts too.
- Both people can still sign in at the moment the role is written. ADR-0087 has the approval count for an hour and reads the roles again, but does not say this about a person who was paused in that hour.

## Alternatives rejected
- Only an owner starts, as the two records say. It was the advice given to both founders; with it an owner has a part in every change of roles. Both chose otherwise.
- An admin changes roles alone, without a second person. ADR-0060 item 6 asks for two, and the question to Eldon kept that.
- Edit the two Accepted records: an accepted record is amended by a new one (AGENTS.md).

## Consequences
- Easier: a company whose owner is away can still give a new employee a role, if an admin and one more owner or admin are there.
- Harder: while every owner is away, no role with admin rights is given or taken. An owner or admin of the whole company can still pause or remove an admin alone, which ends that person's access. Taking a role back is a change of roles and needs a second person. In a company with one owner who has removed the admins, nobody is left to approve one (Q-975).
- To follow, once this record is Accepted and before a role is written: the columns "May initiate" and "May approve" of `AP-PERM-01` in the action policy table, the second because it has to ask for a role for the whole company, and for an owner when an admin starts a change of a role with admin rights; the role store's checks of the two people (point 9) and the two facts about a role that its table lacks, SEC-024; and the executable copy of the row in `apps/engine/change_engine/change_engine/guarded_apply/action_policy_enforcer.py`, whose group for "owner" already holds `tenant_admin`, for the whole row and so also for limits, and whose rule for the approver compares the names of roles and not what they hold for. As it stands that copy lets two admins through for a role with admin rights. It is in the partner's lane and is not changed here.
- The role store must not rely on identity's check alone for who starts: it reads the roles of both people again inside its write (ADR-0087 section 3, step 2).
- No plan row names the second list of point 5. SEC-024 (the role store) and SEC-026 (identity) are the nearest.

## Supersedes
None. Amends [ADR-0060](ADR-0060-role-assignments-in-regional-store.md) item 6 and [ADR-0087](ADR-0087-regional-role-assignment-store-design.md) section 3, for who starts a change of a person's roles, for the scope of the approver's role, and for the owner who takes part when a role has admin rights.
