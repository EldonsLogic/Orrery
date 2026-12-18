# Session log: web-053-lows

Date: 2026-12-18
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-053

## Summary
Slice 1 of the ready slices: the twelve Lows of the #584 review (Tier 2, scripts and CI). `a7760546d` and `1a632f2bf` fixed the Mediums only, so L1 to L10 were all still open.

- L1: inline handlers are found by reading each start tag's attributes as HTML does (any case, after a quote or `/`, script tags included).
- L2: the first duplicate attribute wins; a `src` that resolves to another host (`/\`, tab or newline tricks) fails.
- L3: a CSP rule with `has` or `missing` throws.
- L4: the externalizer drops `async`, `defer` (unquoted too) and `integrity`.
- L5: empty scripts are skipped; a script inside `<svg>` stays inline, is checked as inline whatever its `src`, and fails the build.
- L6, L7: the colour lint reads `${...}` and nested objects; in `.css` a value ends only at `;`, `{` or `}` (`{` kept: it is never part of a CSS value). Comments keep the line-based rule.
- L8: the read spy covers `io.open`, `Path.open` and `Path.read_bytes`, with a test per read path.
- L9, L10: comment in `copy-design-system.mjs`; origin and licence line in the vendor README.
- L11: not fixed in code. The "cache well" claim is in the merged #584 description only; it is withdrawn and UNVERIFIED (no `Cache-Control` rule for `/_next/static/inline/`; `vercel.json` is outside this slice).
- L12: tier stated: Tier 2, the #584 reviewer's reading.

Checks: script tests 261 pass (`node --test web/scripts/*.test.mjs`), token tests 277 pass, `pnpm lint` and `pnpm build` pass, app and marketing `csp` vitest pass. Full vitest suites left to CI.

## Files touched
- web/scripts/check-export-csp, externalize-inline-scripts, check-tokens-only (and tests), copy-design-system.mjs.
- services/blueprint/tests/tokens/test_tkn_vendor.py, services/blueprint/tokens/vendor/README.md.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-053 stays `doing`: Vercel `curl -sI` evidence (M3) and native Arabic review of the `chat.confirm` strings.
