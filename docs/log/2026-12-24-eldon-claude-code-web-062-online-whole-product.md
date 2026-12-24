# Session log: web-062-online-whole-product

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The online judge demo serves the whole product menu and makes a practice company from the judge's own approved plan (package W of the whole-product plan), and its texts are made true.

## Live record
- Merged main 25724dc51 (#910 included), the whole-product shell ed81b677 and the practice company 7c4d01b9. One conflict, the ADR index: all rows kept.
- Read the shell's diff completely while merging. Fixed: the staff console's sign-in check was a second copy of the demo area's (now one `DemoGate`); the menu test in `demo.test.tsx`; a local name that hid `console`.
- f7616973f: `web/app/demo-pages.json` decides what the service serves; `GET /v1/demo/practice` (own approved plan only, built once per space and plan, one at a time with three waiting, sealed, deleted with the space). 29 weakened versions of the rules, every one caught by a test. ADR-0141 items 6 and 7 reworded, still Proposed.
- 7d66321b1: the demo's image missed two things the judge's path reads: the test phone's helper (`services/control-plane/tests/identity/mfa_helpers.py`, cut by `**/tests`) and `docs/brand/tokens`. The first would have failed every first chat message in the real container. A test now runs the whole path on the image's files alone.
- The practice page itself comes from `web-062-practice-pages`; the list opens it, the merge is a later step.

## Files touched
- See the commits of this branch; the parts are listed at the end of the session.

## Decisions
- None yet.

## Tokens or cost
Unknown.

## Next step
Package W: the page list, the practice answer, ADR-0141 item 7.
