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
- The test suites, lint, typecheck and build ran on GitHub (PR #1017).
- Screens looked at in a local browser at 375 and 1280: English and Arabic, light and dark, list, Instagram filter and thread. No sideways scrolling, the page direction follows the language, no console errors with the real clock.
- Keyboard only, English and Arabic: pick Instagram in the filter, reach the row with a visible focus ring, open it, go back.
- The hint "replies are allowed until" was seen with a browser clock set to 2026-01-01, because the example window is long over. With that clock server and browser disagree on the time, and the dev build reports it; with the real clock it does not.
- A first browser run was thrown away: the dev server gives its scripts to `localhost` only, so at `127.0.0.1` the page was shown but did not react.

## Review round (Claude Sonnet 5.6 at f0eef7c4: approve after 3 Low, RULES 42 passed)
- The Instagram hint after the window says only "You can reply once the customer writes again.", in both languages: a closed thread can still have its window ahead, so "the time is over" could be untrue. A test holds it.
- The WEB-035 row says which threads equal the contract's examples (WhatsApp and Instagram) and that the Arabic read by a native speaker is open.

## Tokens or cost
Unknown.

## Next step
The Arabic native read of the inbox texts, on Eldon's list outside the repo. Nothing to build for WEB-035. Review of both PRs, this one after the contract PR.
