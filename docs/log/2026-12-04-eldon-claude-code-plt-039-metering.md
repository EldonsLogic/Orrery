# Session log: plt-039-metering

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: PLT-039

## Summary
PLT-039 built on fixtures: `services/control-plane/metering/` counts usage per tenant, module, category, market and scope per UTC month, with hard (storefront add-on) and soft (WhatsApp free service messages, overage is the tenant's own provider's charge) allowances, one-time warnings, idempotent request ids, fail closed, tenant only from verified claims. 31 tests written first. PLAN row flipped blocked to doing (ADR-0076 merged in #392). Stacked on PR #436 (`gov-080-module-foundation-rows`). Touches paid-feature gating but no real entitlement enforcement (PLT-006 waits on PLT-004): Opus and Tier 3 review requested.

## Files touched
- services/control-plane/metering/: new package
- services/control-plane/tests/metering/: tests
- services/control-plane/README.md: section
- docs/PLAN.md: PLT-039 status

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown.

## Next step
PLT-006 swaps the fake plan directory for real plans once PLT-004 lands; PLT-007 reuses the store port. Set PLT-039 done after review and merge.

## Size exception and review fixes (2026-12-06)
- Size exception: the package and its tests are kept in one PR (about 580 lines, over the 400-line rule) because the service, the store and audit ports, and the tests that pin their contract only make sense together; splitting would leave an untested port.
- Partner round-4 findings fixed: `Decision.replayed` and first-result replay, replay-after-exhaustion test, read-only plan allowances, an `attempt` audit event before the count, MTR-030 audited, request-id and retention rules, denial-audit dedupe rule for the real port, plan-directory rule for non-live tenants, calling rules in the README.
