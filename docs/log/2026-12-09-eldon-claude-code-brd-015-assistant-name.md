# Session log: brd-015-assistant-name

Date: 2026-12-09
Author: eldon
Tool and model: claude-code, Sonnet
Plan IDs: BRD-015

## Summary
Built the last part of BRD-015: the assistant name in `web/marketing` is one catalogue entry with a grep guard. Visible output is unchanged. Row set to done.

## Files touched
- web/marketing/content/names.json: the one entry.
- web/marketing/src/site/names.ts: fills `{assistant}`; used by i18n.ts, home.ts, content.ts, resources.ts, tools/copy.ts.
- web/marketing/messages/ and content/: 343 literals in 51 files replaced with `{assistant}`; nothing else changed in them.
- web/marketing/src/__tests__/assistant-name.test.ts: guard (written first, failing), loader coverage, match with docs/brand/brand.json.
- Comments in two CSS files and three components, and one test fixture, reworded so the guard needs no exceptions.
- web/marketing/README.md: how to write the name.
- docs/PLAN.md: BRD-015 done.

## Checks
- web: vitest 856 passed, `node --test scripts/*.test.mjs` 233 passed, typecheck and lint clean, marketing build passed.
- Putting the name back into the 59 JSON files gives the original bytes.
- All 190 exported pages match the build before the change (scripts, link tags and comments stripped); no token in html, txt, xml or json output. Client JS holds the token and fills it at runtime.
- Hydrated pages checked in a browser, English and Arabic: name shown, no token, no console errors.
- Guard seen failing on a literal injected into a CSS comment and into `ar.json` between escaped isolates, then reverted.
- Follow-up commit: the guard also scans `public/` and `.mts` files; `homeCopy` fills names once instead of on every call.

## Row evidence
brand.json holds both names; ADR-0082 records them (still Proposed); the LEG-008 row names Seshna, Seshat and Sesh; catalogue entry and guard are in this change.

## Found, not fixed
Some Arabic pages show literal `<bdi>` tags in the H1 (`ar/sesh`, `ar/trust`, `ar/facts`, six `ar/compare/*`). Same in the build before this change.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Review the PR. Fix the Arabic H1 tags under a web row.
