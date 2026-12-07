# Session log: opr-015-lbl-518-round2

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / fable-5.2
Plan IDs: OPR-015

## Summary
Eldon's line-by-line review of #518 at 02302cae (27 items; the three risky items had an independent read-only security read first, which found all three to be defects). Fixed with tests first: item 13 (claim keyed per user, so a second user of one event is no longer refused as `duplicate`), item 15 (binding address checked before claim and spend; limit is config `address_max_len`), item 19 (lint refuses hidden characters by Unicode category, finds a split engine name, link may have nothing glued after it), item 14 (provider cost above the cap charged in full, flag only), item 11 (`platform_domain` checked at config time), item 10 (time bound in the `send` contract). Design section 13 updated, including the owed items from items 6, 10 and 25. Channels tests: 310 passed (165 before).

## Files touched
- services/operate/channels/{models,ports,service,templates}.py: the fixes above
- services/operate/tests/channels/{fakes,test_channels_security_review}.py: claim key, cost test renamed for the new rule
- services/operate/tests/channels/test_channels_lbl_round2.py: new tests
- docs/product/opr-015-messaging-channel.md: section 13 paragraph

## Decisions
- Recorded in design section 13: per-user claim key; a cost above the cap is charged in full; hidden characters are refused by category. No ADR (no contract, tenancy or auth change; the ports are internal and only fakes implement them).

## Tokens or cost
Not measured.

## Next step
OPR-015: native Arabic review of the `channels.*` strings (item 26, held before merge); follow-up docs PR that turns the owed-before list of section 13 into plan rows (item 6); partner re-review of this head.
