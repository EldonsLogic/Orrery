# Session log: sec-024-abort-step-fix2

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: SEC-024

## Summary
Second fix round of ADR-0184 (Proposed, #1185, text only) after a model's read at 1e5e4b64: one rule, a random id for every try at a step, answers the three Medium findings, and the six Low findings are fixed.

## Files touched
- docs/decisions/ADR-0184-abort-of-a-prepared-sink-entry.md: the rule and what follows from it, the crash table, a table of late messages, the test list.
- docs/decisions/INDEX.md: its line.

## What changed in the record
- Every try has its own random id, in the log entry and in the audit record saved with the change. The store holds a try when that record is there; a confirm and an abort name exactly one id (Context, 1.2). This replaces the three definitions of "the store holds", the names in the log and the special confirm for entries that repeat a number.
- Every entry names the one before it, so of two writers only the first one's entry counts, and a late entry changes nothing (1.3).
- The writer aborts its own unsaved try at any time, because that abort can touch nothing else (2.3).
- The founders' abort: an outcome says what was closed when it was written, so an abort entry that lands later is no gap (3.6, section 4).
- The company's write lock has a time limit (2.1). The log, the ids and the old public keys are kept as long as the company exists (1.6).
- Section 6 says, in its one table, what ADR-0185 has to carry for the rule.

## Decisions
- None. No founder has read this record.
- One question for both founders is left, in plain words and with the missing cost. The other one (which number a reopening gets) is answered by the rule: the id tells reopenings apart, so it repeats the version as ADR-0087 reads. It stands under "Supersedes" as a reading.
- Named under "Supersedes" with their costs: two additions, two stricter points, four readings looser than the words of ADR-0087, two readings, one new order inside a step.

## Task trail
- Findings checked against ADR-0087 on `main` at e1810fc3b (lines 162 to 168, 183 to 188, 192 to 199, 205, 208 to 210, 215): done. None of the nine was wrong.
- Read against ADR-0185 at 0e036db9 (#1184 moved during this session): done.
- Not done: no code exists and nothing was run. The log rules of 1.3, the lock and its limit, and the change of database identity are UNVERIFIED per host.

## Tokens or cost
Unknown.

## Next step
SEC-024: a new read of ADR-0184 by a different model than the author (RULES 42), then the question in section 7 and the acceptance by both founders.

## Round 3 (same session)
Text fixes after a model's read at ad1db8e5 (one Medium, six Low; RULES 42 security read: pass).
- A failover that loses a confirmed step with no new version, such as a sync confirmation, closes the company until Q-661 is decided. This is now a named cost under "Supersedes", row 23 of the crash table, and part of every summary of what stays closed. It has no way out in this record: ADR-0087:187 refuses the gap in the audit export, and the same picture appears when an older state is put back by hand (:195).
- A host may refuse an entry itself only after it has checked the signature (1.3, section 6).
- A lost closing or reopening is excused whatever lost it (section 5, "Supersedes").
- An abort that a late confirm beat is recorded as `unknown` (3.6). The chain of entries is defined for a damaged entry and for the pin-set entries (1.3). A step that writes no entry saves no id (1.2). The founder question names every step it covers (section 7).
