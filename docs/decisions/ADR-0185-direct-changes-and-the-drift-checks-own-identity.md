# ADR-0185: Role-assignment store: direct database changes, the drift check's own identity, the staff-access lines and the shared readers

Status: Proposed
Owner: partner
Approved by: pending (Tier 3: auth, tenancy and secrets; a security review by a different model under RULES 42, then both founders). Written by Claude Opus 5.5 under the split both sides agreed on #950 ([comment 8205387132](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8205387132), [comment 8205434105](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8205434105)). Fix round 1 answers our first read (review 6554039346) and the read on Eldon's side (review 6554056567). No founder has read it.

Plan ID: SEC-024 (Eldon's row; this text is the partner side's share of the papers its build part waits for). Text only: no code, contract or Blueprint change.

## Context
[ADR-0087](ADR-0087-regional-role-assignment-store-design.md) is Accepted and leaves points "Open before the build" (line 136). This record answers the ones the #950 split gave us and names whose the others are. Line numbers are those of `main` at 85a87581f.

| Asked where | What it asks (operative words) | Answered where |
|---|---|---|
| ADR-0087:136 item (1); :195 ("It does not meet it, and does not supersede it, for: ..."); ADR-0060:36 item 13 | "ADR-0060 item 13 for every direct change that section 6 lists as not caught"; item 13: "Any direct change to the store's data outside the write service must be detectable" | Decision 1 |
| ADR-0087:136 item (2); :247 P5; :168 | the last drift time and mark, "what the drift check keeps across its own restart, its identity and grants, and how the build tells a key or read error from a mismatch" | Decision 2 |
| ADR-0087:195; Q-984 (30)(f) | "how the build tells such a false alarm from a mismatch ... are set before the build part" | Decision 2.5 |
| ADR-0087:136 item (6); :251 | the staff-access line "in the same step as the action", "which identity writes the line of a break-glass action", "append-only", whether a migration or a pin-set change "counts", who "may read that log" | Decision 3 |
| ADR-0087:205 | "who or what makes this comparison is open before the build, since only the two founders may read that log" | Decision 3.6 |
| ADR-0087:201, :251; ADR-0038:49 item 16 | the store's shared readers "in ADR-0038 residual risk 4"; item 16: "lists every secret read by a service that serves more than one tenant ... states what its compromise exposes" | Decision 4 |
| ADR-0087:136 item (3) | the abort step of a prepared sink entry | Eldon's side: ADR-0184 (Proposed, #1185); 1.4 and 1.5 point to it |
| ADR-0087:136 items (4), (9) | end of the D1 duty; the follow-ups of 2026-12-03 | both founders (questions 1 and 2 of comment 8205387132) |
| ADR-0087:136 items (5), (7), (8), (10) | items before implementation; KMS values marked UNVERIFIED; the engine acting without the gateway; threat rows | secrets rows S28 to S52: #1179; read and write contract: Eldon's side; KMS, engine paths and the ADR-0040 step: [sec-024-key-services-paper-check.md](../security/sec-024-key-services-paper-check.md) |
| ADR-0087:136 item (11) | the 15-minute interval | "does not hold the start of the build"; nothing here |

Founder questions 1 to 7 of comment 8205387132 are not answered here. Where a decision depends on one, it says "waits for both founders" and gives the recommended answer. Supersedes lists every change to ADR-0087 with its line and says whether it is stricter; where that is not shown, it says so.

## Decision

### 1. Direct changes the drift check misses (ADR-0060 item 13)
1.1 **Decided already.** ADR-0087:195 meets item 13 "for `assignment`, `assignment_history`, `tenant_version`, `member_binding`, `member_state`, `tenant_state`, `bootstrap_marker` and every `owner_recovery` and `freeze_lift` row that is not `refused`". Not met: the same-version replay of a step with no history row; a `refused` row; `applied_approval`, `applied_revision`, `tenant_blueprint_roles`; `founder_pin_set` between two acceptances; an older signed drift time put back; "every other record of the store that this section does not name (the outbox and the store's tombstone among them)".

1.2 **Options.** (a) One more signature or comparison per table: every new table is open by default. (b) **Recommended: one rule for every record** (1.3 to 1.9). (c) In addition to (b), the database server's own audit (1.10): defence in depth, never the only check. **Recommended: (b) with (c). Waits for both founders** (question 4: close the gap before the first version; recommended yes).

1.3 **Signed set, step counter and digest.**
- The writer-signed set of ADR-0087 section 6 also covers `applied_approval`, `applied_revision`, `tenant_blueprint_roles`, every `refused` `owner_recovery` and `freeze_lift` row, and every column of the outbox, its delivery status included. So `mark_outbox` re-signs.
- Schema test: every per-tenant table is in the signed set or on this list with its own rule: `assignment_history` (hash chain and anchor, ADR-0087 section 8), the audit records (their hash chain, ADR-0087 section 7; they carry the attempt ids of ADR-0184 1.2), the store tombstone (1.9) and the drift-time row (1.6). A table on neither fails the test and cannot be built.
- `tenant_version` gets `step_seq`, inside the set signature. It rises with every step that re-signs the set, for the tenant's whole life; a number whose entry was aborted or came too late is skipped, and no epoch, restore or abort resets or reuses one.
- The steps that move it: those of ADR-0087:195 ("every step that allocates a version, and `confirm_sync`, the timed `deny_pending` step, `rekey_blind_index`, `bump_epoch` and `set_serving`"), a refusal that writes a `refused` row, `register_roles`, `record_apply`, `precheck_apply` where it writes, `mark_outbox`, and `rebind_subject`, which therefore re-signs the set as well as the member's row set (Supersedes).
- Steps that write without re-signing because a signature is already broken or a 1.5 mismatch was found (the closes, the reconciliation steps, `bump_epoch` for that mismatch, `record_drift_run`) do not move it. The tenant stays `unreconciled` and denied (ADR-0087:195).
- The **digest** is a hash, in a fixed order, of everything the set signature covers and everything each member's row-set signature covers (`member_binding` and `member_state` included), without `step_seq`. So an older binding or key id put back at the same `step_seq` changes the digest.

1.4 **Entries in the sink.**
- The sink is the log of [ADR-0184](https://github.com/EldonsLogic/Orrery/pull/1185) (Proposed; read at `ad1db8e5`). Every entry that belongs to a commit is prepared, committed and confirmed there. It carries an attempt id and names the attempt before it. The writer reads back before it commits and after a lost answer, and continues from what it finds. What counts, what came too late, who may abort, and which host may be used are decided there (ADR-0184 sections 1 to 3). This record adds three fields to each entry: `step_seq`, the digest, and the `(step_seq, digest)` the step builds on.
- A step that re-signs takes a new `step_seq`, one above the highest of the tenant in the sink, skipped numbers included. A step that writes without re-signing keeps the number and is marked so; such an entry is never R (1.5). An entry that moves `step_seq` counts only when its number is above every number of the tenant.
- **No re-sign without a prepared entry, and no exception.** While the sink cannot take an entry, every step that would move `step_seq` is refused as unavailable, before it verifies anything.
- The timed `deny_pending` step must still deny then. The writer writes a **hold** into the tenant's drift-time row (1.6), not into the signed set, carrying the time it replaced. A hold denies every read of the tenant at once, as a mark does (ADR-0087 section 6). A hold is never written over a mark, and a mark replaces a hold. While the narrowing is due, the writer writes the hold again on every pass if it is missing. When the sink is back, the writer runs 1.5. If it passes, the writer runs the `deny_pending` step with its entry and puts back the time the hold replaced, never a newer one. If it fails, 1.7 applies and the hold stays. While a hold stands, `record_drift_run` writes no new time and `set_serving` is refused, so the due `deny_pending` step always runs first.
- The clock after which extra access "cannot be removed from the engine" (ADR-0087 section 6, P4) pauses only while a hold denies the whole tenant. That is ADR-0087:184's own condition, a denial. Otherwise it runs, so a member denied before the outage may get the tenant fenced; it then reopens through `set_serving`.

1.5 **The comparison.** One rule, used by four callers: the writer before every step that re-signs, the writer at startup (after the head check of ADR-0087:185), `set_serving` and every drift run. The writer compares under the locks of ADR-0184 2.1. For an open attempt the drift check calls `bump_epoch`, and the writer looks again under those locks (ADR-0184 2.4). "Same state" means the same epoch, version, `historyHead` and digest.
1. Read the sink: the newest confirmed entry that moved `step_seq` (the reference, R) and the open attempts.
2. Read the store in one consistent snapshot and verify every signature: its `step_seq` s and its state.
3. Read the sink's entry that moved `step_seq` to s, if any (E).

| Found | Outcome |
|---|---|
| a signature does not verify | mismatch |
| s below R | mismatch: an older signed state was put back |
| s equal to R, same state, nothing open | match |
| s equal to R, same state, an open attempt the store does not hold | ADR-0184 2.3 and 2.4. The writer aborts its own unsaved attempt. Otherwise, on a `serving` tenant, it calls an honest `bump_epoch`: the set verifies and is re-signed, the head mismatch of ADR-0087:195. On a closed one it audits, and only the steps of ADR-0184 2.5 go on. Way out: the founders' abort, then `set_serving` (ADR-0184 section 3) |
| s equal to R, anything else | mismatch |
| s above R, E confirmed, same state, built on the confirmed entry before it | match: honest steps landed between the reads |
| s above R, E open, same state, built on R or on a confirmed entry after R | in flight: the writer confirms E (ADR-0184 2.2). An older open attempt the store does not hold is handled as in the third row |
| s above R, anything else | mismatch |
| a read fails, or ADR-0184's locks are held | not finished (drift run); refused (writer, `set_serving`) |

The store commits only after its entry is prepared, and R is read before the store. So honest writes between the reads never make a mismatch, and no case loops.

1.6 **The drift-time row.** The time, mark or hold sits in its own per-tenant row with a counter `drift_seq` inside its own signature, outside the set, so writing it re-signs nothing (ADR-0087:195).
- Each write moves `drift_seq`. Every drift run compares it with the sink, and so does the writer before it writes the row, when it can read the sink. After the commit, the writer publishes the row's newest state in one write, not prepared, so there is nothing to abort (ADR-0184 section 6). The sink takes a drift entry only above its newest one. Gaps are normal: after a crash or an outage, the next write or the startup publishes only the newest.
- A stored `drift_seq` below the sink's newest drift entry means an older time was put back. ADR-0087:195 treats a bad drift time as "a cause other than a broken set signature". So when 1.5 matches, the fence is an honest `bump_epoch`.
- An older time put back over a mark or hold that is not yet published is not seen this way. For a mark, the journal (2.6) holds the finding; for a hold, the next pass writes it again (residual: one pass).
- Residual: `assignment-read` does not ask the sink on each request, so a time put back is served until the next run or writer step reads it: one drift interval while runs finish, else the drift limit.

1.7 **Recording a mismatch.**
- As ADR-0087 section 6: `bump_epoch` on a `serving` tenant; an audit record and security event on an `unreconciled` one.
- Before any fence, `bump_epoch` repeats 1.5, the history comparison of ADR-0087:195 and the rebuild of 2.4. **If any of them fails, it re-signs nothing** (ADR-0087:195), so a replayed or edited state is never re-signed. Its entry keeps the number and is never R (1.4). Cost: that tenant waits for Q-661. Which way a fence goes is decided by the writer's own 1.5 under ADR-0184's locks, never by the caller. So a stolen drift identity can close tenants, but cannot send one to Q-661.
- Every other cause, when all three pass, fences with an honest step entry: a drift time, an open attempt, a refused receipt, extra access. The tenant returns through `set_serving`, after the founders' abort where ADR-0184 asks for one.
- Who is told: every mismatch is a security incident with tenant notification (ADR-0060:36 item 13) and goes to both founders at once.
- The fence is never delayed or re-checked first (ADR-0087:195). More than N tenants of one store fenced within an hour alerts both founders at once, so a stolen drift identity is seen; N is set in the store's runbook (ADR-0087 section 9).

1.8 **`set_serving` and restore.** `set_serving` keeps every check of ADR-0087:187 and ADR-0184 section 5, and also runs 1.5. A 1.5 difference refuses it, as ADR-0087:187 refuses "any difference or gap" ("until Q-661 is decided, such a tenant stays denied").
- A stored `drift_seq` below the sink's is no difference here. `set_serving` writes a new time above the sink's newest drift entry; ADR-0087:195 already has "a `set_serving` that passes writes a new time". It is refused while the sink's newest drift entry is a mark the store lacks, because a mark is an unrecorded finding; that is rare, and such a tenant waits for Q-661. A lost hold loses nothing: the due narrowing is in the signed set, and the writer acts on it again.
- After a restore, a point-in-time recovery or a failover, every tenant is fenced (ADR-0087:187). A tenant that lost no step passes the checks of 1.7, so its fence is honest, and the two founders' `set_serving` reopens it, as ADR-0087:187 allows.
- A tenant that lost any step waits for Q-661, a lost closing or reopening included. ADR-0184 section 5 lets those two end with `set_serving` and marks that as looser than ADR-0087:187; this record keeps the stricter rule, which ADR-0184 section 6 accepts.

1.9 **`founder_pin_set` and the tombstone.**
- `founder_pin_set` stays readable by `assignment-write` alone (ADR-0087:176). The writer compares its newest row with the sink's newest confirmed pin-set entry at startup, before every method that needs founder or staff evidence (`complete_recovery` and `complete_lift` among them), and on its own once per drift interval. A difference, or a sink it cannot read, refuses those methods. A difference is also a security event to both founders.
- Each drift run takes its tenant list from the sink, tombstoned tenants included. A sink tombstone with live store rows is already `unreconciled` (ADR-0087:210). A store tombstone with no sink tombstone, and a sink tombstone whose store tombstone and rows are both gone, are security events to both founders and the tenant is told (ADR-0060:36); nothing is served, and the sink tombstone stays the record of the deletion.

1.10 **Database audit, heartbeat, outbox.**
- The database server audits every write by every role and every change of a trigger, grant, row-level policy or audit setting, and ships the audit off-box in-country. It also sees an edit made and undone between two runs (the residual of ADR-0087:195).
- The writer writes a store-wide heartbeat row once per drift interval. A monitor alerts both founders when the heartbeat is missing from the shipped audit for N minutes (N in the runbook), so an audit that is switched off or stops shipping is seen.
- The administration role (S49) never holds the right to change audit settings (UNVERIFIED per host whether a managed database can split that right off).
- With its delivery status signed (1.3), an outbox row set to "delivered" by hand is a mismatch. An outbox row undelivered past the sync window also alerts.

1.11 **Tests.**
- A direct add, change, delete or put-back of any row of 1.3 (a `refused` row, an `applied_approval` row, an outbox delivery status) is a mismatch at the next drift run. So is the same-version state before a `confirm_sync` or a `rebind_subject`.
- **Replay, then an honest step**: the writer's comparison refuses the step and fences the tenant without a re-sign. A confirmed entry built on anything but the confirmed entry before it is a mismatch.
- Honest writes between any two reads of 1.5 are never a mismatch, and neither is an aborted attempt. An open attempt the store lacks gives an honest fence, and the founders' abort and `set_serving` reopen the tenant.
- An older drift time put back gives an honest fence. After a restore that lost no step, `set_serving` writes a new time and passes.
- With the sink down, the timed `deny_pending` step writes a hold, and the tenant is denied at once.
- A table outside 1.3's rules fails the schema test. An edited `founder_pin_set` refuses every founder method. A missing heartbeat alerts.

1.12 **Cases** (each traced with numbers in the log of fix round 2).

| Case | Outcome | Who reopens |
|---|---|---|
| older signed state put back, with or without an honest step after it | mismatch, fence without re-sign | Q-661 |
| crash between prepare and commit, of any step | open attempt not held: honest fence | founders' abort, then `set_serving` |
| crash between commit and confirm | the next step or startup confirms | nobody needed |
| lost answer from the sink | the writer reads back and continues (ADR-0184) | nobody needed |
| sink down | steps refused; a narrowing due gives a hold; runs do not finish, so the drift limit denies | by itself once the sink is back and a run finishes |
| honest writes during a run | match or not finished | nobody needed |
| restore that lost no step / lost a step | honest fence / mismatch | founders' `set_serving` / Q-661 |
| older drift time put back | honest fence | founders' `set_serving` |
| journal emptied, or a false head | security event to both founders (2.6) | nothing is closed |
| stolen drift identity | can fence many tenants (alert) or report clean runs for tenants with no writes (residual of ADR-0087:195) | founders' `set_serving` for each fenced tenant |
| database audit switched off | heartbeat alert | nothing is closed |

### 2. The drift check's own identity (P5)
2.1 **Decided already.** ADR-0087:168: "the caller is the drift check's own service identity, ... which no other service, staff member or founder holds, and the writer refuses the call from any other identity". ADR-0087:195: "The engine copy is never used to repair the store." ADR-0087:184: "The drift check does not call `build`".

2.2 **Identity (S51, #1179).** One workload identity per country store, with its own `S03` certificate (ADR-0038 item 18), never shared with another service.
- On the writer it may call only `record_drift_run` and `bump_epoch`. It never calls `assignment-snapshot.build` and never writes to the engine. **It can repair nothing.**
- It holds no signing key and no KMS use. It checks signatures with the public halves of S30 and S35, which the writer publishes through the reviewed deployment before it signs with a new key.
- A permission or login error on this identity is a security event at once.

2.3 **Database grants: a fourth role, `assignment-drift`** (Supersedes).
- It reads each tenant in its own transaction, with the tenant setting set as the other roles set it (`SET LOCAL`, ADR-0087:176), through a read-only policy of the same form (`tenant_id = current_setting('seshna.tenant')`). Both layers of ADR-0087:176 hold for it. Its tenant comes from the sink entry it is checking, never from a free value.
- `SELECT` on every column of `assignment`, `assignment_history`, `tenant_version`, `member_binding`, `member_state`, `tenant_state`, `bootstrap_marker`, `owner_recovery`, `freeze_lift`, `applied_approval`, `applied_revision`, `tenant_blueprint_roles`, the outbox, the store tombstone and the drift-time row. Every column, because the signatures cover every column: ciphertexts, blind indexes, subject HMACs and the deletion-evidence hash included. Of the audit records, only the attempt id, the version and the chain hashes (ADR-0184 1.2), not their content.
- No grant on `founder_pin_set`. No insert, update, delete or execute; it owns nothing; no human logs in with it.

2.4 **No tenant key at the drift check; the rebuild stays.**
- (a) The drift check unwraps every tenant's key: rejected, one more reader of every tenant key.
- (b) **Recommended.** `record_drift_run`, before it writes a new time, rebuilds the current set from history under the tenant's key, which the writer already holds, and compares it with `assignment`. A difference is recorded as a mismatch instead of the time. So the rebuild of ADR-0087:205 stays, run by the writer on the drift check's call (Supersedes).
- Engine comparison (taken from Eldon's side, #950 comment 8207612743, point 5): one digest of the whole live set, not one per member. The snapshot service puts a fresh random key (256 bits) into each signed snapshot. The adapter returns, for the snapshot version it applied, an HMAC under that key of every member's `(memberRef, status, roleIds, scopes)` in a fixed order, computed from what the engine enforces now, plus the count of enabled accounts that are not members. The drift check passes the answer to `record_drift_run`; the writer computes the same HMAC from its own signed set at the confirmed version, with the key the answer names, and compares. It is a match only when the versions are equal, the digests are equal and the count is zero; a different version does not finish. No key service holds a digest key, and the store keeps no digest key and no keyed digest, so a backup holds nothing to try. On any difference it reports drift, and a full `sync_members` corrects the engine (ADR-0060 item 11). Why this is at least as strict as the per-member digest of round 1: any difference ends in a full sync anyway (ADR-0087:139), so naming the member found nothing more; the count also catches an enabled engine account outside the set, which a per-member digest missed; and the expected value comes from the writer's signed set, never from the snapshot, so a forged snapshot still shows as drift. `scopes` must first be in `sync_members`.
- The adapter part is asked of Eldon's side ([paper check](../security/sec-024-key-services-paper-check.md) section 2a). Until the contract carries it, the engine comparison does not finish, and the tenant is denied once the drift limit passes.
- Open point, not designed here: a small signed permit per tenant from the store, without which a site starts no background work (paper check section 2a). Safe default until it exists: no permit, so no background work. Who writes it: Eldon's side, the contract with its own record, after ADR-0184 and this record have passed their reads; our side, the store's permit method and the gate on the site.

2.5 **Key or read error, or mismatch** (proposed for Q-984 (30)(f), a technical point).
- After the reads of 1.5, anything the rows cause is a mismatch: a missing or malformed signature, an unknown key id, a signature for another tenant or store identity, a counter behind the sink, a state digest (1.3) that differs from the sink's. An engine digest that differs is drift (2.4), corrected by a full sync, not a mismatch. New public keys arrive before use (2.2), so an unknown key id can only come from an edit.
- "Not finished" is only: the public-key source, the database, the sink, the journal or the engine cannot be reached or time out, ADR-0184's locks are held, or an entry is in flight (1.5).
- Two runs in a row that do not finish for a tenant alert both founders.
- Still open in Q-984 (30)(f): what a close does on such an error.

2.6 **Journal, restart and integrity.**
- Before it records a finding, the drift check appends it to its own hash-chained journal, in separate append-only in-country storage that is neither the store nor the sink. It records the finding at once (ADR-0087:195), also when the journal write fails: through `bump_epoch` on a `serving` tenant, through `record_drift_run` on an `unreconciled` one. The journal covers only a crash or an outage. On restart it replays the journal and retries.
- Every `record_drift_run` carries the journal's previous and new head. The writer publishes the head in a store-wide drift entry when it changed. A call whose previous head is not the last published one is still accepted. It raises a security event to both founders: an emptied, reset or lost journal, or a false head sent by a stolen drift identity. Nothing is refused for it.
- Residual: a finding the journal held and lost is missed if its rows are put back first, like a run that dies before it records (ADR-0087:195, "a change put back before then is missed"). The event shows that it may have happened. Refusing new times would recover no finding, and would close every tenant of the country until a founders' reset.
- While the journal cannot be read, no new time is written either.

2.7 **Tests.** Any writer method from another identity is refused. `assignment-drift` cannot write or execute, reads nothing of tenant B in a transaction set for tenant A, and nothing without a tenant setting. The drift check holds no tenant key, signing key or KMS use. An unknown key id is a mismatch; an honest key rotation is not. A finding journalled before a crash is recorded after the restart. An emptied journal, or a head that does not continue, raises an event and refuses nothing. A rebuild that differs from `assignment` refuses the new time.

2.8 **Failure.** As ADR-0087 section 6: a run that does not finish writes no time, and the drift limit denies the tenant.

### 3. The staff-access lines (ADR-0087 section 8)
3.1 **Decided already.** ADR-0087:205 (Q-836, option (c), both founders): one line per staff action, "kept in the customer's country, readable only by the two founders". Cases (i) to (iii) and the fail-closed rule stand. The order of the staff entries on the company's own audit chain is ADR-0092 3.3 and 6.6 (Proposed); this record does not change it.

3.2 **Same step as the action.** (a) Line, then commit: over-reports. (b) An outbox in the store: founder-only lines within reach of database administrators. (c) **Recommended.** A `started` line written outside the store before the action, with every field of ADR-0087 section 8 (i) and the action id; after the commit, a `done` line with the same id. The `done` line cannot undo the commit: when it fails, the action stands, and the founders read a `started` line with no `done` line as "possibly done". The log never under-reports, and no founder-only line sits in the store. The founders' abort (ADR-0184 3.6) is one action for each company: `started` before the order, `done` after the outcome. A missing `done` never repeats an abort.

3.3 **Break-glass: one line per action.** The identity that releases the administration credential (S49) writes a `started` line (who, the store, the time box) before it releases it, and an end line when the session closes. Each action in the session needs its own line before it starts (ADR-0087:205 (iii)). Recommended: S49 works only through an in-country session gateway that writes that line and then forwards the statement; no line, no statement. The line holds who, the statement text, and the customer or the whole store as the operator declares it, recorded as declared. What the statement then did, a function's later effects included, is seen in the database audit (1.10). Whether the chosen host allows this: UNVERIFIED; if not, the build waits.

3.4 **Append-only.** Every writer of the log (S47, the releaser, the session gateway, the pipeline and the writer's pin-set acceptance) may only insert. The log is hash-chained and exported off-box in-country, as T56 is for the audit log. Retention follows data-retention.md section 11.

3.5 **Migrations, pin-set changes and readers. Waits for both founders** (question 3).
- Recommended: yes, the deployment pipeline writes a line before it deploys a schema migration or a pin-set change to a country store: the change, a hash of it, its two approvers and the store. Nothing is deployed without it.
- The writer's pin-set acceptance writes its own line with the same hash, so the pipeline is not the only witness of its own change.
- Recommended: no service and no stand-in reads the log. Until answered, neither reads it (ADR-0087:136 item (6)).

3.6 **Who compares the KMS usage log with the staff-access log.** Until both founders answer otherwise, the two founders do it themselves; the KMS rate alarm of ADR-0087:205 stays. On Google the tenant cannot be seen in the KMS log ("AAD is not logged by Cloud Audit Logs", paper check row 6b), so there the comparison is per country store, not per tenant. A program reading counts from the log would be a new question for both founders, not answered here.

3.7 **Tests.** An action whose `started` line cannot be written does not start. A rolled-back action leaves `started` without `done`. A writer's update or delete on the log is refused. Break-glass with no line releases no credential, and a statement with no line is not forwarded.

3.8 **Failure.** As ADR-0087:205: a line that cannot be written stops or rolls back its action.

### 4. Shared readers (ADR-0038 item 16, residual risk 4)
Every identity below serves every tenant of one country store. The ids are those of #1179 (S28 to S52); "Not decided" there stays so here.

| Identity | Holds | Compromise exposes, for every tenant of the country |
|---|---|---|
| `assignment-write` | S28, S29, S30 (sign), S35, S36, S39, S40, S41, S45, S47; public halves of S37, S38, S42, S43, S48 | read and change of assignments; forged sets, times and anchors; decrypt of retained audit records (S28); re-identification of staff references (S29) |
| `assignment-read` | S31, S32 (per instance), S39 (author reading of ADR-0087:179), S41, S44 | every tenant's assignments it serves; forged replies until the instance key expires |
| `assignment-snapshot` | S34, S39 (author reading), S46 | forged `sync_members` snapshots, so the engine copy can be widened |
| any service that unwraps S39 | S10b through S39: which keys it may unwrap is Not decided | worst case allowed today: every data and backup key of every tenant of the country |
| drift check (S51) | its `S03` identity, the `assignment-drift` credential, a sink read credential, its journal; no key | every column of 2.3: ciphertext, signatures, blind indexes, subject HMACs (linkable within a tenant, not readable); findings it can withhold (residual, 1.12) |
| store administration (S49) | the server's top role, under the S06 controls | every row of every tenant, triggers, grants and row-level security (UNVERIFIED per host) |
| schema migration (S50) | issued per run | as S49 for that run |
| store backup jobs (S52) | the store's backup key | a full copy of the store, values still under each tenant's key |
| revocation-list signer (S33) | Not decided | a dumped read instance kept off the list |

Proposed words for ADR-0038, not made here (ADR-0038 is Accepted): residual risk 4 gains "the role-assignment store's services and operators (ADR-0087, ADR-0185): each serves every tenant of one country store and holds the keys listed in ADR-0185 Decision 4; a compromise exposes what that table states, for every tenant of that country".

Test (ADR-0038 item 16, "SEC-004 tests each one"): for each identity above, a call or transaction bound to one tenant cannot read, unwrap or sign for another tenant, and one with no tenant context is refused.

## Alternatives rejected
- Patching each uncaught table on its own (1.2 (a)): new tables are open by default.
- A sink copy of a mark *instead of* fencing: ADR-0087:136 records it as "not taken" (round 20). Decision 1 only adds sink entries on top.
- A late sink entry for a step that re-signed during an outage: a replay plus later honest steps would be published as honest (1.4).
- A drift check holding tenant keys (2.4 (a)), or one that repairs: the store wins, and only `assignment-write` writes.
- A program that reads the staff-access log: it would undo "readable only by the two founders".

## Consequences
- Harder: every re-signing step reads and writes the sink (two to three round trips more per step; the time is unknown and is measured before the build). A sink outage refuses every such step and denies tenants with a narrowing due. There is a fourth database role, the adapter returns a keyed digest, and the writer rebuilds each tenant once per drift interval.
- **Costs for both founders.**
  - (a) Every step that writes an entry, `confirm_sync`, `mark_outbox` and a login's `rebind_subject` among them, can be cut off between prepare and commit by a hard crash. That company is then closed until both founders sign twice: the abort, then `set_serving` (ADR-0184). How often is unknown and is measured before the build. A planned stop or deploy first lets the writer finish or abort its own attempts (ADR-0184 Consequences, failover runbook), so only hard crashes count. Until ADR-0184 is accepted no step reopens such a company, but no code is built before then either (ADR-0087:185).
  - (b) A found replay or edit keeps a company closed until Q-661 is decided. So does a restore or failover that lost any step, a lost closing or reopening included, where ADR-0184 alone would let `set_serving` end those two, and one that lost a mark (1.8). After an unclean failover every company gets a closing; a second failover that loses those closings sends all of them to Q-661.
- ADR-0087:251 asks for the tenant id in the KMS log. On Google it is not met (paper check row 6b).
- Needs, outside this record: ADR-0184 carries the three fields of 1.4 in its entries; Eldon's contracts carry `step_seq`, `scopes` in `sync_members`, the whole-set digest and the asks of paper check section 2a (the permit among them, an open point); a secrets row for the session gateway (numbers for the coordinator); the threat model names the drift check and S49 to S52 as shared readers.
- Founder questions this record waits for: 3 (staff-log lines and readers) and 4 (close the gap before the first version), both from comment 8205387132.
- Until accepted, nothing here is built. ADR-0087's refusals stand unchanged.

## Supersedes
None in whole. It fills open points of ADR-0087 (P5; Open before the build items (1), (2) and (6)). Once accepted, it changes these points of ADR-0087, for Eldon's review:
- :37 "A `refused` row writes no sink entry": it now writes one. Stricter.
- :171 `rebind_subject` "allocates no `version` and writes no sink entry": it still allocates no version, but re-signs the set, moves `step_seq` and writes a sink entry. Stricter; cost: a rebind at login needs the sink.
- :195, the signed set: wider (1.3), so `mark_outbox` re-signs; `tenant_version` gains `step_seq`. Stricter.
- :185 and :195, a sink outage: every re-signing step is refused, and the timed `deny_pending` step becomes a hold on the whole tenant (1.4). Stricter.
- :187, `set_serving`: also 1.5; a difference refuses it, and it writes a new time above the sink's newest drift entry (1.8). Stricter; cost: after a restore, a tenant that lost only steps with no version also waits for Q-661.
- :35, founder identity: the writer compares `founder_pin_set` with the sink before every founder method and once per drift interval (1.9). Stricter.
- :185, "Head matches" compares `(epoch, version, historyHead)`: also `step_seq` and the digest, through 1.5 at four callers (1.4). Stricter.
- :195, "`bump_epoch` for another cause ... re-signs it at the new epoch": only after 1.5, the history comparison and the rebuild all pass; otherwise it re-signs nothing, and its entry is never R. Stricter; cost: Q-661.
- :195, the drift time: it gains `drift_seq` and its sink entry. The writer may also write a hold into that row; a hold only denies, and its lift puts back the earlier time. A journal head that does not continue raises an event and refuses nothing (2.6). Stricter, but a second writer of that row.
- :184, the confirmation clock: it pauses only while a hold denies the whole tenant (1.4), :184's own condition for a pause. Not looser.
- :176 ("policies for the read, write and snapshot roles") and :251 ("the three store database roles"): a fourth, read-only role. **Not shown to be stricter:** it adds a reader of every column across the country's tenants, which :168 already needs but placed in no role.
- :205, "the drift check rebuilds the current set from history": the writer rebuilds it on the drift check's call. **Not shown to be stricter:** the same check, but no longer independent of the writer (a taken-over writer could forge sets anyway).
