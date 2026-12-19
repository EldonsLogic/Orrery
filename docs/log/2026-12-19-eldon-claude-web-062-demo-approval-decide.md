# Session log: web-062-demo-approval-decide

Date: 2026-12-19
Author: eldon
Tool and model: claude / Opus 5.5 (delegated worker)
Plan IDs: WEB-062

## Summary
Approve, Ask for changes and Reject now work on `/approval/` in the local demo, each behind a fresh TOTP code from the owner's authenticator app, through the real identity and MFA services with their test-only parts (Q-897 option b, ADR-0133).

## Files touched
- services/studio/demo_identity.py (new): real `IdentityService` and `MfaService`, test-only signer, stores and box; terminal enrolment; single-use ticket, non-consuming check, spend, burn
- services/studio/decide.py (new): per-draft owner-approval flow and build state machine in memory; identity ports for both
- services/studio/apphost.py: `POST /v1/discovery/decision`, terminal enrolment in `main`, bound-socket loopback check, draft creation time fixed per interview
- services/studio/tests/test_apphost_decide.py (new), services/studio/README.md
- web/app/src/approval/live.ts, LiveApproval.tsx, live.test.tsx, types.ts; app/(app)/approval/page.tsx; components/shell/SideNav.tsx; messages/en.json, ar.json (Arabic unreviewed, ADR-0033); web/app/README.md
- docs/decisions/ADR-0133 and INDEX row; docs/open-questions.md Q-897 answered

## Decisions
- ADR-0133 (Proposed): local-only exception; Q-505 reconciled inside the demo host only (read the same ticket's grant without removing it; the flow or the gate spends it).

## Tokens or cost
Unknown.

## Next step
- WEB-062: Tier 3 line-by-line and a cross-model security review before any merge; no PR opened (review-waiting cap). Not checked in a real browser with a real authenticator app.
- Q-505 stays open for the production adapter (a non-consuming ticket read in `MfaService` or the factor store port).
