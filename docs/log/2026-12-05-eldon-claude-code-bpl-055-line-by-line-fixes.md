# Session log: bpl-055-line-by-line-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-055,LEG-024

## Summary
Applied the 27 changes in Eldon's Tier 3 line-by-line review of #398 (at 6dc98e13), writing tests first. BP-MOD-006 now fails closed and refuses phone- or email-shaped literals. BP-MOD-005 checks direction and a missing integration. Segment filters tie op to value shape and cap numbers. `visibleToRoles` is required. `msg.meta_instagram` is held back until Q-724. An integration add or mapping change is now bpdiff `compliance`, with the golden files regenerated. Q-703 is resolved, the logs are restored and the new row LEG-024 is added.

## Files touched
- services/blueprint/validator/rules_modules.py: BP-MOD-005 (direction out or both, enabled without integration), BP-MOD-006 (fail closed on unresolved audience, relation or field, follows link fields, refuses E.164-like or `@` literals and 8+ digit whole numbers on non-numeric fields).
- contracts/blueprint.schema.json: `x-messaging-connectors` without Instagram; `segmentFilter` op/value shape; `segmentScalar` bounds ±1e9; `visibleToRoles` required; Marketing validator rule text.
- contracts/blueprint-modules.md, contracts/examples (link-hop filter, `visibleToRoles` on both segments, six new negative cases), contracts/tests/test_blueprint_modules.py.
- services/blueprint/fixtures/registry/marketing.core.json (new fixture manifest); services/blueprint/tests/registry/test_registry_admission.py (17 fixtures).
- services/blueprint/diff/bpdiff/classify.py, diff README rule 2 and 8; tests in tests/diff; compiler golden artifact and sandbox snapshot (compliance 11 to 13, config 40 to 38, new hash).
- services/blueprint/README.md, docs/PLAN.md (BPL-055, BPL-060, new LEG-024), docs/open-questions.md (Q-703 resolved).
- Logs: the CRM review-fixes log and the partner-decisions log restored to the base; their #398 parts moved to this PR's own logs (items 34, 38).

## Decisions
- BP-MOD-006 checks resolution only for filters that carry a value. A presence test has no value, so an undeclared engine field may be tested for presence. Relation ids are matched before link fields.
- Numbers are not checked against the phone pattern on numeric fields (integer, decimal, money, percent). Elsewhere a whole number of 8 digits or more is refused. The schema bounds numbers to ±1e9, so a 9-digit local number in a numeric field is still a gap, owned by BPL-060.
- origin/main was not merged into #398. The base #397 is 39 commits behind main too, and merging main here would put main's changes into #398's diff against its base. #397 should take main first.
- Advisor (Opus) consulted once before the BP-MOD-006 approach; its points (fullmatch, separators, bool before int, per-segment audience error, op-shaped schema branches) were adopted.
- Advisor pre-done check found one defect: removing separators made an ISO date look like a phone number; ISO dates and datetimes are now exempt (tests added).

## Tokens or cost
Unknown.

## Next step
- Follow-ups once #394 is on main (#398 description): a contract test that `x-messaging-connectors` equals the DSC-022 messaging connector ids (item 9), and a test that reads `contracts/connector-messaging.md` for MSG-005 and the section 6 key list (item 25).
- #398 merges only after #394 is merged with both STOP rules. Partner review of this round.

## Re-check fixes (2026-12-05, later)
- Item 57: the ISO date exemption in BP-MOD-006 now needs a real date (strict YYYY-MM-DD, year 1900 to 2100, calendar-valid month and day, valid time and offset). A date-shaped literal that is not a real date is refused (fail closed).
- Fable findings: Unicode digits (Arabic-Indic, Eastern Arabic-Indic) count as digits, a `tel:`, `sms:` or `callto:` prefix and `/` separators no longer hide a phone; a whole number of 9 digits or more is refused on numeric fields too (8 whole digits and fractional amounts still pass). Design choice in the test names and docstrings. Side effect: a slash date such as 05/12/2026 is refused; write dates as ISO.
- Files: `services/blueprint/validator/rules_modules.py`, `services/blueprint/tests/test_modules.py`, `contracts/blueprint-modules.md`, `services/blueprint/README.md`.

## Re-check fixes (2026-12-05, later)
- Item 57: the ISO date exemption in BP-MOD-006 now needs a real calendar date (strict YYYY-MM-DD, year 1900 to 2100, valid month, day, time and offset) and holds only on a `date` or `datetime` field; any other date-shaped literal is refused (fail closed).
- Fable findings: Unicode digits (Arabic-Indic, Eastern Arabic-Indic) read as ASCII digits, a `tel:`/`sms:`/`callto:` prefix and `/` separators are ignored, and a whole number of 9 digits or more is refused on numeric fields too (8 whole digits or a fraction still pass). Choice: a whole-number segment threshold of 100 million or more is not a real filter for a 10-100 staff company. Slash dates such as `05/12/2026` are now refused; use ISO dates.
- Base `bpl-054-manufacturing-blueprint` (#397 fixes at 2da6dadb) merged in.
