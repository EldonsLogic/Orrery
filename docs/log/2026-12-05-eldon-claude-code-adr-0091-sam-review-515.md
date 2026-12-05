# Session log: adr-0091-sam-review-515

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-014

## Summary
OPR-022 (not on main yet, so the trail uses OPR-014). Round 2 (same day): the independent Fable review's two Highs are folded in too (mint needs the interactive-client audience plus Origin and anti-CSRF, since the chat carries the admin identity; the override is bound to the halted run by id, row count and entry-id hash), with its Mediums 3, 4, 6, 7, Lows 9 and 11; its Medium 5 and 8 went into Q-791 (3) and (4). Sam's review of #515 at c2acb8ef (13 points) folded into ADR-0091 (still Proposed). High 1: reveal off in the service too, its own future claim type with the F2 action id and payload hash. High 2: humans-only enforced at mint (cookie only, no bearer, no agent run, service or forwarded token, `Origin` on reads and writes) with the reason the runtime cannot hold the credential. Mediums: override alert, owner notice, single use, action-policy row, on-call investigates halts (3); method binding, 30 s expiry, nonce, HMAC encoding (4); company scope and exact grant, contract change before minting (5); OPR-022 removes `operator` before #472 merges (6); minter takes the raw credential (7); no test exception, CI covers replace, copy, pickle, subclass (8). Lows 9 to 13 also changed. New Q-791 for two Eldon choices. main merged in.

## Files touched
- docs/decisions/ADR-0091-adminclaims-trust-boundary.md, docs/open-questions.md

## Decisions
- None taken in rounds 1 and 2; Q-791 held the open choices.
- Round 3 (2026-12-05): Eldon answered Q-791 (1) to (4), all recommended: keep owner or admin with company scope and land the Blueprint contract change first (new row BPL-070, not implemented here); no second approver for the override; a workspace switch never refreshes step-up; users see reveals of their own entries, counsel to confirm. Recorded in docs/open-questions.md, ADR-0091 (still Proposed) and docs/PLAN.md. For #518, the independent review already posted there counts for the same-family-review question.

## Tokens or cost
Unknown.

## Next step
Eldon re-checks the changed ADR line by line; security review; #472 applies the OPR-022 items (operator removal, reveal refused in the service).
