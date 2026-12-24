# Session log: bpl-016-two-approvers

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-016, BPL-017

## Summary
A component request is approved by two different people, one of them a founder, and a third person reviews the drafted code (Q-420; Eldon on PR #921, item 55, 2026-12-24). Before this, one approval opened the drafting gate. Tier 3: needs a review by a different model and the line-by-line human review. It is the first half of the BPL-017 codegen gate, in its own PR because Eldon asked for that.

## Files touched
- `services/blueprint/component_request/pipeline.py`: `approve` records the first approval and approves on the second; `founders` is asked at every approval; record format 2 with `approvals`; who approved may not attest; a reopen clears the approvals.
- `services/blueprint/component_request/codes.py`, `labels.json`: `CRQ-025` same person twice, `CRQ-026` no founder, in English and Arabic.
- `services/blueprint/factory/drafting.py`: `approved_record` checks both approvals again; `approved_by` in every audit record is the list of the two ids.
- `services/blueprint/factory/promotion.py`: the reviewer is neither of the two approvers (`PRM-002`, `reviewer_is_approver`), read from the sealed record, not from the audit copy.
- Tests: `tests/component_request/test_two_approvers.py` (new), cases added to `test_drafting_approved_record.py` and `test_promotion.py`; existing tests give two approvals through `cr_support.approve`.
- `component_request/README.md`, `factory/README.md`, `services/blueprint/README.md`, ADR-0065 (Proposed), Q-420.

## Security self-review
- **Who is a founder** comes from the host at the moment of approval (identity `founder_ids`), never from a role, a request or the caller. A missing, failing or empty list refuses every approval.
- **Two people** are compared case-insensitively in the store and after NFKC and removal of invisible characters in the factory. Two staff accounts of one person are two ids here; the host must pass one id per person. The identity service knows linked accounts, this store does not.
- **A record with one approver** (format 1) is refused as malformed. Nothing outside tests stores records today, so there is nothing to migrate.
- **Seal.** The approvals are inside the sealed record, so one added in the store breaks the seal. The factory also refuses 12 kinds of wrong approval in a record sealed with the right key.

## Decisions
- None new. Q-420 is applied; option D of item 55 (the person who asked for the component may not promote its draft) was not chosen and is not built.

## Open
- Items 56 (a warning before a person approves) and 60 (withdraw an approval, and reopen it) of PR #921 belong to BPL-016 and are not in this PR; neither is the partner's point on a draft id with a line break at its end.
- Whether the approver's sign-in had a second factor is the host's statement (`Actor.verified`), as before.

## Tokens or cost
Unknown.

## Next step
BPL-017: the codegen gate, on top of this branch.
