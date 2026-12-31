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
2. **Who approves.** Nothing changes: a second, different owner or admin approves. Identity's checks ask the person who starts, with a single-use ticket. The approval is asked for and checked in the role store, inside its write (ADR-0087 section 3, steps 1 and 2).
3. **What else stays.** Nobody changes their own roles. No agent or model starts or approves. The payload is bound by hash. A company with one owner and nobody else who may approve can change no role; what helps it is open ([Q-975](../open-questions.md)).
4. **What this amends.** Only who starts, in ADR-0060 item 6 and ADR-0087 section 3, and only for the roles of a person. Permissions, a tenant's limits and an agent's limits under `AP-PERM-01` are still started by an owner. The texts of the two records are not edited.

### Four member rules answered with it
5. **Taking access away works also while the roles cannot be read.** That is signing somebody else out, pausing or removing them, leaving, and ending a support visit of ours. ADR-0060 item 9 stays in force. For this, identity keeps a second list of owners and admins before the first real customer. What the list holds, how old it may be and how it protects the last owner is for a record of its own by both founders ([Q-1032](../open-questions.md)). The code does not do this yet: it refuses (IDN-012).
6. **Whole company only.** An owner or admin of one branch has no say in roles. As built for the person who starts; the role store has to ask the same of the person who approves.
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

Not asked as a question of their own, and part of what a founder reads here: that only an owner starts a change of an owner role or about an owner (point 1), that the person who approves needs a role for the whole company too (point 6), and that two admins together can make a third person an admin without an owner (Consequences).

## Alternatives rejected
- Only an owner starts, as the two records say. It was the advice given to both founders; with it an owner has a part in every change of roles. Both chose otherwise.
- An admin changes roles alone, without a second person. ADR-0060 item 6 asks for two, and the question to Eldon kept that.
- Edit the two Accepted records: an accepted record is amended by a new one (AGENTS.md).

## Consequences
- Easier: a company whose owner is away can still give a new employee a role, if an admin and one more owner or admin are there.
- Harder: two admins who act together can make a third person an admin, and no owner is asked. An owner can take it back. They cannot give or take an owner role.
- To follow, once this record is Accepted and before a role is written: the "Initiator" column of `AP-PERM-01` in the action policy table; the initiator check of the role store (ADR-0087 section 3, step 1), SEC-024; and the executable copy of the row in `apps/engine/change_engine/change_engine/guarded_apply/action_policy_enforcer.py`, whose group for "owner" already holds `tenant_admin`, for the whole row and so also for limits.
- The role store must not rely on identity's check alone for who starts: it reads the roles of both people again inside its write (ADR-0087 section 3, step 2).
- No plan row names the second list of point 5. SEC-024 (the role store) and SEC-026 (identity) are the nearest.

## Supersedes
None. Amends [ADR-0060](ADR-0060-role-assignments-in-regional-store.md) item 6 and [ADR-0087](ADR-0087-regional-role-assignment-store-design.md) section 3, for who starts a change of a person's roles.
