# ADR-0161: Who may change or undo a report through the direct endpoints

Status: Accepted
Owner: partner
Approved by: the partner, 2026-12-29, "A for all" to a list of cards (issue 950, comment 8198821413), where A on the row of this record was "final: set to Accepted". Eldon, point by point: item 1, the Sales Manager out of the report and undo roles (Q-962), verbatim "Take them out" (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8126805933); item 1's question whether a Sales Manager still undoes workflow, property and field changes, "No, as built", approved on recommendation, on Eldon's general word of 2026-12-28 (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8163283819), which covers that question only; item 2, real reader roles, "Yes to all five" (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8152065685); item 4 and the refusal in item 5, "Yes to all 7" (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8105769697, which also said that the record as a whole stays Proposed); a plan refuses a direct report for now, "Yes, refuse for now" (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8151327313). Eldon, the record as a whole, with the corrected sentence in items 5 and 6 that two refusals name the stored spelling of a report: approved on recommendation, on Eldon's general word of 2026-12-30 (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8202827930); he did not answer it as a single question. The partner's yes of 2026-12-29 was given before that sentence was corrected (fix round 1 of PR #1169): the correction says what the merged code already does and changes no rule. Tier 3. No founder read it line by line. In place of that read, each pull request that built its code had two model reads: the RULES 42 security review on the partner's side (Claude Sonnet 5.5) and a review for Eldon (Claude Sonnet 5.6); the authors were Claude Opus 5.5 and 5.6. These are model reads, not a founder's read, so nobody may read more into this status.

## Context
The engine app has two direct report doors besides the adapter's plan path: `apply_report_change` (make or change a
Report Builder report) and `revert_configuration_change` (undo a deployment). Until now their rule stood only in review
answers: the approval of PR #979 posted from Eldon's account (review 6499470636, 2026-12-24, with two model reads,
Claude Opus 5.6 and Claude Sonnet 5.6; whether he read it himself is not on record) (M3: the revert endpoint must not take back an adapter's change; M4: the report
endpoint must not write over a report it did not make) and Q-960 (a person's hand change of our report: stop and say
so; the owner chooses; option 1 from both founders on #966: the partner's answer of 2026-12-24 17:50Z,
https://github.com/EldonsLogic/Orrery/pull/966#issuecomment-8041621539, and Eldon's of 19:01Z,
https://github.com/EldonsLogic/Orrery/pull/966#issuecomment-8043382179, posted by Eldon's side). PR #1042 built most of that. The review of #1042 on Eldon's side (model reads; its item 4
and question 2) found two gaps: a new report whose definition names another
record type than the call slips past the hold on that type, and the direct endpoint still changes a report the adapter
made, without the approval its plan asks for. Its question 1 asked where the rule is written down: here.

## Decision
1. **Who may call.** Both doors are whitelisted engine methods, reachable only through the engine's route guard with
   the internal token (`route_guard.py`, `X-Internal-Token`). Inside the engine the caller's roles come only from the
   signed-in session, never from the request (`_resolve_caller_roles`, CE-SEC-001). The report door needs one of
   System Manager, Finance Director, Operations Director (`AUTHORIZED_REPORT_DEPLOYMENT_ROLES`, and
   `AUTHORIZED_REPORT_ROLES` in the report engine, which a plan's report step also checks for its actor roles); the
   undo door needs one of the same three (`AUTHORIZED_ROLLBACK_ROLES`). Sales Manager was taken out of all three
   (Q-962, option 1, both founders: the partner, verbatim "yes abd A for all",
   https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8120490804; Eldon, verbatim "Take them out",
   https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8126805933). Q-962 asked about reports only, but the
   undo door has one role set for every kind of change, so a Sales Manager can no longer undo a workflow, property
   or field change through it either (before slice D it could undo any of them, although it could never make one:
   those deployments need the same three roles, `AUTHORIZED_DEPLOYMENT_ROLES`). The two answers do not say so
   expressly. The partner, asked for exactly this, on 2026-12-27: keep it as built ("10. A", typed in chat, passed on in
   https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8130412228). On Eldon's side the same, "No, as built":
   approved on recommendation, on Eldon's general word of 2026-12-28
   (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8163283819); he did not answer it as a single question.
2. **Which reports the report door may touch.** A new report, or an existing report that is ours: made by a report
   deployment of this site under exactly that name, a non-standard Report Builder report in module "Change Engine"
   (`report_owned_here`); on exactly the call's record type; still what our newest deployment of it left there
   (`report_differs_from_last_write`, Q-960 option 1). A new report or an existing one: named by no deployment the
   adapter made (item 5), and with at least one reader role in the call (slice E: `roles` left out, empty or blank is
   refused before any lock as `invalid_report_definition`, a change too, because the definition's default is "All" and
   the engine opens a report with no reader to everyone). Both founders answered "a direct call names real roles,
   "All" and "Guest" are refused": the partner on 2026-12-27, verbatim "answers are as recommended for all opened
   cards" (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8133730399, row #1132), and Eldon on
   2026-12-28, verbatim "Yes to all five", point 2: "A direct call names real roles, "All" and "Guest" are refused; an
   undo restores exactly what was there and warns if everybody can read it"
   (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8152065685). So each reader must be a role the engine
   holds under exactly that name (read under the locks before any intent; the stored name read back and compared
   exactly, so a name the database matches in another width or letter case is refused; a read that fails refuses,
   `engine_unavailable`), and "All" and "Guest" are refused before any lock. The rest is our strict reading of "real
   roles", not the founders' words (L1 of the slice F read): the engine's automatic roles "Desk User" (every staff
   member who signs in) and "Administrator" are refused too, and so are a name with blanks around it, an empty or
   doubled name, and a hidden character in a name; names are compared with width, letter case and hidden characters
   folded. Each refusal names the role and says why in plain words (`invalid_report_definition`; English only, as
   every text of the door). The plan path never reaches "All",
   "Guest" or a blank: its readers are Blueprint role ids (the id pattern has no blanks) turned into the adapter's own
   prefixed role names. It differs in two ways, both unchanged: the Blueprint schema asks at least one reader but not
   unique ones, so a doubled id is not refused there; and it takes a role a step of the same plan makes.
3. **Which deployments the undo door may take back.** Only an applied deployment that the direct doors made (never an
   id of the adapter's shape or a field order record: `adapter_rollback_only`, #979 M3, Eldon's option 1 of
   2026-12-24), whose report is still the row it wrote, with no later applied or held deployment of the same report
   (on any record type; names compared as the report door compares them: with letter case and outer spaces folded, and by
   the store's collation, see "Not covered"),
   on the deployment's own record type for the report it wrote and for the earlier version it
   puts back. A record that says the report existed but kept no copy of the earlier version is refused
   (`report_unverifiable`), never undone as a new report (slice D, #979 Low 16).
4. **Record type (#1042 review, item 4).** The report door refuses a definition whose `ref_doctype` differs from the call's
   `doctype` before any lock or intent, for a new report as for an existing one (`report_other_record_type`, stage
   `VALIDATE`). The undo door refuses, before its hold, a report its deployment wrote on another record type, or whose
   earlier version is on another type, with the same code. Reason: the locks and the hold check cover the call's
   `doctype` only. For the call and its undo of a report written on another type: Yes, the stricter option: asked for by the review on Eldon's side (read by models), item 4 on #1042. Coordinator's choice under the partner's delegation (2026-12-25). The partner: 2026-12-29, "A for all" to a list of cards (issue 950, comment 8198821413), where A on the row of this record was "final: set to Accepted".
   The refusal of an undo whose earlier version is on another type is the author's proposal (Claude Opus 5.5), not
   part of that choice: #979 M2 asked to lock and check that type too; refusing is stricter and needs no second lock.
   Eldon answered on 2026-12-26 at about 23:04Z, verbatim "Yes to all 7", to a card whose rules included "A report
   change or undo aimed at another record type is refused too"
   (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8105769697; it settles this item on his side, after
   his side's correction that the general word of 2026-12-24 did not cover it,
   https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8101961713). The partner: the same "A for all" of 2026-12-29 (Approved by).
5. **Reports the adapter made or changed (#1042 review, question 2).** The report door refuses a report that any
   deployment with an adapter id names (`report_plan_only`; the id is read from the audit row's id column, not from
   its outcome): an applied one, or a held one (`PREPARED`, `RECOVERY_REQUIRED`) whose stored outcome names it. It asks
   for a new name too, so a plan's report that a person deleted or renamed away is not made again directly (#1064
   round 1), and with the stored name when the report exists; names are compared with letter case and outer spaces
   folded, and by the store's collation (see "Not covered"; names the store could not compare count as the same: the
   same code, with a text that says so). A failed lookup, or an answer that is not exactly yes or no, refuses an honest
   new report as well (`engine_unavailable`, nothing stored, the same call can be sent again). An adapter row that is
   `ROLLED_BACK` does not count. Today, with only a `ROLLED_BACK` adapter row, the report door can still change or
   switch on again that report with other readers, or make it again if it was deleted. Such a row comes only from a
   direct undo older than #979 M3: the adapter's own rollback (read from the code and the runbook, not run) switches off a report its plan
   made and leaves the plan's row `APPLIED`, and writes the earlier version of a report its plan changed as a new
   applied deployment; either way the name stays plan-only, and the owner gets it back through a plan. Counting
   `ROLLED_BACK` would also refuse our own report that such an old undo put back. Both doors also refuse while a
   report step of a plan on the site is `PREPARED` or `RECOVERY_REQUIRED` with a stored outcome that names no report
   (`recovery_hold`, slice D): it may hold this report on another record type, past the hold check. A plan step that
   is simply still running looks the same, so the doors wait for it too. The `report_plan_only` text tells the person to change it through a new plan and its approval. It names no
   stored value, except when the stored report exists under another spelling than the call's name that the store
   counts as the same name: then it names both (BPL-033, accents; who gets it: item 6). The undo of an adapter's change stays refused (`adapter_rollback_only`), and the undo of our older
   change over a later adapter change is refused (`report_changed` or `report_newer_deployment`). The undo of an older
   direct change of an adapter's report (made before this record) is accepted: it writes back what stood before that
   change, which is the adapter's version only when nothing else changed the report in between. Yes, the stricter option. Coordinator's choice under the partner's delegation (2026-12-25). The partner: the same "A for all" of 2026-12-29 (Approved by). Eldon: the refusal of this item, verbatim "Yes to all 7" on 2026-12-26 to a card whose rules included "A report from an approved plan only changes through a new approved plan" (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8105769697, which settles the refusal in this item and nothing finer).
6. **Order and failure.** Report door: definition type, then under the locks the idempotency replay and the hold on the
   call's type (`TARGET_IN_RECOVERY_REQUIRED`), then the adapter check (also for a new name), the unnamed held plan step, ownership, the
   stored type, the compare with our last write, the locked re-read just before the write. Every refusal but the
   last comes before any intent; the locked re-read comes after the intent and ends `FAILED_CLEAN` with nothing
   written (`report_changed`, `report_reread_failed`). Undo door: role, then under the lock the deployment's own hold (`recovery_hold`),
   `not_revertible`, the adapter id (`adapter_rollback_only`), a hold on its type, then the report checks (the
   unnamed held plan step, a later deployment, what the deployment recorded, the compare, the record types, the
   links; the later deployments are read under the site's canonical identity, so a row stamped under the host name
   sees them), then its own hold before the first write. Slice D2 (#979 M1, #1120 gaps A and G): either write (the
   earlier version back, or a new report switched off) reads the report again under its row lock, the lock first,
   and writes only over the row the deployment wrote. When the write stops before writing (the report changed:
   `report_changed`; the row lock was not granted: `report_reread_failed`; or another failure with the report
   reading back exactly as before the hold, its `modified` and its content both: `revert_failed_clean`), the hold is
   given back with the guarded write: the answer is `FAILED_CLEAN` and the deployment is applied again, so the record
   type is not held. The given-back outcome keeps one line of the failed attempt (`failed_revert`: who, when, the
   code); a later one moves the earlier line to `earlier_failed_reverts` (five lines in all, the oldest dropped), and a
   finished undo keeps them (slice F); a replay of the apply key removes them, as it removes `reverted_by`. A hold whose
   own write raised may still have landed: the row is read again and, when this revert holds it (reason
   `revert_in_progress`, held from the status read under the lock), given back the same way; when it cannot be, the answer says held (`REVERT_HELD`, `revert_in_progress`), and when the row cannot be read it says it may be held (`revert_hold_unconfirmed`, slice F). Still held
   (CE-SEC-016): a write that returned (also when the cache clear or the final record then failed), a discarded
   session or a lost lock, and a hold that cannot be given back. Every code is fixed. No text names a stored value, except two report door refusals:
   `report_plan_only` and `report_not_ours` name the stored report's name when a stored report exists under another
   spelling than the call's name that the store counts as the same name (BPL-033, accents; quoted, hidden characters
   written as codes, at most 60 characters). That answer goes only to the report door's caller, who came through the
   route guard with the internal token and holds one of the three roles (item 1). Some texts repeat values of the
   call or the caller (such as the deployment id, the record type, a field or reader role name the call gives, the caller's session
   roles). A failed or missing read
   of the deployment records refuses (`engine_unavailable`); only an exact "no" from the adapter check, and an exact
   "ours" from the ownership check, let a call go on.
7. **Who (slice E, #1120 points 1 and 5).** What either door stores names the engine session's signed-in user, never a
   value from the request: `requested_by` (the report call: its intent row, which holds the held answer with it as its
   outcome until the final one replaces it, so a crash, a discarded session or a lost final record still says who; then
   applied, failed clean or held), `revert_started_by` (the hold before an undo and its update), `reverted_by` (a
   finished undo, which also keeps `requested_by` and the failed lines), `failed_revert` and `earlier_failed_reverts`
   (tries given back). No answer shows them, and a
   replay of the apply key removes them all. Whether the user is the person or a service account depends on how the
   gateway signs in to the engine (UNVERIFIED).

| Code | Door | Means |
|---|---|---|
| `report_other_record_type` | both | another record type than the call or the deployment |
| `report_plan_only` | report | the adapter made or changed it; use a plan (also: the names could not be compared; or it names the stored spelling) |
| `report_not_ours` | report | a report of that name we did not make (also: one the store counts as the same name, under another spelling, which it names) |
| `report_changed` | both | changed since our last write (report: also a newer deployment under a spelling the store counts as the same); (undo, slice D2) also between its hold and its write: `FAILED_CLEAN`, hold given back |
| `report_unverifiable` | both | our last write recorded nothing to compare, or (undo) the earlier version was not kept |
| `report_newer_deployment` | undo | a later applied or held deployment of the report (also: the names could not be compared) |
| `adapter_rollback_only` | undo | an adapter deployment |
| `report_reread_failed` | both | the locked re-read before the write failed (FAILED_CLEAN; undo: hold given back) |
| `revert_failed_clean` | undo | the write failed and the report reads as before the hold (FAILED_CLEAN, hold given back) |
| `report_role_missing`, `report_link_missing` | undo | a reader role or a link of the earlier version is gone |
| `invalid_deployment_id` | report | a caller-picked id of the adapter's shape |
| `not_revertible`, `recovery_hold` | undo | not applied, or a hold on the deployment or its type |
| `recovery_hold` (`PLAN_REPORT_STEP_HELD`) | both | a plan's report step is held or running and names no report |
| `engine_unavailable` | both | the records could not be read; "must repair it": a stored record cannot be read |
| `invalid_report_definition` | report | (slice E) also: the call names no reader role |
| `revert_hold_unconfirmed` | undo | the hold's write raised and the row could not be read back: it may be held |
| `revert_failed_clean` | undo | (slice F) also for a workflow, property or field undo whose first write wrote nothing |
| `lock_timeout_not_effective` | undo | (slice F) the undo's lock-wait time could not be set; nothing held |

## Alternatives rejected
- Let the report door change an adapter report and record it: the plan's approval and the owner's export would no
  longer say what the report is.
- Lock and check both record types instead of refusing a move: more code under the locks for a case no honest direct
  call needs; a report on another type is made under a new name.
- Accept a report whose only difference from our last write is a field an engine upgrade added: a person could set
  that new field and it would be written over (fails open).

## Consequences
- Slice F (#979 M1, beyond reports): a workflow, property or field undo whose FIRST write raised gives its hold back
  the same way (`_give_back`, `FAILED_CLEAN` `revert_failed_clean`) when that write's target (the workflow rows, or the
  property setter, `hidden` for a field) reads back exactly as before the hold, under the same lock; its stored outcome
  goes back exactly, with no `failed_revert` line, because those apply engines replay it as it is (the try is in the
  server log). A later write, a target that differs or cannot be read, and the refusal of `options` on a field that
  turned virtual (SEC-021) stay held. A hold whose own write raised is read again and given back for these kinds too
  (as it was read, no line); when their row cannot be read the answer names that the hold may have landed, and when
  the session is then gone the answer says so for every kind (`engine_unavailable`). The undo sets the session's
  lock-wait time before its hold, as the report engine does, kept from 1 to 60 s (`lock_timeout_not_effective`:
  refused, nothing held).
- Not covered (after BPL-033 slice F): when the earlier version
  has the same content as the deployment's write, a restore that landed in the same second as the report's last save
  is given back as `revert_failed_clean` (the report holds the same content either way); a write that failed before writing is still
  held, not given back, in two narrow cases (both fail closed): a person changed the report's Custom Role between the
  undo's check and the failure, or the report's content cannot be read back while its row can; a report undo that crashed or lost
  its session after its hold still holds the type until the locked recovery path (CE-SEC-009) exists, so "never
  stuck" is not claimed; a change of the report's Custom Role takes no lock on the report's row, so one committed
  after the undo's locked read is not seen by it; the adapter's own plan switch writes `disabled` without the
  row-locked compare (an adapter slice); the undo's lock-wait time bounds metadata locks only (`lock_wait_timeout`), so
  while a person's open save holds the row it waits for the server's `innodb_lock_wait_timeout` (MariaDB default 50 s,
  https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables, accessed 2026-12-28;
  production's value UNVERIFIED) with its hold committed, then gives it back; the engine's own name
  comparison treats more spellings as one than letter case and outer spaces (accents, width, hidden characters and
  more: its collation, `utf8mb4_unicode_ci` on the pinned bench, read from information_schema). Built by BPL-033 on
  2026-12-29 in PR #1167, while this record was Proposed: every compare where "the same report" refuses (the door's plan check, the
  undo's later-deployment check, a plan's check for a door report a person deleted) asks the store by that collation
  with both names without outer spaces and, where either has outer spaces, also as they are (one by either counts),
  joined with letter case and outer spaces folded (`same_report_names`); a store that cannot be asked counts as the
  same (the door's and the undo's refusals then say that the names could not be compared, with their codes); the
  compares that let us write stay exact; the compare with our last write picks its deciding row by
  the exact stored name, and a newer row naming another spelling the store counts as the same report makes the report
  "changed" (a store that cannot be asked there refuses, `engine_unavailable`); the in-memory adapter and the simulated
  store fold instead (wider than the store on many characters, narrower on 18 measured ones); on the real store PR #1167
  left no known case where another spelling of a stored report passes a refusal; known and open is only the refusing
  side (some names in rare cased scripts that the store keeps apart count as one, so a report can read as changed);
  nothing calls the report door yet, and the row that first calls it checks the name comparison again before the first
  call; one applied adapter row
  whose outcome cannot be read refuses every report door call of the site, new names included (`engine_unavailable`,
  its text now tells
  the person that the engine owner must repair it); one unnamed held plan step refuses both doors for the whole site
  until it finishes or is recovered, and no tool recovers a crashed one yet (the engine owner is asked); a held direct
  deployment whose stored outcome is missing or unreadable is not counted by the undo's later-deployment check (on its
  own type the type hold refuses; on another type, possible only for rows from before ADR-0161, nothing does); before the older-Mediums pull request the adapter's own `_report_ours` counted any applied `dep_rep_`
  row, the report door's own ids included, so a plan could change a report the report door made; since that pull request it
  counts only rows of the adapter's own id shape, so the plan refuses such a report, and does not make it again after a
  person deleted it, whether the door used its default id or the caller's own (slice E, #1120 point 2: the same answer for both).
  Both founders decided that a plan refuses such a report for now: it stops and names the report.
  Asked whether an approved plan may change a report somebody set up directly, with the recommended answer "not yet:
  the plan refuses and names the report; later it may, once the approval screen says so first", the partner typed
  on 2026-12-27 at about 23:56Z, verbatim, "answers are as recommended for all opened cards"
  (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8133730399); asked on 2026-12-28 "May a plan refuse,
  for now, to change a report someone set up by hand?", Eldon answered, verbatim, "Yes, refuse for now"
  (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8151327313). No plan changes such a report today. A
  plan may do so only after a later decision, once the approval screen says so first. The texts are English only until
  a screen shows them.
- Slice F (M2 of the slice E read; both founders, item 2): an undo still puts back exactly the earlier readers, also
  "All", "Guest" or none; its answer then says so (`open_to_everyone: true`, a fixed field, no user, no stored text),
  and a repeat of the undo (`ALREADY_ROLLED_BACK`) says the same from the stored outcome. A switched-off new report is
  read by nobody (`false`). Fix round (M1 of the slice F read): when the restore write returned and a later step
  failed (the cache clear or the final record), the held answer says it too, the hold row keeps it, and a repeat
  (`DEPLOYMENT_ON_HOLD`) says it again from that row. A session that is discarded or a crash after the restore cannot
  keep it in the row: the runbook asks to read the report's readers before a recovery. "Everybody" here is "All",
  "Guest" or no reader; "Desk User" is not counted.
- The reader roles are read on the engine by the report door (`missing_roles`). How the real engine's role lookup
  matches a name in another width or with a hidden character is UNVERIFIED (not run on a bench); the exact compare of
  the stored name refuses any such match either way. Only the door's intent row carries an outcome before its final
  one (other kinds of change keep an intent with none).
- After an engine upgrade that adds a field to the report record, every direct change and undo of an older report
  answers `report_changed` for good; the way out is a new report under a new name (runbook adapter-recovery-required).
- Plan row BPL-033 (no new row).

## Supersedes
none
