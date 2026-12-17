# Session log: dsc-026-email-connector

Date: 2026-12-17
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-026

## Summary
Third DSC-026 slice (Tier 3 proposed): the send path renders the message from the pinned template revision and runs the `EML-009` outbound filter (prompt-injection-defence 5.3 plus the ADR-0016 engine-marker check) before any claim and again per recipient before the provider call. Tests written first; connector tests 224 to 253 passing.

## Files touched
- connectors/email/email_connector/render.py: typed template parts (params fill body slots only), outbound filter (engine markers, secret patterns, other tenants' ids, encoded blobs, link hosts on the allowlist over https).
- connectors/email/email_connector/gate.py: stored source must hash to `templateHash` (`EML-017`); render and filter before the idempotency claim and per recipient (claim released on refusal); provider gets rendered subject and body, not params; unsubscribe token in hex.
- connectors/email/email_connector/memory_store.py: `link_allowlists` table.
- connectors/email/tests/test_render_filter.py (new), connectors/email/tests/test_send_gate.py (fixture templates carry a source and the tenant link allowlist).
- connectors/email/README.md: the new section and the shorter not-built list.

## Decisions
- None beyond the contract. Assumptions recorded in the README: template revisions are typed parts with a plain-text body; the blob threshold is 100 characters; refusals carry the code only.

## Tokens or cost
Unknown.

## Next step
DSC-026 later slices (README "Not yet built"): HTML body and attachment metadata in the filter, tracking consent (`EML-010`), rate limits and warm-up (`EML-007`), connect staging (`EML-015`), real verifiers and provider adapters. Security review by a different model before merge (Tier 3).

## Review fixes
- Sonnet security review of PR #811: M1 test for the per-recipient filter run; M2 control characters refused in the subject and every header-bound value; L1 engine names match inside words and with accents folded (ADR-0016), generic terms keep word boundaries; L2 bearer, ASIA, AIza and sk- key patterns; L3 whitespace-split blobs; L4 hyphen no longer hides another tenant id. Each new test seen failing under a temporary mutation; 322 connector tests pass. Model: opus-5.5.
