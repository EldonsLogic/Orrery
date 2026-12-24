# Session log: web-035-instagram-threads

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-035

## Summary
The inbox shows an Instagram thread in the same pattern as Messenger, and WEB-035 is closed. Stacked on `web-035-instagram-contract` (contract 0.3.0, ADR-0149).

## Files touched
- `web/app/src/components/inbox/`: Instagram in the channel filter, one thread taken from the contract examples, a line for a message the customer deleted, and reply hints that name no template on Instagram.
- `web/app/messages/en.json`, `ar.json`: the new texts; the "not available yet" line is gone.
- `docs/PLAN.md`: WEB-035 `done`.

## Decisions
- None new. The reply hint follows ADR-0149: Instagram has no template, so after 24 hours only the customer can reopen the thread.

## What the row's conditions say today
- Capability matrix, "Omnichannel inbox" cell: proof pending for Egypt and Qatar; for Saudi Arabia and the UAE release proof pending, launch excluded in writing. Both founders signed the matrix on 2026-12-09 (section 9). Its status line at the top still says "unsigned".
- QA-025 is `done`. Its row asks for the status flip of a screen row in a separate docs PR; here the flip is in the same PR by the coordinator's brief, so this PR is Tier 2.
- M1's exit counts for engine writes only. The screen reads and sends nothing.

## Not in the row, not built
Reply from the screen, unread marks and search over message text (noted in the log of 2026-12-17).

## Checks
- See the PR: test suites ran on GitHub; the screens were looked at in a browser at 375 and 1280.

## Tokens or cost
Unknown.

## Next step
None for WEB-035. Review of both PRs, this one after the contract PR.
