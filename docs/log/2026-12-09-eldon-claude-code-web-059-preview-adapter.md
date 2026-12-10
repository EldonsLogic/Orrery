# Session log: web-059-preview-adapter

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-059

## Summary
WEB-059 code half: a synthetic preview adapter for the public pages, gated to preview deploys, and `regions` in `vercel.json`. No deploy was made; every check on a preview deploy is still owed, so the row stays `doing`. The branch is stacked on `web-055-rate-limit-store` (PR #637).

## Files touched
- `web/public/src/preview.mjs` (new): the fixture port behind a gate (`VERCEL_ENV` exactly `preview`, `VERCEL_TARGET_ENV` exactly `preview`, `PUBLIC_PREVIEW_ADAPTER=synthetic`); answers only `synthetic_` refs. Review fix on PR #640: an unset `VERCEL_TARGET_ENV` was accepted and is now refused; README setup rules and owed checks added.
- `web/public/src/preview.test.mjs` (new): gate table, real function entry under production and preview settings, synthetic-only refs, conformance suite.
- `web/public/src/handler.mjs`: drops a synthetic port when running as production.
- `web/public/src/fixture-port.mjs`: the checkout URL can be set by the caller.
- `web/public/api/index.mjs`: the port comes only from `previewPortFromEnv`.
- `web/public/vercel.json`: `regions: ["fra1"]`.
- `web/public/README.md`: setup and what is owed; `docs/PLAN.md`: WEB-059 set to `doing`.

## Decisions
- No ADR. Tier 3: it puts a port on a public host.
- `fra1` is a proposed value, not an approved region policy (none exists for this project). Vercel lists no Gulf or Egypt region (https://vercel.com/docs/regions, accessed 2026-12-09). A founder confirms it.
- The adapter needs its own opt-in variable as well as `VERCEL_ENV=preview`, so the "keys but no port" setup can still be recorded on a preview.

## Tokens or cost
Unknown.

## Next step
WEB-059 remainder (founder or host): create the Vercel project, deploy a preview with preview-only keys, record the named setups, bundle and token copy, Chrome, Safari and Firefox form POSTs, HSTS, contrast, no Referer on stylesheets, the Origin check on the host, log redaction, and whether a project variable can override `VERCEL_ENV`.
