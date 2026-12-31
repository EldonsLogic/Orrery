# Session log: sec-024-build-papers, fix round 2

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author, high effort as configured; sub-agent of the partner's coordinator). Two advisor calls.
Plan IDs: SEC-024

## Summary
Fix round 2 of 2, the last, on ADR-0185 and the key-service paper check. It answers the fix-check of round 1 (2 High, 1 Medium, 6 Low, all about companies that stay closed) and the six points Eldon's side wrote on ADR-0185 together with ADR-0184 (#1185, Proposed). The aim was less mechanism. The log, attempt ids, read-back, the founders' abort and the two locks are now ADR-0184's, and ADR-0185 points to them. The refusal on a broken journal head, the prepared drift entries and the clock pause outside a hold were taken out. Text only.

## Files touched
- `docs/decisions/ADR-0185-direct-changes-and-the-drift-checks-own-identity.md`:
  - 1.4 points to ADR-0184 for every entry and adds three fields.
  - 1.5 defines "same state" with `historyHead`. An open attempt the store lacks gives an honest fence.
  - 1.6: drift entries are one write after the commit.
  - 1.7: only a replayed or changed set fences without a re-sign, and the writer decides which.
  - 1.8: a restore that lost no step reopens through the founders.
  - 2.4: the engine comparison is one digest of the whole set under the snapshot's random key, plus a count of enabled non-member accounts (Eldon's point 5, #950 comment 8207612743); no digest key anywhere. The permit is named as an open point with its safe default.
  - 2.6: every `record_drift_run` carries the journal head; a head that does not continue raises an event and refuses nothing.
  - 3.2: the abort lines. 3.3: the gateway line as declared.
  - Two costs for both founders in Consequences.
  - Supersedes with line numbers.
- `docs/security/sec-024-key-services-paper-check.md`: row 3 and its note: a custom Google admin role without `trustedImportExport`. Section 2a rewritten after Eldon's answer: a permit of its own (not the snapshot's `expiresAt`), a short list of unconfirmed removals, switched off and never deleted, the whole-set digest; the permit stays an open point.
- `docs/decisions/INDEX.md`: the ADR-0185 line follows the text.

## Cases walked
Start: the sink's newest confirmed entry that moved the counter is 10 (R), the store is at 10, the drift counter is 50 in both. "Sig" is whether the store's signatures still verify. "Closed" means every read is denied.

| # | Case | Numbers after | Sig | Customer sees | Who reopens |
|---|---|---|---|---|---|
| 1 | crash before prepare | store 10, sink 10 | yes | the request fails and is asked again | nobody |
| 2 | crash after prepare 11, before commit | store 10, open 11 not held; next look: honest fence 12 | yes | last confirmed roles up to 15 minutes, then closed | founders' abort of 11, then `set_serving` |
| 3 | crash after commit 11, before confirm | store 11, open 11 held; next step confirms | yes | served with the change; a repeat returns the result | nobody |
| 4 | crash after confirm, before the answer | store 11, R 11 | yes | a repeat returns the stored result | nobody |
| 5 | answer from the sink lost | the writer reads back (ADR-0184 1.3): commits if its entry counts, else aborts its own | yes | a short wait | nobody |
| 6 | crash in the closing (12) after prepare, over open 11 | open 11 and 12; next look: honest fence 13 | yes | closed | one abort record for 11 and 12, then `set_serving` |
| 7 | crash in `set_serving` after prepare | open, not held; honest fence again | yes | closed | abort, then `set_serving` |
| 8 | crash after a drift row commits (51), before it is published | store 51, sink 50; startup publishes 51 | yes | nothing | nobody |
| 9 | restore, no step lost (backup at 10, drift 45) | fence: 1.5 matches, honest entry 11; `set_serving` writes drift 51 | yes | closed from the restore | founders' `set_serving` |
| 10 | restore, a step lost (backup at 9) | 9 below 10: mismatch, fence without re-sign | no | closed | Q-661 |
| 11 | restore, and the sink's newest drift entry is a mark | `set_serving` refused | yes | closed | Q-661 (rare) |
| 12 | older drift time put back, no restore (40 below 50) | honest fence | yes | served up to 15 minutes, then closed | founders' `set_serving` |
| 13 | older state put back (7) | 7 below 10: mismatch; the fence entry keeps 7, is marked, counts as written and is never R; no re-sign | no | served up to 15 minutes or the next write, then closed | Q-661 |
| 14 | put back (7), then an honest step | the writer's 1.5 refuses the step and fences; an entry built on 7 would be a mismatch | no | closed | Q-661 |
| 15 | journal emptied | every `record_drift_run` carries the head; the next one is not the published head: accepted, event | yes | nothing | nobody; founders look; a finding lost is ADR-0087's residual |
| 16 | stolen drift identity sends a false head and calls `bump_epoch` | event; the writer's own 1.5 matches, so each fence is honest | yes | closed tenants (rate alert) | founders' `set_serving` for each |
| 17 | sink down for an hour | steps refused; a narrowing that comes due writes a hold; runs do not finish (limit 4 hours); under a hold a drift run writes no new time and `set_serving` is refused | yes | role changes fail; a tenant with a hold is closed; the others are served | by itself once the sink is back, 1.5 passes and the hold is lifted |
| 18 | rebind at login while the sink is down | refused (no prepared entry) | yes | unknown whether the login still works (ADR-0087:171 does not say) | by itself when the sink is back |
| 19 | two writers on one company | ADR-0184's write lock orders them; a late prepare came too late and counts as not written | yes | a short wait | nobody |
| 20 | a history row edited, the set signature still verifies | `bump_epoch`'s history comparison fails: fence, no re-sign | yes | served up to the next drift run or write, then closed | Q-661 |
| 21 | engine changed behind the adapter, or an extra enabled account | whole-set digest differs, or the count is not zero: drift | yes | nothing; the engine copy is corrected | by itself: a full `sync_members` |

## Decisions
- None taken. ADR-0185 stays Proposed. It waits for both founders on questions 3 and 4 of comment 8205387132, on the two costs in its Consequences, and on the four open questions of #950 comment 8207612743 (how long a locked company's work may start; e-invoices issued before a security lock; a leaver's reports and repeating documents; payroll started by someone later removed).

## Notes
- The two texts no longer differ, except in one place. ADR-0184 section 5 lets a lost closing or reopening end with `set_serving` and marks that as looser than ADR-0087:187. ADR-0185 1.8 keeps the stricter rule, which ADR-0184 section 6 accepts. That is a founders' choice (cost (b)).
- N1 was solved by removing the refusal, not by adding a reset: a reset could recover no lost finding.

## Tokens or cost
Unknown.

## Next step
- A fix-check of this round by the reviewing model.
- Eldon's side: ADR-0184 carries the three fields of ADR-0185 1.4.
- Founders: the two costs, and questions 3 and 4.
