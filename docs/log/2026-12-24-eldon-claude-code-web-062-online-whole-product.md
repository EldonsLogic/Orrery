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

## Files touched
- See the commits of this branch; the parts are listed at the end of the session.

## Decisions
- None yet.

## Tokens or cost
Unknown.

## Next step
Package W: the page list, the practice answer, ADR-0141 item 7.
