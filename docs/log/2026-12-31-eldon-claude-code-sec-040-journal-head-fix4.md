# Session log: sec-040-journal-head-fix4

Date: 2026-12-31
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: SEC-040, SEC-024

## Summary
Fix round for PR #1208 after the partner side's review of 81ec95a6 (Claude Sonnet 5.5: one High, three Medium, thirteen Low). Records only, no service code. All records stay Proposed, SEC-040 stays blocked.

## Files touched
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md: section 7, one clause in 4.4
- docs/decisions/ADR-0184-abort-of-a-prepared-sink-entry.md: answers table, a list of what changed since `89af1552`, the request for ADR-0185, one test
- docs/decisions/ADR-0096-record-ownership-outbox-and-provider-reconciliation.md: wording of the re-anchor exception and the follow-up line
- docs/architecture/record-ownership.md section 6.3; docs/decisions/INDEX.md; docs/open-questions.md: Q-1033, Q-1034

## What changed per finding
- H1: a gate of five conditions, asked at every attempt and again before the call leaves (7.10). The tenant record has to agree with the exported chain; an old flag opens nothing. The way back after the platform's store fell back is a new epoch, step by step.
- M1: one order of nine steps for 6.6 and 7.8. The restore tooling writes every closing record, also for a restore that a newer epoch replaced. The outcome is written before the recovery, so neither waits for the other.
- M2: a second named person confirms before any restore starts; the owner is told about every restore (7.6, 7.8, 7.13 point 7).
- M3: an account whose provider is gone can be closed for good by two of the named people (7.10, seventh reserved entry type `journal_account_closed`); who may request a later restore when a person has left (7.6, 7.13 point 8).
- Lows: a refused second check stays refused across epochs (7.7); which runs need the window row (7.10); a restore before DAT-004 (7.8 step 5); the look before the call and epoch 0 (7.10, 7.12); a token for one company per call (7.5, 7.7); the intent record checked on the platform chain only (7.5); the cost of one export per run (7.13 point 2); ADR-0096 wording; ADR-0069 named in the INDEX row; what changed in ADR-0184; Eldon's word quoted with its id and time zone.
- Not changed, with the reason in the text: the gap in epoch numbers after an honest crash (the chain cannot tell it from a lost start, and reading more is safe); the order of a role change's export, ADR-0092 4.4 against ADR-0184 (both founders have to settle it; 4.4 now names it).

## Decisions
- 7.13 points 7 and 8, Q-1033 (6) and (7): taken by Eldon's coordinator on his general word, not read by him. The partner's answer is open.

## Checks
- The known answers of 7.14 were recomputed from the text by a script: 3 MACs, 7 audit hashes, 11 keys and the statement hash are unchanged. New: `seq` 7, its key and the closure record.

## Tokens or cost
Unknown.

## Next step
A read of the new head by a different model (RULES 42), then the partner's answers to Q-1033 and Q-1034.
