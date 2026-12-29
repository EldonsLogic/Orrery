# Session log: web-035-join-main-after-1097

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-035

## Summary
main (ec22eaf88, with #1097) taken into #1006 by a merge. Two clashes, both in documents. No code was solved by hand.

## What changed
- `contracts/events.md` line 3: this branch had version 0.6.0, main 0.8.0. It is 0.8.0 now.
- `contracts/README.md` line 14 (event stream): this branch had the 0.6.0 entry (ADR-0149), main the 0.8.0 entry (ADR-0167). Both entries stand, in order; the version is 0.8.0.
- The numbers do not collide: main's text of 0.8.0 keeps 0.6.0 for #1006 and 0.7.0 for #1090.
- Every other file joined without a clash. `connectors/` is the same as at 46d47778b, byte for byte; main had changed nothing there. Apart from the two files above, the added and removed lines of the PR are the same as before.

## Decisions
None.

## Checks
- Messaging connector, contracts, event types and Blueprint modules: 3013 pass.
- `check_merge_bookkeeping.py` says FAIL for this merge, because the two files are not among those its helper can join; the earlier merge 2b613a688 fails for the same reason.
- Not run here: the other services and the web tests; GitHub runs them.

## Tokens or cost
Unknown.

## Next step
#1017 takes the new head.
