# Session log: sec-040-journal-head-fix2

Date: 2026-12-31
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: SEC-040, SEC-024

## Summary
Fix round 2 for PR #1208 after the re-read by Claude Sonnet 5.6 at ecac20a8 (three Medium, eight Low). Record only, no service code. ADR-0092 stays Proposed, SEC-040 stays blocked.

## Files touched
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md: section 7, one clause in 6.8, consequences
- docs/architecture/record-ownership.md: section 6.3
- docs/PLAN.md: words of the SEC-040 row only
- docs/open-questions.md: Q-1034, Q-661; docs/decisions/INDEX.md: the ADR-0184 row

## What changed per finding
- M-1: a recovery of the audit store stops money before it is signed. It needs an epoch of the new kind `audit_recovered`; then every module is enrolled again and proven. The list to meet comes from the code table of the provider kind, the journal's own `run_end` rows and the older enrolments (7.1, 7.5, 7.8, 7.10).
- M-2: a module's mark is the time up to which it has read without a gap, computed from the chain in every epoch. `journal_head` gains `windowStart`; a run that starts after its mark gets no `run_end` and no head (7.3, 7.5, 7.10).
- M-3: the intent record of a restore names who requested and who started it, both from signed-in sessions, written by the tooling. `restore_started` must name an unused intent of this tenant and epoch. Every restore of the unfinished recovery bars its people; the same bar for audit chain recoveries (7.5, 7.6).
- L-1 export and chain check for enrolments. L-2 the second check uses the old head of `journal_reanchored`. L-3 record-ownership.md 6.3. L-4 a retired module still counts. L-5 the strongest stolen identity is named (7.12). L-6 `statementHash` is checked. L-7 the sentence nobody decided is gone, here and in Q-1034. L-8 null fields in keys, jobs without provider time, pending anchor, the backup tool's head; eleven known keys.

## Decisions
- None by a founder. Choices of the author, each the refusing side: the list of jobs without provider time; the jobs an account needs come from a table in code; a provider history that is too short leaves money stopped (7.12).

## Checks
- `services/control-plane/tests/auditstore` and `tests/reconciliation`: 41 and 354 passed. No code changed.
- All values of 7.14 were computed again after `journal_head` changed, then read back from the text and recomputed by a second script, the MACs with `openssl`. The journal rows did not change.
- Own security read of the diff. It found and fixed: a lost `restore_started` would have left a mark too high after an audit recovery (all marks now fall back to the connection time); a module retired and enrolled again could have been left out.

## Tokens or cost
Unknown.

## Next step
A read of the new head by a different model (RULES 42), the partner's answers to Q-1033, Q-1034 and the seven audit records of ADR-0184, then both founders' yes.
