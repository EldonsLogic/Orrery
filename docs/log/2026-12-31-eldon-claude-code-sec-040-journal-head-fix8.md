# Session log: sec-040-journal-head-fix8

Date: 2026-12-31
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: SEC-040

## Summary
Closes the read by Claude Sonnet 5.6 at bf49ad39 (FIX FIRST: one Medium, one Low, three Info) on PR #1208. Records only.

## Files touched
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md: 7.8, 7.15, Consequences

## What changed per finding
- Medium: the age of the confirmation counts only where the tool is about to send. A restore that finished or still runs goes on; without a clear answer a person settles whether it ran, with one way out for each outcome (7.8 step 5).
- Low: the owner is told when nothing was put back, and the last message says whether the data was put back (7.8).
- Infos: a person is alerted at steps 1, 2 and 5; the price of the marks that fell without a loss of data; the condition for choosing the database platform (7.8, Consequences).
- Found while walking the cases: an `abandon` does not start over an unfinished restore that ran, because it could force a second restore (7.8).
- New test lines in 7.15.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
A re-read of this head, then the partner side's read and both founders' answers to Q-1033, Q-1034 and Q-1037.
