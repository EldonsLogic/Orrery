# ADR-0184: Role-assignment store: how a prepared entry in the off-box log is aborted

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: auth and tenancy; a security review by a different model under RULES 42, then both founders). Written by Claude Opus 5.6 under the split both sides agreed on #950 ([comment 8205387132](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8205387132), [comment 8205434105](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8205434105)). No founder has read it. Both founders' answers so far stand in "Answers on record" below; the text changed twice after them, both on 2026-12-31. Those changes have neither founder's yes to their wording and are listed under "Changed since `89af1552`".

Plan ID: SEC-024. Text only: no code, contract or Blueprint change.

## Context
[ADR-0087](ADR-0087-regional-role-assignment-store-design.md) (Accepted) keeps, outside the store, a log of the newest state of every company (the "sink", ADR-0087 section 5; **the log** below). Each write goes in three steps: write the intent to the log (**prepare**), commit in the database, then **confirm** the entry in the log. Only then is the caller told that it worked.

If the writer dies between prepare and commit, the log holds an entry that the store does not. The company is then closed until two founders **abort** that entry. ADR-0087:185 asks for this step in a new ADR before any code of the build part: "its two founders' signatures and purpose word, its checks and its test". This is that ADR. Line numbers are those of `main` at e1810fc3b.

**The one rule of this record.** One try at one step for one company is an **attempt**. Every attempt has its own random id, in its prepared entry and, saved together with the change, in the store. The store **holds** an attempt when it has that id, and a confirm or an abort names exactly one id. Two attempts can take the same number, a counter can move on, and a message can arrive late; the id still says which attempt is meant.

An attempt is **open** while its prepared entry has neither a confirm nor an abort. **Head** means the three values ADR-0087:185 compares: `(epoch, version, historyHead)`.

| Already decided in ADR-0087 | Line |
|---|---|
| Prepare, commit, confirm; the caller is told only after the confirm | 185 |
| The store holds the open entry: startup confirms it | 185 |
| A live writer whose transaction rolled back writes a signed abort for its own entry before its next write | 185 |
| The store does not hold it and no abort exists: `unreconciled`, every read denied, until two founders abort it | 185 |
| Completing the entry instead would be a replay, which is [Q-661](../open-questions.md) | 185, 188 |
| Only `set_serving`, signed by two founders, reopens the company | 32, 187 |
| Only `assignment-write` writes to the log | 185 |
| A tenant deletion writes its tombstone first in the log, then in the store; its retry may finish it | 168, 210 |

**What an abort says.** An open attempt has no confirm, so nobody was told that the change worked. The abort says "the store does not have this change, and it will not be added". In one case the change was in force for a moment: it was committed, and a failover lost it before the confirm. A removal takes effect at the commit (ADR-0087:192). The abort itself changes no role, no binding and no other row.

## Answers on record
Eldon's answers were given by button on 2026-12-30, except the last row: that one Eldon's side took on Eldon's general word of that day ([8235789904](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235789904)), and Eldon has not read or answered it. The partner's were given in chat: on 2026-12-30 one letter per question (the letter is their word, the text after it is their side's wording of the option), and on 2026-12-31, at 09:22Z and at about 11:45Z, one sentence each for a whole list of cards, quoted in the rows it answers. A button, a letter or such a sentence is an answer to the question as asked, not a read of this record.

| Question | Eldon | The partner |
|---|---|---|
| This record as a whole, at `89af1552` | "Yes, accept it (Recommended)" ([8230212815](https://github.com/EldonsLogic/Orrery/pull/1185#issuecomment-8230212815)) | "A", yes to the whole record with its four looser points ([8231591221](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221), [review 6565079466](https://github.com/EldonsLogic/Orrery/pull/1185#pullrequestreview-6565079466)) |
| Section 7: may the program cross out a change by itself? | "Not for now, we both sign (Recommended)" ([8230200571](https://github.com/EldonsLogic/Orrery/pull/1185#issuecomment-8230200571)) | "A", "both founders sign, our program does not cross out by itself for now" (8231591221) |
| 1.2: do the seven steps write an audit record? | "Yes, write it (Recommended)" ([8235507194](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235507194)) | "A as recommended for all", 2026-12-31 ([8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667)) |
| End of section 5: does a company stay closed when the lost step only closed or reopened it? | "Keep closed, write the rule (Recommended)"; the repair rule of Q-661 is written before the first real customer ([8235597248](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235597248)) | "A as recommended for all", 2026-12-31 ([8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667)) |
| ADR-0185, more steps where a crash closes a company until both have signed twice (section 6) | "Yes, accept (Recommended)" ([8235511968](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235511968)) | "A as recommended for all", 2026-12-31 ([8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667)) |
| ADR-0185, close the ways to change role records unseen before the first version; the three fields of 1.2 serve this | "Yes, close it now (Recommended)" ([8235502020](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235502020)) | "A as recommended for all", 2026-12-31 ([8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667)) |
| ADR-0185, the three points not shown to be stricter; the third, the look under both locks during a deletion, rests on 2.1 and 2.4 | "Yes, accept them (Recommended)" ([8235633028](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235633028)) | "A as recommended for all opened cards", 2026-12-31 ([8253059538](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8253059538)) |
| ADR-0185, a line in the founders' log before a database update or a change of the founders' keys | "Yes, write the line (Recommended)" ([8235460977](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235460977)) | "A as recommended for all", 2026-12-31 ([8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667)) |
| ADR-0185, may a program or a stand-in read that log? Check 10 of 3.5 follows the answer | "No, only you two (Recommended)" ([8235468657](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235468657)) | "A as recommended for all", 2026-12-31 ([8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667)) |
| ADR-0185 1.5 and 1.9, here 1.3 and section 5: does a company stay closed when the log has lost a line that a later line points back to? | Eldon's side, on Eldon's general word, not read or answered by Eldon: "our side says A. A live company stays closed; no alarm for finished deletions whose old lines are erased on schedule" ([8252564230](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8252564230)) | "A as recommended for all opened cards", 2026-12-31 ([8253059538](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8253059538)) |

The three points and the lost line were put to the partner as cards of their own on 2026-12-31 ([8250884977](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250884977), [8252000886](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8252000886)). The first of these comments also names the six rows that the sentence of 09:22Z answers.

**Changed since `89af1552`,** the text both founders said yes to. None of this has a yes to its wording from either of them:
- 1.2: seven more steps write an audit record. 1.3: what a signature covers, a named entry that is missing from the log is a mismatch, and what the log service must offer.
- 2.5 and 2.6: the margin for a new epoch or version, and a legal hold that arrives after a tombstone. 3.5, check 10: the staff-access line has to be writable.
- Section 5: what counts as a mismatch, one rule for an entry that does not verify, the copied attempt id, and Eldon's condition on Q-661.
- Section 6: the fit with ADR-0185 as merged, and the hold while the log is down. Section 7: both founders' answer in place of the question.
- Sections 8 and 9 and Consequences: the same points as tests and costs. Supersedes: four new rows, for the seven records, the missing named entry, the earlier confirm and the tombstone; the row on the export after the confirm now points to Q-1037. The crash table: rows 2 and 6, the note above it and the last paragraph.
- **Second change, on what the partner's side asked for ADR-0185** ([8253973972](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8253973972)). 1.3: the place and the hash of a named entry, and what holds after a finished deletion. 2.5: the steps on a company closed for an entry that does not verify. Section 5: how long a naming holds, a confirm whose prepared entry does not verify, and the first and the last row of the table. Sections 1.6, 6, 8, 9, Consequences, Supersedes and the last paragraph follow. After a second model's read, seven places have one strict reading each: which company a false entry counts against, what place and hash mean, when an entry counts as erased (1.3); a tombstone that does not verify (2.6); a deleted company, the check of the log credential and the word "mismatch" (section 5). 3.9 names one limit. [Q-1041](../open-questions.md) is open for both founders. The rule on a lost line has both sides' answer (last row above); its wording has none.

## Decision
### 1. The log and the attempt id
1.1 The log is append-only and in the company's country. ADR-0087:185 also allows "a KMS-signed counter" in its place. A counter has no entry to abort, so this record takes the log.

1.2 **Attempt id.** The writer draws a new random id (at least 128 bits) for every try, a second try at the same step included. The id stands in two places: in the prepared entry, beside the numbers of ADR-0087:185, and in the audit record that the step writes in the same transaction as the change (ADR-0087:162, 199). The store holds the attempt when its audit chain has that record. This one test serves every kind of step: a role change, a closing (`bump_epoch`), a reopening (`set_serving`), a deletion. A step that writes no entry has no attempt id and saves none.

**Seven steps get a new audit record.** ADR-0087 names no audit record with an attempt id for `confirm_sync`, `mark_outbox`, the timed `deny_pending` step, `rekey_blind_index`, `register_roles`, an accepted `record_apply` and a `precheck_apply` that writes (ADR-0185 1.4). Each of them writes an entry, so each writes such a record too, in the transaction of its change.
- **Cost:** the attempt id, and one more line in the company's history for each such step where ADR-0087:199 does not already write one. A role change brings at least one such line, its sync confirmation. These lines are exported and kept like the others (1.6).
- **Without the record** an honest crash between commit and confirm looks like a change that was never saved: the store is ahead of the log, `set_serving` refuses (ADR-0185 1.5), and the company waits for Q-661.
- Both founders said yes (Answers on record).

**Three fields for ADR-0185** (its 1.3 and 1.4 define them). The prepared entry also carries `step_seq`, the digest of the state after the step, and the `(step_seq, digest)` the step builds on: the newest confirmed state, or none for a company's first step. All are known at prepare (1.5). They say which state an entry stands for, never whether it counts: a try that came too late can carry the same `step_seq` as the one that counts. An entry whose step does not sign the set again, a tombstone included, keeps the company's current `step_seq` and is **marked** so. It counts by 1.3 like any other, but it is never the newest re-signed state that ADR-0185 1.5 compares with.

1.3 **What counts.** The log keeps one order, the same for every reader, and a read sees every entry accepted before it. Every entry is signed with the store's anchor key, and the signature covers the whole entry: the company, the store identity it was written under (ADR-0087 section 6), whether it is a prepared entry, a confirm or an abort, the attempt id and every other field it carries. A prepared entry carries the attempt before it, the numbers of ADR-0087:185, the three fields and the mark of 1.2, and the fields of 1.4; a tombstone also those of ADR-0087:210; a founders' abort carries the record hash (3.6), which tells it from an abort by the writer (2.3). The prepared entry of a `set_serving` that reopens a company after an entry that does not verify also carries, under its signature, the place in the log and the hash of each such entry that its record names (section 5). An entry written under an earlier store identity still counts. Every reader applies these rules. A host may refuse such an entry itself only if it checks the signature first; otherwise it takes every entry, so that a forged one never holds the place of a real one:
- Every prepared entry also names the attempt before it: the newest prepared entry that counted for that company when the writer looked, or none for its first. Of several that name the same one, the first counts. Each later one **came too late** and counts as not written. So the entries that count form one chain for each company. An entry still counts when the one it names is missing or no longer verifies, because the writer names only an entry that counted. What counts is worked out over the whole log each time. The writer names only an entry it has seen, so a named entry that is missing from the log altogether shows that the log has lost entries. The chain is then broken, perhaps with two ends and nobody able to say which is the newest, and that is a mismatch (section 5); "After a finished deletion" below has the one exception. The region-wide pin-set entries (ADR-0087:35, 185) form a chain of their own; one left open counts as not accepted and is never aborted.
- Of several closing entries (confirm or abort) for one attempt, the first stands and the others change nothing. One of the other kind raises an alert.
- A closing entry may arrive before the prepared entry it names. The attempt is then closed from the moment its prepared entry arrives.
- An entry whose signature does not verify counts as not written. One that names a key which was never the store's does not verify. **One that cannot be checked is something else:** the log cannot be read, or the entry names a key of the store whose public half is missing (1.6). Then the writer refuses its step, the drift run does not finish, and the entry is not named.
- **Which company such an entry counts against:** every company it can be tied to. That is the company it names, the company whose log holds it where a host keeps one log for each company, and the company to which an attempt id in it belongs. One that can be tied to none counts against every company of that country, until both founders have answered [Q-1041](../open-questions.md).
- **Place and hash** of an entry: the place is the position the log itself gave it, which never changes and is never used for another entry, also after an erasing. The hash is the SHA-256 of every byte the log holds for it, the signature included.
- **After a finished deletion.** Once a company's tombstone counts and is confirmed and its store rows are gone (those ADR-0087:210 lists), an earlier entry of that company that retention has erased is no mismatch, although a later entry names it. This holds for no other company. Retention under [data-retention.md](../security/data-retention.md) may erase entries only of such a company, never a tombstone of it or the confirm of one; nothing else deletes an entry. An entry counts as erased only when the record of that erasing verifies and names it by place and hash; every other gap is a mismatch. **Open:** who erases, how that is done without a standing credential that can delete, after what time (data-retention.md names no period for this log), and the form of that record. Until that is written down, no entry is erased. Whoever designs it: an attempt's prepared entry goes together with its confirm or abort, because a confirm left alone reads as a confirmed attempt that the store lacks (section 5), and the record stays as long as the tombstone.

After prepare, the writer reads back. It commits only if its own entry counts and is not closed, so a change whose entry came too late is never saved. It answers the caller by the closing entry that stands.

**What the log service must offer:** the rules above; an accepted entry survives a failover of the log itself; no credential, the host administrator's included, can change, overwrite or delete an entry (without exception, until the erasing after a finished deletion has its design, above); it drops nothing by age or size (1.6); it gives every entry a fixed position (above) and shows which writer credentials it accepts (section 5); and it gives the drift check a credential of its own that can only read (ADR-0185 section 4). That a host's log service can do this in each country is UNVERIFIED. The hosting row proves each point by test before that host is used. A host whose log has no such positions, or does not show which credentials it accepts, cannot be used.

1.4 Every prepared entry also carries the kind of step, the time and the action id of the call, so the founders and the company can see which request did not go through. None of these is personal data.

1.5 Prepare is the last thing before the commit: every check has passed, and every row and the audit record are already written in the transaction. The audit record of a step is exported only after its attempt is confirmed, so a crash leaves no exported record of a change that was never confirmed.

1.6 **Kept for as long as the company exists:** every entry of its log, every audit record with an attempt id, and the public half of every anchor key that signed one of those entries. The checks of section 3 and `set_serving` read all of them. The entries hold ids, numbers, hashes and times. After a deletion the tombstone stays for good (ADR-0087:210), with its confirm and the public half of the key that signed them, and the rest follows [data-retention.md](../security/data-retention.md) within the limits of 1.3. A host whose log drops old entries cannot be used.

### 2. Settling an open attempt without the founders
2.1 **Two locks.** Every step that writes an entry first takes the company's **write lock**: a lock on the company's id that needs no row. It holds the lock until its closing entry stands, or until the writer's time limit. Inside it the step takes the row lock of ADR-0087:158. Both belong to one database connection and end with it. Whoever holds both knows that no earlier transaction for the company is running on that database: the store either holds an attempt or never will. A step that writes no entry takes only the row lock. A step that does not get its locks in time is refused and may be tried again; nothing is closed for that reason.

**Time limit.** At the limit the writer gives up the connection, and with it the locks. The database enforces the same limit for a writer that is cut off. So a writer that has lost the log holds up another writer's role removal only for that long. The value is set before the build. That the chosen database has such a lock and such a limit is UNVERIFIED (candidate for a PostgreSQL-class store: the session-level advisory lock); the build proves both by test.

2.2 **The store holds the open attempt:** the next step confirms it before it does anything else, and prepares nothing before that. It does so only when this is the one attempt the store has beyond the confirmed ones, and the store's head, `step_seq` and digest are those in its entry ("exactly one entry ahead", ADR-0087:185); after a deletion the store's tombstone takes their place. Older open attempts that the store does not hold were never saved, so they do not count here.

2.3 **The writer's own attempt that was not saved:** the process that made it aborts it. It must know that nothing was saved: it never sent the commit, for example because the log did not answer the prepare, or the database told it that the transaction ended without one. That stays true whatever other writers do, so this abort may be sent at any time, with or without the locks, and again until the log takes it, before the process writes for that company again. The call ends as a refused write with its own reason code, audited as ADR-0087:162 says. When the commit was sent and no answer came, section 7 decides.

2.4 **The store does not hold it, and it is not the writer's own:** on a running company the step is refused, and the writer calls `bump_epoch` at once, so the company is `unreconciled` (ADR-0087:185). Under both locks this answer is final, so there is nothing to wait for. On a company that is already closed the finding is audited, the epoch stays as it is (ADR-0087:186), and the steps of 2.5 go on.
- **Who looks:** the writer at every startup, every step that writes an entry, and every drift run. The drift check reads without the locks. For an open attempt it calls the writer, which looks again under both locks before it closes anything, so an honest write in progress closes nothing. Any other mismatch it has found is recorded at once (ADR-0087:195).
- **Until someone looks,** a running company is served its last confirmed roles: normally for the drift interval of 15 minutes at most, and every read is denied once no run has finished for 4 hours. These are the times ADR-0087:195 gives for any difference on a running store.

2.5 While an attempt that the store does not hold stays open, the writer takes only the steps ADR-0087 needs on a closed company: `bump_epoch`, the closes, the timed `deny_pending` step, `record_drift_run`, the steps of the two founders' reconciliation (the one that builds the abort record included), and the retry of a deletion (2.6). A new epoch, version or `step_seq` is always taken above the highest prepared one, an epoch and a version with the margin of ADR-0087:185 and :186 where those lines ask for it. The same steps, and only these, continue on a company closed for an entry that does not verify. Where a finding that ADR-0185 1.5 calls a mismatch also stands, the timed `deny_pending` step does not run (a hold stays, ADR-0185 1.4), and none of the others signs the set again (ADR-0185 1.7).

2.6 **Deleting a company** (`deprovision_tenant`). The tombstone in the log is the prepared entry of this step, "an equivalent two-phase scheme" in the words of ADR-0087:185 (author's reading). It is never aborted, by the writer or by founders: the way out is to finish. The provisioning service calls `deprovision_tenant` again, with the evidence hash already stored and no new signature (ADR-0087:168, 210). That call is an attempt of its own with the same tombstone; the legal-hold check runs again. The first call is refused while an attempt that the store does not hold is open. After the tombstone, no open attempt stops the retry, and the confirmed tombstone closes every attempt of that company.

**A tombstone whose prepared entry does not verify** is not finished by a retry, unless another tombstone of that deletion counts: nothing is erased, the company stays closed, and the founders decide, as ADR-0087:210 has it for a tombstone whose evidence does not verify. If a confirm of it stands, the company waits for Q-661; if none does, it is a false entry like any other (section 5). If the store's rows are already gone, ADR-0185 1.9 holds: a security event, and nothing is served.

**A legal hold that arrives in between.** If a hold is placed after the tombstone is in the log and before the store commits, the retry is refused, the tombstone cannot be aborted, and an undo is refused as well (ADR-0087:210). Nothing is erased, and the company stays closed until the hold ends; then the retry finishes the deletion.

### 3. The founders' abort
3.1 **Method.** `assignment-write.abort_entry(tenantId, abortRecord, signatures)`, one step of the reconciliation procedure, under the break-glass controls of ADR-0087 section 8 (two founders, time box, company notified). `assignment-write` carries it out. No founder, staff member or other service writes to the log.

3.2 **The abort record.** The writer builds it in a step that changes no role and shows it to both founders. It holds a new random record id, the company, its current epoch, the store identity (ADR-0087 section 6) and **every** open attempt of that company that the store does not hold, each with its id, kind of step, numbers, `historyHead`, time and action id.

There can be more than one. Closing the company is itself a write with an entry, and it can crash too. ADR-0087:185 speaks of "exactly one entry behind"; this record reads that as "behind by open entries only" (Supersedes).

3.3 **Who signs.** Two distinct founders, counted by founder id, each with a pinned key (ADR-0087:35). An identity-signed statement never counts. An active stand-in counts only in that founder's place.

3.4 **What they sign.** `("abort_entry", tenantId, epoch, abort record hash, signedAt)`. `abort_entry` is a new purpose word, so this signature is valid for no other step and no other signature is valid here (ADR-0087:39). It is at most one hour old by its signed time, and never ahead of database time, as for `set_serving` and `correct_store`.

3.5 **What is checked,** under both locks, all of it by the writer itself. Any failure refuses the whole call and is audited with its reason code.

| # | Check | Why |
|---|---|---|
| 1 | Both signatures, as 3.3 and 3.4 | one founder, or one stolen key, is not enough |
| 2 | The writer builds the record again and it is the same, except its id | nothing changed since the founders looked |
| 3 | The company is `unreconciled` (the one exception is 3.9) | the way back always ends in `set_serving` with all its checks |
| 4 | The store holds none of the listed attempts | a change that was committed is confirmed, not aborted |
| 5 | Apart from the listed attempts the store and the log agree, compared attempt by attempt and version by version over the whole life of the company (section 5) | a confirmed step that is lost is never hidden by an abort, nor by the closing that came after it; that company stays closed under Q-661 |
| 6 | The audit export has no accepted record of a listed attempt | the export follows the confirm (1.5), so such a record shows that a confirm is missing from the log, which is Q-661 |
| 7 | The audit chain, the writer-signed set and every member's signed row set verify (ADR-0087 sections 6 and 7) | on edited rows nobody can say what the store holds |
| 8 | No tombstone in the store or the log | a deletion is finished, not aborted (2.6) |
| 9 | No outcome record exists for this record id | an order is carried out once |
| 10 | The log and the audit export can be read and written, and the staff-access line can be written (no program reads that log, ADR-0185 3.5) | what cannot be checked or recorded is refused |

3.6 **Order of the steps.**
1. Take both locks and run the checks.
2. Write the staff-access line of each signing founder (ADR-0087 section 8) and the audit record `abort_ordered`, in a transaction of their own, and export the audit record. It holds both founders' staff references, the record hash and the listed attempt ids.
3. Append one abort entry for each listed attempt to the log. Each names the attempt id and the record hash.
4. Write the outcome record, export it, and release the locks. The outcome is `done` when the log shows an abort standing for every listed attempt. Otherwise, also when a late confirm came first, it is `unknown`, and names those that are aborted.

This is the pattern [ADR-0092](ADR-0092-audit-chain-format-tenant-scope-head-anchor.md) (Proposed) sets for staff and break-glass actions in 4.4 and 6.6: the order is on record outside the store before the act, and every order ends in exactly one outcome. Once that record is accepted, its entries on the platform's own chain are written too.

3.7 **What it leaves alone.** It allocates no version, writes no history row, re-signs nothing and moves no epoch, so it needs no prepared entry of its own. It never sets `serving`: `set_serving` stays a second step with its own signatures and purpose word.

3.8 **After the abort.** The company is told which request about who has which role is not in the system, with its time and action id, and that it must be asked for again. The notice also says that the change may have been in force for a short time before a failure lost it. Nothing is replayed.

3.9 **A company whose very first write crashed** (`bootstrap_owner`). There is nothing to mark `unreconciled`. While that attempt is open, `bootstrap_owner` is refused for that company. The abort is accepted when the store has no `tenant_version` row and no tombstone for the company, and the log has no confirmed attempt. This takes the place of checks 3 and 5 and of the signed sets in check 7. Audit records of refused calls and of the order itself may exist. The epoch signed is the entry's own. The write lock needs no row (2.1), so an abort signed while the first write is still running waits or is refused. Then `bootstrap_owner` may run again with every check it has today. **Known limit:** an entry that does not verify and counts against a company before its first Owner exists has no way out. `set_serving` needs rows that are not there, and `bootstrap_owner` stays refused, so that company id stays closed.

### 4. After a crash
The two tables at the end go through every crash point and every late message. The rules behind them:
- The writer never finishes an ordered abort by itself after a restart. It reads the log under the locks, writes the missing outcome (3.6), and waits for new signatures if an attempt is still open.
- An abort entry of that order can still land after the outcome. It counts: both founders signed it, and its attempt was never saved. The outcome says only what was aborted when it was written, so the two agree.
- An order or an outcome that a failover lost from the store is read from the export. `set_serving` is refused while an order has no exported outcome.

### 5. What the head check and the drift check see
The rule is ADR-0087:185: the store matches when its head equals the newest confirmed entry and nothing is open, or when it is exactly one entry ahead and that entry is the prepared one, which is then confirmed. "Any other difference is `unreconciled`." Aborted entries and entries that came too late are skipped; an entry that does not verify is one of these differences until it is named (below).

The abort (check 5) and `set_serving` compare more than the head, because a closing repeats the version and `historyHead` of the store it closes, right or wrong. **The store and the log agree** when all three are true:
- the store holds every confirmed attempt;
- every attempt the store holds has an entry that counts and is not aborted, with the numbers and `historyHead` of the store's history;
- every version in the history belongs to one of these attempts.

**"Mismatch" in this record** is any finding that closes a company. Whether it also forbids signing the set again and waits for Q-661 follows ADR-0185 1.5, which uses the word only for such a finding and calls the others an honest fence.

**A deleted company.** Once its tombstone counts and is confirmed and its store rows are gone, ADR-0185 1.9 decides in place of this table.

| Log and store | Verdict | Way out |
|---|---|---|
| They agree, the head too, nothing is open, and every entry that does not verify and counts against the company (1.3) is named (below) | match | |
| The locks are not free: a write is under way | no verdict; the drift run does not finish and is tried again (ADR-0087 section 6) | |
| An open attempt that the store holds, and no other difference | the writer confirms it (2.2), then a match | |
| An open attempt that the store does not hold, while the store is still at the confirmed state | a mismatch | the founders' abort (section 3), then `set_serving`; a deletion whose tombstone counts is finished (2.6) |
| The store lacks a confirmed attempt of any kind, a closing, a reopening or a sync confirmation included | a mismatch; no abort helps (check 5) | Q-661; a deletion whose tombstone counts is finished (2.6) |
| The store holds an attempt or a version with no entry of its own that counts (missing, or its signature does not verify), with an entry that differs (`step_seq` and digest included, compared as ADR-0185 1.5 says) or with an aborted one; it is past the confirmed state without holding the attempt that explains it; it holds two open attempts; or an entry that counts names one that is missing from the log altogether (1.3, with its one exception after a finished deletion). For example after the log lost its newest entries, or after a restore to an aborted moment | a mismatch, and a security event if a signature does not verify; it is never confirmed afterwards | Q-661 |
| An entry that does not verify, counts against the company (1.3) and is not named (below), while every attempt and version the store holds has its own entry that counts | a mismatch and a security event | the log credential is replaced, which the program checks (below), then `set_serving` with a record that names each such entry by its place in the log and its hash |

**One rule for an entry that does not verify:** it counts as not written (1.3), and what the store holds decides. If the store holds something that is now left without an entry that counts, the company waits for Q-661, whatever else is wrong. Otherwise the last row applies, also when the false entry copies the attempt id of a real one that still stands, unless another mismatch row applies too (next paragraph).

**A confirm whose prepared entry does not verify.** A confirm that verifies and stands (1.3) makes its attempt a confirmed attempt even when no prepared entry of that attempt verifies; a store that lacks it waits for Q-661. The last row applies only when no other mismatch row does. After the abort of an open attempt it applies again: the false entry still has to be named before `set_serving` passes.

**How long a naming holds.** The prepared entry of the `set_serving` in the last row names each such entry (1.3). An entry so named is no difference for that `set_serving`, and afterwards while that `set_serving` entry counts and is confirmed. An aborted one, or one that came too late, names nothing; one cut off before its confirm is confirmed first (2.2). Naming clears only the last row of this table, never another verdict. The named entry still counts as not written, and a new entry that does not verify, a copy of a named one at another place included, closes the company again. **A naming holds only while the named entry does not verify.** If it verifies later, it is an entry like any other again and the table is read with it. One that cannot be checked (1.3) is refused, not named.

**The log credential, checked by the program.** The audit record of the finding holds the id of the log's writer credential in use at that moment, never the credential itself. A `set_serving` that names an entry is refused while the writer still uses the credential of any finding it names, or while the log still accepts that credential. If either cannot be read, it is refused too.

**The copied attempt id, here and in ADR-0185.** Both records have one condition, agreed in [8240208794](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8240208794) and written in ADR-0185 1.5 and 1.7 by #1218: Q-661 if an attempt or a version that the store holds is left without its own entry that counts, as 1.3 here decides; otherwise the company is closed with a security event, and the way out is the last row of this table. This accepts nothing unproven: the real entry still verifies, `set_serving` makes every comparison again, and both founders sign a record that names the false line.

- A mismatch closes the company: `bump_epoch` on a `serving` company, an audit record and a security event on one that is already closed (ADR-0087 section 6).
- `set_serving` also matches the founders' aborts with their orders. Every such abort entry must name an attempt that an exported order lists, and every attempt that an outcome names as aborted must be aborted in the log. Anything else is a gap, and a gap refuses `set_serving` (ADR-0087:187).
- The drift check never confirms and never aborts.

**A lost closing or reopening: one cost for both founders, here and in ADR-0185 1.8.** The stricter rule is in the table: the company waits for Q-661, which has no date, because ADR-0087:187 refuses "any difference or gap". An unclean failover closes every company, so a second one that loses those closings shuts them all. A looser rule would let `set_serving` end it: the company is closed again at a higher epoch by then, so the lost step decides nothing any more. Its price is a step in the log that the store does not have, with nothing to say what lost it. **The stricter rule holds until both founders choose the looser one**; that would change both records, and accepting this one does not choose it. Eldon chose to keep it on 2026-12-30, with the condition that the repair rule of Q-661 is written before the first real customer; the partner chose the same on 2026-12-31 (Answers on record).

### 6. Which record decides what
[ADR-0185](ADR-0185-direct-changes-and-the-drift-checks-own-identity.md) (Proposed, read as merged with #1218) covers direct database changes, the drift check's own identity and the staff-access lines. It also writes about the log. This table is the one place that says which record decides, and what ADR-0185 has to carry so that both hold together:

| Subject | Decided in | What ADR-0185 carries for it |
|---|---|---|
| When an attempt is open, confirmed, aborted or too late, and who may close it | this record; 1.3 alone decides whether an entry counts, never its number | every entry it adds that is prepared before a commit, of whatever kind, has an attempt id and names the attempt before it; the step's audit record has the id, for the seven steps of 1.2 too |
| Whether store and log match: against the newest **confirmed** entry | ADR-0087:185, as section 5 lists it | a closing that is saved while an older attempt is still open is confirmed like any other |
| Which steps without a new version write an entry, and their step counter | ADR-0185 | a number is skipped when every entry that carries it was aborted or came too late. Each such step that is cut off between prepare and commit closes the company until both founders have signed twice, and one that a failover loses is row 23 at the end; both costs are named there |
| What the host's log refuses | 1.3; for drift entries ADR-0185 | the log takes the entry of `bump_epoch` while another attempt is open; otherwise the company could not be closed. It refuses no prepared entry for its number, and a forged entry holds no number |
| What closing a company for an open attempt does to the signed set | ADR-0087:195, as for any head mismatch: the set is verified and signed again | this is no mismatch of the signed set. Otherwise check 7 refuses the abort, and every crash waits for Q-661 |
| A confirmed closing or reopening that the store lost | both, with the same rule (end of section 5) | its 1.8 |
| An entry that does not verify: what names it, and for how long | this record: the field in 1.3, the effect in section 5 | its 1.5, "Naming an entry that does not verify", says the same; which company the entry counts against, what place and hash mean, when a naming ends and the check of the credential are written here only and hold there too |
| A log that lost an entry which a later one names, and what retention has erased after a finished deletion | this record, 1.3 and section 5 | its 1.5 row 3 and its 1.9 say the same |
| The timed `deny_pending` step while the log is down | ADR-0185 1.4 | it writes a **hold** beside the drift time, which denies every read of the company. A hold has no prepared entry, so there is nothing to confirm or to abort. The step itself runs with its own entry once the log is back, after any held attempt is confirmed (2.2) |
| The drift check's identity, grants and journal, and the drift counter. An entry published after the commit was never prepared, so there is nothing to abort | ADR-0185 | the drift check may read the attempt ids of the audit records; these records have their own rule in its list of tables (their hash chain) |
| The form of the staff-access lines | ADR-0185, under ADR-0087 section 8 | the abort is one staff action for each company: `started` comes before the order in 3.6, `done` after the outcome. A missing `done` never reopens or repeats an abort: the log says what was closed |

If the two ever differ on one case, the answer that closes the company holds until both founders decide. ADR-0087 stands above both.

### 7. When no answer comes to a commit
**Answered by both founders on 2026-12-30: (b), both sign, for now** (Answers on record). Both are asked again once it is measured how often this happens and a switch to a spare database has been practised. The case and the two options:

A role change, or any other step except a deletion (the closing or reopening of a company, for example), is being saved, and at that moment the line between our program and the database drops. No answer comes. The program is still running. It connects again, looks, and the change is not there. May the program cross the change out by itself?
- **(a) Yes, when it can prove it.** It must be the same running program, on the same database as before, with nobody else able to write for that company, and with nothing else different. Two limits: never for a company's very first Owner, and only at a hosting provider where our restore drill has shown that the program notices a switch to the spare database, for every kind of switch we can try. In every other case the company closes and both founders sign.
  **Cost:** a drill shows the cases we tried. If a provider switched in a way we did not try and the program missed it, the program could cross out a change that had been saved, and in force for a moment, on the old database. The person who asked is told that the change did not go through. When both founders cross a change out, the company gets a notice that it may have been in force. Here it gets none. That providers show every switch is UNVERIFIED.
- **(b) No, both founders sign every time.** One case fewer in the program.
  **Cost:** each short break in the line at that moment can close the whole company, so that nobody there can work, until both founders have signed twice.

Choosing (a) later changes "rolled back" in ADR-0087:185 and needs its own row under Supersedes.

### 8. What an attacker could try

| Attempt | What stops it |
|---|---|
| One founder, or a thief with one founder's key, aborts alone | two founder ids (check 1) |
| Use an abort, or a closing and then an abort, to hide a confirmed change that was lost | check 5, which looks at every attempt, behind the closing too |
| Swap the company or the attempts after the founders looked | the signature names the company, epoch and record hash; the writer builds the record again (check 2) |
| Replay an old abort | the record id, the epoch and the one-hour limit |
| Write a false entry with only the log credential | it does not verify, so it counts as not written and cannot take the place of the real one (1.3). The company closes. The way out is a new credential, then `set_serving`. A thief who keeps the credential can close companies again and again, and can open none |
| Get a false entry named once and then send it again | the naming holds for one place in the log and one hash; the copy stands at another place and closes the company again (section 5) |
| Pass off lost entries as erased by retention | that counts only for a company whose tombstone counts and is confirmed and whose store rows are gone, and only for an entry that a verified record of the erasing names (1.3); every other gap is a mismatch |
| Write a false line that names no company | it counts against every company of the country (1.3), so it closes them all; [Q-1041](../open-questions.md) asks both founders whether that stays |
| Send a false tombstone to have a company erased | it does not verify, so no retry finishes it and nothing is erased (2.6) |
| Send a genuine signed entry again, or hold it back and send it later | it names its own attempt and the one before it, so it is a repeat or too late (1.3). At worst an announced change lands with nobody to finish it, and the company closes |
| Let a late commit bring an aborted change back | both locks on the same database, the first Owner's write included; elsewhere the later confirm changes nothing, and a store that holds an aborted attempt is closed (section 5) |

**What remains.**
- Whoever controls `assignment-write` with its keys can abort its own unconfirmed changes. It can already refuse or forge changes (ADR-0087 section 7), so this adds nothing.
- An aborted change may have been the removal of a person's role, and it may have been in force until a failover lost it. That person has the role again once the company is reopened, until the company asks again. The notice of 3.8 is there for that. Access can also be stopped through identity at any time, without this store (ADR-0087:196).

### 9. What the conformance test must show
The test stand-in of the store and the real store pass the same tests.
- **Every row of both tables at the end,** by stopping the writer or by holding the message back, and every row of the table in section 5. Each closed company is then taken through its way out until it is served again, or until its deletion is finished; in rows 12, 18 and 23, and after a marked closing, it stays closed.
- **Late messages.** The second table is run for a role change, a closing, a reopening and a deletion, with the same number taken by both writers. A message of one writer never closes the other writer's attempt. A tombstone that lands after an undo changes nothing.
- **Held is held.** A saved change whose confirm is missing is confirmed by the next step before that step prepares anything, the timed `deny_pending` step included, and an abort of it is refused. While the log is down, no step with an entry commits; a due `deny_pending` step leaves a hold, and the change is still held when the log is back. The same for each of the seven steps of 1.2, stopped between commit and confirm.
- **A closing hides nothing.** A store that lost a confirmed step of any kind, a closing or a reopening included, or a log that lost an entry, is still refused by check 5 and by `set_serving` after one closing and after two.
- **Locks.** While one writer works within its limit, however slowly, the other and the drift check close nothing. A writer that passes the limit loses the locks, and its transaction cannot commit afterwards. A transaction that is still running, `bootstrap_owner` included, keeps an abort waiting.
- **Checks.** Each check of 3.5 refuses on its own. For the signatures: one founder; two keys of one founder; a staff or identity signature; another purpose word, `set_serving` and `correction` included; older than one hour; ahead of database time; another company; an earlier epoch; a record used before.
- **Nothing else moves.** After an accepted abort the version, the epoch, the history and every role are as before, the company is still closed, and `set_serving` is accepted if nothing else differs. The next write takes a number above the aborted one.
- **The log.** Each rule of 1.3, a change to any signed field and a named entry that is missing altogether included, also with a forged entry sent before the real one to a host that refuses by itself, and with an entry that names one that no longer verifies. A log that lost only its newest confirm: the attempt is confirmed again. A false entry that copies the attempt id of a real one, once sent before the real one and once after it, leaves the last row of the table in section 5 as the way out; a held attempt whose only entry does not verify waits for Q-661. A log that lost only its newest abort: the company is closed until both founders have signed a new one. A company whose entries were signed with several anchor keys, one after the other, passes.
- **Naming.** After the `set_serving` that names a false entry, later runs find nothing for that entry, also when that `set_serving` was cut off between commit and confirm. The same false entry sent again at another place closes the company again. A `set_serving` that was aborted or came too late names nothing. With a false entry named, a lost confirmed step, a missing entry and a held attempt without its own entry are still refused. A confirm that verifies, whose prepared entry does not, while the store lacks the attempt: Q-661, and naming that entry does not help. A named entry that verifies later is read as an entry again. An entry with an unknown key does not verify; one with a key of the store whose public half is missing is refused and not named. `set_serving` is refused while the writer uses the old log credential, while the log still accepts it, and when either cannot be read.
- **Whose entry.** A false entry counts against the company it names, the one whose log holds it and the one whose attempt id it copies, also when these are three companies. One tied to none closes every company of the country, for as long as Q-1041 is open. Before a first Owner exists, `bootstrap_owner` stays refused.
- **A company closed for a false entry.** The steps of 2.5 go on and every other step is refused. With an older state put back beside it, the timed `deny_pending` step does not run, a hold stays, and none of the others signs the set again.
- **After a finished deletion** an earlier entry that a verified record of the erasing names raises nothing, the one that the tombstone names included. One that no such record names is a mismatch, and so is the same gap in a company with no tombstone, with an open one, or with rows left in the store. Erasing a tombstone, its confirm or an entry of any other company is refused. An attempt loses its prepared entry and its confirm together, never one alone.
- **A tombstone that does not verify,** with a confirm that stands and without one: the retry is refused and no row is erased; with another tombstone of that deletion that counts, the retry finishes.
- **The three fields of 1.2.** An entry counts although one that came too late carries the same `step_seq`. A marked closing is read back, confirmed and aborted like any other, and no comparison takes it as the newest re-signed state. A saved step whose digest is no longer the store's is not confirmed. An unmarked closing above an open attempt takes a higher `step_seq`, a marked one keeps the company's current one; both build on the newest confirmed state.
- **The live writer.** It aborts its own attempt that was not saved, and the company stays open. It aborts nothing after its own restart, or for another process.
- **No answer to the commit (section 7).** The change landed: confirmed, never aborted. It did not: never aborted by the writer.
- **A legal hold** placed after the tombstone: the retry, an abort and an undo are refused and no row is erased; when the hold ends, the retry finishes.
- **Audit.** Each abort has its order and exactly one outcome, both exported, and one that a late confirm beat is not recorded as `done`; `set_serving` is refused until then. No audit record of a change is exported before its confirm. If a staff-access line or the order cannot be written or exported, nothing is written to the log.

## Alternatives rejected
- **Tell attempts apart by epoch, version or a step counter.** Two writers can take the same number when a message is late, and a counter moves on.
- **A table of its own for the attempt ids.** One more table to sign and check; the audit record is already written in that transaction and chained.
- **The writer aborts by itself after a restart.** ADR-0087:185 gives this to two founders, and the writer cannot know what the lost process did.
- **Finish the prepared change instead.** The log holds only its hash, and it would be a replay (Q-661).
- **One signature for both the abort and `set_serving`.** ADR-0087:39 makes a signature valid for one step only, and `set_serving` signs a comparison that is clean only after the abort.
- **The abort as a normal write with its own version.** It would need its own prepared entry, which can be left open by the next crash.
- **One signature for a list of companies after an outage.** A list hides the one company that differs.
- **Delete the open entry.** The log is append-only, and the gap would hide what happened.

## Consequences
- Easier: ADR-0087 "Open before the build" item (3) has a design. A crash in the middle of a write no longer closes a company for ever; a failover or a restore that loses a confirmed step still can (row 23).
- Harder: such a crash still closes the company until both founders have signed twice. After an outage that is one abort for each company with a write in progress, on top of the `set_serving` that ADR-0087 already asks for. Every step that writes an entry takes one lock more and reads the company's log first, and seven more steps write an audit record (1.2).
- No new key and no new credential. Every entry is signed with the store's anchor key and written with the log's writer credential (proposed rows `S35` and `S36`, #1179), both held by `assignment-write` only.
- Needs, outside this record, before the build part:
  - #1179 or a later edit: `S35` signs abort entries (there marked as the author's reading) and keeps the public half of every earlier key (1.6), the founder key row covers the purpose word `abort_entry`, and T62 no longer calls the abort step a gap.
  - The contract for reading and writing assignments: a call whose attempt is still open returns "outcome not known yet", never "done". The audit record gains the attempt id and stays in the store's own database.
  - The failover runbook: a planned stop waits until no attempt is open.
  - Before any entry is erased: who erases the entries of a deleted company, how without a standing credential that can delete, after what time, and in what form the erasing is recorded (1.3). Open; no record or row has it yet.
  - The hosting row: the proof of 1.3, what the log service must offer included, for each host, and of the lock and time limit of 2.1 for the chosen database.
- The test in ADR-0087:217 "`set_serving` is refused while no abort step exists" becomes "while an attempt is open that the store does not hold".
- Until this is accepted, nothing here is built, and ADR-0087's refusals stand unchanged.

## Supersedes
None in whole. It fills the open step of ADR-0087:185. Accepting this record also accepts these points on ADR-0087, each with its cost:

| Point | Against ADR-0087 | Cost |
|---|---|---|
| The sink is a log; the KMS-signed counter is no longer an option (1.1) | stricter | a host that offers only a counter cannot be used |
| The entry of :185 and the audit record of :199 carry an attempt id, and an entry names the one before it and has the three fields of ADR-0185 (1.2, 1.3) | an addition | more fields in each entry, and one more read of the log in each step |
| Seven steps write an audit record with the attempt id: `confirm_sync`, `mark_outbox`, the timed `deny_pending` step, `rekey_blind_index`, `register_roles`, an accepted `record_apply` and a `precheck_apply` that writes (1.2) | an addition to :199 | one more line in the company's history for each such step where :199 does not already write one, at least one for each role change; exported and kept as long as the company exists. Without it, an honest crash after the commit of such a step waits for Q-661. Both founders said yes (Answers on record) |
| An entry that names one missing from the log altogether is a mismatch (1.3, section 5) | a reading of "any difference or gap" (:187) | a log that lost entries keeps the company closed until Q-661 is decided, also when the lost entry was an aborted one. Both sides answered A, Eldon's on the general word (Answers on record) |
| After a finished deletion, an earlier entry that retention has erased is no mismatch (1.3) | looser than "append-only" (:185) and "any difference or gap" (:187), for a deleted company only | the erasing has to write a record that names each entry; one it does not name still raises an alarm (1.3). Nothing is served for that company, and its tombstone stays. Without it, every finished deletion raises an alarm at each run once old entries are erased. Both sides answered A, Eldon's on the general word (Answers on record) |
| The next step on a running company confirms a held attempt too (2.2); :185 names only the startup | an addition | none known: it is the same check, made earlier |
| The writer never aborts its own tombstone (2.6); :185 has a live writer abort its own entry after a rollback | stricter | a deletion that has reached the log can only be finished. A legal hold placed at that moment keeps the company closed, with nothing erased, until the hold ends |
| The abort and `set_serving` compare every confirmed attempt and every version, also behind a closing (section 5) | stricter | a longer check at each reopening; the whole log and every old public key are kept as long as the company exists (1.6). **A small lost step can shut a company (row 23):** if a failover loses a confirmed step with no new version, such as a sync confirmation, nobody in that company can work until Q-661 is decided, and that has no date. It takes an unplanned switch to a spare database that lacks the last writes (whether a host can do that is UNVERIFIED, :208), or a restore from a backup, which takes back the steps of every company of the country since that moment, all at once. Each role change is followed by at least one such step, so this is at least as likely as losing a role change. The head comparison of :185 would pass it; the comparison with the audit export (:187) refuses it once the record is exported. It gets no way out here, because it looks the same as an older state put back by hand (:195) |
| Every step that writes an entry takes the write lock before the row lock that :158 takes "first", for a limited time (2.1) | an addition | a database without such a lock cannot be used. If the log is down longer than the limit right after a prepare, another writer can close the company before the first one's own abort arrives; both founders then sign |
| An entry that came too late counts as not written, a tombstone that lands after an undo included (1.3) | a reading, looser than "only an entry with neither commit nor abort fences" (:185) and "a tombstone in either the store or the sink" (:165) | that such a change was never saved rests on the writer reading back before every commit. Without it, one slow message closes a company, or deletes one whose deletion was undone |
| "Exactly one entry behind", and "ahead", are counted without open attempts that the store does not hold (2.2, 3.2) | a reading, looser than the words | two founders can cross out several unsaved changes with one signing each, and must look at each one. Without it, a second crash while a company is being closed shuts it for good |
| An abort's audit record that the store lost is no lost change; it is read from the export (section 4) | a reading, looser than "any difference" | the export keeps a record the store does not have, and does not say what lost it. An abort changes no role (3.7). Without it, that company waits for Q-661 |
| An entry that does not verify counts as not written, and `set_serving` may pass once its signed record names it; the naming holds for later runs while that `set_serving` entry counts and is confirmed (section 5) | a reading, looser than "any difference" | both founders may reopen a company over a log line that the system cannot check, and vouch that it is false; that line raises no alarm again while it does not verify. The program has to keep the id of the log credential with each finding and ask the log which credentials it accepts, and a host that cannot say so cannot be used. Without it, one false line shuts a company for good, or closes it again at the next run |
| A false entry counts against every company it can be tied to, and one tied to none against every company of the country (1.3) | a reading of "any difference" | whoever holds the log's writer credential can close a whole country with one line, and each company then needs both founders' signatures; a company with no first Owner yet stays closed. The second half holds until Q-1041 is answered |
| A reopening repeats the store's version (:195 lists `set_serving` apart from the steps that allocate one; no line gives it one) | a reading | none known: its attempt id tells it apart |
| The audit record is exported after the confirm (1.5) | a new order inside the same step | a change that a failover loses before its confirm leaves only its prepared entry outside the store. ADR-0092 (Proposed) 4.4 wants a role change exported before the act; [Q-1037](../open-questions.md) asks both founders which order holds |
| The tombstone in the log is the prepared entry of a deletion, and each retry writes it again (2.6) | a reading | a deletion that was cut off shows more than one tombstone |

## Every crash point, every late message and the way out
**Who can do what.** The running writer aborts its own attempt that was not saved. Any writer confirms what the store holds, and otherwise closes the company. The drift check calls the writer. Two founders together abort, and then reopen. One founder alone, or staff, can do none of this.

"Next look" is 2.4: at a restart, the next writer step or the next drift run. "Closed" means `unreconciled`: every read is denied. "Abort + reopen" means both founders sign `abort_entry`, then both sign `set_serving`. After an unclean failover every company is closed and needs `set_serving` anyway (ADR-0087:185). A restore to an earlier moment counts as a failover here.

A crash before the prepare (for an abort: before `abort_ordered`) leaves nothing in the log. The company stays as it was, and the same step is asked for again. Row 8 is the one case with more to say. Rows 5 to 7 hold for every step except a deletion (2.6). "Held" rests on the audit record of 1.2, for the seven steps named there too.

| # | The writer dies | Left behind | Company | Way out |
|---|---|---|---|---|
| | **Changing** (every step with a new version: a role, a recovery step, a correction, the start or undo of a deletion; and every other step that writes an entry, such as a sync confirmation, section 6) | | | |
| 1 | after prepare, before commit | open, not held | last confirmed roles until the next look, then closed | abort + reopen |
| 2 | after commit, before confirm | open, held | open, with the change | the next step or startup confirms; no signature |
| 3 | as 2, then a failover loses the commit | open, not held | closed | abort + reopen |
| 4 | after confirm, before the answer | confirmed, held | open, with the change | a repeat of the call returns the stored result (ADR-0087:31) |
| 5 | not dead: the database rolled back | open, not held | open | the writer aborts its own attempt; if it dies first, row 1 |
| 6 | not dead: the database never answered the commit | open; held or not | open if held (confirmed) | row 1 if it is not held (section 7) |
| 7 | not dead: the log never answered the prepare, whether or not the database connection is lost too | nothing, or an entry that lands sooner or later, not held | open | the writer aborts that attempt; if it dies first, the second table |
| | **Closing** (`bump_epoch`). A marked closing (1.2) has recorded a mismatch in the data itself: whatever its row, that company waits for Q-661 | | | |
| 8 | before prepare, or the log is down | nothing new; the drift check may leave a mark | the difference is still there; with a mark every read is denied at once | the next look closes it; then the way out of the first cause |
| 9 | after prepare, before commit | open, not held; perhaps an older one too | as before until the next look, then closed at a higher epoch | one abort record for all open attempts + reopen |
| 10 | after commit, before confirm | open, held; perhaps an older one, not held | closed | the next step confirms the closing; then abort + reopen for the older one, or `set_serving` if there is none |
| 11 | as 10, then a failover loses the commit | open, not held | closed again at a higher epoch | abort + reopen |
| 12 | after confirm, then a failover loses the commit | confirmed, not held | closed again at a higher epoch | as row 23 |
| | **Aborting** (`abort_entry`) | | | |
| 13 | after `abort_ordered`, before the last abort entry | some attempts aborted, or none | closed | the writer records `unknown`; both sign a new record for what is still open, then reopen |
| 14 | as 13, and an abort entry lands after the outcome | that attempt aborted | closed | nothing to repair: the order lists it. A new record only for what is still open; if nothing is, `set_serving` |
| 15 | after the last abort entry | aborted | closed | the writer records `done` from the log if that is missing; `set_serving` |
| | **Reopening** (`set_serving`) | | | |
| 16 | after prepare, before commit, or committed and lost before the confirm | open, not held | closed | abort + reopen |
| 17 | after commit, before confirm | open, held | open | the next step confirms; no signature |
| 18 | after confirm, then a failover loses the commit | confirmed, not held | closed | as row 23 |
| | **Deleting** (`deprovision_tenant`); the company is locked for everyone since the start of the deletion | | | |
| 19 | after the tombstone in the log, before the store's commit; or a failover lost that commit, also after the confirm | tombstone in the log, rows still in the store | closed | the provisioning service calls again and finishes (2.6); no new signature; the company id is never open again |
| 20 | after the store's commit, before the confirm | open, held | gone | the next call confirms and reports completion |
| | **First Owner** (`bootstrap_owner`) | | | |
| 21 | after prepare, before commit, or committed and lost before the confirm | open, no company in the store | not open yet | both founders sign `abort_entry` (3.9); then the provisioning service calls `bootstrap_owner` again; no `set_serving` |
| 22 | after commit, before confirm | open, held | not open until the first sync and the Owner's enrolment | the next step confirms; no signature |
| | **Any step above except a deletion** | | | |
| 23 | after confirm, then a failover loses the commit | confirmed, not held | closed | none until Q-661 is decided |

**Late messages.** Writer A gets no answer, or loses its connection. Writer B goes on with the same company: the same step again, another one, or a step of the two founders. A's message then lands:

| A's message | before B looks | after B looked, before B's entry | after B's entry |
|---|---|---|---|
| the prepare of a change A never saved | open, not held: B closes the company; abort + reopen (only reopen if A's own abort arrives too; a tombstone: finish the deletion) | it has the place, and B's entry came too late: B does not commit and looks again, as on the left | it came too late and changes nothing |
| an abort of A's attempt, A's own or one that both founders ordered | the attempt is closed; B goes on | closes A's attempt and nothing else | the same |
| the confirm of a change A saved | confirmed; B goes on | B has confirmed it already; nothing changes | the same |
| the confirm of a step that a failover lost, a sync confirmation included | row 23: no way out until Q-661 is decided | the same; if the founders' abort is there already, it changes nothing and A's caller is told so | the same |

If the writer dies again on a way out, the row of that step applies; for a first Owner `bootstrap_owner` takes the place of `set_serving`. Each restart of the writer on a closed company with a difference can move the epoch (ADR-0087:186); both founders then sign again.

Every row of the first table except rows 12, 18 and 23 ends open with the store and the log in agreement, closed with a named way out, or deleted. ADR-0087:187 keeps these denied until [Q-661](../open-questions.md) is decided, and this record gives them no way out: a **confirmed step** of any kind that the store lost (row 23), a log that lost the entry of a saved step or holds it damaged, a log in which an entry names a missing one (except after a finished deletion, 1.3), and rows edited by hand. A false entry against a company that has no first Owner yet has no way out either (3.9).
