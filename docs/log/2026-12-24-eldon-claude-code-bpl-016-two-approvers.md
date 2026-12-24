# Session log: bpl-016-two-approvers

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-016, BPL-017

## Summary
A component request is approved by two different people, one of them a founder, and a third person reviews the drafted code (Q-420; Eldon on PR #921, item 55, 2026-12-24). Before this, one approval opened the drafting gate. Tier 3: needs a review by a different model and the line-by-line human review. It is the first half of the BPL-017 codegen gate, in its own PR because Eldon asked for that.

## Files touched
- `services/blueprint/component_request/pipeline.py`: `approve` records the first approval and approves on the second; `founders` is asked at every approval, draft and promotion, and no founder mark is stored; every id, time and key is matched whole; record format 2 with `approvals`; who approved may not attest; a reopen clears the approvals.
- `services/blueprint/component_request/codes.py`, `labels.json`: `CRQ-025` same person twice, `CRQ-026` no founder, in English and Arabic.
- `services/blueprint/factory/drafting.py`: `approved_record` checks both approvals again; `approved_by` in every audit record is the list of the two ids.
- `services/blueprint/factory/promotion.py`: the reviewer is neither of the two approvers (`PRM-002`, `reviewer_is_approver`), read from the sealed record, not from the audit copy.
- Tests: `tests/component_request/test_two_approvers.py` (new), cases added to `test_drafting_approved_record.py` and `test_promotion.py`; existing tests give two approvals through `cr_support.approve`.
- `component_request/README.md`, `factory/README.md`, `services/blueprint/README.md`, ADR-0065 (Proposed), Q-420.

## Security self-review
- **Who is a founder** comes from the host at the moment of approval (identity `founder_ids`), never from a role, a request or the caller. It is asked again when AI drafts and when a person promotes, so a founder who left no longer counts. A missing, failing or empty list refuses every approval.
- **Two people** are compared case-insensitively in the store and after NFKC and removal of invisible characters in the factory. Two staff accounts of one person are two ids here; the host must pass one id per person. The identity service knows linked accounts, this store does not.
- **A record with one approver** (format 1) is refused as malformed. Nothing outside tests stores records today, so there is nothing to migrate.
- **Seal.** The approvals are inside the sealed record, so one added in the store breaks the seal. The factory also refuses wrong approvals in a record sealed with the right key.
- **A line break at the end of an id** (found by the review, reproduced): `match` with `$` took `founder-b` and `founder-b` with a line break as two people, and let a submitter approve their own request. Every check of an id, time or key in the store is a full match now, and the drafter refuses a component id, need or request id that ends in one. This closes the partner's point on #921.

## Decisions
- Q-420 is applied. The person who asked for the component may promote its draft. Eldon's side, 2026-12-24, on the general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it.

## Open
- Items 56 (a warning before a person approves) and 60 (withdraw an approval, and reopen it) of PR #921 are decided and not built. The answer on #921 named BPL-016 for them; they stand in the BPL-017 row, because BPL-016 is `done`, both need the review screens, and item 60 also has to notice an older sealed copy that is put back.
- The component registry's own admission takes an id, version or capability with a line break at its end (`contracts/component.manifest.schema.json`, `registry/admission.py`). It is no way round this gate, which matches ids whole. It is in the BPL-017 row as its own fix, with the contract's review.
- Whether the approver's sign-in had a second factor is the host's statement (`Actor.verified`), as before.

## Tokens or cost
Unknown.

## Next step
BPL-017: the codegen gate, on top of this branch.
