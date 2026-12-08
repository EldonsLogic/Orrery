# Session log: web-053-web-030-followups

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5 (orchestrator); workers sonnet-5.5 (vendoring, lint) and opus-5.5 (CSP)
Plan IDs: WEB-053

## Summary
Did the WEB-030 line-by-line follow-ups (#371): brand colour tools vendored with a drift test (Q-65), `script-src` enforced on marketing and a CSP added for `web/app` with a build-time inline-hash check, Report-Only header removed, wider named-colour lint, docstring and theming doc on contract spellings. Native Arabic review of three strings is still open, so the row stays `doing`.

## Delegated tasks and results
- Worker (Sonnet), vendoring: `services/blueprint/tokens/vendor/` holds byte-identical copies of `themelib.py`, `derive_tenant_theme.py`, `tokens.json`; `brand_tools.TOOLS_DIR` points there; `test_tkn_vendor.py` (drift per file, nothing under `docs/` opened at runtime). `python3 -m pytest services/blueprint/tests -q`: 2725 passed. Orchestrator re-checked with `cmp`: identical.
- Worker (Sonnet), lint: `web/scripts/check-tokens-only.mjs` covers more properties, SVG/JSX colour attributes and multi-line values; reported line is the colour word's line; comments are scanned like code. No source changes needed.
- Worker (Opus), CSP: a static Next export has 1,291 inline scripts over 188 marketing pages (549 distinct), too many to hash in one header. `web/scripts/externalize-inline-scripts.mjs` moves each inline classic script to `/_next/static/inline/<sha256>.js` (same-origin, order kept, async/defer dropped); hashed boot scripts stay inline; JSON-LD stays inline (data blocks are not executed and not under CSP). `web/scripts/check-export-csp.mjs` fails `pnpm build` on any executable inline script whose hash is not in the enforced policy. Marketing enforces the full policy; app gets its own (design-system pages also allow Google Fonts). Browser run on a local server sending the vercel.json headers: marketing `/en/`, `/ar/compare/odoo/`, app `/login/`, `/chat/`, `/design-system/` hydrate with no CSP violations; an injected inline script was blocked (control). No Vercel preview available, so headers on Vercel are unverified.
- Orchestrator: reverted a `next build` rewrite of `web/app/tsconfig.json`; `node --test scripts/*.test.mjs` 204 pass; `check-tokens-only` ok; hygiene and docs checks pass.

## Open
- Native Arabic review (RULES 32) of `chat.confirm.summary` ("ملخص التغيير"), `chat.confirm.action` ("الإجراء"), `chat.confirm.target` ("الهدف") in `web/app/messages/ar.json`: needs a native speaker; requested on the PR. WEB-053 flips to `done` after it.
- Risks: Vercel negative-lookahead `source` in `web/app/vercel.json` to confirm on the first preview; the gateway origin must join `connect-src` when wired; up to ~6 extra cached same-origin script requests per page.
- `pnpm test` in `web/` fails on Node 22 (`node --test scripts/` folder form); pre-existing, not changed here.

## Files touched
- services/blueprint/tokens/** and tests/tokens/**, docs/brand/12-tenant-theming.md, web/scripts/*, web/marketing/{vercel.json,package.json,src/site/csp.test.ts}, web/app/{vercel.json,package.json,src/app/csp.test.ts}, docs/PLAN.md (WEB-053 doing), this log.

## Decisions
- None new; follows Q-65 and #371 N1 (no report endpoint) as written in the row.

## Next step
Native Arabic review, then WEB-053 `done`.
