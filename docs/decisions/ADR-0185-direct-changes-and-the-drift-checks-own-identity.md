# ADR-0185: Role-assignment store: direct database changes, the drift check's own identity, the staff-access lines and the shared readers

Status: Proposed
Owner: partner
Approved by: pending (Tier 3: auth, tenancy and secrets; a security review by a different model under RULES 42, then both founders). Written by Claude Opus 5.5 under the split both sides agreed on #950 ([comment 8205387132](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8205387132), [comment 8205434105](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8205434105)). No founder has read it.

Plan ID: SEC-024 (Eldon's row; this text is the partner side's share of the papers its build part waits for). Text only: no code, contract or Blueprint change.

## Context
[ADR-0087](ADR-0087-regional-role-assignment-store-design.md) is Accepted and leaves points "Open before the build" (line 136). This record answers the ones the #950 split gave us and names whose the others are. Line numbers are those of `main` at 85a87581f.

| Asked where | What it asks (operative words) | Answered where |
|---|---|---|
| ADR-0087:136 item (1); ADR-0087:195 ("It does not meet it, and does not supersede it, for: ..."); ADR-0060:36 item 13 | "ADR-0060 item 13 for every direct change that section 6 lists as not caught"; item 13: "Any direct change to the store's data outside the write service must be detectable" | Decision 1 |
| ADR-0087:136 item (2); ADR-0087:247 P5; ADR-0087:168 | "how the build keeps the last finished drift time and the mark ..., what the drift check keeps across its own restart, its identity and grants, and how the build tells a key or read error from a mismatch"; "how that identity is issued and with what grants the drift check reads the store is set with P5" | Decision 2 |
| ADR-0087:195; Q-984 (30)(f) | "how the build tells such a false alarm from a mismatch ... are set before the build part" | Decision 2.5 |
| ADR-0087:136 item (6); ADR-0087:251 | the staff-access line "in the same step as the action", "which identity writes the line of a break-glass action", "append-only", whether a migration or a pin-set change "counts", whether "a service ... or a founder's stand-in may read that log" | Decision 3 |
| ADR-0087:205 | "who or what makes this comparison is open before the build, since only the two founders may read that log" | Decision 3.6 |
| ADR-0087:201, :251; ADR-0038:49 item 16 | "to be listed with this exposure ... in ADR-0038 residual risk 4 (item 16"; item 16: "lists every secret read by a service that serves more than one tenant ... states what its compromise exposes" | Decision 4 |
| ADR-0087:136 item (3) | the abort step of a prepared sink entry | Eldon's side: ADR-0184 (not written yet). Decision 1.4 says what this record needs from it |
| ADR-0087:136 items (4), (9) | end of the D1 duty; the follow-ups of 2026-12-03 | both founders (questions 1 and 2 of comment 8205387132) |
| ADR-0087:136 items (5), (7), (8), (10) | items before implementation; KMS values marked UNVERIFIED; the engine acting without the gateway; threat rows | secrets and threat rows: #1179; read and write contract: Eldon's side; KMS, engine paths and the ADR-0040 step: [sec-024-key-services-paper-check.md](../security/sec-024-key-services-paper-check.md) |
| ADR-0087:136 item (11) | the 15-minute interval | "does not hold the start of the build"; nothing here |

Founder questions 1 to 7 of comment 8205387132 are not answered here. Where a decision below depends on one, it says "waits for both founders" and gives the recommended answer. Every recommendation below is the stricter option; none loosens a rule of ADR-0087, ADR-0060 or ADR-0038.

## Decision

### 1. Direct changes the drift check misses (ADR-0060 item 13)
1.1 **Decided already.** ADR-0087:195: "This design meets it for `assignment`, `assignment_history`, `tenant_version`, `member_binding`, `member_state`, `tenant_state`, `bootstrap_marker` and every `owner_recovery` and `freeze_lift` row that is not `refused`" Not met: the same-version replay of a step with no history row; a `refused` row; `applied_approval`, `applied_revision`, `tenant_blueprint_roles`; `founder_pin_set` between two acceptances; an older signed drift time put back; "every other record of the store that this section does not name (the outbox and the store's tombstone among them)".

1.2 **Options.**
- (a) Patch each gap on its own: one more signature or comparison per table. Every new table needs its own patch, so "every other record" stays open by default.
- (b) **Recommended: one rule for every record**, in five parts.
  - (i) **Wider signed set.** The writer-signed set of ADR-0087 section 6 also covers `applied_approval`, `applied_revision`, `tenant_blueprint_roles`, every `refused` `owner_recovery` row, and the outbox's fixed columns: its id, payload hash and the version that enqueued it. The delivery status, which `mark_outbox` writes, is left out, as ADR-0087 leaves out the other columns that steps with no history row write. A per-tenant table outside the signed set fails a schema test, so it cannot be built.
  - (ii) **Step counter.** `tenant_version` gets a step counter, `step_seq`, inside that signature. Every step that re-signs the set moves it by one: the steps of ADR-0087:195 ("every step that allocates a version, and `confirm_sync`, the timed `deny_pending` step, `rekey_blind_index`, `bump_epoch` and `set_serving`"), plus the steps that write rows newly added in (i). Those are a refusal that writes a `refused` row, `register_roles`, `record_apply`, and `precheck_apply` where it writes. `rebind_subject` also re-signs the set, so it moves the counter too. A step that writes without re-signing, because the signature is already broken, does not move it. Those steps are the closes, the reconciliation steps, `bump_epoch` for that mismatch and `record_drift_run`. The tenant then stays `unreconciled` and denied (ADR-0087:195), so nothing is served meanwhile.
  - (iii) **Sink entry.** Each step that moves `step_seq` publishes `(tenantId, epoch, version, step_seq, signed-set digest)` to the in-country sink. A narrowing step whose entry cannot be written, the timed `deny_pending` step, still commits and still denies. The tenant is then denied until the entry is written.
  - (iv) **Comparison.** The drift check reads the store in one consistent snapshot and compares its `step_seq` and digest with the sink's newest entry. A store behind the sink is a replay of an older signed state, at the same version or not: a mismatch. If the sink moved ahead after the snapshot was taken, it reads again before it calls anything a mismatch. A store ahead of the sink is a prepared entry (Decision 1.4), not a mismatch, and the tenant stays denied.
  - (v) **Drift time.** The drift time or mark gets its own counter, `drift_seq`, inside its own signature. It stays outside the set, so writing it re-signs nothing (ADR-0087:195). `record_drift_run` moves `drift_seq` and then publishes the newest `drift_seq` to the sink, in an entry kept apart from the step entries. A mark commits locally, denies at once, and is published when the sink can take it. A stored `drift_seq` lower than the sink's newest means an older time was put back: a mismatch. If an older time is put back over a mark before the sink holds that mark, the drift check's journal (2.6) still holds the finding, so the next run records it. `assignment-read` does not ask the sink on each request, so a replay of the time is served until the next run at the latest. That is the residual of ADR-0087:195 for every replay.
- (c) In addition to (b): the database server's own audit of every write by any role other than `assignment-write`, shipped off-box in-country. It catches a write whatever table it touches, but whoever holds the server's top role can switch it off (UNVERIFIED per host), so it is defence in depth, never the only check.
- **Recommended: (b) with (c).** This waits for both founders (question 4: close the gap before the first version; recommended yes).

1.3 **`founder_pin_set` and the tombstone.** Neither can sit in a per-tenant signed set. `founder_pin_set` is region-wide. The store tombstone is written in the transaction that deletes `tenant_version` (ADR-0087:210).
- Every method that needs founder or staff evidence compares the newest `founder_pin_set` row with the sink's newest confirmed pin-set entry. It refuses on any difference or when the sink cannot be read.
- Each drift run compares store tombstones with sink tombstones, and `founder_pin_set` with the sink. A difference raises a security event. A store tombstone with no sink tombstone is a mismatch. A sink tombstone with live store rows is already `unreconciled` (ADR-0087:210).

1.4 **What this needs from ADR-0184 (Eldon's side).** (b) adds sink entries for steps that allocate no version, and for `drift_seq`. ADR-0184 must say how a prepared entry of such a step is settled. Until it does, a tenant whose store is ahead of its sink stays denied (ADR-0087:136 item (3)), never served on the strength of a narrowing alone.

1.5 **Tests.**
- For each record, a row added, changed, deleted or put back by a direct write is a mismatch at the next drift run. This covers a `refused` row, an `applied_approval` row and an outbox row.
- Replaying the state before a `confirm_sync`, or before a `rebind_subject`, at the same version is a mismatch.
- An honest `mark_outbox` breaks no signature.
- An older drift time put back by hand is a mismatch. So is one put back over a mark while the sink is down.
- An honest write between the snapshot and the sink read is no mismatch.
- A new table outside the signed set fails the schema test.
- Editing `founder_pin_set` makes every founder method refuse. A store tombstone without a sink tombstone is reported.

1.6 **Failure.** A mismatch is handled as ADR-0087 section 6 says: `bump_epoch` on a `serving` tenant, and an audit record with a security event on an `unreconciled` one. When the sink cannot be read, nothing is served from the store's word alone: the step is refused or the read is denied.

### 2. The drift check's own identity (P5)
2.1 **Decided already.** ADR-0087:168: "the caller is the drift check's own service identity, ... which no other service, staff member or founder holds, and the writer refuses the call from any other identity". ADR-0087:195: "The engine copy is never used to repair the store." ADR-0087:184: "The drift check does not call `build`"

2.2 **Identity.** Recommended: one workload identity per country (an `S03` certificate, ADR-0038 item 18), never shared with `assignment-write`, `assignment-read` or `assignment-snapshot`.
- On the writer it may call only `record_drift_run` and `bump_epoch`; the writer refuses every other method from it.
- It never calls `assignment-snapshot.build` and never writes to the engine.
- It holds no signing key. It checks signatures with the public halves of the writer set-hash key and the history-anchor key (proposed ids S30 and S35, #1179). The writer publishes a new public key to the drift check through the reviewed deployment before it signs anything with that key.
- **It can repair nothing.**

2.3 **Database grants.** Recommended: a fourth database role, `assignment-drift`. ADR-0087 section 1 names three roles, so this record says openly that it adds one (Supersedes).
- It may `SELECT` the tables and columns the comparison reads in every tenant of the country store: the drift times and marks, the outbox and the tombstones included.
- It may not insert, update or delete anything, and may not execute a function. It owns no table.
- It passes row-level security only through a read-only policy for this role alone. No human logs in with it.

2.4 **No tenant key.** The comparisons in ADR-0087 section 6 must not need the tenant's envelope key.
- (a) The drift check unwraps every tenant's key to rebuild the set in clear. It would then read every tenant key of the country.
- (b) **Recommended.** It compares only what the writer signs.
  - A ciphertext is bound to its table and column (ADR-0087:179), so history and `assignment` can never be compared as ciphertext. Instead, each history row carries a writer-signed digest of that member's `(memberRef, status, roleIds, scopes)` after the step, and each member's signed row set (ADR-0087 section 6) covers the same digest. This is a schema addition (Supersedes).
  - The drift check checks that the digest of a member's newest history row equals the digest in that member's signed row set.
  - It compares the engine through the same digest, which the adapter returns over the site's shadow users at the confirmed version. On any difference it reports drift, and a full `sync_members` from `assignment-snapshot` corrects the engine, so the store wins (ADR-0060 item 11).
  - This changes the adapter and read contracts (Eldon's side): the adapter must return that digest. Until it does, the engine comparison does not finish, and the tenant is denied once the drift limit passes (ADR-0087 section 6).

2.5 **Key or read error, or mismatch.** This is proposed as part of the answer to Q-984 (30)(f), which is technical, not a founder question.
- After a consistent read (1.2 (b) (iv)), anything the row itself can cause counts as a mismatch: a missing or malformed signature, an unknown key id, a signature for another tenant or store identity, a `step_seq` or `drift_seq` behind the sink.
- "Not finished" is only a failure shown by something outside the rows: the KMS, the public-key source, the database or the sink cannot be reached, or the call times out. A check that overlapped an honest write also does not finish; the re-read of 1.2 (b) (iv) shows that overlap.
- Because new public keys reach the drift check before use (2.2), an unknown key id can come only from an edit.
- So whoever can edit a row can never choose the softer outcome.
- Still open in Q-984 (30)(f): what a close does on such an error.

2.6 **Last drift time, mark and restart.**
- The time or mark sits in its own per-tenant row, signed and bound as ADR-0087 section 6 says, with `drift_seq` (1.2 (b) (v)).
- Only `assignment-write.record_drift_run` writes it. `assignment-read`, the writer and `assignment-drift` may read it.
- Before it tries to record a finding, the drift check writes it to its own durable in-country journal. That journal is neither the store nor the sink, because an outage of those is why a mark exists. On restart it replays the journal and retries.
- While the journal cannot be read, the drift check writes no new time for any tenant, so the drift limit denies every tenant it covers. A later run that finds the rows clean never serves a tenant meanwhile (ADR-0087:195).
- If the journal is lost for good, each tenant comes back only through the two founders' reconciliation (`set_serving`, ADR-0087 section 5).

2.7 **Tests.**
- `record_drift_run`, or any other writer method, called from a different identity is refused.
- `assignment-drift` cannot write or execute anything. The drift check holds no tenant key and no signing key.
- An unknown key id in a row is recorded as a mismatch. An honest key rotation is not.
- An unreachable KMS gives a run that does not finish.
- A finding journalled before a crash is recorded after the restart. With the journal unreadable, no new time is written.

2.8 **Failure.** As ADR-0087 section 6 sets out: a run that does not finish writes no time, and the drift limit denies the tenant.

### 3. The staff-access lines (ADR-0087 section 8)
3.1 **Decided already.** ADR-0087:205 (Q-836, option (c), both founders): one line per staff action, "kept in the customer's country, readable only by the two founders". Cases (i) to (iii) and the fail-closed rule stand.

3.2 **Same step as the action.**
- (a) Write the line, then commit. A rolled-back action leaves a line, so the log over-reports.
- (b) An outbox in the store. That puts founder-only lines where database administrators can reach them.
- (c) **Recommended.** Before the action, a line `started` written outside the store, with every field of ADR-0087 section 8 (i): who, which customer, which action, the reference with its key version id, and the action id. After the commit, a line `done` with the same action id. A `started` line with no `done` line means "rolled back or unknown", which the founders treat as possibly done. The log never under-reports, and no founder-only line ever sits in the store.

3.3 **Break-glass.** The identity that releases the break-glass credential (the S06 controls, PLT-019) writes the line before it releases it. The operator never writes it. No line, no credential.

3.4 **Append-only.** Every writer of the log (the proposed S47 of #1179 and the break-glass releaser) may only insert. The log is hash-chained and exported off-box in-country, as T56 is for the audit log. Its retention follows data-retention.md section 11.

3.5 **Migrations, pin-set changes and readers. Waits for both founders** (question 3). Recommended: yes, the deployment pipeline writes a line before it deploys a schema migration or a pin-set change to a country store. The line names the change, its two approvers and the store, and nothing is deployed without it. Recommended: no service and no stand-in reads the log. Until answered, neither reads it (ADR-0087:136 item (6)).

3.6 **Who compares the KMS usage log with the staff-access log.** Recommended, on the answer "no" to question 3:
- The log store itself counts the lines per tenant and action type as they are inserted, and sends the daily counts to monitoring, with no staff account and no reference in them.
- `assignment-write`, which this comparison is meant to catch, never produces the counts.
- A program compares those counts with the KMS usage counts and alerts both founders on a difference. The founders then read the log.
- No program reads the log itself.

3.7 **Tests.** An action whose `started` line cannot be written does not start. A rolled-back action leaves `started` without `done`. A writer's update or delete on the log is refused. Break-glass with no line releases no credential. The count export carries no account or reference, and `assignment-write` cannot write to it.

3.8 **Failure.** As ADR-0087:205: a line that cannot be written stops or rolls back its action. A count export that fails alerts both founders; it is detection only and stops no action.

### 4. Shared readers (ADR-0038 item 16, residual risk 4)
Every identity below serves every tenant of one country store. The ids are the proposals of #1179. S39 to S41 are per-tenant keys that the service uses for each tenant it serves. Where #1179 marks a reader "Not decided", the row says so.

| Identity | Holds | Compromise exposes, for every tenant of the country |
|---|---|---|
| `assignment-write` | S28, S29, S30 (sign), S35, S36, S39, S40, S41, S45, S47; public halves of S37, S38, S42, S48 | read and change of assignments; forged sets, times and anchors; decrypt of retained audit records (S28); re-identification of staff references (S29) |
| `assignment-read` | S31 (to certify its instance keys), S32 (per instance), S41, S44; S39 and S40 Not decided (#1179) | read of every tenant's assignments it serves; forged replies until the instance key expires |
| `assignment-snapshot` | S34, S46; S39 Not decided (#1179) | forged `sync_members` snapshots, so the engine copy can be widened |
| drift check (Decision 2) | its `S03` identity, the `assignment-drift` credential, a sink read credential, its journal; no tenant key (2.4) | read of ciphertext, digests and signatures; findings it can withhold (ADR-0087:195, the residual of the drift check's identity) |
| break-glass releaser | S06 under its controls | as ADR-0038 residual risk 3 states |

Proposed words for ADR-0038, not made here (ADR-0038 is Accepted): residual risk 4 gains "the role-assignment store's services (ADR-0087, ADR-0185): each serves every tenant of one country store and holds the keys listed in ADR-0185 Decision 4; a compromise exposes what that table states, for every tenant of that country".

Test (ADR-0038 item 16, "SEC-004 tests each one"): for each identity above, a call bound to one tenant's per-call context cannot read, unwrap or sign for another tenant, and a call with no tenant context is refused.

## Alternatives rejected
- Patching each uncaught table on its own (1.2 (a)): new tables are open by default.
- A sink copy of a mark *instead of* fencing: both founders declined it (ADR-0087:136, round 20, "not taken"). Decision 1 only adds sink entries on top.
- A drift check holding tenant keys (2.4 (a)): it would be one more reader of every tenant key.
- A drift check that repairs: the store wins, and only `assignment-write` writes.
- A program that reads the staff-access log: it would undo "readable only by the two founders" until question 3 says otherwise.

## Consequences
- Harder: every step that re-signs writes a sink entry, history carries a digest, the adapter returns one, there is a fourth database role, and the drift check keeps its own journal.
- Needs, outside this record:
  - ADR-0184 settles prepared sink entries of steps that allocate no version (Decision 1.4).
  - The read and write contract and the adapter contract carry `step_seq` and the per-member digest (Decision 2.4; Eldon's side).
  - Secrets rows: the drift check's `S03` identity, the `assignment-drift` credential, the drift check's sink read credential and its journal (new ids for the coordinator).
  - The threat model names the drift check as a shared reader.
  - INDEX.md gains this record's line.
- Founder questions this record waits for: 3 (staff-log lines and readers) and 4 (close the gap before the first version), both from comment 8205387132.
- Until accepted, nothing here is built. ADR-0087's refusals stand unchanged.

## Supersedes
None in whole. It fills open points of ADR-0087 (P5; Open before the build items (1), (2) and (6)). Once accepted, it makes these partial changes to ADR-0087, each stricter, for Eldon's review:
- a `refused` row gets a sink entry, where rule 2 says "A `refused` row writes no sink entry";
- the steps with no history row, and `rebind_subject`, move `step_seq` and get sink entries;
- the signed set of section 6 is wider (1.2 (b) (i));
- section 1 gains a fourth database role, `assignment-drift`;
- history rows and members' signed row sets carry the per-member digest (2.4);
- the drift time and mark carry `drift_seq`, published to the sink.

None of these loosens a rule.
