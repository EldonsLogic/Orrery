# ADR-0184: Role-assignment store: how a prepared entry in the off-box log is aborted

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: auth and tenancy; a security review by a different model under RULES 42, then both founders). Written by Claude Opus 5.6 under the split both sides agreed on #950 ([comment 8205387132](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8205387132), [comment 8205434105](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8205434105)). No founder has read it.

Plan ID: SEC-024. Text only: no code, contract or Blueprint change.

## Context
[ADR-0087](ADR-0087-regional-role-assignment-store-design.md) (Accepted) keeps, outside the store, a log of the newest state of every company (the "sink", ADR-0087 section 5). Each write goes in three steps: write the intent to the sink (**prepare**), commit in the database, then **confirm** the entry in the sink. Only then is the caller told that it worked.

If the writer dies between prepare and commit, the sink holds an entry that the store does not. The company is then closed until two founders **abort** that entry. ADR-0087:185 asks for this step in a new ADR before any code of the build part: "its two founders' signatures and purpose word, its checks and its test". This is that ADR. Line numbers are those of `main` at e1810fc3b.

**An open entry** below is a prepared entry with neither a confirm nor an abort. **The store holds an entry** when its history has the row of that entry's `(epoch, version)` and reaches the entry's `historyHead`.

| Already decided in ADR-0087 | Line |
|---|---|
| Prepare, commit, confirm; the caller is told only after the confirm | 185 |
| The store holds the open entry: startup confirms it | 185 |
| A live writer whose transaction rolled back writes a signed abort for its own entry before its next write | 185 |
| The store does not hold it and no abort exists: `unreconciled`, every read denied, until two founders abort it | 185 |
| Completing the entry instead would be a replay, which is [Q-661](../open-questions.md) | 185, 188 |
| Its version number is never used again | 185, 186 |
| Only `set_serving`, signed by two founders, reopens the company | 32, 187 |
| Only `assignment-write` writes to the sink | 185 |
| A pin-set entry left open counts as not accepted; the next startup handles it | 35 |

**Why an abort loses nothing that anyone was promised.** An open entry has no confirm, so nobody was told that the change worked. The abort says "this change never happened". It changes no role, no binding and no other row.

## Decision

### 1. What the sink must be able to do
1.1 The sink is an append-only log in the company's country. ADR-0087:185 also allows "a KMS-signed counter" in its place. A counter has no entry to abort, so this record takes the log.

1.2 The sink itself enforces these rules, not only the writer:
- One prepared entry per `(tenantId, epoch, version)`. A second one with the same numbers is refused, so an aborted number cannot be used again.
- One closing entry per prepared entry: a confirm **or** an abort. The first one stands and the second is refused. The same closing entry sent twice counts once.
- A read sees every entry that was accepted before it.

That a host's log service can do this in each country is UNVERIFIED. The hosting row proves it by test before that host is used.

1.3 Every prepared entry also carries the time and the action id of the call. The action id is opaque and holds no personal data. With it the founders and the company can see which request did not go through.

1.4 Prepare is the last thing before the commit: every check has passed, and every row and the audit record are already written in the transaction. So a failure after prepare is rare.

### 2. Settling an open entry without the founders
2.1 Every writer step first takes the company's lock (the `tenant_version` row, ADR-0087:158) and looks for an open entry. While the writer holds that lock, no other transaction for the company is running on that database, so the store either holds the entry or will never hold it.

2.2 **The store holds it:** the step confirms it before it does anything else, and only when the store's head is exactly that entry and exactly one entry after the newest confirmed one (ADR-0087:185). No new entry is prepared while the store holds an unconfirmed one. A store that is ahead in any other way is closed (section 5).

2.3 **The store does not hold it, and the entry is the step's own:** the live writer aborts it itself, under the lock, if all of these are true:
- it is the same running process that prepared the entry;
- the database has told it that the transaction ended without a commit;
- the company's epoch is still the one in the entry;
- the store's head equals the newest confirmed entry.

The call ends as a refused write with its own reason code, audited as ADR-0087:162 says. What the writer does when the database never answered is question 1 below.

2.4 **The sink never answered the prepare:** the writer does not commit. It writes its own abort for those numbers also when it cannot see the entry, so an entry that arrives late is already closed.

2.5 **The store does not hold it, and it is not the step's own:** the step is refused and may be tried again. If the entry has been open for more than 60 seconds, the writer's head check or the drift check calls `bump_epoch`, and the company is `unreconciled`. At startup, and after a failover, a restore or a point-in-time recovery, there is no such wait. Until then the company is served its last confirmed roles, as during every honest write. ADR-0087 sets no limit for this wait; 60 seconds is proposed here (UNVERIFIED against real write times; the build may only shorten it).

2.6 While an entry that the store does not hold stays open, the writer takes only the steps ADR-0087 needs on a closed company: `bump_epoch`, the closes, the timed `deny_pending` step, `record_drift_run` and the steps of the two founders' reconciliation.

### 3. The founders' abort
3.1 **Method.** `assignment-write.abort_entry(tenantId, abortRecord, signatures)`, one step of the reconciliation procedure, under the break-glass controls of ADR-0087 section 8 (two founders, time box, company notified). `assignment-write` carries it out. No founder, staff member or other service writes to the sink.

3.2 **The abort record.** The writer builds it in a read-only step and shows it to both founders. It holds a new random record id, the company, its current epoch, the store identity (ADR-0087 section 6), the store's head, the newest confirmed entry, and **every** open entry of that company that the store does not hold, each with its numbers, `historyHead`, time and action id.

There can be more than one. Closing the company is itself a write with a sink entry, and it can crash too. ADR-0087:185 speaks of "exactly one entry behind". This record reads that as "behind by open entries only", because otherwise one crash while closing would shut a company for ever (author's reading, for both founders to accept). Until they accept it, a company with more than one open entry stays closed.

3.3 **Who signs.** Two distinct founders, counted by founder id, each with a pinned key (ADR-0087:35). An identity-signed statement never counts. An active stand-in counts only in that founder's place.

3.4 **What they sign.** `("abort_entry", tenantId, epoch, abort record hash, signedAt)`. `abort_entry` is a new purpose word, so this signature is valid for no other step and no other signature is valid here (ADR-0087:39). It is at most one hour old by its signed time, and never ahead of database time, as for `set_serving` and `correct_store`.

3.5 **What is checked,** under the company's lock, all of it by the writer itself. Any failure refuses the whole call and is audited with its reason code.

| # | Check | Why |
|---|---|---|
| 1 | Both signatures, as 3.3 and 3.4 | one founder, or one stolen key, is not enough |
| 2 | The writer builds the record again and it is the same, except its id | nothing changed since the founders looked |
| 3 | The company is `unreconciled` (the one exception is 3.9) | the way back always ends in `set_serving` with all its checks |
| 4 | The store's head equals the newest **confirmed** entry | a confirmed change that is lost is never hidden by an abort; that company stays closed under Q-661 |
| 5 | The store holds none of the listed entries | a change that was committed is confirmed, not aborted |
| 6 | The audit export has no accepted record at a listed entry's numbers | such a record shows that the change was committed once and then lost, which is Q-661 |
| 7 | The writer-signed set and every member's signed row set verify (ADR-0087 section 6) | on edited rows nobody can say what the store holds |
| 8 | No tombstone in the store or the sink | deletion has its own way to finish (ADR-0087 section 9) |
| 9 | No outcome record exists for this record id | an order is carried out once |
| 10 | The sink, the audit export and the staff-access log can be read or written as needed | what cannot be checked is refused |

3.6 **Order of the steps.**
1. Take the lock and run the checks.
2. Write the staff-access line of each signing founder (ADR-0087 section 8) and the audit record `abort_ordered`, in a transaction of their own, and export the audit record. It holds both founders' staff references, the record hash and the listed entries.
3. Append one abort entry per listed entry to the sink, oldest first. Each names the entry it closes and the record hash, and is signed with the store's anchor key.
4. Write the audit record `abort_done`, export it, and release the lock.

This is the pattern [ADR-0092](ADR-0092-audit-chain-format-tenant-scope-head-anchor.md) (Proposed) sets for staff and break-glass actions in 4.4 and 6.6: the order is on record outside the store before the act, and every order ends in exactly one outcome. Once that record is accepted, its entries on the platform's own chain are written too.

3.7 **What it leaves alone.** It allocates no version, writes no history row, re-signs nothing and moves no epoch. So it needs no prepared entry of its own and cannot leave a new one open. It never sets `serving`: `set_serving` stays a second step with its own signatures and purpose word.

3.8 **After the abort.** The company is told that one request about who has which role did not go through, with its time and action id, and that it must be asked for again. Nothing is replayed. The next version is taken above the highest prepared number, aborted ones included.

3.9 **A company whose very first write crashed** (`bootstrap_owner`). The store has no row for it, so there is nothing to mark `unreconciled`. While that entry is open, `bootstrap_owner` is refused for that company. The abort is accepted when the store has no row and no tombstone for it and the sink has no confirmed entry; the epoch signed is the entry's own. Then `bootstrap_owner` may run again with every check it has today. How the writer locks a company with no row yet is set by the build.

### 4. After a crash at each step
"Closed" means `unreconciled`: every read is denied.

| Crash | Sink | Store | What happens |
|---|---|---|---|
| Before prepare | nothing | nothing | nothing to settle |
| After prepare, before commit | open | not held | closed; founders' abort, then `set_serving` |
| The database rolled back, the writer is alive | open | not held | the writer aborts its own entry (2.3); the company stays open |
| After commit, before confirm | open | held | the next step or startup confirms; no founder needed |
| Committed, then lost in a failover before the confirm | open | not held | every company is closed after an unclean failover (ADR-0087 section 6); abort, then `set_serving`, unless check 6 finds the change in the export |
| After confirm, before the answer | confirmed | held | a repeat of the call returns the stored result (ADR-0087:31) |
| While closing the company (`bump_epoch`) | one more open entry | not held | the next head check closes it at a higher epoch; both entries go into one abort record |
| Abort: after `abort_ordered`, before the first abort entry | open | not held | still closed; outcome `not_started`; both founders sign a new record |
| Abort: after some of several abort entries | some aborted | not held | still closed; outcome `partly_done`, naming them; a new record lists the rest |
| Abort: after the last abort entry, before `abort_done` | aborted | not held | still closed; the writer writes `abort_done` from the sink's entries |
| After `abort_done`, before `set_serving` | aborted | not held | still closed; `set_serving` |
| `set_serving`: after prepare, before commit | one more open entry | not held | still closed; abort that entry, then sign `set_serving` again |

The writer never finishes an ordered abort by itself after a restart. It reads the sink under the lock, writes the missing outcome record, and waits for new signatures. `set_serving` is refused while an order has no exported outcome.

### 5. What the head check and the drift check see
The rule is ADR-0087:185: the store matches when its head equals the newest confirmed entry and no entry is open, or when it is exactly one entry ahead and that entry is the open one. "Any other difference is `unreconciled`." Aborted entries are skipped: they count as never written.

| Sink and store | Verdict |
|---|---|
| Head equals the newest confirmed entry, nothing open | match |
| An entry is open for up to 60 seconds, and the store is one entry before it or exactly at it | an honest write may be running: the drift run does not finish and is tried again (ADR-0087 section 6) |
| Open for longer, the store is exactly at it | the writer confirms it (2.2); until then no drift run finishes, an alert is raised, and the drift limit of ADR-0087 section 6 keeps running |
| Open for longer, the store does not hold it | a mismatch; the way out is the founders' abort (section 3) |
| The store is ahead with no prepared entry for it, with an entry that differs, or by more than one entry (for example the sink lost its newest entries) | a mismatch; it is never confirmed afterwards, and no abort helps (check 4); Q-661 |
| The store is behind the newest confirmed entry | a mismatch; no abort helps (check 4); Q-661 |
| The store holds an aborted entry (for example after a restore to that moment) | a mismatch; never confirmed, never served; Q-661 |
| A closing entry whose signature does not verify, or an abort of a confirmed entry | a mismatch and a security event |

- A mismatch closes the company: `bump_epoch` on a `serving` company, an audit record and a security event on one that is already closed (ADR-0087 section 6).
- The 60 seconds are for a running store only. At startup, and after a failover, a restore or a point-in-time recovery, every row counts at once.
- The comparison that `set_serving` runs also matches each founders' abort in the sink with its two audit records. One without the other is a gap, and a gap refuses `set_serving` (ADR-0087:187).
- The drift check never confirms and never aborts.

### 6. Which record decides what
[ADR-0185](https://github.com/EldonsLogic/Orrery/pull/1184) (Proposed, still a draft) covers direct database changes, the drift check's own identity and the staff-access lines. It also writes about the sink. So that the two cannot contradict each other:

| Subject | Decided in |
|---|---|
| Whether a prepared entry is open, confirmed or aborted, and who may close it | this record |
| Whether a store that is ahead of, behind or equal to the sink matches | ADR-0087:185, as section 5 lists it |
| Which further steps write to the sink, their step counter and drift counter, and where those resume after a restore | ADR-0185 |
| The drift check's identity, grants and journal | ADR-0185 |
| The form of the staff-access lines, a `started` and a `done` line included | ADR-0185, under ADR-0087 section 8 |

If the two ever differ on one case, the answer that closes the company holds until both founders decide. ADR-0087 stands above both.

What the abort step does with the entries and lines ADR-0185 adds:
- **An entry that is prepared before its commit,** also for a step with no new version, is settled by the rules of this record. ADR-0185 says how such an entry is named and when the store counts as holding it. An aborted number of its step counter is not used again, as for a version.
- **An entry that is published after the commit,** such as one of the drift counter, was never prepared, so there is nothing to abort.
- **A step that committed while the sink was down** has no prepared entry. The store is then ahead with nothing to confirm, which is a mismatch (section 5), and an abort is refused. A gentler way for a step that only narrows access would need its own rule in ADR-0185, accepted by both founders.
- **The abort itself** re-signs nothing and moves neither counter.
- **The staff-access lines** are in another log. They are never prepared, confirmed or aborted. The abort is one staff action for each company, so it writes its own lines, whatever was written when the break-glass access was released. If ADR-0185 is accepted, `started` comes before the order in 3.6 and `done` after `abort_done`, with the same action id. A missing `done` never reopens or repeats an abort: the sink says what was closed.

### 7. Question for both founders
**Question 1.** The line to the database drops just as a change is being saved, and no answer comes. The program that was saving it is still running. It looks again, and the change is not there. May it cross the change out itself?
- **(a) Yes, when it can prove it (recommended).** Only the same running program, on the same database (the store identity has not changed), holding the company's lock, with nothing else different. If any of these is missing, the company closes and both founders sign. This stays inside ADR-0087:185, which lets a live writer abort its own rolled-back entry, and only says how it may find out. It gives nothing away: nobody was told that the change worked, and the lock shows that it cannot arrive later.
- **(b) No, both founders sign every time.** One case fewer in the program. The price: each short break in the line to the database can close a company until both founders have signed twice.

Until it is answered, (b) holds.

### 8. What an attacker could try

| Attempt | What stops it |
|---|---|
| One founder, or a thief with one founder's key, aborts alone | two founder ids (check 1) |
| Use an abort to hide a confirmed change that was lost | check 4 |
| Swap the company or the entries after the founders looked | the signature names the company, epoch and record hash; the writer builds the record again (check 2) |
| Replay an old abort | the record id, the epoch and the one-hour limit; an entry closes once |
| Write a false abort with only the sink credential | it does not verify: the company closes, which is a denial and never an opening |
| Let a late commit bring an aborted change back | the lock on the same database; elsewhere the confirm is refused by the sink, and a store that holds an aborted entry is closed (section 5) |

**What remains.**
- Whoever controls `assignment-write` with its keys can abort its own unconfirmed changes. It can already refuse or forge changes (ADR-0087 section 7), so this adds nothing.
- An aborted change may have been the removal of a person's role. That person has the role again once the company is reopened, until the company asks again. The notice of 3.8 is there for that. Access can also be stopped through identity at any time, without this store (ADR-0087:196).

### 9. What the conformance test must show
The test stand-in of the store and the real store pass the same tests.
- **Every row of section 4** is produced by stopping the writer at that point, and ends as the table says. In no row is a company served while the sink has an open entry older than the limit.
- **Signatures.** Refused: one founder; two keys of one founder; a staff or identity signature; another purpose word, `set_serving` and `correction` included; older than one hour; ahead of database time; another company; an earlier epoch; a record used before.
- **Checks.** Refused: a `serving` company; a store behind the newest confirmed entry; a listed entry that the store holds; a record that leaves out an open entry or names one that is not open; an accepted record in the audit export at those numbers; a signed set that does not verify; a tombstone; a sink, export or staff-access log that cannot be used.
- **Nothing else moves.** After an accepted abort the version, the epoch, the history and every role are as before, the company is still closed, and `set_serving` is accepted if nothing else differs.
- **The sink.** A second prepared entry with the same numbers, a confirm after an abort and an abort after a confirm are refused by the sink itself. The same closing entry sent twice counts once.
- **The live writer.** After a rollback it aborts its own entry and the company stays open. It aborts nothing after its own restart, after the epoch moved, or for another process. A prepared entry that arrives late is already closed.
- **Late commit.** A transaction that is still running holds the lock, so the abort waits or is refused, and never passes it.
- **Head check and drift check.** Every row of the table in section 5 gives its verdict. In particular: an aborted entry causes no mismatch in later runs; an honest write in progress closes nothing; a store that is ahead with no prepared entry, or by two entries, is closed and never confirmed; so is a store restored to a point where it holds an aborted entry.
- **Numbers.** The next write after an abort takes a number above the aborted one.
- **First Owner.** After a crash in `bootstrap_owner`, a second try is refused until the abort and accepted after it.
- **Audit.** Each abort has its order and exactly one outcome, both exported, and the sink's entries match them. If a staff-access line or the order cannot be written or exported, nothing is written to the sink.

## Alternatives rejected
- **The writer aborts by itself after a restart.** It would spare the founders most cases, but ADR-0087:185 gives this to two founders, and after a restart or a failover the writer cannot know what the lost process did.
- **Finish the prepared change instead.** The sink holds only its hash, and it would be a replay (Q-661).
- **One signature for both the abort and `set_serving`.** ADR-0087:39 makes a signature valid for one step only, and `set_serving` signs a comparison that is clean only after the abort.
- **The abort as a normal write with its own version.** It would need its own prepared entry, which can be left open by the next crash.
- **One signature for a list of companies after an outage.** `set_serving` is signed for each company anyway, and a list hides the one company that differs.
- **Delete the open entry.** The sink is append-only, and the gap would hide what happened.

## Consequences
- Easier: ADR-0087 "Open before the build" item (3) has a design. A crash in the middle of a write no longer closes a company for ever.
- Harder: such a crash still closes the company until both founders have signed twice. After an outage that is one abort for each company with a write in progress, on top of the `set_serving` that ADR-0087 already asks for.
- No new key and no new credential. The abort entry is signed with the store's anchor key and written with the sink writer credential (proposed rows `S35` and `S36`, #1179), both held by `assignment-write` only.
- Needs, outside this record, before the build part:
  - #1179 or a later edit: `S35` signs abort entries (there marked as the author's reading), the founder key row covers the purpose word `abort_entry`, and T62 no longer calls the abort step a gap.
  - The contract for reading and writing assignments: a call whose entry is still open returns "outcome not known yet", never "done".
  - The failover runbook: a planned stop waits until no entry is open.
  - The hosting row: the proof of 1.2 for each host.
- The test in ADR-0087:217 "`set_serving` is refused while no abort step exists" becomes "while an entry is open".
- Not solved here: a confirmed change that the store lost, and rows changed outside the writer. Both stay closed under Q-661.
- Until this is accepted, nothing here is built, and ADR-0087's refusals stand unchanged.

## Supersedes
None in whole. It fills the open step of ADR-0087:185. Once accepted, it makes these partial changes to ADR-0087, for both founders to see:
- stricter: the sink is a log, and the KMS-signed counter is no longer an option (1.1);
- stricter: an open entry closes a running company after 60 seconds (2.5);
- a reading: "exactly one entry behind" means "behind by open entries only" (3.2).
