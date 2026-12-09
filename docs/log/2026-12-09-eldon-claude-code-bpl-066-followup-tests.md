# Session log: bpl-066-followup-tests

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: BPL-066

## Summary
Added the two follow-up tests BPL-066 took over from #398 and set the row `done`.

## Files touched
- contracts/tests/test_blueprint_modules.py: `x-messaging-connectors` equals the DSC-022 `connectorId` enum (replaces the hard-coded set); new test reads `contracts/connector-messaging.md` for the MSG-005 row and the section 6 consent key, and checks the consent record requires those fields
- docs/PLAN.md: BPL-066 `doing` to `done`

## Decisions
- Row `done` because every point in the row text is on main with this PR: the email contract, ADR-0079 note and BP-MOD-007 to BP-MOD-010 (#412 via #398), the security review (partner's RULES 42 review on #398 at `090640ca`, before it merged; segment follow-up #616), and these two tests. Contract level only: rendering and sending belong to later rows.
- Still open and not part of the row text (from the #616 review, round 2; they did not hold that merge): anchored patterns accept one trailing newline; no stated escaping rule for tenant text at render; a bare relation id filter is not row-checked against its target; direction-override characters accepted in header text. No new plan row added.

## Tokens or cost
Not measured.

## Next step
Review of this PR (Tier 2, tests only). A founder decides where the open #616 findings go.
