# Session log: erp-025-document-route-adr

Date: 2026-12-24
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: ERP-025

## Summary
ERP-025 slice 7a, documents only: ADR-0145 (Proposed) decides how a signed-in customer user gets a receipt or statement PDF through the gateway, read as their own shadow user. It covers the route, the limits, branding, what fails closed, and the build slices 7b to 7f. Coordinator 237 brief; two advisor calls.

## Files touched
- docs/decisions/ADR-0145-customer-document-pdf-route-as-the-signed-in-user.md: new ADR.
- docs/decisions/INDEX.md: one line for ADR-0145.
- docs/log/2026-12-24-partner-claude-code-erp-025-document-route-adr.md: this log.

## Decisions
- [ADR-0145](../decisions/ADR-0145-customer-document-pdf-route-as-the-signed-in-user.md), Proposed, Tier 3. Identity was already decided (ADR-0007 items 4, 10, 11, 13; ADR-0069 section 3) but has no form on the gateway-to-engine HTTP hop. Today the engine accepts only the internal token and runs as Guest (`api/route_guard.py:80-100`). The ADR gives ADR-0007 item 11's per-site credential a wire form: a signed, single-use proof that lives 30 s. The engine then reuses the existing `resolve_frappe_user` and `set_user` path (`adapter/frappe_backend.py:2478-2525`).
- Branding: coordinator's choice under the partner's overnight delegation (2026-12-24), option A, the tenant's one Blueprint branding. The partner confirms or changes it in the morning.

## Not checked
- Render time and memory on the engine image (all limits are proposed).
- Whether the records screens expose engine naming-series names as record ids.
- Frappe dispatch and cache behaviour were read in Frappe 15.131.0 source only; the engine image's version was not checked (UNVERIFIED).
- GitHub CI.

## Tokens or cost
Not measured.

## Next step
Eldon's line-by-line review and a RULES 42 review of ADR-0145. Then slice 7b (engine act-as verifier, ERP-025) after #939 merges. The subject-to-memberRef lookup is Eldon's (SEC-024, ADR-0087 section 3a), not planned as ours.
