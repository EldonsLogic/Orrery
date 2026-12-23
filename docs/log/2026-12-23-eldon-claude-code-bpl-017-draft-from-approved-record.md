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
