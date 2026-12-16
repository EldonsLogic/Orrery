# Session log: sec-026-reason-allowlist

Date: 2026-12-16
Author: eldon
Tool and model: claude (Opus 5.5, worker subagent)
Plan IDs: SEC-026

## Summary
PR #734 fix: the support-grant reason check is now an allow-list by Unicode category instead of a deny-list, and a reason must hold visible text.

## Files touched
- services/control-plane/identity/support.py: `_reason_ok` accepts only letters, marks, numbers, punctuation and symbols, plus U+0020, U+00A0, U+200C-U+200F and U+061C; refuses every other control, format, separator, private-use, surrogate and unassigned character and the default-ignorable fillers and variation selectors; requires at least one non-mark visible character.
- services/control-plane/tests/identity/test_sec026_stepup_approvals.py: parametrised tests for tag characters (U+E0000-E007F), U+200B, U+2028/U+2029, other spaces, private use, unassigned, fillers; invisible-only reasons; Arabic with each allowed mark, harakat and NBSP.

## Security review (RULES 42, self-check; cross-model review still needed on the PR)
- Fails closed: any category outside the allow-list is refused with IDN-043 before anything is stored.
- Lone surrogates stay refused (Cs), so the approve digest is always computable.
- Not covered: homoglyph or mixed-script confusables, long combining-mark stacks within the 500 code point cap, NFC normalisation. Category data follows the running Python's Unicode version.

## Decisions
- Spaces other than U+0020 and U+00A0 (for example U+3000, U+2003) are refused as separators.

## Tokens or cost
Unknown.

## Next step
Cross-model security review of PR #734 at the new head (SEC-026).
