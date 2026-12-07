# Session log: opr-015-lbl-delta-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code (Claude Sonnet 5.5, subagent)
Plan IDs: OPR-015

## Summary
Fixed the delta line-by-line findings on PR #518: the engine-name search now keeps only letters and decimal digits, and the IPv4 refusal no longer misses an address glued to a letter, an underscore or a dot-word.

## Files touched
- services/operate/channels/templates.py: `_flat` keeps only characters of Unicode category Ll, Lu, Lt, Lo or Nd after NFKD (the Hangul fillers stay dropped as an explicit exception, because they are letters by category but invisible); `_IPV4` is now `(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?!\d|\.\d)`.
- services/operate/tests/channels/test_channels_lbl_round2.py: new tests written first (19 failed before the fix) for names split by hyphens, dashes, middle dot, apostrophe, slash, commas, braille blank, a modifier letter and parenthesised letters, for seven glued IPv4 forms, and one ordinary-number case that must still pass.
- docs/product/opr-015-messaging-channel.md: section 13 says the split-name check covers any non-letter, non-digit character, and that IPv6, decimal or hex IPv4, an Arabic full stop between octets and bare `localhost` are not covered.

## Decisions
- None new. A modifier letter that NFKD turns into a real letter (for example the superscript h) adds that letter to the name, so it is not a split and is not tested.

## Tokens or cost
Unknown.

## Next step
OPR-015: the partner's re-check of the new head.
