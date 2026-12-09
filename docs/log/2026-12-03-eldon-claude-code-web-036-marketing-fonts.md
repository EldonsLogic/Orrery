# Session log: web-036-marketing-fonts

Date: 2026-12-03
Author: eldon
Tool and model: claude-code
Plan IDs: WEB-036

## Summary
Marketing now loads the self-hosted Cairo and Readex Pro subsets (fonts.css and /fonts/ files, copied from web/app at build time) instead of the @fontsource bundles. Built the site: no Google Fonts or CDN font URL in `out/`; marketing sets no CSP headers (static export, vercel.json has none), so there is no allowance to remove. Caveat: the subset Cairo covers weights 500-600 and Readex Pro 400-500; marketing CSS uses 700 in 5 places, which now renders at 600 (nearest face).

## Files touched
- web/scripts/copy-tokens.mjs: copy fonts and fonts.css into marketing/public/fonts
- web/marketing/src/app/[locale]/layout.tsx: drop fontsource imports, link /fonts/fonts.css
- web/marketing/package.json, web/pnpm-lock.yaml: remove @fontsource deps
- web/.gitignore: ignore the copies
- docs/PLAN.md: WEB-036 doing

## Decisions
- Sam's review fix: fonts.css is copied to marketing/public/fonts (not src/), so the token checker never scans its font-family descriptors and its exemption stays Studio-only.
- Open (needs decision, belongs to #320): Cairo 700 is not in the shared subset; the face and binary live in #320.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Flip WEB-036 to done after merge; retarget PR to main once #320 merges.
