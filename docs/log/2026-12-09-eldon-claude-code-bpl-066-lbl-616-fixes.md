# Session log: bpl-066-lbl-616-fixes

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-066

## Summary
Fixes on #616 for Eldon's line-by-line (items 3, 4, 10, 15, 18, 20 Request change; item 16 Flag sentence), in the same PR, no new plan row. `BP-MOD-006` now refuses, for every op, a dotted segment filter whose owner is not a declared relation or link field of the audience entity or whose target entity is missing, and a filter when a segment role has no permission row on the audience entity or the hop target (a `child_table` target follows the parent's row, UNVERIFIED at runtime). Presence on an undeclared plain leaf still passes; the contract now says it is not visibility-checked here (it cannot be in `hiddenFields`, `BP-REF-001`) and makes it a BPL-060 duty. `noControlChars` uses the connector-email `params` class (C0, DEL, C1, U+2028, U+2029); ZWNJ and RLM stay allowed. Contract states where subject and From name come from and the DSC-025 encode duty (UNVERIFIED).

## Files touched
- services/blueprint/validator/rules_modules.py: hop and permission-row checks, docstring
- services/blueprint/tests/test_modules.py: probe negatives, flipped presence-hop test, real codes for undeclared fields, control-character and Arabic-joiner cases
- contracts/blueprint.schema.json, contracts/blueprint-modules.md: `noControlChars` class, BP-MOD-006 text, item 16 sentence
- contracts/examples/invalid/blueprint-modules-email-cases.json: NUL, TAB, U+2028 cases
- docs/decisions/ADR-0079-...: the note (added by this PR) follows

## Decisions
- An unknown role id in a segment's `visibleToRoles` is refused by `BP-MOD-006` (it holds no permission row), stricter than "raises nothing".
- `contracts/connector-email.md` left unchanged (not a #616 path); the DSC-025 duty is stated in blueprint-modules.md.

## Tokens or cost
Not measured.

## Next step
Re-review of #616 (Tier 3); Eldon's line-by-line post at the new head.
