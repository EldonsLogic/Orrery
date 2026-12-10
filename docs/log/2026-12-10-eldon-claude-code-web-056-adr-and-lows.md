# Session log: web-056-adr-and-lows

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: WEB-056

## Summary
Answered the partner's review of PR #630 (head `ee8d83dd`): merged main, added ADR-0119 (Proposed) for the per-purpose public link keys (RULES 42, Medium 1), and fixed Lows 2 to 5.

## Files touched
- docs/decisions/ADR-0119-per-purpose-public-link-keys.md: new, Proposed; per-purpose sets, 43-character base64url floor, key life, leak response; two points left open for the founders.
- docs/decisions/INDEX.md: ADR-0119 row.
- web/public/src/tokens.mjs: secrets must be base64url (Low 2); arrays refused for the key ring, each set and `secrets` (Low 3).
- web/public/src/tokens.test.mjs: tests for both (red before the change).
- docs/runbooks/public-link-keys.md: ADR link; fail-closed list updated; rollback never drops a kid that signed links, unsubscribe fix-forward only (Low 4); issuer order in the pay and accept leak response (Low 5).

## Decisions
- None taken. ADR-0119 is Proposed; the leaked-unsubscribe-key risk and the opt-out list-and-undo go-live requirement are listed under "Open before acceptance" for both founders. ADR number 0119 chosen above every ADR on main and in open PRs (0112, 0113 left as gaps in case an unpushed session holds them).

## Tokens or cost
Unknown.

## Next step
Founders decide the two open points in ADR-0119; partner re-review of the delta; Tier 3 line-by-line of the `tokens.mjs` change.
