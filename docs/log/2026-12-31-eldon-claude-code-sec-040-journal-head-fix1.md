# Session log: sec-040-journal-head-fix1

Date: 2026-12-31
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: SEC-040

## Summary
Fix round 1 for PR #1208 after the security read by Claude Sonnet 5.6 (one High, five Medium, seven Low at 33f0aed2). Record only, no service code. ADR-0092 stays Proposed, SEC-040 stays blocked.

## Files touched
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md: section 7 rewritten; one clause each in 4.4 and 6.8; "Approved by"; consequences
- docs/architecture/record-ownership.md: sections 6.2, 6.3 and 8 (points 7 and 9)
- docs/decisions/ADR-0096-record-ownership-outbox-and-provider-reconciliation.md: one follow-up line (the record is Proposed)
- docs/open-questions.md: Q-1033 and Q-1034 with the answers of Eldon's side; docs/decisions/INDEX.md

## What changed per finding
- H1: money opens only when every module enrolled for the account has read again, with or without a head; the list stands in the audit chain (`journal_module`), an empty list opens nothing (7.10).
- M1: 6.3 and 7.10 say the same; each window starts at or before the module's own mark. M2: the verifier judges each statement on the chain as it stood before it (7.9). M3: the second check uses the candidates of the statement; the first answer comes from an identity of its own, `journal-verify` (7.7). M4: whoever ran or ordered the restore signs neither approval, and the verifier compares them (6.8, 7.6). M5: only the tooling restores; what a restore around it does and how it is noticed stands in 7.12.
- L1 one start and one completion per epoch, rising epochs, a key for every entry (7.5). L2 one writer per type. L3 anchors, leases and the tenant record are outside the restored database; a lost anchor has a way back (`anchor_lost`). L4 clause in 4.4. L5 the epoch never falls along a line, checked in the append (7.2). L6 every module's mark is matched to its row (7.7 step 5). L7 grammars, encodings, clocks and row forms fixed (7.3), new known answers (7.14).

## Decisions
- Eldon's side on Q-1033 and Q-1034, taken by his coordinator on his general word of 2026-12-30 23:52; he has not read them and can change them ([comment](https://github.com/EldonsLogic/Orrery/pull/1208#issuecomment-8238049502)). The partner's answer is open.

## Checks
- Own security read of the finished text. It found and fixed: a window read in part could have opened the flag (it must now reach the end of the restore without a gap); a finding could have carried the `kind` of a run's end; a rolled-back anchor passed as "nothing moves".
- The known answers of 7.14 were read back from the ADR text and recomputed by a second script, the MACs with `openssl`.

## Tokens or cost
Unknown.

## Next step
A read of the new head by a different model, then the partner's answers to Q-1033 and Q-1034 and both founders' yes to the section.
