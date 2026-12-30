# Session log: sec-024-abort-step-fix1

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: SEC-024

## Summary
First fix round of ADR-0184 (Proposed, #1185, text only) after a model's read at c579e55e ([comment 8206704300](https://github.com/EldonsLogic/Orrery/pull/1185#issuecomment-8206704300)): a way back is named for every crash while a role is changed or a company is closed, reopened, deleted or set up.

## Files touched
- docs/decisions/ADR-0184-abort-of-a-prepared-sink-entry.md: the fixes below, and a table of every crash point at the end.
- docs/decisions/INDEX.md: its line.

## What changed in the record
- When the store holds an entry is said for each of three kinds of step: a new version, a new epoch, or neither (Context). A closing that crashed before or after its commit is told apart by the epoch.
- A step that repeats numbers has the action id in its name in the log, so a reopening is never refused as a second entry (1.2).
- An open entry closes a running company as soon as somebody looks under two locks, as ADR-0087:185 says. The drift check asks the writer to look again, so a slow honest write closes nothing (2.1, 2.5).
- Several open entries at once, a crashed deletion and a crashed first Owner each have their way out (2.2, 2.9, 3.9).
- A closing entry repeats the numbers of the store it closes, so a lost confirmed change could have stood behind it unseen. The checks now look behind it (2.7, check 4). Found while fixing; it was not in the read.
- The audit record of a change is exported after its confirm, so a change lost before its confirm can always be aborted (1.5).
- An entry with a bad signature cannot take the place of the real one (1.3).

## Decisions
- None. No founder has read this record.
- Question 1 now carries its limits and its cost. Question 2 is new: ADR-0087 does not say which number a reopening gets in the log. Recommended: it repeats the last one, as ADR-0087 reads today.
- The points on ADR-0087 that are accepted with the record stand under "Supersedes", each marked stricter, looser, an addition or a reading, with its cost.

## Task trail
- Findings checked against ADR-0087 on `main` at e1810fc3b: lines 26 to 35, 158 to 168, 183 to 189, 192 to 195, 199, 208 to 210 and the sink tests of 217: done.
- Fix of 2 High, 5 Medium and 8 Low in one push: done.
- Not done: no code exists and nothing was run. The lock of 2.1, the log rules of 1.3 and the change of database identity on a failover are UNVERIFIED per host.

## Tokens or cost
Unknown.

## Next step
SEC-024: a new read of ADR-0184 by a different model than the author (RULES 42), then questions 1 and 2 and the acceptance by both founders.
