# Session log: opr-015-sam-fixcheck-a25ce487

Date: 2026-12-06
Author: eldon
Tool and model: claude-code (Claude Opus 5.5, subagent)
Plan IDs: OPR-015

## Summary
Fixed the five Low findings of the partner's fix-check of PR #518 at a25ce487, after merging main into the branch (clean merge).

## Files touched
- services/operate/channels/templates.py: the engine-name search normalises with NFKD, so a combining mark that NFKC would recompose (for example P or a with an acute accent) no longer hides the name; `_IPV4` refuses an address followed by a sentence-ending dot.
- services/operate/tests/channels/test_channels_lbl_round2.py: regression tests for both (written first, 6 failed before the fix).
- docs/product/opr-015-messaging-channel.md: section 13 stale sentences edited in place (claim key includes the user, high cost charged in full, push gated by two literal-true switches, the reserve-first order explained by audit and rollback, which audit cost data metering may trust).

## Decisions
- None new. The metering trust rule is written as an owed-before item for the metering slice.

## Tokens or cost
Unknown.

## Next step
OPR-015: the partner's re-check of this head; native review of the Arabic `channels.*` strings; the follow-up docs PR that turns the section 13 owed items into plan rows.
