# Session log: web-053-followups

Date: 2026-12-17
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-053

## Summary
Fixed the four Medium findings of the #584 review (Tier 2) that were never applied on main: M1 realpath guard in both CSP scripts (CLI tests run through a symlink); M2 `script-src` allow-list (`'self'`, `'none'`, sha256 only), `script-src-elem` and `script-src-attr` refused, marketing `script-src` pinned exactly; M3 app `vercel.json` uses the named lookahead form `/:path((?!design-system(?:/|$)).*)` plus a `/design-system` rule, and `sourceMatches` accepts `:name(`; M4 `check-export-csp.mjs` fails the build when an origin in `NEXT_PUBLIC_ASSET_ORIGIN` is missing from `img-src`. The twelve Lows are not in this PR.
`node --test web/scripts/*.test.mjs` pass; app vitest csp.test.ts 5 pass; marketing vitest not run locally (no node_modules in the worktree), CI runs it.

## Files touched
- web/scripts/check-export-csp.mjs, externalize-inline-scripts.mjs and the csp test: M1, M2, M4, `sourceMatches`.
- web/app/vercel.json, web/app/src/app/csp.test.ts, web/marketing/src/site/csp.test.ts: M3 and the exact marketing pin.

## Open
- M3 evidence: `curl -sI` of `/login/`, `/404.html`, `/design-system/` and `/design-system` on a Vercel deployment, recorded before WEB-053 goes `done` (founder action, no preview project, ADR-0018).
- M4 risk: the asset origin must be in `img-src` once `NEXT_PUBLIC_ASSET_ORIGIN` is set; the build now fails if not.
- Native Arabic review of the three `chat.confirm` strings (RULES 32) and the twelve Lows from the #584 review remain.

## Decisions
- None new.

## Tokens or cost
Unknown.

## Next step
WEB-053: Vercel `curl -sI` evidence, the twelve Lows of the #584 review (new PR, no new row), native Arabic review.
