# Session log: web-019-design-system-preview

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-019,INF-013

## Summary
WEB-019: the seshna-app static export now also serves the generated design-system pages at `/design-system/` (index and `preview-tenant-themes.html`), copied unchanged from `docs/brand` after `next build`. All responses carry `X-Robots-Tag: noindex, nofollow`. INF-013 flipped to done: #352 and #365 merged, and the founder Vercel steps (project `seshna-app`, root `web/app`, Deployment Protection on) are recorded in the 2026-11-26 INF-013 logs. No new Vercel project or secrets are needed; the existing `seshna-app` project deploys it.

## Files touched
- `web/scripts/copy-design-system.mjs` (+ test): copy step into `out/design-system/`.
- `web/app/package.json`: build runs the copy step.
- `web/app/vercel.json`: noindex header on every path.
- `docs/PLAN.md`: INF-013 done, WEB-019 doing.

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Founder: open the `seshna-app` preview on this PR and check `/design-system/` (Deployment Protection stays on). Local check done: build passes, `pnpm check:bundles` 0 violations, both pages return 200 and render. QA-017 can add the smoke check for the URL. WEB-019 to done once merged and the preview is seen.
