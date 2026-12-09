# Session log: fix-587-lbl

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5 (author); opus subagent (advisor, read-only)
Plan IDs: DSC-031

## Summary
Applied Eldon's line-by-line changes on #587 (items 6, 7, 18 and two new Lows): the contract version hint is now 0.3.0, the Unicode 18.0.0 source URL is pinned, the refusal wording is corrected, the "no bank text needs one" claim is marked UNVERIFIED, there is a U+0600 engine-side vector, and Cf is stated at Unicode 18.0.0.

## Delegated tasks
- Advisor (Opus subagent, read-only) checked the diff: all five items correct. It raised one inconsistency (the reference engine reads Cf from the runtime's `unicodedata`) and three nits; all four were fixed (documented known limit plus a guard test, schema description, ADR consequence, `record_payment` moved to its own paragraph).

## Files touched
- contracts/business-operations.md: section 4.1 version hint; section 5 URL, UNVERIFIED claim, Cf at 18.0.0, refusal sentence; BO-C-050 list line.
- contracts/business-operations-conformance.json: BO-C-050 U+0600 step and title.
- contracts/business-operations.schema.json: externalText description names Cf at 18.0.0.
- contracts/tests/test_business_operations_contract.py: pinned URL, known-limit note, U+0600 guard test.
- docs/decisions/ADR-0100-...: URL, UNVERIFIED, two Consequences sentences.

## Decisions
- None new. Note: CI's Python 3.12 has Unicode 15.0.0 tables, so the reference's Cf check is not at 18.0.0; that is stated as a known limit of the reference, not of the contract.

## Tests
- contracts/tests and build_state: 546 passed. With the reference's Cf check removed, only BO-C-050 fails, so the new step pins it.
- check_docs 0/0, repo hygiene OK.

## Next step
Partner Tier 3 review of #587.
