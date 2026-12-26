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
- 20d85878c, 7887cb919 and after: the demo notice is one line with the facts behind an arrow; sample pages say what is true (nothing saved, no file uploaded, no decision sent); Import and Export open for the signed-in owner, all in the browser; an import now ends on its answer instead of a dialog that covers it; the approved plan leads on to the practice company; Reject is an outline button; the menu scrolls to the open page.
- Merged the practice company's review fixes (4a4bc8d10). The practice page's own reader (`port.ts` on `web-062-practice-pages`) was run on this service's real answers: ready, signed out, not approved, refused, busy, error, each read as meant.
- Walked with a scripted AI on localhost: the judge's whole path and every menu page, English and Arabic, 375, 768 and 1280, light and dark: no sideways scroll, no console error, no request to another host, no engine name, no WCAG A or AA finding by axe.
- Final checks: studio 799 passed and 1 failed, because the merged review fixes hold a "no" to price lists for a person and a test of `origins.py` did not count held answers; test corrected, its file 31 passed. Web unit tests 1966 passed, 1 red as named under Next step. Web script tests 273, repo script tests 1022, typecheck, lint, normal and online build, docs, hygiene, plan independence and secret scan pass.

## Files touched
- Service: `services/studio/online.py`, `online_practice.py`, `online_store.py`, `online_labels.json`, `Dockerfile`, `Dockerfile.dockerignore`, `README.md`, their tests; `.github/workflows/tests.yml`.
- Screens: `web/app/demo-pages.json`, `web/app/messages/`, `web/app/src/demo/`, `web/app/src/components/{shell,chat,approval,blueprint,records,factory,settings,departments,reports}`, `web/app/src/ui/Button.*`, their tests.
- `docs/decisions/ADR-0141-online-judge-demo.md` items 6, 7 and 8.

## Decisions
- ADR-0141 item 7 reworded and items 6 and 8 extended, still Proposed: the partner's yes and the security review are needed.
- Import: shown to the signed-in owner rather than its button removed, because the file is read in the browser and nothing is sent.

## Tokens or cost
Unknown.

## Next step
Merge `web-062-practice-pages`: until then `lib/demoPages.test.ts` ("has a built page for every ready entry") is red on this branch, because `/practice/` is in the list and its page is on that branch. Then the security review of the practice answer.
