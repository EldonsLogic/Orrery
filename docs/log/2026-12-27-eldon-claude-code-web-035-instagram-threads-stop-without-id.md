# Session log: web-035-instagram-threads-stop-without-id

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-035

## Summary
The new head of #1006 (46d47778b) is taken into #1017. No conflict, nothing edited by hand, no file under `web/` changed.

## What changed
- Merge 4971ee94f only. What #1006 brings is in its own log, [2026-12-27, a STOP without a usable message id](2026-12-27-eldon-claude-code-web-035-stop-without-id.md): a message id that names nothing is no id on all four channels, and the STOP beside it still revokes.
- The inbox shows none of it: the contract's examples are unchanged.

## Decisions
- None.

## Checks
- At 4971ee94f: 2428 connector and contract tests and the 43 inbox tests pass.
- Not run again: the whole web test run, typecheck and lint (last run at 858acf112; no file under `web/` changed since). GitHub runs them.

## Tokens or cost
Unknown.

## Next step
#1006 is read first; this one follows it.
