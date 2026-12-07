# Session log: bpl-071-review-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5 (started as sonnet-5.5, switched to opus-5.5 mid-session)
Plan IDs: BPL-071

## Summary
Fixed the four findings of the round-1 review of PR #505 (BPL-071). For each one the failing test came first, and every fix fails closed. Go-live now refuses while any item blocks production. Unknown gap kinds are refused in the quote and in owner approval.

## Files touched
- services/blueprint/build_state/machine.py: `go_live`, and a re-issue of a live apply in `resolve_apply`, refuse with BS-006 `blocks_production` unless the owner-approvals port reports `blocksProduction` exactly False. The port answer must carry the key as a bool.
- services/blueprint/build_state/ports.py: docstring only, adds `blocksProduction` to the port keys (coordinator approved this file as out of scope).
- services/discovery/owner_approval/flow.py: `verify` returns `blocksProduction` from the live gap report. It is True when that report cannot be read.
- services/discovery/owner_approval/sections.py: an unknown gap kind is OA-012 and is no longer relabelled `other`.
- services/discovery/quote/generate.py: an explicit `KINDS` set. Any other kind, including a case variant or a non-string, is QTE-GAP-001.
- Tests: services/blueprint/tests/build_state/test_bs_blocks_production.py (new) and bs_support.py (fake port key); quote and owner-approval BPL-071 test files (unknown kinds, a check that the kind sets agree across the three modules, the port flag).
- evals/tests/test_e2e_rehearsal.py (coordinator approved this file as out of scope): the template's 6 reports had no provider, so the rehearsal went live over uncovered items. The happy path now covers them with an obviously synthetic test-only capability. A new test shows that without the stubs, go-live is refused and nothing is applied live.

## Decisions
- The go-live check reuses BS-006 with the detail `blocks_production`. It does not add a new code, because errors.py and labels.json were out of scope. A dedicated code can follow if wanted.
- Steps before production (owner approval of the draft, review, sandbox, simulation, cutover) stay open while items block. This matches the owner notice "you can approve this draft".

## Tests
Python 3.12, pytest 9.2.0: services/blueprint/tests 2679 passed; services/discovery/tests 642 passed (5 xfailed); quote, gap_analysis and accountant_view 221 passed; evals/tests 416 passed (22 xfailed). Repo hygiene OK.

## Tokens or cost
Unknown.

## Next step
Round-2 review of PR #505 by a different model, then Eldon's line-by-line review (Tier 3). The BPL-071 PLAN row acceptance (blocked item refused before production) is now met in code.
