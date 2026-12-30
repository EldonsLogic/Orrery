# Session log: sec-024-abort-step-fix3

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6 (writer W19, sent by the coordinator coord-1230-0453)
Plan IDs: SEC-024

## Summary
Last small text round of ADR-0184 (Proposed, #1185) after the read at 91fc1060 (pass, two Low) and the partner side's request in [comment 8207809899](https://github.com/EldonsLogic/Orrery/pull/1184#issuecomment-8207809899): the log entry carries the three fields of ADR-0185, and a lost closing or reopening follows one rule in both records.

## Files touched
- `docs/decisions/ADR-0184-abort-of-a-prepared-sink-entry.md`: the points below.

## What changed in the record
- The prepared entry also carries `step_seq`, the digest and the state the step builds on. An entry written without signing the set again keeps the number and is marked; it counts, but is never the newest re-signed state (1.2). Effect on 2.2, 2.5, the table of section 5, the closing rows and the tests.
- Only 1.3 decides whether an entry counts, never its number (section 6). ADR-0185 1.4 at e4b33220 has a rule of its own there; the sentence for the partner's side is in the coordinator's result file.
- A lost closing or reopening waits for Q-661, as in ADR-0185 1.8, until both founders choose the looser rule. It is said once, at the end of section 5; rows 12 and 18, the tests and the last paragraph follow it.
- A restore from a backup is named beside a switch to the spare database as a way to lose a small step ("Supersedes").

## Decisions
- None. No founder has read this record. Accepting it does not choose the looser rule on a lost closing or reopening.

## Task trail
- The three fields walked against ADR-0087 on `main` (lines 165, 183 to 188, 195, 210) and against this record's rules (ids, read-back, what counts, late messages, closings, reopenings, the crash table): all three hold. The rule "counts only when its number is above every number" does not: an entry that came too late can carry the number of an honest one, which would then not count.
- Read against ADR-0185 at e4b33220: done.
- Not done: no code exists and nothing was run. What 1.3 and 2.1 ask of a host stays UNVERIFIED.

## Tokens or cost
Unknown.

## Next step
SEC-024: a short check of this range by a different model than the author (RULES 42), then the question in section 7 and the acceptance by both founders.
