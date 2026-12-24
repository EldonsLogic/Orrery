# Session log: cmp-047-third-review-1008

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
Fix for the third security review of PR #1008 (Claude Sonnet 5.6, at `c0b753e6`, RULES 42 PASS, 1 Low).

## Finding and fix
- Low: a founder rolls back the older of two completed schedules with the same content, and the newer one still gave that content to new companies. The check asked when the stopped schedule was created. It now asks when it was stopped: the scheduler writes `stoppedAt` with a roll-back and with a staff hold. A stop without a time counts as later. The case was also run through the real scheduler and was red on the old code.
- A note of the same review for the pack loader's pin read (a row without `pinSeq` has no pin) stands in the README.

## Tokens or cost
Unknown.

## Next step
CMP-047: the same round for #1021 (merge) and #1050 (versions a company has had).
