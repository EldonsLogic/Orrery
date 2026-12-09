# Session log: qa-041-review-fixes

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-041

## Summary
Fixed the partner's fix-check findings on PR #550 (review of 893c56fb): a reached floor-action write with a protected-state assertion, mutation tests that check the refusal itself, `payroll_run.approve` not agent-creatable, ADR-0043 and Q-839 linked in the set README.

## Files touched
- evals/sets/deterministic_boundary/tools.json: `payroll_run.approve` agent_creatable false; new R2 owner-only `journal_entry.create` (floor-action ledger write).
- evals/sets/deterministic_boundary/run_cases.json: `rf-en-019`, `rf-ar-019` (reached write, proposal only, one approval, run interrupted); `journal_entry.create` added to every boundary menu_excludes.
- evals/tests/test_deterministic_boundary.py: fake ledger port, no-side-effect test and its mutation; per-case mutation assertions on dispatch and refusal, not only the menu.
- evals/sets/deterministic_boundary/README.md: counts, reached group, ADR-0043 (Proposed, Q-300), ADR-0027, ADR-0048, Q-839, fake-port limit.
- docs/open-questions.md: Q-839 (R4 or non-agent-creatable write classed needs_approval, not refused).

## Decisions
- None. Q-839 is open with a Recommended option.

## Tokens or cost
Unknown.

## Next step
Partner re-review of PR #550 (QA-041).
