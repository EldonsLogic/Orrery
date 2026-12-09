# Session log: bpl-066-review-616-fixes

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-066

## Summary
Worked in #643 on the four open #616 review findings (they belong to BPL-066), Blueprint 0.14.0: Medium 1, Medium 3 and Low 8 fixed in schema and contract; Low 4 only stated as a BPL-060 duty, not enforced in code. The PR is now Tier 3 (contract change, security). Probe through the real validator (`services/blueprint/validator`): a hidden field with a trailing newline and `is_set` is now refused (BP-SCHEMA-001); without the newline BP-MOD-006 refuses it.

## Files touched
- contracts/blueprint.schema.json: 0.14.0; `noControlChars` beside every `$`-anchored `pattern` (26 sites: trailing-newline bypass, Medium 1); new `headerText` (control characters plus U+202A to U+202E and U+2066 to U+2069) on `fromName`, template `subject` and `preheader`, A/B `subject` (Low 8); `httpsLink` refuses `"`, `<`, `>`, backslash and backtick (Medium 3)
- contracts/blueprint-modules.md: 0.14.0; header-bound line extended; new "Rendering tenant text" rule (HTML-escape every tenant string, never a template, unknown placeholder refuses the send; BPL-059, BPL-060, DSC-026; Medium 3); bare relation id filter stated as a BPL-060 duty (Low 4); changelog
- contracts/README.md: Blueprint row 0.14.0
- contracts/examples/invalid/blueprint-modules-email-cases.json, blueprint-modules-marketing-cases.json: 14 negative cases
- contracts/tests/test_blueprint_modules.py: structural test (every anchored pattern carries `noControlChars`), no duplicate keys, direction controls refused, Arabic marks kept, href characters, doc rules
- docs/decisions/ADR-0079-engine-core-modules-in-the-blueprint.md: 0.14.0 tightening note

## Decisions
- 0.14.0, not 0.13.0: open PR #468 claims 0.13.0. A 0.x minor may break (contracts README rule 1); ADR-0079 note says so.
- Medium 1 fixed schema-wide (every anchored pattern), not only the five fields the review named, so a later tightening does not need another version.
- Rendering duties named for BPL-059, BPL-060 and DSC-026 as proposed (their row texts do not carry them; `docs/PLAN.md` was outside this task's paths), needs founder confirmation.
- (First round; fixed in code in the line-by-line round below.) Low 4 not enforced in code: the fix is in `services/blueprint/validator/rules_modules.py`, outside this task's allowed paths. Stated in the contract as a BPL-060 duty, UNVERIFIED.

## Tokens or cost
Not measured.

## Next step
Partner RULES 42 security review (Tier 3) still due; Eldon's line-by-line answered in the round below.

## Line-by-line round (Eldon, #643 comment 7566622439, at 371f181c)
- Item 1 / #616 Low 4: fixed in code. `_filter_visibility` (BP-MOD-006) row-checks a bare relation id against its target (child_table to a child entity exempt; missing target refused). Contract sentence now a rule; schema x-validator-rules updated.
- Item 2 / #616 Low 5 remainder: relation and link field sharing an id with different targets need a row on both. Low 9 remainder: `services/blueprint/README.md` BP-MOD-006 now states the visibility rule.
- Item 3: rendering owners named per row (BPL-059 the partner's, agreement asked in the security review; BPL-060, DSC-026 Eldon's).
- Item 4: `[0-9]` in `timeOfDay` and `semver`; structural test refuses `\d`, `\w`, `\s` outside a negated class.
- Item 5: `httpsLink` needs an ASCII host, no user-info, visible ASCII only (braces kept for the placeholder list).
- Item 6: `headerText` also refuses U+00AD, U+200B, U+2060 to U+2064, U+206A to U+206F, U+FEFF and needs one visible character.
- Items 7, 8: left as the review says. Tests first (contract 57 and validator 4 failing before). contracts + blueprint + discovery + compliance: 5971 passed.
- Cross-path note: services/blueprint/validator, tests and README edited with the coordinator's go for this PR (Eldon's lane).
