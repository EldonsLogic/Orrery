# ADR-0184: Role-assignment store: how a prepared entry in the off-box log is aborted

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: auth and tenancy; a security review by a different model under RULES 42, then both founders). Written by Claude Opus 5.6 under the split both sides agreed on #950 ([comment 8205387132](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8205387132), [comment 8205434105](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8205434105)). No founder has read it.

Plan ID: SEC-024. Text only: no code, contract or Blueprint change.

## Context
[ADR-0087](ADR-0087-regional-role-assignment-store-design.md) (Accepted) keeps, outside the store, a log of the newest state of every company (the "sink", ADR-0087 section 5). Each write goes in three steps: write the intent to the sink (**prepare**), commit in the database, then **confirm** the entry in the sink. Only then is the caller told that it worked.

If the writer dies between prepare and commit, the sink holds an entry that the store does not. The company is then closed until two founders **abort** that entry. ADR-0087:185 asks for this step in a new ADR before any code of the build part: "its two founders' signatures and purpose word, its checks and its test". This is that ADR. Line numbers are those of `main` at e1810fc3b.

**An open entry** below is a prepared entry with neither a confirm nor an abort. **Head** means the three values ADR-0087:185 compares: `(epoch, version, historyHead)`. **The store holds an entry** is read from what the step moves:

| The step moves | Numbers in its entry | The store holds the entry when |
|---|---|---|
| the version: every step that writes a history row | a new version | its history has that version, and the last `row_hash` there is the entry's `historyHead` |
| only the epoch: `bump_epoch`, which closes a company | a new epoch; version and `historyHead` as they were | the store's epoch is the entry's epoch |
| neither: `set_serving` as ADR-0087 reads today (question 2), `confirm_sync` and others | those of the store's head, repeated | the store's head is those numbers. That is so before and after the commit, so this entry cannot show whether the step was saved (2.6) |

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
| A tenant deletion writes its tombstone first in the sink, then in the store; its retry may finish it | 168, 210 |
| A pin-set entry left open counts as not accepted; the next startup handles it | 35 |

**What an abort says.** An open entry has no confirm, so nobody was told that the change worked. The abort says "the store does not have this change, and it will not be added". In one case the change was in force for a moment: it was committed, and a failover lost it before the confirm. A removal takes effect at the commit (ADR-0087:192). The abort itself changes no role, no binding and no other row.

## Decision

### 1. What the sink must be able to do
1.1 The sink is an append-only log in the company's country. ADR-0087:185 also allows "a KMS-signed counter" in its place. A counter has no entry to abort, so this record takes the log.

1.2 **Names.** An entry's name is `(tenantId, epoch, version)`. An entry that repeats numbers already used (the third kind above) also carries the action id of its call in its name, and so does a pin-set entry. So an aborted number cannot be used again, while a reopening, a second try at one and a repeated pin-set acceptance each have a name of their own.

1.3 **What counts.** The log keeps one order, the same for every reader, and a read sees every entry accepted before it. Every entry is signed with the store's anchor key. Every reader applies these rules, and where the host can refuse such an entry itself, it does:
- Of several prepared entries with one name, the first counts.
- Of several closing entries (confirm or abort) for one prepared entry, the first stands. A later one of the same kind changes nothing, whoever sent it. A later one of the other kind counts for nothing.
- A closing entry may arrive before the prepared entry it names. It is kept, and the prepared entry is closed from the moment it arrives.
- An entry whose signature does not verify counts as not written. It takes no name and closes nothing.

After it writes an entry, the writer reads back which one stands. It commits only if its own prepared entry counts and is not closed yet, and it answers the caller by the closing entry that stands.

That a host's log service can do this in each country is UNVERIFIED. The hosting row proves it by test before that host is used.

1.4 Every prepared entry also carries the time and the action id of the call. The action id is opaque and holds no personal data. With it the founders and the company can see which request did not go through.

1.5 Prepare is the last thing before the commit: every check has passed, and every row and the audit record are already written in the transaction. So a failure after prepare is rare. The audit record of a step is exported only after its entry is confirmed. So a crash leaves no exported record of a change that was never confirmed.

### 2. Settling an open entry without the founders
2.1 **Two locks.** Every writer step first takes the company's **write lock**: a lock on the company's id that needs no row. The step holds it through prepare and commit until its closing entry stands. It survives a rollback, and it belongs to the same database connection as the transaction, so it ends early only when that connection ends. Inside it the step takes the row lock of ADR-0087:158. Whoever holds both locks knows that no earlier transaction for the company is running on that database: the store either holds an open entry or never will. That the chosen database has such a lock is UNVERIFIED (candidate for a PostgreSQL-class store: the session-level advisory lock); the build proves it by test. A step that does not get the locks in time is refused and may be tried again; nothing is closed for that reason. The timed `deny_pending` step takes only the row lock, so an outage of the log never holds it up.

2.2 **The store holds the entry:** the next step confirms it before it does anything else, and prepares nothing before that. It does so only when the store is exactly this one commit ahead (ADR-0087:185): every other version in its history has a confirmed entry. Older open entries that the store does not hold were never saved, so they do not count here and do not stop the confirm. A store that is ahead in any other way is closed (section 5).

2.3 **The store does not hold it, and the entry is the step's own:** the live writer aborts it itself, under the write lock, if all of these are true:
- it is the same running process that prepared the entry;
- the database has told it that the transaction ended without a commit;
- the company's epoch is still the one it was when the step began;
- the store has lost no confirmed change (check 4 of section 3).

The call ends as a refused write with its own reason code, audited as ADR-0087:162 says. If the log cannot be reached, the writer keeps the write lock and tries again. What it does when the database never answered is question 1 below.

2.4 **The sink never answered the prepare:** the writer does not commit. It writes its own abort for that name also when it cannot see the entry, so an entry that arrives late is already closed (1.3).

2.5 **The store does not hold it, and it is not the step's own:** the step is refused, and the writer calls `bump_epoch` at once, so the company is `unreconciled` (ADR-0087:185). Under both locks this answer is final, so there is nothing to wait for.
- **Who looks:** the writer at every startup, every writer step, the step that builds the abort record (3.2), and every drift run. The drift check reads without the locks. If it sees an open entry or a difference, it calls the writer, which takes both locks and looks again before it closes anything. So an honest write closes nothing, however slow it is.
- **Until someone looks,** a running company is served its last confirmed roles. A writer that restarts looks at once. Otherwise the next writer step or drift run does: normally within the drift interval of 15 minutes, and every read is denied once no run has finished for 4 hours. These are the times ADR-0087:195 gives for finding any difference on a running store; this record adds none.

2.6 **An entry that repeats the store's head** is confirmed by the next step, whether its own step was saved or not. This confirm says "the head is still this" and nothing about the step. Whether a company was reopened is read from its `state` in the store. The confirm never sets `serving`.

2.7 **A closing hides nothing.** The entry of `bump_epoch` repeats the version and head the store had when it was closed, right or wrong. So checks 4 and 5 and the comparison of `set_serving` go behind it: they look at every confirmed entry and every version in the history, not only at the newest.

2.8 While an entry that the store does not hold stays open, the writer takes only the steps ADR-0087 needs on a closed company: `bump_epoch`, the closes, the timed `deny_pending` step, `record_drift_run`, the steps of the two founders' reconciliation, and the retry of a deletion (2.9). A new epoch or version is always taken above the highest prepared one.

2.9 **Deleting a company** (`deprovision_tenant`). For this step the tombstone in the sink is the prepared entry, "an equivalent two-phase scheme" in the words of ADR-0087:185 (author's reading). The store holds it when the store has the tombstone with the same evidence hash, so the history rows are not needed. It is confirmed like any other entry, and it is never aborted: the way out is to finish. The provisioning service calls `deprovision_tenant` again, with the evidence hash already stored and no new signature (ADR-0087:168, 210); the legal-hold check runs again. The first call is refused while an entry that the store does not hold is open. After the tombstone, no open entry stops the retry, and the confirmed tombstone closes every entry of that company.

### 3. The founders' abort
3.1 **Method.** `assignment-write.abort_entry(tenantId, abortRecord, signatures)`, one step of the reconciliation procedure, under the break-glass controls of ADR-0087 section 8 (two founders, time box, company notified). `assignment-write` carries it out. No founder, staff member or other service writes to the sink.

3.2 **The abort record.** The writer builds it in a step that changes no role and shows it to both founders. It holds a new random record id, the company, its current epoch, the store identity (ADR-0087 section 6), the store's head, the newest confirmed entry, and **every** open entry of that company that the store does not hold, each with its numbers, `historyHead`, time and action id.

There can be more than one. Closing the company is itself a write with a sink entry, and it can crash too. ADR-0087:185 speaks of "exactly one entry behind"; this record reads that as "behind by open entries only". Accepting this record accepts that reading (Supersedes).

3.3 **Who signs.** Two distinct founders, counted by founder id, each with a pinned key (ADR-0087:35). An identity-signed statement never counts. An active stand-in counts only in that founder's place.

3.4 **What they sign.** `("abort_entry", tenantId, epoch, abort record hash, signedAt)`. `abort_entry` is a new purpose word, so this signature is valid for no other step and no other signature is valid here (ADR-0087:39). It is at most one hour old by its signed time, and never ahead of database time, as for `set_serving` and `correct_store`.

3.5 **What is checked,** under both locks, all of it by the writer itself. Any failure refuses the whole call and is audited with its reason code.

| # | Check | Why |
|---|---|---|
| 1 | Both signatures, as 3.3 and 3.4 | one founder, or one stolen key, is not enough |
| 2 | The writer builds the record again and it is the same, except its id | nothing changed since the founders looked |
| 3 | The company is `unreconciled` (the one exception is 3.9) | the way back always ends in `set_serving` with all its checks |
| 4 | The store has lost no confirmed change: it holds **every** confirmed entry that took a new version, and its epoch is not below the newest confirmed one | a confirmed change that is lost is never hidden by an abort, nor by the closing that came after it (2.7); that company stays closed under Q-661 |
| 5 | The store holds none of the listed entries | a change that was committed is confirmed, not aborted |
| 6 | The audit export has no accepted record at a listed entry's numbers | the export follows the confirm (1.5), so such a record shows that a confirm is missing from the log, which is Q-661 |
| 7 | The writer-signed set and every member's signed row set verify (ADR-0087 section 6) | on edited rows nobody can say what the store holds |
| 8 | No tombstone in the store or the sink | a deletion is finished, not aborted (2.9) |
| 9 | No outcome record exists for this record id | an order is carried out once |
| 10 | The sink, the audit export and the staff-access log can be read or written as needed | what cannot be checked is refused |

3.6 **Order of the steps.**
1. Take both locks and run the checks.
2. Write the staff-access line of each signing founder (ADR-0087 section 8) and the audit record `abort_ordered`, in a transaction of their own, and export the audit record. It holds both founders' staff references, the record hash and the listed entries.
3. Append one abort entry per listed entry to the sink, oldest first. Each names the entry it closes and the record hash.
4. Write the audit record `abort_done`, export it, and release the locks.

This is the pattern [ADR-0092](ADR-0092-audit-chain-format-tenant-scope-head-anchor.md) (Proposed) sets for staff and break-glass actions in 4.4 and 6.6: the order is on record outside the store before the act, and every order ends in exactly one outcome. Once that record is accepted, its entries on the platform's own chain are written too.

3.7 **What it leaves alone.** It allocates no version, writes no history row, re-signs nothing and moves no epoch. So it needs no prepared entry of its own and cannot leave a new one open. It never sets `serving`: `set_serving` stays a second step with its own signatures and purpose word.

3.8 **After the abort.** The company is told which request about who has which role is not in the system, with its time and action id, and that it must be asked for again. The notice also says that the change may have been in force for a short time before a failure lost it. Nothing is replayed.

3.9 **A company whose very first write crashed** (`bootstrap_owner`). The store has no row for it, so there is nothing to mark `unreconciled`. While that entry is open, `bootstrap_owner` is refused for that company. The abort is accepted when the store has no row of any kind and no tombstone for it, and the sink has no confirmed entry; this takes the place of checks 3 and 7. The epoch signed is the entry's own. The write lock needs no row (2.1), so an abort signed while the first write is still running waits or is refused. Then `bootstrap_owner` may run again with every check it has today.

### 4. After a crash
The table at the end of this record goes through every crash point: what is left, who does what, and the way out. The rules behind it:
- The next writer step, a second writer and a startup all do the same: take both locks, look, then confirm (2.2) or close (2.5).
- The writer never finishes an ordered abort by itself after a restart. It reads the sink under the locks, writes the missing outcome record, and waits for new signatures.
- An order or an outcome that a failover lost from the store is read from the export.
- Every order ends in exactly one exported outcome: `done`, `partly_done` with the entries that were closed, or `not_started`. `set_serving` is refused while an order has none.

### 5. What the head check and the drift check see
The rule is ADR-0087:185: the store matches when its head equals the newest confirmed entry and no entry is open, or when it is exactly one entry ahead and that entry is the prepared one, which is then confirmed. "Any other difference is `unreconciled`." The newest entry is the one with the highest `(epoch, version)`. Aborted entries are skipped: they count as never written.

| Sink and store | Verdict | Way out |
|---|---|---|
| Head equals the newest confirmed entry, nothing open | match | |
| The locks are not free: a write is under way | no verdict; the drift run does not finish and is tried again (ADR-0087 section 6) | |
| An open entry that the store holds, and no other difference | the writer confirms it (2.2, 2.6), then a match | |
| An open entry that the store does not hold | a mismatch | the founders' abort (section 3), then `set_serving` |
| The store lacks a step that changed no role and was confirmed: a closing, or a reopening that repeats the head | a lost closing is a mismatch: closed again at a higher epoch, which takes its place. After a lost reopening the company is still closed | `set_serving` |
| The store lacks a confirmed change | a mismatch; no abort helps (check 4) | Q-661 |
| The store has a version with no entry, with an entry that differs, or two unconfirmed ones (for example the sink lost its newest entries) | a mismatch; it is never confirmed afterwards | Q-661 |
| The store holds an aborted entry (for example after a restore to that moment) | a mismatch; never confirmed, never served | Q-661 |
| An entry that does not verify, or a closing entry of the other kind after the first | a mismatch and a security event | the sink credential is replaced, then `set_serving` with a record that names each such entry |

- A mismatch closes the company: `bump_epoch` on a `serving` company, an audit record and a security event on one that is already closed (ADR-0087 section 6).
- The comparison that `set_serving` runs also matches each founders' abort in the sink with its order and outcome. `done` needs an abort entry of that order for every listed entry (or of a later order, if the log lost the first), `partly_done` for exactly the entries it names, and `not_started` for none. An order that ended in any of the three ways is complete. Anything else is a gap, and a gap refuses `set_serving` (ADR-0087:187).
- The drift check never confirms and never aborts.

### 6. Which record decides what
[ADR-0185](https://github.com/EldonsLogic/Orrery/pull/1184) (Proposed) covers direct database changes, the drift check's own identity and the staff-access lines. It also writes about the sink. This table is the one place that says which record decides:

| Subject | Decided in |
|---|---|
| Whether a prepared entry is open, confirmed or aborted, who may close it, and the names in the log | this record |
| Whether a store that is ahead of, behind or equal to the sink matches: compared with the newest **confirmed** entry | ADR-0087:185, as section 5 lists it |
| Which steps that move neither epoch nor version write to the sink, their step counter and drift counter, and where those resume after a restore | ADR-0185 |
| What happens when such a step commits while the sink is down (the timed `deny_pending` step) | ADR-0185 |
| The drift check's identity, grants and journal | ADR-0185 |
| The form of the staff-access lines, a `started` and a `done` line included | ADR-0185, under ADR-0087 section 8 |

If the two ever differ on one case, the answer that closes the company holds until both founders decide. ADR-0087 stands above both.

How the rules of this record meet the entries and lines ADR-0185 adds:
- **An entry with a step counter** has that counter in its name (1.2), so several can stand at one version. The counter gives the entry a number of its own. The store then holds it when the store's counter and digest are the entry's, and section 2 applies as for a new version. An aborted counter number is not used again. Such an entry can be left open by a crash, and then only two founders clear it; that cost belongs in ADR-0185.
- **An entry that is published after the commit,** such as one of the drift counter, was never prepared, so there is nothing to abort.
- **A step that commits while the sink is down** and moves neither epoch nor version is no difference under ADR-0087:185, and this record adds none. A step that moves the epoch or the version never commits without its prepared entry.
- **The abort itself** re-signs nothing and moves neither counter.
- **The staff-access lines** are in another log. They are never prepared, confirmed or aborted. The abort is one staff action for each company, so it writes its own lines, whatever was written when the break-glass access was released. If ADR-0185 is accepted, `started` comes before the order in 3.6 and `done` after `abort_done`, with the same action id. A missing `done` never reopens or repeats an abort: the sink says what was closed.

### 7. Questions for both founders
**Question 1.** The line to the database drops just as a change is being saved, and no answer comes. The program that was saving it is still running. It looks again, and the change is not there. May it cross the change out itself?
- **(a) Yes, when it can prove it (recommended).** It must be the same running program, talking to the same database as before, with nobody else able to write for that company, and with nothing else different. Two limits: never for a company's very first Owner, and only at a hosting provider where our restore drill has shown that a switch to the spare database can always be recognised. In every other case the company closes and both founders sign. Nobody was told that the change worked, so no promise is broken.
  **Cost:** we rely on recognising that switch. If a provider hid one, the program could cross out a change that had been saved for a moment on the old database. That providers show it is UNVERIFIED (ADR-0087:195).
- **(b) No, both founders sign every time.** One case fewer in the program.
  **Cost:** each short break in the line to the database can close a company until both founders have signed twice.

Until it is answered, (b) holds.

**Question 2.** Both founders reopen a closed company. ADR-0087 does not say what number this step gets in the outside log. Every role change gets a new one. The reopening is listed apart from the steps that do (ADR-0087:195), and no line gives it one. Which is it?
- **(a) It repeats the last number (recommended).** This is how ADR-0087 reads today. If the program dies in the middle, the company is simply still closed or already open, and at worst both founders sign the reopening once more. The same is true if a switch to the spare database loses the reopening.
  **Cost:** the log alone does not show whether a reopening was saved. That is read from the store and its audit record. If ADR-0185 is accepted, its step counter shows it.
- **(b) It gets a new number, like a role change.** The log then shows each reopening by itself. This changes ADR-0087.
  **Cost:** if the program dies in the middle, both founders sign twice: cross out, then reopen. And if a switch to the spare database loses a finished reopening, the company counts as having lost a confirmed change and stays closed until Q-661 is decided.

Until it is answered, (a) holds, as the author's reading of ADR-0087:195. The table at the end shows the way out for both answers.

### 8. What an attacker could try

| Attempt | What stops it |
|---|---|
| One founder, or a thief with one founder's key, aborts alone | two founder ids (check 1) |
| Use an abort, or a closing and then an abort, to hide a confirmed change that was lost | check 4, which looks behind the closing (2.7) |
| Swap the company or the entries after the founders looked | the signature names the company, epoch and record hash; the writer builds the record again (check 2) |
| Replay an old abort | the record id, the epoch and the one-hour limit; an entry closes once |
| Write a false entry with only the sink credential | it does not verify, so it counts as not written and cannot take the place of the real confirm or abort (1.3). The company closes. The way out is a new credential, then `set_serving`. A thief who keeps the credential can close companies again and again, and can open none |
| Let a late commit bring an aborted change back | both locks on the same database, the first Owner's write included; elsewhere the later confirm counts for nothing, and a store that holds an aborted entry is closed (section 5) |

**What remains.**
- Whoever controls `assignment-write` with its keys can abort its own unconfirmed changes. It can already refuse or forge changes (ADR-0087 section 7), so this adds nothing.
- An aborted change may have been the removal of a person's role, and it may have been in force until a failover lost it. That person has the role again once the company is reopened, until the company asks again. The notice of 3.8 is there for that. Access can also be stopped through identity at any time, without this store (ADR-0087:196).

### 9. What the conformance test must show
The test stand-in of the store and the real store pass the same tests.
- **Every row of the table at the end** is produced by stopping the writer at that point, once with one writer and once with two, and ends as the table says. Each closed company is then taken through its way out until it is served again, or until its deletion is finished.
- **Closing and reopening.** A crash between commit and confirm of `bump_epoch` and of `set_serving`, each with and without an older open entry: the next step confirms, and the older entry can still be aborted. A `bump_epoch` that was not committed is not held and is aborted. After a crash in `set_serving` a second one is accepted.
- **A closing hides nothing.** A store that lost a confirmed change, or a sink that lost an entry, is still refused by checks 4 and 5 and by `set_serving` after one closing and after two.
- **Deletion.** A crash after the sink's tombstone, after the store's commit, and after a failover that lost that commit: the retry finishes each one without a new signature, also with an open entry of a closing. A tombstone is never aborted.
- **Two writers.** While one writes, however slowly, the other and the drift check close nothing. When the first loses its connection after the commit, the second confirms, the first one's own confirm changes nothing, and its caller is told that the change took effect.
- **Signatures.** Refused: one founder; two keys of one founder; a staff or identity signature; another purpose word, `set_serving` and `correction` included; older than one hour; ahead of database time; another company; an earlier epoch; a record used before.
- **Checks.** Refused: a `serving` company; a store that lacks a confirmed change; a listed entry that the store holds; a record that leaves out an open entry or names one that is not open; an accepted record in the audit export at those numbers; a signed set that does not verify; a tombstone; a sink, export or staff-access log that cannot be used.
- **Nothing else moves.** After an accepted abort the version, the epoch, the history and every role are as before, the company is still closed, and `set_serving` is accepted if nothing else differs.
- **The sink.** A second prepared entry with the same name, a confirm after an abort and an abort after a confirm count for nothing. The same closing entry sent twice, by one writer or two, counts once. An abort that arrives before its prepared entry closes it. An entry with a bad signature does not take the place of the real one that follows, and after `set_serving` with a record that names it the company is served.
- **A log that lost only its newest confirm or abort.** The lost confirm: the store holds the entry, and it is confirmed again. The lost abort: the entry is open, the company is closed, and the order's outcome does not match the sink, so `set_serving` is refused until both founders have signed a new abort for that entry.
- **The live writer.** After a rollback it aborts its own entry and the company stays open. It aborts nothing after its own restart, after the epoch moved, or for another process.
- **Question 1.** With (a): no answer but the commit landed, never aborted, confirmed; database identity changed or unreadable, never aborted; first Owner, never aborted by the writer. With (b): never aborted by the writer.
- **Late commit.** A transaction that is still running, `bootstrap_owner` included, holds the locks, so the abort waits or is refused, and never passes it.
- **Head check and drift check.** Every row of the table in section 5 gives its verdict. In particular: an aborted entry causes no mismatch in later runs; a store restored to a point where it holds an aborted entry is closed and never confirmed.
- **Outcomes.** `set_serving` is refused while an order has no exported outcome, and accepted after `not_started` and `partly_done` once every entry is closed.
- **Numbers.** The next write after an abort takes a number above the aborted one, and the next closing an epoch above every prepared one.
- **First Owner.** After a crash in `bootstrap_owner`, a second try is refused until the abort and accepted after it.
- **Audit.** Each abort has its order and exactly one outcome, both exported, and the sink's entries match them. No audit record of a change is exported before its confirm. If a staff-access line or the order cannot be written or exported, nothing is written to the sink.

## Alternatives rejected
- **The writer aborts by itself after a restart.** It would spare the founders most cases, but ADR-0087:185 gives this to two founders, and after a restart or a failover the writer cannot know what the lost process did.
- **Finish the prepared change instead.** The sink holds only its hash, and it would be a replay (Q-661).
- **One signature for both the abort and `set_serving`.** ADR-0087:39 makes a signature valid for one step only, and `set_serving` signs a comparison that is clean only after the abort.
- **The abort as a normal write with its own version.** It would need its own prepared entry, which can be left open by the next crash.
- **One signature for a list of companies after an outage.** `set_serving` is signed for each company anyway, and a list hides the one company that differs.
- **Delete the open entry.** The sink is append-only, and the gap would hide what happened.

## Consequences
- Easier: ADR-0087 "Open before the build" item (3) has a design. A crash in the middle of a write no longer closes a company for ever.
- Harder: such a crash still closes the company until both founders have signed twice. After an outage that is one abort for each company with a write in progress, on top of the `set_serving` that ADR-0087 already asks for. Every writer step takes one lock more.
- No new key and no new credential. Every entry is signed with the store's anchor key and written with the sink writer credential (proposed rows `S35` and `S36`, #1179), both held by `assignment-write` only.
- Needs, outside this record, before the build part:
  - #1179 or a later edit: `S35` signs abort entries (there marked as the author's reading), the founder key row covers the purpose word `abort_entry`, and T62 no longer calls the abort step a gap.
  - The contract for reading and writing assignments: a call whose entry is still open returns "outcome not known yet", never "done".
  - The failover runbook: a planned stop waits until no entry is open.
  - The hosting row: the proof of 1.3 for each host, and of the lock of 2.1 for the chosen database.
- The test in ADR-0087:217 "`set_serving` is refused while no abort step exists" becomes "while an entry is open that the store does not hold".
- Not solved here: a confirmed change that the store lost, a log that lost entries, and rows changed outside the writer. They stay closed under Q-661.
- Until this is accepted, nothing here is built, and ADR-0087's refusals stand unchanged.

## Supersedes
None in whole. It fills the open step of ADR-0087:185. Accepting this record also accepts these points on ADR-0087, each with its cost:

| Point | Against ADR-0087 | Cost |
|---|---|---|
| The sink is a log; the KMS-signed counter is no longer an option (1.1) | stricter | a host that offers only a counter cannot be used |
| Checks and `set_serving` compare every confirmed entry and every version, also behind a closing (2.7) | stricter | a longer check at each reopening |
| Every writer step takes the write lock before the row lock that ADR-0087:158 takes "first" (2.1) | an addition | a database without such a lock cannot be used, and one writer connection stays with a step until its confirm |
| "Exactly one entry behind", and "ahead", are counted without open entries that the store does not hold (2.2, 3.2) | a reading, looser than the words | two founders can cross out several unsaved changes with one signing each, and must look at each one. Without it, a second crash while a company is being closed shuts it for good |
| A confirmed closing, a reopening that repeats the head, or an abort's audit record that a failover lost is no lost change (sections 4 and 5) | a reading, looser than the words "any difference" | the log and the export keep a step the store does not have; no role change is involved. Without it, that company stays closed until Q-661 is decided |
| An entry that does not verify counts as not written, and `set_serving` may pass once its signed record names it (section 5) | a reading, looser than the words "any difference" | false entries stay visible in the log for good, and both founders vouch that they are false. Without it, one false entry shuts a company for good |
| The audit record is exported after the confirm (1.5) | a new order inside the same step | a change that a failover loses before its confirm leaves only its prepared entry outside the store: time, action id and hash |
| The tombstone in the sink is the prepared entry of a deletion (2.9) | a reading | none known |

## Every crash point and the way out
**What each actor can do,** in every row below:

| Actor | Can | Cannot |
|---|---|---|
| The writer that is still running | abort its own rolled-back entry (2.3); confirm an entry the store holds | abort after its own restart |
| A second writer, or the writer after a restart | confirm an entry the store holds; otherwise close the company | abort |
| The drift check | see the difference and call the writer, which looks again under both locks; leave a mark if the closing cannot be written (ADR-0087:195) | confirm, abort, reopen |
| Staff | nothing in these rows | confirm, abort, close, reopen |
| One founder | sign; until the second one signs, nothing happens and the signature runs out after an hour | anything alone |
| Two founders | `abort_entry`, then `set_serving`, each signed by both | abort a change that is saved or confirmed, or a deletion |

"Next look" is 2.5: at once at a restart, otherwise the next writer step or drift run. "Closed" means `unreconciled`: every read is denied. "Abort + reopen" means both founders sign `abort_entry`, then both sign `set_serving`. After an unclean failover every company is closed and needs `set_serving` anyway (ADR-0087:185).

| # | The writer dies | Left behind | Company | Way out |
|---|---|---|---|---|
| | **Changing** (every step with a new version: a role, a recovery step, a correction, the start or undo of a deletion) | | | |
| 1 | before prepare | nothing | as before | none needed; ask again |
| 2 | after prepare, before commit | open, not held | last confirmed roles until the next look, then closed | abort + reopen |
| 3 | not dead: the database rolled back | open, not held | open | the writer aborts its own entry; if it dies first, row 2 |
| 4 | not dead: the database never answered | open; held or not | open if held (confirmed) | question 1; until answered, row 2 if it is not held |
| 5 | not dead: the log never answered the prepare | perhaps an entry, not held | open | the writer aborts that name; if it dies first, row 2 |
| 6 | after commit, before confirm | open, held | open, with the change | the next step or startup confirms; no signature |
| 7 | as 6, then a failover loses the commit | open, not held | closed | abort + reopen |
| 8 | after confirm, before the answer | confirmed, held | open, with the change | a repeat of the call returns the stored result (ADR-0087:31) |
| | **Closing** (`bump_epoch`) | | | |
| 9 | before prepare, or the log is down | nothing new; the drift check may leave a mark | the difference is still there; with a mark every read is denied at once | the next look closes it; then the way out of the first cause |
| 10 | after prepare, before commit | open, not held; perhaps an older one too | as before until the next look, then closed at a higher epoch | one abort record for all open entries + reopen |
| 11 | after commit, before confirm | open, held; perhaps an older one, not held | closed | the next step confirms the closing; then abort + reopen for the older one, or `set_serving` if there is none |
| 12 | as 11, then a failover loses the commit | open, not held | closed again at a higher epoch | abort + reopen |
| 13 | after confirm, then a failover loses the commit | confirmed, not held | closed again at a higher epoch | `set_serving` |
| | **Aborting** (`abort_entry`) | | | |
| 14 | before `abort_ordered` | perhaps a staff-access line | closed | both sign a new abort record, then reopen |
| 15 | after `abort_ordered`, before the first abort entry | open, not held | closed | the writer records `not_started`; both sign a new abort record, then reopen |
| 16 | after some of several abort entries | some aborted, the rest open | closed | the writer records `partly_done`; both sign a new record for the rest, then reopen |
| 17 | after the last abort entry, before `abort_done` | aborted | closed | the writer records `done` from the sink; `set_serving` |
| 18 | after `abort_done` | aborted | closed | `set_serving` |
| | **Reopening** (`set_serving`), question 2 (a): it repeats the last number | | | |
| 19 | before prepare | nothing | closed | `set_serving` again |
| 20 | after prepare, before commit | open, repeats the head | closed | the next step confirms the head (2.6); `set_serving` again, under a new name |
| 21 | after commit, before confirm | open, repeats the head | open | the next step confirms; no signature; the founders read `state` |
| 22 | after commit, then a failover loses it, before or after the confirm | open or confirmed, repeats the head | closed | `set_serving` again |
| | **Reopening,** question 2 (b): it gets a new number | | | |
| 23 | after prepare, before commit, or committed and lost before the confirm | open, not held | closed | abort + reopen |
| 24 | after commit, before confirm | open, held | open | the next step confirms; no signature |
| | **Deleting** (`deprovision_tenant`); the company is locked for everyone since the start of the deletion | | | |
| 25 | before the tombstone in the sink | nothing | locked | the provisioning service calls again |
| 26 | after the tombstone in the sink, before the store's commit; or a failover lost that commit, also after the confirm | tombstone in the sink, rows still in the store | closed | the provisioning service calls again and finishes (2.9); no new signature; the company id is never open again |
| 27 | after the store's commit, before the confirm | tombstone held | gone | the same call confirms and reports completion |
| | **First Owner** (`bootstrap_owner`) | | | |
| 28 | after prepare, before commit, or committed and lost before the confirm | open, no row in the store | not open yet | both founders sign `abort_entry` (3.9); then the provisioning service calls `bootstrap_owner` again; no `set_serving` |
| 29 | after commit, before confirm | open, held | not open until the first sync and the Owner's enrolment | the next step confirms; no signature |

If the writer dies again on a way out, the row of that step applies. Each restart of the writer on a closed company with a difference can move the epoch (ADR-0087:186); both founders then sign again.

Every row ends open with the store and the log equal, closed with a named way out, or deleted. Left outside the table, because no crash of a step causes them alone and ADR-0087:187 keeps them denied until [Q-661](../open-questions.md) is decided: a **confirmed change** that the store lost (with question 2 (b), a confirmed reopening too), a log that lost entries, and rows edited by hand. This record gives them no way out.
