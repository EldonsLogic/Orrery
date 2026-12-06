# Session log: qa-017-preview-smoke

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-017,INF-013

## Summary
QA-017: a smoke check that a preview URL loads and shows no engine markers, with CI wiring in a new workflow. INF-013 marked done: its scope (per-PR preview links) is finished; PRs 137, 184, 352 and 365 are merged and the Vercel checks (seshna-webapp, orrery-marketing) are green on open PRs 461 and 470 (checked 2026-12-03).

## Files touched
- scripts/check_preview_engine_markers.py: loads the URL, checks status, HTML and title, scans headers, cookies, HTML and same-origin linked assets for frappe, erpnext, hrms, webshop (same pattern as web/scripts/check-bundle-engine-gpl.mjs). Exit 0 clean, 1 fail, 2 protected and no secret.
- scripts/tests/test_check_preview_engine_markers.py: 15 tests, including planted violations in title, body, header, cookie and asset that must fail, and a live localhost run.
- .github/workflows/preview-smoke.yml: runs on a successful Preview deployment_status (and manually with a URL).
- docs/PLAN.md: INF-013 done, QA-017 doing.

## Decisions
- Previews are protected (ADR-0018), so the workflow needs the repo secret VERCEL_AUTOMATION_BYPASS_SECRET. Without it the step ends with a visible warning and is not a pass. Founder step: create the bypass in Vercel and add the secret to both projects' repo.
- deployment_status workflows run from the default branch, so the workflow acts only after this PR merges.
- INF-013 log says project `seshna-app`; the live checks show `seshna-webapp`. Not changed here.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Add the bypass secret, then confirm the first post-merge run; set QA-017 done after that run is green.
