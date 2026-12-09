# Session log: fix-467-ci-e

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: OPR-021

## Summary
CI fix on #467: the Blueprint assistant gate rated the whole transition tool at the max over all its transitions, so the new delivery floor (R3) refused an assistant that only allowlists submit and cancel; the gate now uses the max over the allowlisted transitions (floor R2). creditnote added to the Blueprint-side never-transition tokens. A listed deliver is still refused.

## Files touched
- services/blueprint/tests/test_assistants.py
- services/blueprint/validator/rules_assistants.py

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
What the next session should pick up, with plan IDs.
