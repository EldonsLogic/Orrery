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

- Sonnet review of 5e91da3d: no Blocker or High. Fixed: blank glyphs (U+2800, U+FFFC, U+13441/2, U+1D159, U+16FE4) counted as visible; a leading combining mark could join the UI text. Open (Low): U+200F/U+061C can reorder numbers in display (approver UI should isolate the reason with `dir=auto`/`<bdi>`), long runs of NBSP or marks within 500 code points, some marks that render as nothing outside their script (U+2D7F, U+17D2), and `approve` does not recheck reasons stored under the old rule.
- Test source now uses `\u` escapes only; 5e91da3d had raw invisible characters in it.

- Coordinator findings on b2fee484, fixed: `services/control-plane/README.md` now describes the allow-list; the leading-mark check skips leading U+200C-U+200F, U+061C and spaces, so RLM, LRM or ZWJ followed by a combining mark is refused (tests for U+200F, U+200E and U+200D before U+0301).

## Decisions
- Spaces other than U+0020 and U+00A0 (for example U+3000, U+2003) are refused as separators.

## Tokens or cost
Unknown.

## Next step
Cross-model security review of PR #734 at the new head (SEC-026).
