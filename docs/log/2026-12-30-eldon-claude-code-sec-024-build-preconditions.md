# Session log: sec-024-build-preconditions

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6 (writer, sent by the coordinator coord-1230-0224)
Plan IDs: SEC-024

## Summary
The start condition of the build part in the PLAN row SEC-024 now says what ADR-0087 (Accepted) says: four conditions, two met and two open. Text only; nothing is built and no decision changes.

## Files touched
- `docs/PLAN.md`, row SEC-024 only: the start condition of the build part. The words are those proposed by the partner's side ([comment 8204078429](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8204078429)) and agreed on Eldon's side in [review 6553362241](https://github.com/EldonsLogic/Orrery/pull/1175#pullrequestreview-6553362241), with three additions: the secrets rows must be on `main` (#1179 carries them), the abort-step ADR is named, and the sentence on item (11) is marked as the author's reading.

## How each claim was checked
- ADR-0087 Accepted: its line 3, on `main` since `289e14479` (#1175).
- Q-836 decided, option (c): `docs/open-questions.md` line 499 and ADR-0087 section 8. Its follow-on points are item (6) of "Open before the build", so they stay under the fourth condition.
- Secrets rows: S28, S29 and S30 are on `main`; the others are in #1179 (head `886e90b66`), open at the time of writing.
- "Settled as each one says": ADR-0087 Consequences, line 254. The old row left this condition out.
- Abort step before any code of the build part: ADR-0087 section 5, line 185, and item (3) of line 136.
- Item (11) does not hold the start: ADR-0087 line 136. Both sides' reviews of #1175 call this the author's reading.

## Decisions
- None. No founder has read or answered anything in this change.
- The folder for the store and its lane (`scripts/lanes.json`) are not part of this change; the question is [comment 8204704743](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8204704743).

## Task trail
- Read ADR-0087 (section 2 open points, sections 5, 7, 8, Consequences), ADR-0060 items 8, 11, 13 and 15, ADR-0020, ADR-0025 and the head of #1179: done.
- An edit of `scripts/lanes.json` and one of ADR-0038 were made locally and taken back before any commit, when the scope became `docs/PLAN.md` and this log.

## Tokens or cost
Unknown.

## Next step
SEC-024: #1179 on `main`, then the ADR for the abort step (Tier 3, Proposed) and the ADR for the direct changes the drift check does not catch (items 1 and 2).

Correction, 2026-12-30: items (1) and (2) of "Open before the build" (ADR-0087 section 2) are two different things, and the line above names both as the first. Item (1) is the direct changes that the drift check does not catch (ADR-0060 item 13). Item (2) is what the build of the drift check itself still has to settle: how it keeps the last finished drift time and the mark of an unrecorded mismatch, what it keeps across its own restart, its identity and grants, and how it tells a key or read error from a mismatch (Q-984). Both are open and come before the build part. The same push says in the PLAN row whose reading item (11) is (Low L1 of [review 6553729368](https://github.com/EldonsLogic/Orrery/pull/1181#pullrequestreview-6553729368)).
