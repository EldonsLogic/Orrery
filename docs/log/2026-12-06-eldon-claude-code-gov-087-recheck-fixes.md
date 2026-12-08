# Session log: gov-087-recheck-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: GOV-087,SEC-040

## Summary
Answers the partner's 2026-12-06 re-check of #534 (Tier 3, docs only, Eldon's line-by-line still owed). Medium A: the provider journal head is now proven under the tenant's existing exports by a `journal_head` entry written into the tenant-wide audit chain at the end of each run, bound to the provider account three ways, with recovery tests (cut at 40, heads at 30/50/70 gives 30 only); this needs an ADR-0092 amendment (Q-831), so no journal re-anchor exists until then. Medium B: a request in `failed` (not_applied) with a lapsed approval stays `failed`, and the next run raises a new round (new request, round in the hash, same proposal id and key). Low 1: cannot be done from this PR (#513 is another branch): tracked as Q-830, still needs the note on #513. New Medium: a persisted `restore_state` (`pending` with the epoch bump, `complete` with a completion id after restore and re-anchor); `restore_verified` only from a run carrying the current completion id. SEC-040 row, ADR-0096 and open points 9 and 10 updated. Docs check, plan independence and hygiene pass. Not verified: CI.

## Files touched
- docs/architecture/record-ownership.md: sections 5.2, 6.3, 6.5, 8
- docs/decisions/ADR-0096-record-ownership-outbox-and-provider-reconciliation.md: consequences
- docs/PLAN.md: SEC-040 row
- docs/open-questions.md: Q-830, Q-831

## Decisions
- None new (design text for ADR-0096, still Proposed).

## Tokens or cost
Unknown.

## Next step
Note on #513 (Q-830); ADR-0092 amendment (Q-831); SEC-040 stays blocked.
