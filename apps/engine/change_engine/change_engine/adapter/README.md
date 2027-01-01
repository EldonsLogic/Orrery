# Engine adapter: property changes the engine holds

BPL-033 slice 2 (Eldon's D21 on #917, D2 on #916). A `field.set_property` or `relation.set_property` step is either
written on the engine and read back, or refused at plan with a stable code before anything is written. No step answers
"applied" with nothing written, except where the engine already holds the value the step sets (a held `/unique`, a held
`/type`, below). The list lives in `frappe_backend.py` (`WRITTEN_PROPERTIES`, `HELD_ONLY_PROPERTIES`,
`UNSET_VALUES`); `tests/test_bpl_033_slice2_phantom_steps.py` walks every property the Blueprint schema allows and fails
when one is accepted at plan and leaves the engine unchanged, or when its rollback does not put it back.

| Path | Field | Relation | Why |
|---|---|---|---|
| `/labels` | written (refused when only the Arabic label changes) | same | the English label, the one label the engine holds (as `field.add` writes it) |
| `/labels/en` | written | written | the engine label |
| `/labels/ar` (and any other locale) | refused | refused | the engine holds one label; writing Arabic there replaced the English one |
| `/required` | written | written | `reqd`; unset writes 0 when the field was created mandatory |
| `/readOnly` | written | not a relation property | `read_only`; unset writes 0 |
| `/default` | written (a yes/no default as 1 or 0; refused when the engine would refuse it, below) | not a relation property | `default`; unset writes empty when the field was created with one |
| `/options` | written (not on a link field, see the plan check; refused when it leaves out the current default, below) | refused | `options`; unset writes empty |
| `/unique` | only when the engine already holds the value, else refused at plan (`unique_or_index`) | not a relation property | constraint DDL is deployed nowhere (Q-603) |
| `/indexed` | refused (not a Blueprint field property: the SEC-022 allow-list in `engine.py` refuses it before the backend is asked) | not a relation property | the backend's held-only check for it is never reached |
| `/type` | refused, unless the engine field already holds the target type (then passes and writes nothing, see below) | not a relation property | a column type change; no undo restores the data exactly |
| `/precision`, `/maxLength` | refused | not a relation property | column changes |
| `/min`, `/max`, `/computed` | refused | not a relation property | the engine has no place for them (and no generated code) |
| `/target` | refused | refused | retargets stored links |
| `/visibleToRoles` | refused | not a relation property | rights go through `role.upsert` only |
| `/onDelete` | not a field property | refused | the engine has no delete rule on a link field |
| `/cardinality`, `/kind` | not a field property | refused | one link field cannot become another kind of relation |
| `/id` | refused | refused | the engine field name cannot be renamed |

Every refusal above is `unsupported_value_type` (except `/unique`: `unique_or_index`). `WRITTEN_PROPERTIES` also lists
`/hidden`, `/description` and `/label` for older callers, but they are not Blueprint field properties: the SEC-022
allow-list refuses them at plan, so they never reach apply. A property that is written is still refused when it is
unset or set from nothing and the engine cannot unset it (its undo would fail and lock the site after a later failing
step). An unset is one write or one delete, never both: when the field's own row (Custom Field, or the DocField of a
type the adapter made) holds the unset value the property setter is removed, otherwise the unset value is written as the
setter through the guarded writer; a row that cannot be read is refused before any write.

**A refused property the engine already holds** (fix round 1 of #938; the coordinator's choice under the partner's
delegation, for Eldon's line-by-line read): a `field.set_property` of `/type` passes, and writes nothing, when the engine
field's type is exactly the one this backend makes for the target type, with no options (a Select or Link target never
counts). `string` and `email` are both a Data field with no options, so a `/type` between them passes and writes nothing.
`/precision`, `/maxLength` and `/target` also have an engine value (`precision`, `length`, a link's `options`) but are
not extended in this round: they stay refused. It is read on the engine at plan, at readiness and on execute. This lets an older site, whose backend answered
applied to a type change and wrote nothing, roll that artifact back: the record follows the engine. Another type on the
engine, a missing field or any other refused property stays refused. Such a step wrote nothing, so if a later step fails
its undo puts back the record alone (the export-hash compare still checks the record came back); the same holds for a
held `/unique`.

Two more rules, read on the engine at plan, at the readiness check and on execute:

- **Only fields the adapter placed.** A property change or a removal (`field.quarantine`, `relation.quarantine`: they
  write `hidden` and `reqd`) needs a field the engine holds (`unsupported_value_type` otherwise) that this adapter placed
  (`protected_subject` otherwise): a field of a type it made, or the Custom Field the engine holds now when the guarded
  field writer created it for this site: an `APPLIED` audit row of a `dep_cf_` deployment (read under the site's identity
  and the older host-name alias; prefix, status, site, type and field checked with exact case in Python) whose outcome
  stores exactly that Custom Field's `creation` (fix round 2 of #938). The writer reads `creation` back as the engine
  stores it (DATETIME(6), microseconds included) and stores it in the same statement that marks the row `APPLIED`, while
  the deployment's locks are held; a creation it cannot read holds the deployment for recovery. Later "ours" means the
  same value, so no clock, time zone, change of country or restore moves it, and a field deleted and made again by hand
  (a new `creation`) is not ours. The engine keeps `creation` on every later save of the field (Customize Form saves it
  in place); a customization sync from an app's files copies `creation` from the file, and then the field is refused
  (fails closed), except that a sync file exported from our own field carries our exact `creation`, so a field
  remade by hand from that file passes as ours (that needs bench rights, the same bar as editing the audit row, or a
  person with write rights to customizations inside the engine, such as a System Manager, who imports that file). An
  older `dep_cf_` row with no stored value (written before fix round 2) proves nothing, before or after a
  change of country: the owner sees `protected_subject` on that field for good, and applying again does not repair it
  (the restore asks the same rule); the way on is the same as below: restore the backup, or have a person with engine
  rights delete that field by hand (its data goes with it), then apply again. Nothing is live, so no customer site holds
  such a row. A Custom Field with no
  readable creation is not ours either. A crash, or a `creation` that cannot be read, after the engine created the
  field but before the row was marked `APPLIED` leaves a field with no `APPLIED` row: a retry and `field.quarantine`
  both meet `protected_subject` for good; only deleting the field by hand on the engine (or a backup restore) clears
  it (runbook `adapter-recovery-required.md`, slice 4). An `entity.add` on an existing type creates its fields through the same writer,
  so its entity-field journal is no proof of its own. A `field.add` or `relation.add` whose field the engine already
  holds is a restore, so it needs the same. A field placed by hand or shipped with the engine is never changed. Known
  gap, as before this PR: the undo that removes a property setter matches the type, the field and the property only, so
  a setter someone else made by hand on a field we placed is removed too.
- **No default the engine would refuse** (Eldon 18, 25 on #938). The engine refuses to save a field whose choice
  default is not one of its choices, or whose yes/no default is not 0 or 1, and that refusal at the write used to lock
  the site. A step that would leave such a field is refused (`unsupported_value_type`) at plan, at the readiness check
  and before the write, on the field as the earlier steps of the same artifact leave it: `field.add` and `entity.add`
  definitions, `/default` and `/options` set and unset, and `option.add`, `option.quarantine` and `option.reorder`, in
  order (a choice an earlier `option.add` adds counts; a choice taken away while it is the default does not pass). A
  yes/no default passes only unset, true, false, 0, 1, '0' or '1'. A `set_property` is also judged on its `before`, and
  the plan walks the stored inverse after the forward, so neither compensation nor rollback writes a default that is no
  longer a choice. A `field.add` or `entity.add` whose field the engine still holds only puts that field back; it writes
  no default, so its default is not judged. A yes/no default "on" is written as 1 (the engine reads the word "True" as 0).
  The field the engine holds (for `entity.add`, under its `custom_` name or natively under the bare id) is checked by
  the engine's own rule at plan and readiness (slice 3; the engine checks every field of the type on each save): an
  older yes/no default "True" or "yes", which the engine reads as 0, goes back; a choice default outside the choices is
  still refused.
- **No undo the engine would refuse.** `field.quarantine` of a field, and `entity.quarantine` of a mapped entity with a
  field, whose type has no engine type (an older site took `/type` = `attachment` and wrote nothing) are refused at plan,
  judged on the record's element.

**`stock_on_hand` on an older site** (slice 3). The old code deployed a report with no entity on Sales Order (every
site built from the trading template holds `stock_on_hand` that way). A `report.upsert` that gives it an entity
replaces it in place only when the engine row still matches what the old code wrote for the record's definition on
these points: enabled, on Sales Order, module Change Engine, not standard, a Report Builder report, read by the managed
roles of its `visibleToRoles` (none taken away, none added), with the columns, filters (none), sort and total row the old
code wrote (fix round 1), and an `APPLIED` report deployment of this site names it (#1115 N1). Letter head, prepared
report, time limit and the script fields are not compared. It is
compared at plan, and again at the write under the report engine's locks, in the session that writes it, before any
intent or write. A report gone, disabled or on another type is refused (`unsupported_value_type`); one a person changed
is refused (`protected_subject`) and stays as the person left it. The pointer, `subject.id` and `definition.id` of
every report, workflow and role step must name one id (`definition_conflict`) at plan, readiness and execute, so the
report read, the one written and the one an undo puts back are the same. If a later step of the same apply fails,
compensation puts the report back from what the run kept, whatever the stored inverse holds: the record gets the
definition it held, the engine gets the report back on Sales Order as it was (the compare proved it is what that
definition rebuilds). Before it writes, compensation compares the engine row with what the fix wrote, readers included,
before its first write and again under the report engine's locks (slice 3, fix round 2): a report a person changed since the
fix holds the run (`recovery_required`) and stays as the person left it. Slice 4: the report engine reads the report again
just before its write, as a locking read of its name and `modified`, and refuses (`protected_subject`, nothing written, the
intent finalized) when it is no longer the row it read under its locks. The two `modified` values are compared as times,
never as text (fix round 1). A re-read that fails, times out or deadlocks, or a time that cannot be read, is no hand change:
the step ends `engine_unavailable` (`REPORT_REREAD_FAILED`), side-effect free unless the same step made the report's type
first, so earlier steps are compensated. A failed read at the report engine's own first read of the report (Step 5, under its
locks) is never taken for "no report" (it is the same refusal).
Shown on the real bench (BPL-027 bench run, 2026-12-24): the row read and the locking read give `modified` as equal
datetimes, and the locking read gives nothing for a missing report. Known gaps: the report engine's lock is
advisory, so a person's save on the engine is excluded only from that second read on, on the fix and on its undo alike.
Slice B (Q-960 option 1, both founders 2026-12-24: stop and say so): a `report.upsert` or `report.disable` of a report that
already has an entity is compared with our last written deployment row of it (`report_differs_from_last_write`, the direct
door's compare, Custom Role readers included), at plan, at readiness, before the step's write and again under the report
engine's locks (`_report_write_refusal`). A person's change, switch-off or switch-on is refused before anything is written,
and so is a report a person deleted while one of our deployments, or one of the direct report endpoint, names it (never
made again; its `report.disable` writes
nothing and applies, and a later failure undoes that removal on the record alone), and one of ours whose row recorded
nothing to compare (made before slice 5 A). On the wire this is `protected_subject` with the step's number (the
plan reason codes are a closed list, contract 5.4); `report_changed` or `report_unverifiable` and the report id go to the
internal log. A report with an entity that a plan switched off before slice B (that disable wrote no row) reads as a
person's switch-off: refused until someone switches it on again by hand. A field an engine upgrade adds to the report row
also reads as a change (fail closed) and blocks every plan of our reports; no tool stamps a report again yet (a later
slice). The way out today for both, and for a report with no stamp: delete the report by hand with the second person, take
it out of the Blueprint (its `report.disable` then writes nothing), and make it under a new id, in one plan (its rollback is
refused: it would make the deleted report again). A rollback or a compensation
that would write over a later hand change is refused the same way (a
compensation then ends `recovery_required`, the person's version kept). `report.disable`, and the enable of a no-entity
report, now go through the report engine's order (locks, hold check, intent) and write their own deployment row, so the
next compare reads our true last write. A switch whose write raised is closed `FAILED_CLEAN` with no hold when a fresh read
shows our value is not there; otherwise, or when its final row cannot be written, the row is held (`recovery_required`)
with what we meant to write (runbook); while that row is held, a plan of the report that finds exactly what we meant to
write logs `report_unfinished` instead of `report_changed` (still refused). The fix in place and the enable of a no-entity report ask one check
(`_legacy_refusal`): a report we made (an `APPLIED` report deployment of this site names it, #1115 N1), the row as the old
code wrote it, no Custom Role reader, and our last write where one is stamped; the enable ignores the switch-off alone
(#917: a hand switch-off of such a report is not refused) and never stamps a report that had no stamp. It stores what it
switched instead (`switched_report`, #1115 review of Eldon's side, M1): a later `report.disable`, the undo of the same plan
included, switches it off again only while the report is exactly that, every field and Custom Role reader (a person's
edit since is refused, `report_changed`); that switch-off is unstamped too. A plan's upsert with an entity, the direct
door and the deploy path still read such a report as `report_unverifiable`; the put-back itself and the fix in place do
not refuse a report with no stamp (they judge it by the old code's content, as above). Known, all fail closed
(#1115 FC2, FC3, S1): a person's edit of a field the old compare skips, made while the report is switched off, is not seen
by the put-back, and the next plan's switch-off then writes only `disabled` (the person's edit is kept); with a held row
on the report's type, or a switch-off held after its write landed, the plan says "not blocked" for an old unstamped
report and execute then answers `recovery_required` before any write, or `report_changed` after a landed hold; and a
report that code before #1115 put back (no deployment row) can never be switched off or rolled back by a plan
(`protected_subject`; nothing locks). On a report with no
stamp, the compare with what the old code wrote skips the fields the old code never wrote (description, letter head,
prepared report, timeout, query, script, format): a hand edit there only is not seen (left open, #1115 L-b). Not built yet (Q-960's second half): the refusal does not name what changed, and
the owner cannot choose to put ours back from the plan; today the owner keeps the hand change or undoes it on the engine.
The fix's rollback is refused at plan, because it would deploy a report with no entity again. A report that has an entity can
never drop it. Which entity `stock_on_hand` should name, and its metric binding, wait for the stock report row.

**Taking back one report deployment through the revert endpoint** (slice 5 A; `revert_configuration_change`, the report
branch of `execute_rollback`). Each report deployment stores the row as it wrote it, read again from the engine in the same
transaction, with the readers of the report's Custom Role, if it has one (`written_report`, compared without the engine's
times, names, owner, places and document state, and without the order of the reader rows; the order of columns and filters
counts: `report_fingerprint`). Before any hold, the revert of a deployment that replaced an existing report refuses, with
nothing written: a deployment recorded before this slice, which has no stamp (`report_unverifiable`); a report a person
changed since that write, its Custom Role readers included, or one that went away (`report_changed`; a field an engine
upgrade adds also reads as a change: refused, never written over); a revert while a later deployment of the same report is
still applied, also when that one wrote the same content (`report_newer_deployment`: revert newest first); an old version
whose reader role was deleted or renamed since (`report_role_missing`), or that links to a record type, module, letter head
or any other record that is gone (`report_link_missing`): the links are read from the engine's own description of a report
and its child tables, custom fields included, because the engine's save checks each of them and would refuse after the hold
(one stricter case: an empty link in a child row is refused too, although the engine would skip it). A
failed read of any of these refuses too (`engine_unavailable`, nothing written). Each refusal leaves the deployment's audit row as it was and
writes one fixed log line (deployment, code, record type). The old row is then written without its times and without its
reader rows' own names (the engine refuses an older `modified` as stale, and updates a reader row by name, doing nothing
when that row is gone), under a row lock that checks the stamp again (the lock covers the report and its reader rows; the Custom Role is read
again there but not locked). A change that lands between the check and that lock
(a person's save, or a linked record deleted) leaves the deployment held: see the runbook. The revert never writes or removes a
Custom Role: while one exists for the report, it still decides who can read it. The revert of a new report disables it,
after two checks (#1042 round 2): no later deployment of the report is still applied (asked first, `report_newer_deployment`,
also when this adapter made the later one), and the report is still the row it wrote (`report_unverifiable`,
`report_changed`); its stored outcome keeps that row, so the direct endpoint can tell our switched-off report from a person's.
**On a site that is not a dev or test machine, the direct field and property endpoints refuse** (BPL-050). Inside the
engine, unless `CHANGE_ENGINE_ENV` names a dev or test machine (unset or unknown counts as production; a check that cannot
be read refuses), the direct field endpoint (`apply_configuration_change` with a field) and the direct property endpoint
(`apply_property_setter_change`, also reached through `apply_configuration_change` with a property) answer
`DIRECT_CHANGE_CLOSED` (`adapter_only`) after the role and site checks (the field endpoint also after the zone rules) and
before anything is written. The revert endpoint does the same for the undo of a direct field or property deployment:
after the role and site checks, before its hold, with nothing written (`DIRECT_CHANGE_CLOSED`,
`direct_change_revert_closed`); a deployment this adapter made is refused earlier (`adapter_rollback_only`, below), and an
unknown id is `DEPLOYMENT_NOT_FOUND`. The direct workflow endpoints do the same with their own code
(`DIRECT_WORKFLOW_CLOSED`, below). A field or property change that the direct endpoints made on a machine that now runs as
such a site has no undo through the revert endpoint. This adapter does not change, hide or restore a field it did not
place, and refuses an add of a field with that name (`protected_subject`), so such a field and a direct property change
on it stay as they are: to take them back, a person stops and asks both founders; no plan row covers it yet. A direct
property change on a field this adapter placed is written over by the next approved change of that property through the
adapter (read in the code, not run; ADR-0197).
**Changes this adapter made never go back through the revert endpoint** (#979 M3, Eldon's answer of 2026-12-24, option 1).
The endpoint refuses them before any hold, with nothing written (`adapter_rollback_only`): fields, property setters,
workflows, reports and field orders alike. They go back only by the adapter's own rollback, which asks for approval
(`rollbackApproved`) and keeps this adapter's record, and so the owner's export, right. The endpoint knows them by the id
the adapter gives every deployment (`dep_cf_`, `dep_ps_`, `dep_wf_`, `dep_rep_` or `dep_fo_`, then 32 hex characters, or 8
digits for rows written before 049c349cc), read from the argument and from the stored row. The direct endpoints' own ids
(12 hex characters) are not of that shape, and the four direct endpoints refuse a caller-picked id of that shape, or any
`dep_fo_` id, before any work (`invalid_deployment_id`, #1042 round 1): a change under it could never go back there.
The endpoint revert above is for changes made through the direct report endpoint; on the real bench, tests 13 to 15 check
the refusal, and test_15b runs the direct endpoint's own change and revert (#1042 round 1).
**The direct report endpoint does not write over a report it did not make** (#979 M4). `apply_report_change` refuses,
under its locks and before any intent, an existing report of the same name unless a report deployment of this site made it
(`report_not_ours`, one fixed text, nothing of the report's content): an `APPLIED` deployment whose outcome names exactly
the stored name, or one taken back by disabling the report it made while the report is still disabled, and the report
must still be a non-standard Report Builder report in the Change Engine module. A report put back to its earlier version
by a revert is not counted. An unreadable audit row is passed over when a readable one proves ownership, and refuses
(`engine_unavailable`) when none does. Our report must also already be on exactly the requested record type: its stored
`ref_doctype` equal to the call's `doctype` (a definition whose `ref_doctype` differs is refused before any lock, new report
or not, ADR-0161), or the call is refused, still before any intent (`report_other_record_type`, #1042 round 1), because the locks and the hold check cover the call's `doctype`
only. A failed ownership read refuses (`engine_unavailable`). It then reads the report again under a
row lock just before its write (#979 L18): a person's save, or a report a person made, in between ends `REPORT_CHANGED`,
nothing written and no hold. Before any intent it also compares the report with what our newest deployment of it left
there (#1042 round 2; Q-960 option 1: stop, say so, the owner chooses): that deployment's `written_report`, or the same
switched off when its revert disabled it, read newest first (a revert that put an older version back is passed over), and
compared as the revert compares (`report_fingerprint`, Custom Role readers included, so the engine's own normalising at
save is ours). A hand change, or a report a person deleted and made again under our name, is refused (`report_changed`),
and so is a deciding row that recorded nothing (`report_unverifiable`, older rows). A report this adapter made or changed is
refused before all of this (`report_plan_only`, ADR-0161), also under a name a person deleted or renamed away: it changes only through a plan.
The adapter's own report steps keep their own check (`_report_ours`).
**Readers and who** (BPL-033 slice E, #1120 points 1, 4 and 5). The endpoint refuses a call whose `roles` are left out,
empty or blank, for a new report and for a change (`invalid_report_definition`, before any lock): the definition's
default is "All" and the engine opens a report with no reader to everyone. Slice F: "All", "Guest", a name with
blanks around it, an empty or a doubled name is refused the same way; fix round (M2 of the slice F read): so are
"Desk User", "Administrator", a hidden character in a name, and, under the locks before any intent, a name the engine
holds no role for under exactly that name (`missing_roles`: the stored name read back and compared exactly; a failed
read refuses, `engine_unavailable`), each named in the answer. An undo that puts back such readers, or none, says so
(`open_to_everyone`), also in a held answer, its hold row and a repeat once its restore landed. What
either door stores names the engine session's signed-in user: `requested_by` (the call: its intent row, whose outcome is
the held answer with that user until the final one replaces it, so a crash, a discarded session or a lost final record
still says who; then applied, failed clean or held), `revert_started_by` (an undo's hold), `reverted_by` (a finished
undo, which keeps `requested_by` and the failed lines), `failed_revert` and up to four `earlier_failed_reverts` (tries
given back; slice F). No answer and no replay shows them. Whether
that user is the person or a service account depends on how the gateway signs in to the engine (UNVERIFIED here). A
plan's report step on a record type held for recovery, the legacy fix in place too, is blocked at plan
(`recovery_required`), and readiness refuses it before step 1 (`failed_clean`, site `ready`), as for `field.add`.

**The owner adds a field: `field.reorder` on the engine** (slice 5 B). A compiled field add is a `field.add` and the derived
`field.reorder` of the entity's list (contract 9.4), artifact schema 0.3.0 at contract 0.3.0; a caller must compile with the
adapter's `artifactSchemaVersions` (a 0.2.0 artifact is refused, `unsupported_contract_version`, because this adapter lists
0.1 and 0.3 only). The reorder writes the type's whole field order as the engine's own type-level setter (`field_order`, the
row its form layout tool writes), through the guarded property setter writer (`execute_field_order_deployment`: locks, audit,
baseline, clean refusal, read-back; a `dep_fo_` deployment). That property is not on the public setter path's allowlist and
no caller argument opens it. Only fields this adapter placed move (`_adapter_placed`); the engine's own fields, layout fields,
hidden fields and fields made by hand keep their relative order. A Blueprint order that would move a hand-made field is refused
(`definition_conflict`). The engine's own fields are never judged (#985 item 4): they keep the engine's order among
themselves, and each of ours stays right after the field the Blueprint puts before it, also when two engine fields stand the
other way round (the trading Blueprint has `paid_amount` before `outstanding_amount` on both invoices, the engine the other
way); the read-back checks that same list. A change that only asks to move the engine's own fields moves none of them: the form
keeps the engine's order for them, our fields that follow one are placed after it, and nothing is written when none of
ours changes place. As few of ours move as possible: the longest run of the Blueprint list already in order on the
engine stays put, each other one goes right after its Blueprint predecessor (after any hand-made field inserted after that
one), or right before its successor when it leads; so a plain add moves only the new field. A field of ours that carries a
hand-made field (one inserted after it, `insert_after`) weighs more than all our other fields together (#985 item 28): it
stays and the others move around it, so a swap of two of ours, or the undo of an add, with a person's field after one of
them goes back. The step is refused only when the engine's own fields, hand-made Blueprint fields and the fields of ours
that carry a hand-made field stand in another order among themselves than the Blueprint asks; a hand-made field is never
torn off. The plan also places the stored inverse's reorder on the order the forward would leave (#985 item 27; a field
the change adds is projected at the top of the type, where the engine sorts a custom field with no `insert_after`), and
refuses the change (`definition_conflict`, on its reorder step) when that undo could not be placed. The forecast is read
before the writer's locks: a field a person adds during the run can still end a compensation `recovery_required`. On a
rollback it judges the inverse only, not the forward steps a failing rollback's compensation runs again (#1055 L4). Not
covered either: a person who adds a field after the apply, after a second field of ours, can still make the undo
impossible; it is then refused, nothing written. After the write the engine order is read again, uncached.
A person's order is kept; the plan refuses the step (`definition_conflict`) at plan, at readiness and in the writer under its
locks (again just before the write as a locking read, one `get_values ... for_update` that sees the latest committed rows
even when the type has no setter yet): a field order setter that is not the order our LAST `APPLIED` field order deployment
stored (each stores its place among ours, `fieldOrderSeq`, taken under the writer's locks; a stamp with no place, or two at
the top place with different values, is refused too): a person's form layout save (before our first write on that type, any
such save on a type with custom fields writes one), or an older order of ours set again; our stamp with no setter left (a layout reset); or, before any setter, one of our fields with an `insert_after`
of its own, read from the engine's field list so an `insert_after` setter counts too (#985 item 5) (or, on a type we made, when the step writes, its fields out of the record's order). Two field order rows on one
type, or one that is not type level, are refused the same way (`definition_conflict`, not retryable). A label edit in the
form layout tool after our write does not change the setter (the tool writes it only when the order changes).
The plan step of a refused reorder carries the refusal's own reason (#985 item 15): `subject_missing` for a field the
engine no longer holds, `protected_subject`, else `definition_conflict` (a person's layout and a person's own field
cannot be told apart there: the plan's step entry has no other slot, contract 5.4; field ids are in no answer).
A setter equal to our last stamp is not compared with `previousOrder` (#985 H2). A person's move changes the setter, so
that comparison only weighed our own last write against the compiler's list, and the two differ after our own chains: the
compiler lists the fields a change adds, restores or removes at the end of `order` and `previousOrder` in two different
orders, and the undo of a removal without a reorder leaves the restored field out of the Blueprint order until the next
order write (the fix removes the refusal, not that). A field removal that carries a `field.reorder` both ways (contract
9.3 allows one whose `derivedFrom` names the removal: forward the rest then the removed field, inverse the old order
after the restore) applies and rolls back on both adapters, and its undo puts the field back at its old place in the
record and on the engine (`test_bpl_050_close_the_row`). Its reorder is judged like any other: after a person saved a
form layout on the type, such a removal, or its rollback, is refused with nothing written (`definition_conflict`),
while a removal without a reorder still applies (it writes no order). Before, an undo, a compensation, a re-add, or a later add after a
chain of our own changes and undos was refused with no person involved. A move and a move back, or a person saving our
exact value, leaves the layout we wrote; nothing of theirs is overwritten. On a type we made with no setter yet there is no
stamp, so there every field counts and the step is judged only when it writes. So, on such a type, these are refused
(`definition_conflict`): an undo that must write while one of its own restored fields stands out of the sorted order, and a
field removed (no reorder step, so no stamp) then added back at another place. The rule is unit-tested offline; these two
cases follow from it by reading the code and are not run as scenarios (the bench class has no such type); no stamp proves
who moved a field there.
A person's save that lands after the writer's checks and before its write (in the window between the writer's baseline and
the write's own locking read) stops the write before it writes: the deployment ends `FAILED_CLEAN` (the writer is told
nothing was written in that call, `RefusedBeforeWrite`), the step is refused `definition_conflict`, the apply is compensated,
the site stays `ready`, nothing is held and the person's order stays. When that write is the undo reorder inside a
compensation, the refusal stops the compensation and the site ends `recovery_required` (the `dep_fo_` row still holds
nothing). Before #985 the writer then saw its target changed
since its read before the intent (taken before the person's save) and held the type with no tool to clear it; bench
test_18d shows on the real engine that the two differ and that the run now ends clean. Still held (fails closed): when the
locking read itself fails (for example a lock wait timeout) and a person's save commits meanwhile, the writer cannot tell
that nothing was written, compares as before and holds the type.
What goes back: the inverse writes the base revision's Blueprint order; it does not restore the engine's earlier order (v1's
fields carry no `insert_after`, so the engine sorts them its own way until the first reorder), and our setter row stays. The
revert endpoint refuses a `dep_fo_` deployment before any hold (`adapter_rollback_only`): a field order goes back only by
the adapter's rollback. Known limits: the drift check is content only (no `modified`); a person with bench rights who copies
our last stored value into the setter passes as ours; once a person's order is on a type, every later field add there is
refused until the person's order is put back to our last stored one (any order-changing save in the form layout tool
triggers this, and so, by the engine source the reviewer read but not run on the bench, does adding a field there). Removing the person's row works only on a type where we
never wrote an order (afterwards a reset reads like a lost write and is refused too). There, the form layout tool's
"Reset Layout" removes only the type's order and "insert after" setters; a save in that tool also wrote "insert after" on
the custom field rows themselves, ours included (frappe v15.131.0 `customize_form.py:512-517`), which the reset leaves, and
our step refuses a field of ours with an `insert_after` of its own (#985 item 18). So "insert after" must also be emptied on
each of our fields before applying again. Never "Reset to Defaults": it deletes the type's custom fields
(`customize_form.py:683-703`). After our first write the engine ignores "insert after" on every field the saved order
names (`model/meta.py:487-493`, `:520-522`): from then on only the order row places them. The type-we-made branch is covered
offline only; the bench class has no such type.
Not told to the owner yet (#985 L4): before approving, nothing says that taking a field add back hides the field and keeps
its values, or that the undo can be refused after someone saved the form layout. That owner text is part of slice S4b, in
English and Arabic; this slice does not build it.

**The way on for the owner** (fix round 1; these go into the owner sentences of S4b, in English and Arabic):
- The rollback of a revision that holds the fix is refused: to undo its other steps, make a new forward change that
  undoes them; the report keeps its entity.
- A half-done fix (the report already moved on the engine while the record still holds the old definition): the plan
  refuses the fix again. Moving the report back by hand is not enough (its columns name its type and its readers
  changed): restore the engine backup taken before that apply, then apply again.
- A report a person changed (`protected_subject`): undo the hand change on the engine, or leave the report as it is and
  take the fix out of the change. The same holds for any report of ours a person changed, switched off or deleted since our
  last write (slice B).
- A change that only swaps two of the engine's own fields answers "applied", and the form keeps the engine's order for
  them (#985 item 29, now in the adapter's list, slice C): to show them the other way round needs a layout change on the
  engine, which this adapter never makes.
- A change refused because its undo could not place the fields reads `definition_conflict`, like any other conflict: the
  operator cannot yet see that the way back is the reason. It waits for the contract change of the rest of item 15.

**A clean no from the engine puts the steps back** (slice 4, Eldon's list on #938, the family of item 18). When the
engine refuses a property setter or a report at the write and the guarded writer reads the target back as it was
(`FAILED_CLEAN` with its apply-failed disposition), the step is side-effect free: compensation undoes the earlier
steps, the apply ends `compensated` and the site stays `ready`. The usual cause the plan cannot see: a field made by
hand on the same type with a default the engine refuses (the engine checks every field of the type on each save). A
step that already wrote (a quarantine refused at its second setter, a restore after its first, a type made first) is
not side-effect free, nor is any other refusal (no read-back), a workflow (the engine may add its state field, a
schema change that commits, before it refuses) or a raw write (warehouse, settings, role): those still end
`recovery_required`. A new type the engine refuses is side-effect free only when, after a rollback, neither its DocType
row nor its table exists (read past the engine's table cache).

**Only ours** (slice 4). A `report.upsert` of a report the engine already holds is refused (`protected_subject`) unless
the adapter made it: in its module, not standard, and an `APPLIED` report deployment of this adapter (an id of the
adapter's own shape, `dep_rep_` and 32 hex characters or 8 digits) on this site names exactly that name (so a report left
disabled by a compensation applies again). A report the direct report endpoint made (its ids are never of that shape) is
refused the same way, before any write (#1115 M2); and once a person deleted it, a plan does not make it again while an
applied or undone direct deployment names it (`report_changed`, the strict answer). That read goes through every applied or
undone deployment row of the site with no field name (reports, workflows, field orders and the like): when one of them
cannot be read and no readable one names the report, every new report of the site is refused (`engine_unavailable`,
fail closed, the family of L4 of #1115) until the engine owner repairs that row. A site from before this rule where a plan
already took a direct report keeps it a plan's report (an adapter row names it). Not proven: one of ours deleted and made again by hand
in the adapter's module under the same name. `entity.quarantine` hides journaled fields only when every one is a field
the adapter placed (`_adapter_placed`, at readiness and before the first write). Option steps change only a select field
the adapter placed, and never remove the default choice. Report, workflow, role and location ids
must be Blueprint ids (`[a-z][a-z0-9_]{1,63}`, so no id the engine's name rules fold onto another), a location's
definition must name its pointer id (it is written and undone by that id), a field or relation step names one field (its
pointer, its one parent, `subject.id`, an add's definition, the parent and field ids Blueprint ids) on execute, and the
stored inverse is held to the same one-id rule at plan (`definition_conflict`). Readiness keeps its shape-only rule for
field steps (BPL-041): it asks `named_subject_conflict` only, not the field rule. A single reference whose `onDelete` is
`cascade` or `set_null` is refused (`unsupported_value_type`): the engine's link only restricts a delete. A new report
id the engine holds by hand is refused at plan and at the write (slice B), not yet at readiness. "Only ours" now covers
`report.disable`, the enable of a no-entity report (`_restorable_report`) and the fix in place of one too (slice B, #1115
N1: at plan, readiness for the enable, the step and under the locks); that enable is compared as the old code wrote the
report, switched on, because a disable before slice B wrote no row (#1115 M4). A report of ours with no `APPLIED` row (made by code older than this rule, or a crash
before finalization) is refused for good, like a field with no `APPLIED` row (runbook `adapter-recovery-required.md`).
`entity.quarantine` now also refuses on an older site whose journaled field has no stored creation, so the rollback of
that `entity.add` is blocked there too.

**Lists on built-in types** (Q-968, answered on both sides; Eldon's side on a general word, not point by point). An
`entity.add` of a mapped type passes with an inline relation only when it is the list the mapping names
(`CONTRACT_CHILD_LISTS` in `mapping.py`, pinned to the mapping files): its id the mapping's `parent.relation` and its
target that child entity, both exact, a `child_table` of cardinality `many`, the child itself mapped, each list once.
The engine already has that list, so nothing is written for it (listed as `inline_relations`). Any other inline list on
a mapped type is refused (`unsupported_value_type`, Q-968 point 2) at plan, readiness and execute, and so is an inline
single reference there (point 1 and the first sentence of contract 5.4: an `entity.add` makes no engine field for it);
before, both were answered applied with nothing written. `relation.add` and `relation.quarantine` of a list stay
refused. A mapped type whose record holds any other relation can no longer be removed (`entity.quarantine`, a rollback
of its build): its undo would be the refused step, so a later failing step would lock the site; a plan that does not
touch it applies. That holds on an older site built with such a relation; that lock is open for a founder (ADR-0180),
and taking the relation off is refused too (`relation.quarantine` of a list, or of a reference the engine never held,
`_refuse_unheld_relation`). The only way out today is a new site
built from a Blueprint without that relation; building again from the same Blueprint is refused. One exception, read on the engine: a single reference added
later by `relation.add` (a real Link). While the engine holds every such reference as a visible Link to its target that
this adapter placed (`_held_references_only`), the type is removed, undone, rolled back and restored as before, the
Link and its values untouched; the plan reads it through `default_refusals`, readiness and execute through
`_refuse_unbuilt`, and the undo (an `entity.add` carrying the reference) passes only on the same read. A step whose
definition leaves out a reference the record holds is refused at plan (the plan judges the record as it stood before
the run), and so is a plan that also removes that reference first (execute would find it hidden); remove the reference
in one plan, the type in the next. Today's compiler emits neither for a type's removal (measured on the trading
fixture). A rollback that would restore a type an older site removed with such a relation, or whose Link is gone or
hidden since, is refused at readiness (the plan lets a restore through), with nothing written. A person who deletes or
hides the Link on the engine during a run, after the type's removal and before its compensation, leaves the site
`recovery_required` (the code before this rule compensated, and the record then named a Link the engine no longer
held). That is kept: the compensation reaches the backend as a plain execute, so letting it through would also let an
apply or a rollback through when the Link goes between readiness and execute. The trading template's
`price_list.lines` (to `price_list_item`, which the mapping gives no parent) is refused because the mapping does not
name it (the unchanged template was refused before this rule too, at five other steps, on the simulated engine);
`purchase_order.lines` and the other five mapped lists pass. The adapter makes no engine read of the list itself
(`parent.engineField`); the bench test (test_bpl_027_fixture_real_adapter test_05) reads that each of the six engine
types holds it as a Table of the named line type, and has not run before this change's first real-bench run.
A refused list gives the step's number and its reason code only, like every refusal (a plan step has no place for more;
the apply error carries `stepSeq` and `reasonCode`): it names neither the list nor what to change. Owner sentences for that belong to slice S4b;
no plan row or question of its own asks for them.

**Still answered "applied" and not written, and listed by the adapter** (Eldon 2, 45 and D3 on #938; fix round 1 of #966;
slice C, Q-961 option 1: both founders' answers of 2026-12-24). The one list is code: `NOT_WRITTEN_SETTINGS` and
`not_written_settings` in `frappe_backend.py`, read for a plan by `ChangeEngineAdapter.unwritten_settings(artifact)` (step,
element, setting, code, one plain English sentence). The plan contract has no place for it yet (`plan.schema.json` is closed),
so nothing shows it to the owner until a contract version adds one; the Arabic sentences belong to that owner screen (S4b).
`tests/test_bpl_033_unenforced_settings.py` walks the Blueprint schema from its root (fix round 1, M2): for every step kind
a section allows, every setting its element carries, workflows and roles included, must be written, refused, metadata or
in the list, so a new setting fails the test until it is classified. The list today:
- a field in a `field.add` or `entity.add`: `min`, `max`, `computed`, the Arabic label (only the English label is written,
  the Arabic one only when no English one is given), and the labels of a select field's choices (only the values are kept);
  the same for `/options` and `/labels` set later; the Arabic label of a relation;
- an `entity.add`: on a mapped built-in type, the inline list the mapping names (its name, `required`, `onDelete`; the
  engine's own list is used; every other inline list there is refused, Q-968 point 2, and an inline single reference by
  point 1), or, in the undo of a removal,
  a single reference the engine still holds as `relation.add` wrote it (nothing is written again), and `kind`, `labels`,
  `pluralLabels`, `numbering`, `components` and `workflow` (a workflow is written by its own steps);
- a `report.upsert`: `kind`, `labels`, `schedule`, `filters` (written empty; a new filter is refused, see below), and of
  each metric only `groupBy` (its `ref` and `display` are not written; a report with no `groupBy` gets only the ID column);
- a location: branch and department (no engine record, contract open question 11), and a warehouse's `labels`, `city`
  and `parent`;
- a `field.reorder` on a built-in type: the engine's own fields keep the engine's order (#985 item 29);
- a `settings.set` other than `i18n/defaultLocale` and `compliance/country` (the two `_sync_settings` writes);
- a `role.upsert` whose scope is a branch, warehouse or department (or none): every grant is withheld, so the role gets no
  access (`_role_grants`, ADR-0051); and a scope's `values` on a company or own-records role (fix round 2, Low 1: not
  used; the schema walk now gives a scope sample a reaching type, so a new key inside the scope fails the test);
- a `role.upsert` (fix round 1): the role's `labels`, `function` and `homeView`, `isAdmin` when true and
  `canUseChatActions` when false (none is written to the engine; other layers may read them from the Blueprint), the
  action `approve` (never given), and `create` and `update` (with `submit` and `cancel`) on a grant that has hidden or
  read-only fields (RM-018);
- a `workflow.upsert` (fix round 1): the workflow's and its stages' `labels`, a stage's `locksEditing` when true, and on a
  transition its `guards` and its `approval` (the engine does not check them: anyone allowed to take the step takes it),
  `notify`, `kind` and the Arabic action name;
- an `option.add`: the choice's labels; and every step of a kind with no engine write
  (`ENGINE_NO_WRITE_KINDS`: components, approvals, `entity.set_property`; dev and test only, refused elsewhere).
`provenance` is metadata, written nowhere. `meta`, `integrations`, `branding`, `assistants` and `modules` are carried by
no step kind (a plan cannot point there), so the list cannot name them. Not in the list because they need an engine read: `submit` and `cancel` on a
type that cannot be submitted, and a grant withheld because a hidden field cannot be masked or a child table is involved
(`_role_grants`). The `field.reorder` note stands on every reorder of a built-in type, not only on a real swap.

**Refused when nothing enforces it** (slice C, Q-961 option 1; a report's `filters` below), as `unsupported_value_type`, on a forward run only: at plan,
at preview and at the apply's own plan check (before readiness and before any write). A rollback or a compensation is never refused
for it: it puts back what the record held before.
- A field's `visibleToRoles` (in `field.add` or `entity.add`, mapped or not) that a role outside the list would read,
  judged on the site as the whole artifact leaves it (`visibility_gaps`): the one thing that keeps a field from a role on
  the engine is that role's own `hiddenFields` (role.upsert lays the field on a level the role does not read, and a
  caller's reads run as the caller's own user); `readOnlyFields` does not hide. Our Tool API strips such a field from tool
  results (services/operate/toolapi/generate.py `field_access`), but the record path through this adapter
  (`_execute_as_caller`) does not pass there, so that is no enforcement here. Not refused: an empty list (every reader),
  and a field every reading role outside the list hides (the template's `item.cost_price`, hidden by `sales_rep`,
  `branch_sales_manager` and `warehouse_keeper`). Fail closed: a field of a child entity, always (this backend writes no
  child table, so a holder named in the Blueprint proves nothing; fix round 1, Low 5); a rule that is not a list of role
  ids (refused, never a retryable error; fix round 1, Low 1; a role named twice, such as `["owner","owner"]`, is a list of
  ids and is accepted: fix round 2, Low 2); a role whose grant is withheld (its scope, or a hidden field
  the engine cannot keep from it) still counts as a reader. A `role.upsert` that would open such a gap is refused too;
  it is judged on its own definition, not on the role the plan ends with (fix round 2: so a step that drops a hide a later
  step puts back is refused). A gap the site already had before the artifact (a site from before this slice) blocks no other plan and no role step
  that gives nothing new, but a role step is refused when it would give that role its first real read of the field or a
  wider one (fix round 1, M1, `read_widens`): its scope reaches further (a branch, warehouse or department limit reads
  nothing, own records some, the company all), a hidden field goes away, a grant on the field's entity or one holding it
  gains `read`, `create`, `update`, `delete` or `export` (by the engine's type name; slice F, Low 1 of #1118: a role that
  already reads such a field gets no write or export of it either), or a grant on a child entity goes away; and, for a field not of a child entity, when the engine's rules
  would give the role a read of the field it does not have today (`role_gives_first_read`, read only at plan: a hidden
  field that had no place on the type withholds the grant until the field is added). That question reads the engine as it
  is before the plan, so what an earlier step of the same plan adds is taken as already there (fix round 2, M1 and Low 4,
  `_gives_first_read`, compared by the engine's names, so `later_` and `later` are one field and `widget_` and `widget`
  one type): a hidden field an earlier `field.add`, `relation.add` or `entity.add` adds is left out of the definition
  asked (it can only withhold, so leaving it out shows more read: fail closed), and a grant on a type an earlier
  `entity.add` adds and no entity of the site names is left out (the type does not exist yet; a gap on it is a new gap
  anyway). An error inside the question is the
  retryable `engine_unavailable`, never "no read"; an answer the write would meet as well (a missing or protected type, a
  conflict, too many levels) refuses the step; a backend without the question refuses it (fix round 2, Lows 5 and 6). A hidden field dropped on another
  entity is refused too, on purpose (it may free a withheld grant); the way on is to hide the ruled field in the same
  step. Adding hidden fields, taking actions away and narrowing the scope pass, and every undo runs. Own records to the
  whole company counts as wider. Also refused, on purpose: a forward restore of such a field (the way
  on is a role step that hides it in the same plan). Checked at plan and at the apply's own plan check, not in
  `check_ready`: the backend is not given the Blueprint's roles.

**Orders of steps in one plan** (fix round 2). Results on the simulated engine (tests in
`tests/test_bpl_033_unenforced_settings.py`, `TestOrdersInOnePlan`), or by reading where named. F is a field with a
rule, R a role that reads its type, H a field with no rule.

| Order in one plan | Result |
|---|---|
| `field.add` F, then R hides F | passes (the field step is judged on the end state; the window is below) |
| `field.add` F, no step hides it from R | the field step is refused |
| R hides F, then `field.add` F | passes; R's grant is withheld when written (F has no place yet) and `field.add` rewrites no rule, so R reads nothing of the type until a later plan writes it, judged then (by reading) |
| older site, R hides H the type lacks (reads nothing): `field.add` H or `relation.add` H, then R unchanged | the role step is refused (M1) |
| the same with H spelled another way that the engine names alike (`later_` hidden, `later` added) | the role step is refused |
| an `entity.add` of another id for the same type (`widget_` for `widget`), or any step that names it | refused at plan, `definition_conflict` (N1 of #1118, below) |
| the same with R hiding F too | applied; R does not read F |
| `role.disable` R, `field.add` H, `role.upsert` R | the role step is refused, as above |
| `entity.add` of a new type, then R gains read on it (R reads F already, or reads nothing) | applied; R's read of F is unchanged (Low 4) |
| R hides F, then R without the hide | the second step is refused |
| R without the hide, then R hides F (R hid F before) | the first step is refused, new and older site |
| either of the two above where R already read F (an older site's gap) | passes; nothing new is opened |
| another role's upsert or disable before or after R (R withheld, or R with a live grant that hides F) | passes; R reads nothing new (each role's read hangs on its own grant and hides) |
| `role.disable` R, then R as before / wider | passes / refused (the reviewer's runs) |
| R without the hide, then `field.quarantine` F (either order) | passes; the engine is given R with the hide of F, so R does not read the column the engine keeps (N4 of #1118, below) |
| `field.set_property /visibleToRoles` | refused at plan: this backend does not write it |
| `field.add` F_ (or a reference of id F) beside F on one type, live or put aside | refused at plan, `definition_conflict` (held point 1) |
| any step, with a stored inverse that would leave R wider than before (a rollback or a compensation) | the forward is refused at plan, `definition_conflict` (held point 2) |
| an inverse with no steps after a forward that widens R; a forward with no steps whose inverse widens R | refused at plan / the plan is rejected (H2 of Eldon's review of #1171) |
| a restore of an element held aside with another definition than the one held (H1 of Eldon's review of #1171) | refused before any write, `definition_conflict` (contract 5.6 restore rule) |
| a stored inverse that would leave part of the change: an element added still live, a part not back (High of review 6553914842) | the rollback is refused before any write, `undo_incomplete`, with what is left (contract 5.7) |
| a second workflow live on a type that holds one, in the plan's end state or in an inverse | refused at plan, `definition_conflict` (M1 of review 6552261300) |
| a workflow replaced by one of another id on the same type in one plan (the compiler's swap: upsert, then disable) | plans (card 52): the new one goes on in the commit in which the old one goes off; a stop between the two steps writes the old one back in the commit that switches the new one off |
| the old workflow switched off, then another (or the same one) brought on that type in one plan | refused at plan, `definition_conflict` on the disable (`_refuse_flow_gaps`): a moment with none |

**A workflow is replaced in one plan, the new one first** (card 52; the partner, 2026-12-31, "A as recommended for all",
PR #950 comment 8250066667; Eldon's side, #1171 point 4 "build the one-step swap now", PR #950 comment 8236842663, taken
by Eldon's side on Eldon's general word; Eldon has not read it). For plans applied
through the adapter there is never a moment with no workflow on its type:
- On the engine (`_FieldDeploymentAdapter`): the adapter takes the workflow engine's switch-off of the old one into one
  transaction with the new one. It notes that switch-off; it saves the new definition switched off (the engine's checks, its
  states and state field; the old one still guards), then in one transaction switches the new one on and every other one
  on the type off, reads back exactly one active workflow, and commits once. Anything else raises before that commit and
  the old one stays on (the workflow engine then holds the deployment for recovery, the old one active). That outcome
  names the new definition left saved switched off (`unswitched_workflow`) and says the old one is still on only when a
  read after the rollback shows it (`previous_still_on`). Saving a workflow, also one switched off, lets the engine fill
  the empty states of that type's documents, as on every earlier deployment; after a failed switch those states stay. An
  update in place and a first workflow keep the engine's path, and so does any switch-off outside a workflow deployment whose
  intent is written (the revert engine).
- The direct workflow endpoints (`apply_workflow_change`, also reached through `apply_configuration_change`, and the
  revert of a workflow deployment) refuse inside the engine unless `CHANGE_ENGINE_ENV` names a dev or test machine (unset
  or unknown counts as production; a check that cannot be read refuses), with `DIRECT_WORKFLOW_CLOSED`: the deploy before
  any workflow write (`adapter_only`), the revert before its hold (`direct_workflow_revert_closed`; a workflow deployment
  the adapter made is refused earlier, `adapter_rollback_only`) (BPL-050, ADR-0197). On such a site a workflow changes only
  through the adapter. A workflow that the direct endpoint put on a machine that now runs as such a site has no undo
  through the revert endpoint. If it has the name and type of a workflow the record holds live (only a live one counts),
  the next approved change of that workflow through the adapter, an upsert, writes the Blueprint's definition over it
  (read in the code, not run); no other step rewrites it. A workflow under the name a step writes that the record does
  not hold (live or put aside) on that type under that name refuses that step, whether it is on or off
  (`protected_subject`, ADR-0193 item 7). Where the
  direct deploy runs (a dev or test machine), it switches off the workflow that was on for the type, so after one under a
  new name the approved workflow is off and only the direct one is on. If a direct workflow is on and the record does not
  hold it live (one the record does not hold, or one the record holds put aside that the direct endpoint switched on
  again), every workflow step of the adapter on its type is refused (`protected_subject`, below) with nothing written,
  and this code has no way back: a person stops and asks both founders; no plan row covers it yet (as for a definition a
  stopped switch left saved, ADR-0193: a person acts by hand, here only after both founders agreed). A workflow the direct
  endpoint made that is off and has another name does not stop the adapter's steps and stays on the engine as it is.
- A stop between the two steps (a later refusal, a fault): the undo of the new one is its disable. When the record still
  holds one other workflow live on the type and the engine has the disabled one on, that other one is written back first
  and goes on in the commit that switches the disabled one off (`_flow_fallback`, the backend's `workflow_fallback`). It
  is written from the record's definition, so a change a person made to that workflow by hand on the engine is
  overwritten. The plan check counts the same (`_sim`). On a type with two live in the record (a site from before M1 (a)) the plan check
  does not know which one the engine has on and counts a disable as maybe none (so what could leave none is refused);
  when such a disable runs, the engine's active one is switched off with the other written back, never none.
- The other order, the old one off first, is refused at plan (above). A plan that only switches a workflow off still plans.
  A single step that moves a workflow to another record type also plans, and leaves the first type with none, as before
  this change.
- A workflow step on a type where the engine has a workflow on that the record does not hold live (made by hand or by
  another module, also under the step's own id) is refused, `protected_subject`: at plan (`_unheld_flow_on`: names only,
  read through the adapter's own engine session, not with the caller's rights; a read that fails refuses) and on the engine before any write (`_refuse_unheld_flows`, the ids
  the record holds come with the step as `held_flows`). It is read again as a locking read in the transaction of the
  switch (and before a first workflow or an update in place): one that appears only then stops the switch, and the run
  ends `recovery_required` for a person, the hand-made one still on.
- For a `workflow.upsert` or a `workflow.disable`, the engine's workflow of the step's name (the Blueprint id), on any
  record type and on or off, must be one the record holds, live or put aside, on the type the record holds it on
  (`_own_flows`, `flow_row_ours`); any other is refused, `protected_subject`: at plan (`_unheld_flow_name`), on the
  engine before any write (`_refuse_unheld_flow_name`, the ids come with the step as `own_flows`; for a disable as a
  locking read, also for the workflow it writes back), and as a locking read in the write's own transaction before its
  first write (`_FieldDeploymentAdapter._refuse_unheld_name`, for a replacement and for a first workflow or an update in
  place). The check uses the engine's own database lookup by name, the same one the write uses (the engine matches names
  without letter case), then compares the stored name and its type exactly. A read that fails refuses. A workflow put
  aside by a compensation, a rollback or a replacement stays the record's, so a later run writes it again.
- A crash in the middle leaves one workflow on: before the switch the old one, after it the new one; the apply then ends
  `recovery_required` for a person (`recover_interrupted`), never a second blind run. After a crash past the switch the
  engine has a workflow on that the record does not hold, so a later workflow step on that type is refused (above)
  until a person has settled the site. A crash before the switch, or a switch that failed, leaves the new definition
  saved switched off, which the record does not hold either: a later step with that name is refused (above). A person
  settles it, only under the conditions of `docs/runbooks/adapter-recovery-required.md` step 4 (which rows, the rest equal
  to base, never a workflow that is on): read the engine and confirm the old workflow is still the one active on the type;
  delete the new workflow
  the run left (switched off, not in the adapter's record); set its held `dep_wf_` row in `tabChange Engine Audit`
  (`PREPARED` or `RECOVERY_REQUIRED`) to `FAILED_CLEAN`; then clear the site as the runbook says. The next run applies.
Tests: `tests/test_bpl_033_rule_swap.py` (simulated engine, every commit observed) and
`tests/test_bpl_033_rule_swap_real_bench.py` (pinned bench, a second connection reads each commit).

**An undo that leaves something behind may not say "done"** (contract 5.7 since 0.4.3, ADR-0186; both founders, comments
8202827930 and 8202925967). Each apply of an artifact with an inverse keeps the record before it with its prepare intent
(`configBefore`: every setting document and every element, without an element's `provenance`, which no step carries;
the glossary and `_` keys stay, as only a hand-made step changes them). A rollback, after its plan checks and before any write, runs the inverse on a copy of
the record and compares the end with that record (`_undo_leaves`, `_left_behind`). What differs is refused: outcome
`rejected`, `rollback_not_possible`, `undo_incomplete`, the pointers in `details.fields` (an element added and still live,
one gone, one changed; inside an entity the field or relation; at most 32) and their number in `details.actual`. Nothing is
written, the site stays on the change and open, and a person makes a new change that takes the rest away. What the undo
puts aside (`retained`) is not left behind. Order counts only for a field or option list the change moved with its own
reorder (not a derived one) that the undo leaves as the change left it; a restored field at its former index is no
leftover (#985 H2). Lists whose order gives no step (role permissions, relations, transitions and their guards,
conditions, filters, an entity's components) are compared sorted by key. A row of the apply that does not read as
written, a record of another shape, two records that differ, or a record kept only by an apply that did not finish, is
refused the same way with every pointer the change touched (`_saved_baseline`, fix round 1 of #1188, Medium 1); the
record of an apply already marked undone still decides when no other is left (the mark is written just before the
rollback's last write of the site). Limits: this compares the adapter's record, not a read of the engine (the engine
checks above stay); an apply from before this rule kept no record (no row of it carries one; a row that is gone or lost
its record reads the same), and then a forward step counts as left only when no inverse step names its pointer, and
every undo step that may give access counts as left too (ADR-0193 item 5: every kind not on the list of kinds known to
give none, `_GIVES_NONE`, so a role, workflow, approval or report written, a workflow or approval switched off, an
`entity.add` or `entity.set_property`, a component step and a kind added later count; a `field.set_property` counts unless its property is known to give
none; switching a role or a report off does not, and a field or relation brought back must equal the one put aside);
an undo step that brings back an element an earlier change put aside counts as left too (L3 of the second read of
#1222, `_brought_back_from_earlier`). So a wrong undo step of a kind known to give none, at the right pointer or as an
extra step, passes (and a split or detached step of a new entity, which this adapter does not
plan yet, would count as left); an undo that puts a moved list in a third order (neither as before nor as the change
left it) is not reported; the record is kept per apply with an inverse, also after it is undone (size not measured). A forward whose inverse can never run (a restore with another definition, a
reorder of other keys) still plans; its rollback refuses it before any write (`definition_conflict`). Refusing it at plan
would turn about 30 existing tests red that apply such forwards on purpose to test the compensation, which picks each
undo its own way and can still go back clean; that is left for the next part of BPL-033.

**What this rule does not cover yet** (said openly; fix round 2, Low 3). Each open one is for slice D2 of BPL-033.
- Closed on the engine (round 2 of the fix of Medium 1 of #1128): a rollback and a compensation are not judged at plan,
  so a hand-made inverse (checked by its hash only) can put a role in the record without a hide, for example an inverse
  whose role step drops it. On the engine both are held to what each role read (the two bullets below): such a role reads
  the field there only if it read it right before the run, or, for a rollback, right before the plan it undoes. The
  record too since held point 2 of BPL-033 (`_refuse_loose_inverse`): on a forward run, before any write, the stored
  inverse is run on copies of the record, whole (as a rollback runs it) and walked back from every step (as a
  compensation picks its undo, `_undo_for`); no state on the way may give access the record before the forward did not
  give, except what the forward gave at that point (`_wider`: an element live that was not, a role with a wider scope, a
  grant, action or flag it did not have, or a hidden or read-only field dropped; a field rule that names more roles or is
  gone; a workflow with a move or a role on a move it did not allow, or a state that no longer locks editing; a
  report with more readers or columns; an approval changed; a workflow or approval gone counts as a guard gone, a new one
  as no widening). A workflow is judged on what the engine writes of it (`_flow_view`: the first state, each state's
  `doc_status` and its edit role, a state gone), and on the one workflow the engine keeps active on a type
  (`_deploy_workflow` switches off the one active there before): a type left with none, or with another one, is wider
  (fix round 1 of #1171, M1). Site settings are not judged, and that includes the compliance settings: an inverse may
  set the compliance country, VAT registration or e-invoicing under a rollback approval alone (Low 3 of Eldon's review
  of #1171; a rollback of settings stays the founders' call). An inverse with no steps is judged as a rollback that runs
  nothing, and a forward with no steps whose inverse would widen is rejected whole (H2 of that review); only a first
  build may carry no inverse, and on a site that holds anything a missing one is judged as a compensation. The check
  runs element by element (M2): each element's states are copied and judged only for the steps that name it: a step
  runs three times on a copy (forward, rollback, its compensation) with about eight judgements, counted in the tests.
  Many steps on one element (fix round 2): each state of the element is kept once by its content, each undo of a kept
  state runs once and each state is judged once, so the walks back from every step share their states. On the
  simulated engine, 500 forward and 500 inverse steps spread over many elements take about 0.4 s of checking (before:
  about 111 s); on one element (one role, one workflow, an entity's own properties, the fields of an entity whose label
  is set or whose fields are reordered in full) about 0.6 to 0.9 s of checking and 2 to 3 s through a whole plan
  (before: 155 s for 499 steps on one entity). A seeded comparison with the full walk on whole copies of the record keeps
  the two equal. An entity stays one part when a step changes it as a whole (added or put aside, a reorder that leaves
  out a key its list may hold, a property outside the allow list); a step or put-aside entry that may place an element
  under another id than its pointer's makes the whole record one part. Known gap: for one such part, the check still
  grows about with the cube of its steps when the walks share no state (an inverse that changes every field: 200 field
  steps under an entity kept whole take about 33 s of checking, 17 s before fix round 2; the record as one part, 200
  steps about 7 s), and 500 such steps that do share them take about 4 s of checking; the founders are asked about it. Where a whole undo ends (a rollback, or a compensation that undid every
  step), nothing that was there before the forward may be left wider, and what the forward only added may be left (a
  missing or wrong inverse step; contract 5.6) only if nothing is then wider than the state the undo started from
  (`_ends_wider`). Where a compensation stops early (no undo step, or a removal that cannot run), it may leave the
  forward's own state but nothing wider than it (`_stops_wider`). A leftover within these limits does not stop the plan:
  a compensation ends `recovery_required`, and a rollback is refused before any write (`undo_incomplete`, the next
  section; before contract 0.4.3 it answered `applied` and left the added element live). Else the forward does not plan
  (`definition_conflict`). The artifact id
  is the hash of the whole artifact, inverse included, so a rollback runs only the inverse judged at its apply. Not
  covered: a forward applied before this check (its rollback is held on the engine only, as above); an inverse that
  narrows passes (a narrower record is no widening, and the compensation's own record check still fails it closed).
- Closed (H1 of Eldon's review of #1171): a restore of an element held aside takes the definition held. After every
  step the record and the engine hold one definition of an element: the contract 5.6 restore rule (`definition_conflict`)
  holds before any write (`_exec`), for every kind, at the plan of a forward and of a rollback.
- Closed (N4 of #1118): a quarantined field with a rule keeps its column on the engine, so every role written to the
  engine (forward, readiness, rollback, compensation) is given the hide of each such field on its type that its rule does
  not list it for (`_engine_role_step`), also once the Blueprint drops the hide with the field (the validator asks it to,
  BP-REF-001); a grant with no `hiddenFields` counts as hiding nothing. The record keeps the role as written. An added
  hide whose field the type no longer holds in any form is dropped by the backend (`_quarantinedHides`: nothing to read,
  and an unplaced hide would withhold the whole grant). Such a role gets the rights of a masked grant, as any role that
  hides a field. A site written before this keeps the old read until a plan writes that role again (that plan is the way
  out). A grant on a whole entity put aside is refused at plan. A compensation (also of a failed rollback) puts aside
  again what its run added, so its hides are taken from the fields put aside before the run, the ruled fields the run
  added (a restore or a first-time `field.add` / `entity.add`) and the site as it is at each undo (fix round 1, M1);
  a field the run itself put aside comes back live and gets no added hide (a role that read it before reads it again).
  When the run added a ruled field, every role the record holds with a grant on that type that the rule does not list,
  and that the compensation did not write back, is written again on the engine alone with that hide (`_rehide_added`:
  the run can fail before its role steps). Those roles then carry the limits of a masked grant (no create or update on
  that type; run: a role with read, create and update keeps only read) that the record does not show, as any role kept
  from a put-aside field; code before this did the same at the next plan that wrote the role, and nothing lifts it while
  the field stays put aside. Nothing tells the owner; applying the same change again, or a plan that writes each such
  role, puts the engine back in line with the record (L-a of the #1128 fix-check). A failed write ends `recovery_required`.
- Closed (Medium 1 of the review of #1128): a compensated run never leaves a role a read of a ruled field outside its
  rule that it did not read before the run. The columns a failed run added stay on the engine, so a hide that had no
  place before the run (the role read nothing: its grant was withheld) can now be placed, and the role written back as the
  record holds it would get the grant, with no hide for a live ruled field it never hid (a site from before slice C). So,
  before the first write, the adapter reads on the engine, for each role the site holds or the plan names, the types it
  holds a rule on and the ruled fields outside its rule it reads (`_closed_reads`: a rule of the role on the level the
  field's engine field sits on; a field of a child entity counts as read by a reader of an entity holding it; a type or
  column the engine does not hold is read by nobody, also through a holder (held point 3: a child field whose column
  is not there yet is no read a rollback could give back); a read that fails ends the run `failed_clean`,
  `engine_unavailable`, before any write). Every role write of the compensation (the undo of a role step and
  `_rehide_added`) is then held to it, per grant (`_clamp_reads`, on the engine's step only; the record keeps the role as
  written): a grant on a type where the role held no rule before the run is left out, so the role again holds none there;
  on a type where it held one, each ruled field there outside its rule that it did not read is hidden as well (named in
  `_quarantinedHides`, so a hide whose field the type does not hold is dropped). After the compensation the same read is
  taken again; a role that now reads such a field it did not read before ends the compensation `recovery_required`
  (runbook `adapter-recovery-required.md`), whatever opened it. Reads a role can lose in a compensation, named here
  and, when one is lost, in a log warning `compensation left a role without a read it had before the run` with the
  tenant, each (role id, entity id, field id) read and each (role id, engine type) rule lost, ids only, never a value
  (taken from the read after, so only when a step took effect; no contract field carries it): a field put aside
  before the run that the role still read (a site written before N4) is hidden from
  it, as above; an added hide that cannot be placed (a ruled field on a native level 0 field, or one the contract keeps
  on another record) withholds the role's whole grant on that type, as the bullet below says. A grant left out loses
  nothing: the role held no rule on that type before the run. A ruled field of an entity of kind child is judged on its
  own engine type and through the level 0 of every entity holding it (this backend writes no child table); a hide on a
  holder cannot close such a field, so a grant on a holder type is left out when the role is outside the child field's
  rule and did not read it. With no step that took effect the read after is not taken (nothing on the engine changed).
  Not covered: a role made by hand in the engine is not read (below). Not fail closed (L4 of the read of #1128): the
  read is taken only through the runtime backend's `_site_session` and `_rule_rows`; a backend without either (none
  today; a rename would do it) takes no read, so no compensation or rollback is held to one and nothing is logged. The
  tests of this fix break when either name goes; making that case refuse the run is a follow-up.
- Closed (round 2 of the same fix): after a rollback a role reads a closed field (a ruled field outside its rule) only
  if it read it on the engine right before the rollback, or right before the plan the rollback undoes; a rollback gives
  back what was there, never more. On the older site of the review (`mgr` hides only `later`, which the type lacks, so it
  reads nothing), a plan that adds `later` and has `mgr` hide `later` and the ruled `secret` applied, and its rollback
  wrote `mgr` back hiding only `later`, now placed: `mgr` read `secret`, which it read at neither moment. How: the read
  an apply takes before its first write is saved with its prepare intent (`closedReads`, the JSON payload; no table
  change) and marked `finalized` when the apply finishes. A rollback loads it for the apply of the artifact it undoes
  (`prepare_intents`, this tenant's rows only; `_saved_reads`: only an apply that finished and is not yet undone; the
  rollback marks it `undone` when it finishes, so an apply of the same artifact again keeps its own; a replay saves
  nothing new; several, none expected: only what all of them found). Each role step of the rollback is given to the
  engine with the hide of every ruled field outside its rule that the role read at neither moment
  (`_rollback_role_step`; no grant is left out but one on a type that holds a child entity's ruled field the role
  read at neither moment, so a grant the plan took away comes back, and a grant the engine
  withheld before can be given with those hides: `mgr` above then reads `customer` without `secret`, as the record
  grants; "never more" is about closed fields), and a read before
  finalize ends the rollback `recovery_required` (stage `finalize`, the log line `rollback opened a closed field`; runbook)
  if a role reads such a field anyway. Example given back: `clerk`, which read `secret` on a site from before slice C, is
  narrowed by a plan to hide it; the rollback gives the read back, and the engine's rules are those before the plan.
  Fails closed: with no saved read (an apply from before this change) or one that does not read as written, only the
  read right before the rollback counts; the rollback is never blocked for that and finishes, and the adapter logs a
  warning `rollback kept a closed field hidden, no saved read of the plan it undoes` with the tenant and each
  (role id, entity id, field id) kept hidden (an added hide, or a grant on a holder left out for its child's field),
  never a value; a plan cannot give such a read back (a first read of a closed field is refused at plan). No contract field carries that notice (the apply and
  rollback outcomes have none): it is a log line, and the runbook says what to do. Reads a rollback does not give back,
  named: a read lost that way; as above, a grant whose added hide cannot be placed (withheld whole); and a ruled field
  the plan put aside and the rollback brings back: the hides of the rollback's role writes are taken before its first
  step, when the field is still put aside (N4), so a role written there hides it even if it read it before the plan (a
  site from before slice C), and it stays hidden. The record and
  its export hash are the rollback's as before (only the engine's copy of a role changes).
- A field with a rule whose id is a native field of the type on level 0 (`customer_name` on Customer), or one the
  contract keeps on another record, can only be kept from a role by withholding the role's whole grant on that type
  (`_hidden_fields` never moves a native field). A first-time `field.add` of such a field is refused at plan
  (`unsupported_value_type`, fix round 1, L4). Not refused: its restore, an `entity.add` of a mapped type that carries it,
  and a site that already holds one; there every role outside the rule that hides it has no access to that type, and
  nothing tells the owner (fail closed). D2.
- Closed (held point 1 of BPL-033, Low 3 of the read of #1128): two field or relation ids of one engine type that the
  engine stores in one field (`secret` and `secret_` are one `custom_secret`; a field and a relation of one id; a field
  and the contract's native field it maps to) are refused at plan (`definition_conflict`, `_refuse_column_aliases`), on
  the same terms as the types below: live or put aside on the site, in the artifact's end state, or named by its steps;
  a pair the site already holds both of is not refused, except inside an entity put aside: its fields are not counted
  as held, so an older site whose type holds such a pair cannot restore that entity (`definition_conflict`; fails
  closed, Low 1 of Eldon's review of #1171). Roles, workflow states, reports and workflows need no such check:
  each is named on the engine by its own id (a role or a state with the `bp-` prefix), so two ids never share a name.
- Closed (N1 of #1118): two Blueprint ids that the engine names as one type (`widget` and `widget_`) are refused at plan
  (`definition_conflict`), on any step that names one of them (pointer, a grant, a report's or workflow's entity, a
  relation target), also when one is on the site, held or put aside, and the other comes in the plan. A pair a site
  already holds both of is not refused, so no site is stuck; there a grant is matched to a ruled field by the engine's
  type name (`visibility_gaps`), so a grant on `widget_` that hides nothing counts as a gap of `widget`: a role step that
  opens that gap or gives the role its first read of the field is refused (the rule above), while a read such a site
  already granted stays until a plan writes that role.
- A role made by hand in the engine (not ours) reads a ruled field: only our own roles' hides protect it. D2: always lay
  a ruled field on a protected level, proven on the bench.
- Inside one apply, the steps are written one by one and record reads do not wait for the apply (no site-state check on
  the record path: `execute_action`, the action policy, `_execute_as_caller`; by reading), so a reader can see the state
  between two steps. If a later step fails and its compensation fails too, the site stays `recovery_required` and that
  state stays until a person fixes it. After a first-time `field.add` F and before the role
  step that hides it, F sits on level 0: a new column is empty (a default is in the Blueprint, not data), and a value
  written in that moment can be read (D2). A restored ruled field does not: it keeps the level the added hides (N4)
  kept it on while it was put aside, so no role outside its rule reads it between the two steps, nor after a stop
  between them, compensated or not (held point 5, `test_bpl_033_held_points.py`). Where a restored field sits on level 0
  (a field with no rule whose only hide went with it, or a site whose roles were written before N4), the roles that read
  it in that moment read the column before the plan already. The engine's hidden mark stops no record read: shown on the
  real bench (`TestBpl033HiddenMarkOnLevel0` in `test_bpl_068_real_bench.py`, green in CI).

**A report's `filters` are refused** (Q-961 option 1, both founders 2026-12-24; card 52 round of BPL-033). Nothing applies
them (the engine gets them written empty), so a `report.upsert` whose definition carries a filter is refused at plan,
preview and the apply's own plan check, `unsupported_value_type` (`_refuse_unenforced`), as a forward step only. Not
refused: no filters or an empty list, and a report equal to the one the site already holds (live or put aside) except its
labels (a site from before this rule is not stuck; a changed filter, more readers, other columns or another entity with
the same filters are refused). The example Blueprint, its sealed samples and the trading
template lost their filters in WEB-062 (#1174). The list above still names `report_filters` for such an older report.

Component binding (ERP-046, contract 4.4, ADP-C-074 to ADP-C-076): after the integrity and target checks the adapter
refuses, forward and inverse, a component level below the site class's, an unknown site class, and on a production site
an artifact without levels and digests (schema 0.1.0 or 0.2.0, `component_not_eligible`, pointer `/components`). That
last refusal (`require_binding`) is on by default in every build, test builds included. Only the literal `False` turns it
off, and only in a build with test hooks, which an environment set to production, empty or unknown refuses. A test that applies an old
sample to a production site says so by name: `harness.make_old_sample_adapter`, or `make_harness` and
`make_frappe_harness`, the test builds that run the whole shared suite (ADP-C-075 run (1)). On a production site each
part lists every component a step puts to work and every component the site already runs (`component_not_eligible`).
A bound document type names its component (BPL-050): on a production site, and on every site of a production adapter,
an `entity.add` of a document type that posts to the ledger or to stock needs a binding in its
definition that names a component (an entry of `components` with a non-empty string `component`), in the artifact and in
its stored inverse; else the request is refused before any handler with `component_not_eligible` and the step's pointer
(`/steps/<i>` or `/inverse/steps/<i>`), on plan, preview and apply alike; on a rollback the check judges the inverse,
the part that runs. A step whose entity cannot be read
is refused the same way. A finished run sent again keeps its stored outcome (ADR-0041). An id is judged by the engine
type it resolves to (`_posting_type`): the types of the entities whose `ledgerEffect` is not `none` in the engine mapping
contract (`POSTING_ENTITY_IDS`, pinned to its examples by a test) and the engine's other posting types
(`POSTING_ENGINE_TYPES`).
The level is the sender's claim until artifacts are signed (ERP-054).

## Option steps on the engine (BPL-050)

`option.add`, `option.quarantine` and `option.reorder` write a select field's options on the engine in every environment,
proven on the pinned bench (`test_bpl_050_options_real_bench`, run by `run_real_bench_ci.py` with the backend in
production): a reorder of the options and of the fields, a removal of one and of two options as the compiler emits it, a removal
with its reorder, a re-add after quarantine (back in its former place), the rollback of each, and a compensation after
a fault, each read on the engine itself. Before any write:

- the plan reads every option step on the engine as the earlier steps leave its list, and the stored inverse on the
  lists the forward leaves (`option_refusals`), so it refuses up front what the option checks of apply and of the undo
  would refuse: a native or hand-made field (`protected_subject`), a missing field (`subject_missing`), a list this
  adapter did not write, a reorder that does not name exactly the values held, and an `option.add` with no later
  reorder of its list (`definition_conflict`); a type the engine does not hold is `subject_missing`;
- an add of a value the engine already holds, or a quarantine of one it does not hold, changes nothing there: a person
  changed the list, so it is refused (`definition_conflict`) at plan and at the write, never reported as done;
- reorders come in pairs (the compiler emits a reorder in both directions or in neither): on the engine every forward
  reorder needs an inverse reorder of the same kind at its pointer, and every inverse option reorder a forward reorder
  at its pointer, derived or not; else the step is blocked (`definition_conflict`). The in-memory adapter asks this of
  derived forward reorders;
- steps keep the contract's order (9.4 items 1 and 2): in an artifact with a field reorder or an option step (forward
  or stored inverse), a step whose `seq` is not its place, whose `phase` is not its kind's, or whose phase is below an
  earlier step's is blocked (`definition_conflict`) on both adapters, so a reorder runs after the additions and before
  the removals. The phase comes from the kind (`STEP_PHASES_V1`, the schema's `phasesV1`), so it holds without the
  schema validator too. An artifact with no field reorder and no option step, in the forward or the stored inverse, is not
  judged by this rule;
- on a production adapter, an artifact that adds a new field to a type the site's record already holds carries the
  `field.reorder` of that type (the compiler derives one for every add since schema 0.2.0), else the add is blocked
  (`definition_conflict`), at plan, at apply and at rollback (the stored inverse); with it, the engine holds the record's
  field order. This holds for every artifact schema the adapter takes (a pre-binding 0.1.0 artifact reaches a production
  adapter on a sandbox site only). A restore of a removed field and a field of a type the same artifact adds are not
  judged; neither is an adapter that is not production (for it, the field order section above says how the engine places
  a field until the first reorder of its type). A relation is not part of the field order (the record keeps relations in
  their own list, and there is no relation reorder): `relation.add` puts its reference field where the engine puts a new
  field and leaves the order of the record's fields on the engine as it was, so it is not judged here
  (ADR-0197);
- a field reorder whose `order` names a key the Blueprint does not hold is `definition_conflict` (contract 9.4 item 6);
  a Blueprint field the engine no longer holds stays `subject_missing`;
- an embedded inverse must carry its forward's `artifactSchema`, else `invalid_request`.

Known limits:

- an older artifact of a single option removal (a forward quarantine and an inverse add with no reorder, as the compiler
  emitted before ADR-0196) cannot be applied: the engine cannot put the restored option back in its former place, so the
  plan refuses it (`definition_conflict`). The compiler now derives the option reorder in both directions for every
  change of an option list, and that shape applies and rolls back on the bench (`test_9`);
- a record that holds a quarantined option keeps its stored value, but saving it again through the engine's own checks
  is refused until a person picks one of the offered values (seen on the bench).
- a choice order set by hand on the engine is kept once the adapter has written that list: every write of a select
  field's options by this adapter (option steps, `field.set_property` of `/options` with a value, their rollback and
  compensation) goes through the guarded writer with a witness of the options it wrote last on that field for this site
  (`_option_last`: its `APPLIED` property setter deployments of `options`, each storing its place among ours,
  `optionSeq`, taken under the writer's locks, the field's own row as it found it, `optionOwn`, and that row's
  `creation`; a stamp of an earlier field of that name, deleted and added again, is no witness). Two places hold a
  hand-set list: a property setter (what the adapter writes, and what the engine shows) and the field's own row (its
  Custom Field, or the DocField of a type this adapter made), where the engine's own form saves a custom field's options
  and where our setter hides them. Judged (`_options_touched`): the options shown must be the witness, and the own row
  must hold what our last stamped write found there or that write's value (any save of that form copies the options
  shown into the row, even one that changes only a label). Read at plan for each list an option step names, before each write, again
  under the writer's locks and once more as a locking read just before the write; else `definition_conflict` with
  nothing of ours written (a save that lands at the last read ends the write `FAILED_CLEAN`). Not judged: a field with
  no stamped write of ours yet (an older site, or any new select field before its first change of options): the
  options it was created with are not stored, so an order a person set in either place before then is taken as the list
  and our first write shows the Blueprint's order over it; the first write stamps it. A person who picks in the form
  exactly the list the own row already holds leaves no trace (the engine writes nothing). Not judged either: a
  `field.set_property` of `/options` with no value (no compiler emits one) on a field whose own row holds no options,
  which removes our setter unjudged and unstamped (on any other field it writes the empty list through the witness);
  after it the next write of that list refuses until the stamped list is shown again. Two stamps at the top place with
  different values refuse. On a type this adapter made, the field's own row is read without a lock: a save of that row
  by a person at that moment is hidden by the setter we then write, and the next write of that list refuses. There a
  new DocField row takes its type's `creation` (the engine's `set_user_and_timestamp`), so a field deleted and added
  again on such a type keeps its old stamp, and the next write of that list may refuse (it fails closed).
