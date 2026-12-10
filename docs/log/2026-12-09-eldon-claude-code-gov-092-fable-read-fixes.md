# Session log: gov-092-fable-read-fixes

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: GOV-092

## Summary
Fixed the two blocking findings of an independent read of #530 in scripts/phase_exit_check.py. (1) A counted session log or a cited ADR whose raw text has an HTML comment opener, or a code fence opener or closer indented 1 to 3 spaces, is now refused at the three places the HTML check runs (counted log, cited ADR, ADR header with a market). A code span is never stripped across a line break; the paragraph helper and its block-start pattern are deleted. (2) The committed reader lists names with `-z`, splits on NUL, and reads ADR names without case, so a second file under one ADR number (space, non-ASCII letter, `.MD`, lower-case prefix) is counted and refused; the draft reader matches the same way.
Existing tests that allowed a comment inside a counted log now expect a refusal; tests added for the attack samples, the kept legitimate cases and the twin files. The #512 branch was merged first (its PLAN fold lines kept both).

## Files touched
- scripts/phase_exit_check.py
- scripts/tests/test_phase_exit_check.py
- docs/PLAN.md (merge of #512, both fold lines kept)

## Decisions
- No new plan rows. Refusing is cheaper and safer than modelling list-item fences; cost: such logs and ADRs must use column-0 fences and no comments.

## Tokens or cost
Unknown.

## Next step
Sam to re-check #530.
