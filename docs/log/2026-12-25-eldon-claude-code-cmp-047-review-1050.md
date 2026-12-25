# Session log: cmp-047-review-1050

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
Fixes for the security review of PR #1050 (Claude Sonnet 5.6, at `106b405e`, RULES 42 PASS, 1 Medium and 2 Low).

## Findings and fixes
- Medium: a founder could move a company to a version it was never on. The pin store now keeps every pin of a company with its date, and the way back without a schedule goes only to a version and content in that history (`version_never_live`). A history that cannot be read in full refuses.
- Low: a schedule created at the same moment could be missed. The pin store now asks for the open schedule again inside the write. A test runs both orders.
- Low: after such a roll-back, an earlier schedule could no longer roll back its own move and held. The test was red on the old code. The pin now records which move the company stands on again.
- Found while rereading the fix: the new read of the earlier move came after the founder's sign-in was spent, so a failed read would have cost a sign-in. It now comes before, with a test that was red first.

## Texts that were wrong
ADR-0093 and the README said that a founder can take back a company whose first version came from a schedule. It has no earlier version, so it gets a corrected one with the next schedule.

## Answer recorded
"Without a schedule" is refused while a schedule still moves companies to the version being left (ADR-0093 section 6). Eldon's side, 2026-12-25, on Eldon's general word of 2026-12-24 ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner: pending.

## Tokens or cost
Unknown.

## Next step
CMP-047: `rollback_pin` after #1014, the event type after #1006, then what the README lists as still open.
