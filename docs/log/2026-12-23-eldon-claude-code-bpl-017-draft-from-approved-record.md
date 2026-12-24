# Session log: bpl-017-draft-from-approved-record

Date: 2026-12-23
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-017

## Summary
The factory drafts only from a sealed, human-approved BPL-016 record named by id (Q-424). Before this, `Drafter.draft` took a request dictionary from the caller and checked no approval at all. Tier 3: needs the line-by-line human review and a review by a different model.

## Files touched
- `services/blueprint/factory/drafting.py`: `draft(record_id, now, attempt=1)`, a host-wired `source` (the BPL-016 store), `approved_record`, `covered_by`, `record_version`, `request_of`, codes `FDR-016` to `FDR-020`, a second read of the record just before the draft is moved into place.
- `services/blueprint/factory/README.md`: new; drafting from a record, every refusal and its cause, limits.
- `services/blueprint/tests/factory/test_drafting_approved_record.py`: new, written before the change (279 failed and 52 errors across the three files before it; all pass after).
- `services/blueprint/tests/factory/test_drafting.py`, `test_promotion.py`: every existing case kept; each now drafts from a real approved record. Hostile content BPL-016 would refuse is put in the record by a writer who holds the key, so the drafter's own content checks stay proven.

## Task trail
- One agent, no sub-agents. Baseline on main: 4483 passed in `services/blueprint/tests`.
- 18 guards were removed one at a time; each removal failed at least one new test.

## Security self-review
- **Untrusted input.** The caller gives a record id (`CR-` and 16 hex, full match) and an attempt number. Need, id, title and description come from the sealed record, pass the injection, per-client, personal-data and rigid-zone checks again, and reach the model only as one `untrusted` block. A malformed id is not copied into the audit record.
- **Approval.** Status, outcome, the human in the last history event, the draft digest and the need must all agree. No argument, dictionary, look-alike store, subclass or replaced `get` can stand in for the seal check. The module has no approval path; a model reply that claims approval is refused.
- **Seal.** Wrong key, missing key, unknown key id and any change after sealing are refused. The store reports a wrong key and a later change as the same failure, so the reason names both.
- **Tenant.** A principal from any tenant is refused before the record is read. Tenant references and evidence reach neither the model, the draft nor the audit. A "record of another tenant" check was not invented: see Open.
- **Replay.** Folder and model call key are bound to the draft digest. A second draft of one approved version in one sandbox root is refused before any spend. `attempt` allows a retry after a refused reply, which otherwise replays for 24 hours.
- **Time of check to time of use.** The record is copied once, used, then read and verified again after the `pending` audit record and just before the move. A change, removal, key change or library supersession during the model call leaves no draft. A small window remains until the move; the result is still an unreviewed sandbox draft.
- **Fail closed.** Any exception in the read is a refusal with an audit record; an unreadable library manifest is too.

## Decisions
- None new. Q-424 (approved records by id), Q-600 (staff only) and ADR-0065 (Proposed) are applied.

## Open
- **Tenant rule, founder decision.** BPL-016 records are global by design (hashed tenant references, no owning tenant) and staff tokens carry no tenant, so "belongs to another tenant" has no defined meaning for a staff caller. Options: keep records global (recommended, as built), or add an owning tenant to the record, which changes BPL-016.
- **Withdrawn and superseded** are not BPL-016 statuses, and `component_request.superseded` has no producer. The drafter refuses any status but approved, and judges superseded from the library folders.
- Q-420 asks for two approvers, one a founder. BPL-016 records one, so one is what the drafter can verify.
- BPL-016 approves component ids in namespaces in use (such as `sales`) that the drafter then refuses (`FDR-014`).
- Found in `component_request/pipeline.py`, not changed: an empty master key (`integrity_keys={"k1": b""}`) is accepted, and seals made with an empty key then verify. Q-428 says the service must not start without a key.
- Stale text outside this task's paths: `services/blueprint/README.md` (drafting paragraph: old signature and `FDR-001..015`) and ADR-0065 (Proposed: "Not built yet: the link from an approved BPL-016 record", and a retry needing a new request id).

## Tokens or cost
Unknown.

## Next step
BPL-017: open the PR when a slot is free, with the two stale texts fixed in it; then the review by a different model and the line-by-line human review.

## Fix round 1 (2026-12-23)
Independent review by claude-sonnet-5-6 at 5f364a3a1: FIX NEEDED (2 Medium, 4 Low). Fixed by claude-opus-5-6, tests first: 55 cases failed before the change, all pass after. 18 new guards were removed one at a time; each removal failed a test.
- **M1, weak sealing key.** `component_request/pipeline.py` `_key_ring`: building the store is a `ValueError` for a key that is not bytes of 32 or more (also one that is not active, or that a ring entry of the same id replaces), an empty or non-text key id, an empty or malformed ring, and a `key_id` that names no key. New `tests/component_request/test_weak_keys.py`; short keys in the tests, one in `services/discovery`, are now 32 bytes or more. Nothing outside tests builds this store today, so no running host changes.
- **M2, approved but not draftable.** `factory/README.md` says which approved records the drafter refuses and that approval is final. Three cases through the real pipeline pin it. BPL-016 is unchanged.
- **L3.** `services/blueprint/README.md` and ADR-0065 (Proposed) describe drafting from a record.
- **L4.** The field-order test now fails if the block or the hash loses its sorting.
- **L5.** Promotion records carry `record_id` and `approved_record`.
- **L6.** `record_id` is set before anything can refuse, so a staff refusal or a broken principal names the record.
- **`factory/codegen/generate.py`.** Only its own tests import it, so nothing real can reach it. `factory/README.md` says so and lists the checks it lacks. Code unchanged.

### Security self-review of this round
- **Key strength.** Length and type are checked, not randomness: 32 equal bytes pass. The key service must create the key.
- **Messages.** The errors name the rule and never a key or its length; tests check this.
- **No key at all** still builds a store, as before. It cannot approve, and the drafter trusts nothing from it. "The service must not start without a key" (Q-428) belongs to the host, which does not exist yet.
- **Audit.** `record_id` is copied only when it fully matches the id pattern, also for a caller who is not staff. The record is still not read for them.
- **Promotion** copies the approval from the trusted `drafted` audit record, never from `draft.json`, which must equal it.

### Checks after merging main (59fa17829)
- `services/blueprint/tests` 4630 passed. `services/discovery/tests` 860 passed, 5 expected failures. The other discovery folders CI runs (accountant view, gap analysis, quote, template flow) 455 passed.
- `check_docs`, `check_repo_hygiene`, `check_plan_independence`, `scan_secrets`: OK. Not run: `finish_session.py` (it needs an open PR), CI.

### Open after this round
- Closed above: the empty master key and the two stale texts listed under Open and Next step.
- **Founder decision (review M2):** should BPL-016 run the drafter's word lists before approval, so a human is not asked to approve what cannot be drafted?
- `component_request/README.md` does not state the 32-byte rule (outside this task's paths).

## Last points after the round 2 review (2026-12-23)
Round 2 by claude-sonnet-5-6 at a3f80174c: APPROVE with two Lows, both closed here by claude-opus-5-6. Promotion refuses a draft record that names no approval, or the approval of another record (`PRM-004`): 10 cases promoted the draft before the change and are refused after it, and removing any of the three new conditions fails a test. `factory/README.md` lists every check `codegen` lacks, and `component_request/README.md` states the 32-byte key rule. Main had not moved. `services/blueprint/tests` 4640 passed, `services/discovery/gap_analysis/tests` 173 passed; `check_docs`, `check_repo_hygiene`, `check_plan_independence`, `scan_secrets` OK. Promotion trusts the audit record for the approval and does not read the BPL-016 store again. Not run: `finish_session.py` (it needs an open PR), CI. The row stays `doing`.

## Fix round 2, before the PR opens (2026-12-23)
A second independent read of the risky parts by claude-opus-5-6 at ddb6f52b2 asked for eight small points. No caller of `draft()` got a draft without an approval; the weak place was `promote()`. Fixed by claude-opus-5-6, tests first.
- **Promotion reads the approval itself.** It no longer rests on the audit copy of the approval. `Promoter` takes the BPL-016 store as `source`, reads the record again just before the `pending` record, and refuses with the new code `PRM-009` when the approval no longer stands or is not the one the draft names. The entry above says `PRM-004` refuses "the approval of another record". That held only when the two ids differed: a draft whose two ids both named another approved record was promoted.
- **Time.** `draft()` refuses a time that is malformed or before the approval (`FDR-001`, reason `now`), `promote()` one before the draft (`PRM-007`). Audit records keep `at` only in the right form.
- **Library.** A library folder that is missing, empty or not fully readable, or a broken file in it, is `FDR-020` `library_unreadable`. Before, a missing or locked folder counted as "nothing covers this need". One case beyond the tried patch: a file nested too deep to parse.
- **Staff check.** An agent run or a delegated session cannot draft (`FDR-015`), as it already could not promote.
- **`codegen`.** `tests/factory_codegen/test_codegen_not_wired.py` fails when a Python file outside that package loads it. It reads the syntax tree, so an import spread over several lines is seen too.
- **Text.** `factory/README.md`, the service README and ADR-0065 (Proposed) follow the code and name two more kinds of approved request that drafting refuses (`FDR-001`, `FDR-002`). Both were reproduced through the real pipeline.

### Checks of this round
- 38 new cases and one changed one (a broken library file) fail on the old behaviour and pass now (for the promotion cases the old class was given an unused `source` field, so the missing argument is not what fails). The other six new cases pass on both by design: a draft at the exact approval time, a promotion after a reseal under a new key, two cases for checks that had no test, and the two `codegen` tests.
- 30 guards were removed or weakened one at a time; each made a test fail.
- `services/blueprint/tests` 4684 passed, `services/discovery/gap_analysis/tests` 173 passed. Repo checks: OK. Not run: `finish_session.py` (it needs an open PR), CI, the folder tests as root or on Linux.

### Open after this round
- A review of this round by a different model, and the line-by-line human review.
- Later slices, not in this PR: name and description taken from the approved record in code; two approvers and who may promote; the word checks before approval; a `withdraw` step for an approved request; a sealed, append-only audit store; the drafter's audit naming a folder it could not remove.

## Findings of the review of 5737a3e71 (2026-12-24)
Review by claude-sonnet-5-6: two findings and text nits, no way past the approval gate. Fixed by claude-sonnet-5-6.
- **F1.** `tests.yml` runs the `codegen` guard test on every workflow run. Before, only a change that selected the blueprint suite ran it. Proof: an import added in `services/control-plane` fails the step's command; removed again. The test reads static imports and names that start `factory.codegen`; a relative or built-up `import_module` name is not seen.
- **F2.** A library folder that holds a linked folder is refused (`FDR-020` `library_unreadable`). Both new cases drafted the need before the fix. No link is in `components/` or `services/blueprint/library/`.
- **N1.** `factory/README.md` names the one refusal that comes after the model call.
- **Checks.** `services/blueprint/tests` 4686 passed, `services/discovery/gap_analysis/tests` 173 passed, the four tests that read `tests.yml` 85 passed and 14 skipped; `check_docs`, `check_repo_hygiene`, `check_plan_independence`, `scan_secrets` OK. Not run: CI, `finish_session.py` (it needs an open PR).
- **Open.** A different-model read of this delta and the line-by-line human review.

- **Dead link (line-by-line, 2026-12-24).** Any link in a library folder is refused (`FDR-020`): a link to a missing folder, a link to a file and a link loop are listed with the files, so the drafter skipped them and drafted; the six new cases failed first (claude-sonnet-5-6). `services/blueprint/tests` 4692 passed, gap analysis 173 passed. `factory/README.md` still says "linked folder".

## Fix round 4, findings of the second read (2026-12-24)
Fixed by claude-sonnet-5-6, tests first (26 drafting and promotion cases and the guard's 9 new forms failed before the change).
- **Engine name (ADR-0016).** Refused (`FDR-003`, a plain reason, no hits) in the request and in the draft, except the manifest's `engineCompatibility`. `factory/README.md` says which spellings are caught and which are not.
- **Promotion** reads the approval a second time directly before the move.
- **`codegen` guard** also sees attributes and any string without spaces that names `codegen` (module names and paths). The CI step runs the same file.
- **README.** "A link of any kind"; limits on withdrawing an approval and on staff sign-ins without a tenant (`FDR-005`).

## Fix round 5, three Low points of the second read of 1987726c2 (2026-12-24)
The read by claude-opus-5-6 passed those lines (RULES 42; R1 to R4 closed). Fixed by claude-sonnet-5-6, tests first (6 cases failed before the change).
- **Engine name.** Matched inside one word, or across words from the start of a word, so "rapper bookings" after "of" is drafted. A split name whose first part is stuck to the word or letters before it (`myfra ppe`) now passes; `factory/README.md` says so.
- **Promotion** compares the copied files again after the `pending` record.
- **Texts.** The audit's `component_id` can repeat the name; a withdraw step is proposed, for the founders to decide.
- **Checks.** `services/blueprint/tests` 4724 passed, gap analysis 173 passed.
- **Taken component id (2026-12-24).** The partner's L1 and the same gap for `services/blueprint/library/`: every read of the record now refuses an id another component uses (`FDR-014`, at promotion `PRM-009`); tests failed first (claude-sonnet-5-6). `services/blueprint/tests` 4739 passed.
- **Two points of the line-by-line read (2026-12-24).** A library id or capability is taken also when it differs only in capitals or in spaces or a line break at its ends (6 cases failed first); a test pins `FDR-019` before `FDR-014` (claude-sonnet-5-6). `services/blueprint/tests` 4746 passed.
