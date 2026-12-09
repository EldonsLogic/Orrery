# Session log: bpl-066-segment-field-visibility

Date: 2026-12-09
Author: eldon
Tool and model: claude-code (Sonnet 5.5; advisor read before the approach)
Plan IDs: BPL-066

## Summary
Follow-up to merged #398 under the existing BPL-066 row (still `doing`; no new row). Post-merge review findings: (1 Medium) `BP-MOD-006` now refuses a segment filter, any op, on a computed field, a field in `hiddenFields` of a segment role, or a field whose `visibleToRoles` lacks a segment role; (2 Low) schema `noControlChars` on `fromName`, template `subject`/`preheader`, A/B `subject`, with a contract sentence that DSC-025 encodes (RFC 2047) and strips CR/LF; (3 Low) contract sentence on href placeholders (checked in BPL-059/060). Blueprint 0.12.0 (0.10.0 is claimed by #532, 0.11.0 by #468; tightening, so a minor in 0.x, ADR-0079 note).

## Files touched
- contracts/blueprint.schema.json, contracts/blueprint-modules.md: 0.12.0, `noControlChars`, contract sentences
- contracts/README.md: version pin (forced by test_versions_agree)
- contracts/examples/invalid/blueprint-modules-email-cases.json: six CR/LF schema cases
- services/blueprint/validator/rules_modules.py, services/blueprint/tests/test_modules.py: rule and tests
- docs/decisions/ADR-0079-...: one note (append only)

## Decisions
- ADR-0079 note on the 0.12.0 tightening. Out of scope, left as follow-up: a segment role with no read permission on the audience entity.

## Tokens or cost
Not measured.

## Next step
Sam's review (Tier 3, security); Eldon's line-by-line via the coordinator.
