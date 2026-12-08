# Session log: dsc-028-n1-closed

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: DSC-028

## Summary
Fixes Sam's 2026-12-07 delta review of #510 (CHANGES at cc508d3d) in this PR (RULES 53), using the review's own alternative: N1 is closed in contract 0.2.0 instead of tracked by a row. Every `push_shared_secret` webhook is now a lookup trigger only (`stateEffect` `audit_only` always; only the authenticated lookup's `authenticated_poll` event applies a change), so the partner's condition (nothing in the ledger, billing or customer notices acts on a state from a webhook alone) holds by schema, and SEC-041 is not needed. No plan row added.

- Medium 1 (gate tracking lost): fixed by closing N1; the decision SEC-041 was to take before go-live is taken in ADR-0090 item 9 and enforced by the schema.
- Medium 2 (test obligation dropped): fixed; `test_n1_every_shared_secret_webhook_is_a_lookup_trigger_only` refuses an applied change from a shared-secret webhook for every forward move and accepts the same move from an authenticated poll; the transition-sweep test now expects no applied webhook transition.
- Low 1: PLAN DSC-028 and ADR-0090 item 9 no longer name the removed row; the full condition wording is kept in the contract open points.
- Low 2: d1619097 (fold of SEC-041 into DSC-028) was made by Eldon's row-rollback coordinator session on 2026-12-07; its model was not recorded (UNVERIFIED). This commit: Claude Code, Sonnet 5.5.

## Files touched
- contracts/shipping-connector.schema.json: one rule, shared_secret means audit_only (replaces the two narrower SHP-008 rules); x-validator-rules text
- contracts/shipping-connector.md: section 5 SHP-008 bullet, open point on N1, changelog
- contracts/tests/test_shipping_contracts.py: N1 conformance test, sweep test updated
- docs/decisions/ADR-0090-shipping-connector.md: item 9
- docs/PLAN.md: DSC-028 text

## Decisions
- ADR-0090 item 9: shared-secret webhooks are lookup triggers only (closes #510 N1). Tier 3: needs Eldon's line-by-line and the partner's re-review.

## Tokens or cost
Unknown.

## Next step
Sam re-reviews #510 (DSC-028).

## Follow-up commit
Stale wording swept after c9f1ee11: the `SHP-008` error row, the allowed-transitions bullet and its schema rule now say any shared-secret webhook is `audit_only`; ADR-0090's polling alternative notes the webhook's remaining role as a lookup prompt.
