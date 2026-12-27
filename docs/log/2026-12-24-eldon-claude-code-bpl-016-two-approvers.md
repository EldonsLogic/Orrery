# Session log: bpl-016-two-approvers

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-016, BPL-017

## Summary
A component request is approved by two different people, one of them a founder, and a third person reviews the drafted code (Q-420: two approvers and a third person, Eldon on [PR #921, item 55](https://github.com/EldonsLogic/Orrery/pull/921#issuecomment-8027393719), 2026-12-24; one of the two a founder, Eldon's answer of 2026-11-26 in [PR #372](https://github.com/EldonsLogic/Orrery/pull/372)). Before this, one approval opened the drafting gate. Tier 3: needs a review by a different model and the line-by-line human review. It is the first half of the BPL-017 codegen gate, in its own PR because Eldon asked for that.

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
- Q-420 is applied. The person who asked for the component may promote its draft: the recommended option, taken by Eldon's side on 2026-12-24 on Eldon's general word ([log](2026-12-24-eldon-claude-code-answers-on-general-word.md)). No answer of Eldon to this question is recorded; it stays open in Q-420.

## Open
- Items 56 (a warning before a person approves) and 60 (withdraw an approval, and reopen it) of PR #921 are decided and not built. The answer on #921 named BPL-016 for them; they stand in the BPL-017 row, because BPL-016 is `done`, both need the review screens, and item 60 also has to notice an older sealed copy that is put back.
- The component registry's own admission takes an id, version or capability with a line break at its end (`contracts/component.manifest.schema.json`, `registry/admission.py`). It is no way round this gate, which matches ids whole. It is in the BPL-017 row as its own fix, with the contract's review.
- Whether the approver's sign-in had a second factor is the host's statement (`Actor.verified`), as before.

## Tokens or cost
Unknown.

## Next step
BPL-017: the codegen gate, on top of this branch.

## 2026-12-26: after the partner's side review of fab229925 (Claude Sonnet 5.5: 1 Medium, 4 Low)
Tool and model: claude-code / claude-opus-5-6. Every finding was reproduced first; all five hold.
- **M1, overlapping approvals.** One person who sent two approvals at the same moment got the request approved; a third approval that came late broke the seal of an approved record for good. `draft` had the same fault while the model answers. The store now works on copies and stores a change whole, only over the version it was made from (`_take`, `_out`); `approve` and `draft` read the record again after the host or the model answered. What a real store must do is in `component_request/README.md`, "One change at a time". Tests: `test_overlapping_changes.py`, ordered with events.
- **L1.** Everyone who asked and everyone who attested is barred, read from the history, also after a reopen. Consequence: when both founders asked for the same need or attested it, no founder is left to approve that request.
- **L2.** The founder rule is credited to the answer of 2026-11-26 (PR #372), here, in ADR-0065, the README and the code. Two questions are open again in Q-420: the names of the approver roles, and whether the person who asked may promote. Two sentences on one reviewer were out of date (README, `contracts/events.md`).
- **L3.** A test for capitals in the founder list.
- **L4.** The codegen gate refuses a record without two different approvers. It does not ask the founder list; #1018 replaces this gate with the one of `drafting.py`, which does.
