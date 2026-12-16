# Session log: dat-003-residency-map

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: DAT-003

## Summary
DAT-003: wrote the data residency map (stores per data class, model provider regions, other processors).

## Files touched
- docs/security/data-residency-map.md: new map
- docs/PLAN.md: DAT-003 done
- docs/open-questions.md: Q-899 (where the central identity store sits; Q-897 and Q-898 are taken by open PRs)

## Decisions
- None. The map records existing decisions.

## Tokens or cost
Unknown.

## Next step
Partner review of the PR with a different model. Answer Q-899 before real users are stored (PLT-005).

## Review fix round 1 (PR #762, partner's review at a1bdc97a)
- H1: identity rows follow Q-14 (one store per country, thin directory); Q-899 narrowed to the directory and to sign-up and billing records.
- M1, M2: added the missing data-classification stores; widened the control-plane row and named the source of its place.
- L1 to L4: Q-123 citation, ADR-0122 wording, Vercel scope, "Not decided".
- Model: claude-code / sonnet-5.5.
- Next step: partner re-review.
