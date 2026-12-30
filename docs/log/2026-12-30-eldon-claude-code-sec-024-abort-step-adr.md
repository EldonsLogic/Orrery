# Session log: sec-024-abort-step-adr

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6 (writer W14, sent by the coordinator coord-1230-0327)
Plan IDs: SEC-024

## Summary
ADR-0184 (Proposed) designs the step that ADR-0087 section 5 leaves open: how two founders abort a prepared entry in the off-box log that the store does not hold. Text only; nothing is built.

## Files touched
- `docs/decisions/ADR-0184-abort-of-a-prepared-sink-entry.md`: new, Proposed.
- `docs/decisions/INDEX.md`: its line.

## What it fixes and what it asks
- Fixed in the text, all at least as strict as ADR-0087: the purpose word `abort_entry`, two founders by founder id, ten checks, the order of the steps, a table of what happens after a crash at each step, a table of what the head check and the drift check see, and the conformance tests.
- One question for both founders: may the running program cross out its own change when the line to the database dropped and it can show that the change is not there? Recommended: yes. Until answered: no.
- Three partial changes to ADR-0087 are named under "Supersedes": two stricter ones (a log instead of a counter; an open entry closes a running company after 60 seconds) and one reading ("one entry behind" means "behind by open entries only"). Until the reading is accepted, a company with more than one open entry stays closed.

## Decisions
- None. No founder has read this record. The number ADR-0184 was named by the partner's side ([comment 8205653588](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8205653588)).

## Task trail
- Read ADR-0087 (header, sections 1 to 9, the sink and reconciliation tests, Consequences, Supersedes), ADR-0060 items 1 to 15, ADR-0092 sections 3, 4 and 6, #1179 (rows S30, S35, S36, S42, S45, T52 to T62) and #1184: done.
- ADR-0185 (#1184) is a draft that will change, so it is cited by subject. Section 6 says which record decides which case; where the two differ, the answer that closes the company holds.
- `docs/security/` is not edited: the rows for this step are in #1179, and the security review (RULES 42) has to be written by a different model than the author.

## Tokens or cost
Unknown.

## Next step
SEC-024: a security review of ADR-0184 by a different model, then question 1 and the acceptance by both founders. After that the contract for reading and writing assignments.
