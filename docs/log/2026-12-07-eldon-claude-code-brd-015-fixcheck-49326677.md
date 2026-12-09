# Session log: brd-015-fixcheck-49326677

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BRD-015

## Summary
Fixed the three findings still open in the partner's fix-check of #411 at 49326677 (9fe361a8 after it changed only PLAN.md); main merged first. Docs only.

## Files touched
- docs/decisions/ADR-0082-seshat-engine-and-sesh-assistant-names.md: `SITE_PUBLIC` is an indexing control, not access control; deployment reachability UNVERIFIED; the pre-launch allowance holds only while the site is unpublished or access-controlled (new Medium). WEB-060 reference now points at BRD-015.
- docs/brand/brand.json: engine and assistant `use` match the amended condition (pre-launch copy on an unpublished or access-controlled site; no public launch or paid promotion before LEG-008) (Low L2).
- docs/open-questions.md: Q-602 records the waiver amendment as decided and keeps counsel clearance open (new Low).

## Decisions
- None. Founder check left open: whether any `web/marketing` deployment (Vercel previews included) is reachable without access control.

## Tokens or cost
Unknown.

## Next step
Partner fix-check of the new head. BRD-015 now includes the former WEB-060 catalogue-entry work in `web/marketing`, which this PR does not do.
