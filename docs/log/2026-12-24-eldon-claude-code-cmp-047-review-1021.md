# Session log: cmp-047-review-1021

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
Fixes for the security review of PR #1021 (Claude Sonnet 5.6, at `aac81add`): 2 Low. The fixes of #1008 are merged in.

## Findings and fixes
- Low 1: ADR-0093 section 6 said both that the registry settles a lost move and that it cannot. The old sentences are gone.
- Low 2: a hold because the registry gave no answer now names the reason for each company, so a wrong service name and a store outage look different. It also keeps the codes of companies that were refused in the same step; the review did not name that one.
- README names the urgent mark on pin events (ADR-0071 section 4) as open, together with the event type.
- A test that a founder whose session id begins with `-` or `_` can cancel a move (the `jti:` form comes with #1008).

## Decisions
None.

## Tokens or cost
Unknown.

## Next step
CMP-047: Q-947 and Q-948, both answered with option (a), after #1008 and #1021 have passed their review.
