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

## Fix round 1
Round 1 review (Claude Sonnet 5.5, RULES 42 FAIL at `99580314`): 2 High, 10 Medium, Lows. Fixer Claude Opus 5.5, two advisor calls. Every finding is closed in the text of ADR-0145 (now about 105 lines):
- H2: the nonce is a primary-key row in the site's own database, committed in its own transaction before the user switch; Redis rejected (option F). Accept window `issued-at - 5` to `expires-at + 5`, lifetime 1 to 30 s. A database restore to an earlier point is the one gap, stated with what still holds.
- H1: branding needs Eldon's change to `contracts/engine-adapter.md` section 1 and `compiled-artifact.schema.json:64`; documents stay neutral and 7f waits on it. The overnight label is unchanged.
- M1 to M10 and the Lows: hook and method split checked against Frappe 15.131.0 source (`api/v1.py:39`, `__init__.py:653`, `app.py:239-246, 438-439, 453-461`, `sessions.py:403-435`); `S09` named with its readers-row change; label review and naming check in the switch-on list; `resolve_document_branding` and `sanitize_brand_logo` reused; encoding and header form fixed; spawned worker, leases; real reader codes; cheap count first; our body names; PLAN row text needed before code.
- Not checked: Frappe on the engine image, render time and memory, CI.
