# Session log: web-030-web-followups

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-030

## Summary
WEB-030 web and brand follow-ups from the GOV-075 answers, checks written first: token resolver (contract spellings only, `resolved` discarded and recomputed, Cf refused), Studio sandbox-only auto-approval, structured approval card target, CSP hash for the boot script, named-colour token check, web dependency licences. Stacked on PR 371.

## Files touched
- services/blueprint/tokens/{resolver,codes}.py and tests: Q-63, Q-69, Q-73. `primary`/`accent` are now unknown fields; a supplied `resolved` is ignored with notice TKN-NOTICE-RESOLVED-DISCARDED and recomputed; Cf characters refused in display names except U+200C (needed in Persian and Urdu).
- services/studio/session.py, tests/test_studio_sandbox_only.py: Q-79, apply and rollback refuse a non-sandbox target (403 STUDIO-APPROVAL-SANDBOX-ONLY).
- web/app/src/chat, components/chat/Cards.tsx, messages en/ar: Q-322, confirm card shows action and target from structured fields. New Arabic strings UNREVIEWED (ADR-0033).
- web/marketing/src/site/themeBoot.ts, csp.test.ts, vercel.json, layout.tsx: Q-97, SHA-256 of the boot script in a Report-Only CSP; a test fails if the script changes without the header.
- web/scripts/check-tokens-only.{mjs,test.mjs}: Q-120, named colours refused in colour properties.
- docs/legal/licence-register.md: Q-121, new section 1b-iii for web dependencies.
- docs/PLAN.md: WEB-030 doing.
- Q-381 (PNG icons): already done on main (manifest lists 192, 512 and maskable PNGs; pwa.test.ts covers it). No change.

## Decisions
- CSP ships as Report-Only: Next's own inline hydration scripts are not hashed, so enforcing would break pages (UNVERIFIED on a deployed preview). Enforcing needs per-page hashes or a nonce; open follow-up.
- The app (`web/app`) has no inline boot script, so only marketing got the hash.
- `themeAlgo` pinning kept (contract has no `themeAlgo`; Q-63 says add by contract minor).
- The theming doc (docs/brand/12-tenant-theming.md) still sketches `primary`/`accent`; Q-63 asks to correct it. Not touched here (brand lane docs, separate edit).

## Tokens or cost
Not measured.

## Next step
This work now rides in PR 371 (PR 466 was merged into it). Flip WEB-030 to done after PR 371 merges. Follow-ups are plan row WEB-053.

## Review fixes (Eldon line-by-line, 2026-12-06)
- Studio: the sandbox guard now asks the adapter for `siteClass` (apply after provisioning, rollback before any plan call) and refuses anything but `sandbox`; tests cover production, null and a missing key.
- Token resolver: U+200C is refused in display names (Q-69, Q-94); `to_store` returns `themeAlgo` only; the two unused codes `TKN-FIELD-CONFLICT` and `TKN-RESOLVED-INVALID` are removed.
- Token checker: named colours inside `var()` fallbacks, `color-mix()` and gradients are refused; only `url(...)` is skipped.
- CSP: an enforcing `Content-Security-Policy` header for `frame-ancestors`, `object-src`, `base-uri` and `form-action`; `script-src` stays Report-Only (UNVERIFIED on a deployed preview).
- Confirm card: `target` is trimmed and refuses control characters and bidi overrides or isolates (LRM and RLM stay allowed); long targets wrap.
- Docs: Q-61 and Q-76 restored to main's text, Q-526 keeps `WEB-027` in Related, Q-141 keeps its original wording after "Was:"; Q-65 and the other follow-ups moved to plan row WEB-053; the Lucide pin in the licence register is 1.84.0.
