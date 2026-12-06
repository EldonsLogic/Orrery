# Session log: opr-027-partner-round-2

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-027

## Summary
Fixes for the partner's open findings on PR #559: per-item record and field authorizer, re-verification per item and per frame, private heartbeat position, the FastAPI 422 and a body cap while reading, malformed surface type, one sequence bound, and ADR-0097 for the endpoint's authorization and tenancy policy (RULES 42). Merged the updated #557 base.

## Files touched
- services/operate/agui/updates.py: `authorize` (required), `current()` re-verify, `shown` vs internal position, `MAX_SEQ`.
- services/operate/agui/notifications.py: surface type check first (malformed); feed contract text.
- services/operate/agui/app.py: no postponed annotations; `read_capped` for the updates route.
- services/operate/tests/agui/test_updates.py: new tests; the route test fails (not skips) when `CI` is set.
- .github/workflows/tests.yml: installs fastapi and httpx for the operate tests.
- docs/decisions/ADR-0097-*.md, docs/decisions/INDEX.md, docs/PLAN.md: policy ADR and row wording.

## Decisions
- [ADR-0097](../decisions/ADR-0097-notifications-endpoint-authorization-and-tenancy.md) (Proposed).

## Tokens or cost
Unknown or approximate, if known.

## Next step
OPR-028 (real feed and authorizer, opaque cursor, thread budget, chat route body cap). ADR-0076 partner concurrence waits on #557 merging.
