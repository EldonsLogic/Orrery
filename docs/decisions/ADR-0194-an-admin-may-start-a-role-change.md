# ADR-0194: An admin of the whole company may start a role change too (amends ADR-0060 item 6 and ADR-0087 section 3)

Status: Proposed
Owner: eldon
Approved by: pending. Both founders answered the questions behind this record on 2026-12-30 (["What the founders answered"](#what-the-founders-answered)). Neither has read the record as a whole.

Plan ID: SEC-026. It touches auth and two Accepted records, so it is Tier 3: a security review by a different model or founder and both founders' yes to this text come before Accepted (RULES 42, ADR-0035).

## Context
- [ADR-0060](ADR-0060-role-assignments-in-regional-store.md) item 6 (Accepted): "Owner initiates, a second different Owner or admin approves, never self-targeted, payload bound by hash." [ADR-0087](ADR-0087-regional-role-assignment-store-design.md) section 3 (Accepted) has the role store check that the "initiator is a human Owner of that tenant" and the "approver is a different human Owner or admin".
- Row `AP-PERM-01` of the [action policy table](../security/action-policy-table.md) says today: started by "Owner"; approved by "A second Owner or admin", one approval; "SOD-DIFF, SOD-NOT-SELF; no fallback"; an agent drafts only, "never even for its own role"; it expires after one hour. The row also covers permissions, a tenant's limits and an agent's limits.
- The checks of [ADR-0118](ADR-0118-session-revoke-member-removal-and-tenant-suspension-authority.md) in identity let an admin of the whole company start a role change. Nothing uses that today: no route calls the checks, no store writes roles, and every grant is refused.

## Decision
1. **Who starts.** An owner or an admin of the whole company may start a change of another member's roles. For an owner role, and for any change about a member who is an owner, it stays an owner of the whole company.
2. **Who approves.** Still a second, different owner or admin, now with a role for the whole company (point 6). The one who approves may be an admin, also for a change of an owner role: one owner and one admin can together make or remove an owner, as ADR-0060 item 6 already allows. Identity's checks ask the person who starts, with a single-use ticket. The approval is asked for and checked in the role store, inside its write (ADR-0087 section 3, steps 1 and 2). Identity does not see it, and its checks already change something before any approval: taking a role, and giving one that needs a second factor, ends that person's sessions in the company and writes on their member's row. What that means for the last owner is part of [Q-1032](../open-questions.md).
3. **What else stays.** Nobody changes their own roles. No agent or model starts or approves. The payload is bound by hash. A company with one owner and nobody else who may approve can change no role; what helps it is open ([Q-975](../open-questions.md)).
4. **What this amends.** Two things in ADR-0060 item 6 and ADR-0087 section 3, and only for the roles of a person: who starts, and that the person who approves needs a role for the whole company (point 6), which neither of the two says. Permissions, a tenant's limits and an agent's limits under `AP-PERM-01` are still started by an owner. ADR-0087 section 3a stays as it is: binding an existing seat to a person needs an owner who starts and a second person who approves, never admins alone. The texts of the two records are not edited.

### Four member rules answered with it
5. **Taking access away works also while the roles cannot be read.** That is signing somebody else out, pausing or removing them, leaving, and ending a support visit of ours. ADR-0060 item 9 stays in force. For this, identity keeps a second list of owners and admins before the first real customer. What the list holds, how old it may be and how it protects the last owner is for a record of its own by both founders ([Q-1032](../open-questions.md)). The code does not do this yet: it refuses (IDN-012).
6. **Whole company only.** An owner or admin of one branch has no say in roles. As built for the person who starts. The person who approves needs a role for the whole company too; the role store has to ask for it.
7. **The owner of a branch may leave on their own** while an owner of the whole company stays, with the code from their authenticator app. The branch may then have no owner. As built; the one who stays has to be able to sign in.
8. **Giving up one's own role takes two others:** one starts, another approves. As built in identity, which refuses it for oneself (IDN-090).

## What the founders answered
All on 2026-12-30. Eldon's answers are clicks on a button; each post says "It is a click, not a read of the code." The partner typed one letter per question. Their list says: "In each line the letter is their word, and the text after it is what the question said A or B means." The post on #1046 calls the answers "the partner's own yes to the rules below, not an approval of this pull request".

| Point | Eldon | The partner ([8231591221](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221), named again in [8231861190](https://github.com/EldonsLogic/Orrery/pull/1046#issuecomment-8231861190)) |
|---|---|---|
| 1, who starts | "An admin too" ([8230264879](https://github.com/EldonsLogic/Orrery/pull/1046#issuecomment-8230264879)). Chosen against the advice given to him, "only an owner". The question said: "A second person approves either way." | "B": an admin too, also against the advice of "only an owner" |
| 5, roles cannot be read | "Yes, all of it must work (Recommended)" ([8230324320](https://github.com/EldonsLogic/Orrery/pull/1046#issuecomment-8230324320)) | "A", one letter for these four and for answers A and B of ADR-0118; on the second list: "needs a new record of both founders" |
| 6, whole company | "No, whole company only (Recommended)" ([8230339435](https://github.com/EldonsLogic/Orrery/pull/1046#issuecomment-8230339435)) to "May an owner or admin of only one branch have a say in roles?" | the same "A" |
| 7, a branch owner leaves | "Yes (Recommended)" ([8230346317](https://github.com/EldonsLogic/Orrery/pull/1046#issuecomment-8230346317)) | the same "A" |
| 8, one's own role | "Two others (Recommended)" ([8230355954](https://github.com/EldonsLogic/Orrery/pull/1046#issuecomment-8230355954)) | the same "A" |

### Three points that no founder was asked separately
Eldon's coordinator took the first two on 2026-12-31 on Eldon's general word of 2026-12-30, for security. Eldon has not read or answered them and can change them. The partner has not answered them either.

- **Only an owner starts** a change of an owner role or about an owner (point 1): yes. As built.
- **The person who approves needs a role for the whole company** (point 6): yes. A role record says "branch" and not which one. Not built: there is no role store.
- **Two admins together can make a third person an admin** without an owner. It stays as Eldon answered on 2026-12-26: "In a customer's company, an admin can make others admins" ([8105903731](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8105903731), "Yes to all 9"). **Open for both founders:** must one of the two people be an owner when a role with admin rights is given or taken? Advice: yes, for security, because an admin can sign out, pause and remove members and let our support in. The admin could still start. The price: no admin is added while every owner is away ([Q-975](../open-questions.md)).

## Alternatives rejected
- Only an owner starts, as the two records say. It was the advice given to both founders; with it an owner has a part in every change of roles. Both chose otherwise.
- An admin changes roles alone, without a second person. ADR-0060 item 6 asks for two, and the question to Eldon kept that.
- Edit the two Accepted records: an accepted record is amended by a new one (AGENTS.md).

## Consequences
- Easier: a company whose owner is away can still give a new employee a role, if an admin and one more owner or admin are there.
- Harder: two admins who act together can make a third person an admin, and no owner is asked. An owner alone can pause or remove that person, which ends their access. Taking the role back is a change of roles and needs a second person. In a company with one owner who has removed the admins, nobody is left to approve one (Q-975). The two admins cannot give or take an owner role.
- To follow, once this record is Accepted and before a role is written: the columns "May initiate" and "May approve" of `AP-PERM-01` in the action policy table, the second because it has to ask for a role for the whole company; the role store's checks of the initiator and of the approver, whose role has to be for the whole company (ADR-0087 section 3, step 1), SEC-024; and the executable copy of the row in `apps/engine/change_engine/change_engine/guarded_apply/action_policy_enforcer.py`, whose group for "owner" already holds `tenant_admin`, for the whole row and so also for limits, and whose rule for the approver compares the names of roles and not what they hold for.
- The role store must not rely on identity's check alone for who starts: it reads the roles of both people again inside its write (ADR-0087 section 3, step 2).
- No plan row names the second list of point 5. SEC-024 (the role store) and SEC-026 (identity) are the nearest.

## Supersedes
None. Amends [ADR-0060](ADR-0060-role-assignments-in-regional-store.md) item 6 and [ADR-0087](ADR-0087-regional-role-assignment-store-design.md) section 3, for who starts a change of a person's roles and for the scope of the approver's role.
