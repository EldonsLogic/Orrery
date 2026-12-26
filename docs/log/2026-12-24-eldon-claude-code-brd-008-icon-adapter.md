# Session log: brd-008-icon-adapter

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: BRD-008

## Summary
Server adapter for BRD-008: an uploaded logo (SVG, PNG, JPEG) becomes the tenant icon set after a clean verdict from a scan port; nothing calls it until SEC-006 and PLT-017 exist. Delegated to this subagent by the coordinator session (brief: allowed branch `brd-008-icon-adapter`, draft PR).

## Files touched
- `services/blueprint/tokens/icons.py`, `icon_worker.py`: new adapter and child process
- `services/blueprint/tokens/vendor/`: pinned copies of the two icon tools, with the drift test
- `services/blueprint/tests/tokens/test_tkn_icons.py`: tests
- `web/app/messages/{en,ar}.json`: refusal messages; two favicon preview lines brought up to date
- `services/blueprint/requirements-icons.txt`, the two workflows that install it, `scripts/licence_policy.json`, `docs/legal/licence-register.md`: Pillow 13.0.0 (MIT-CMU)
- `services/blueprint/README.md`, `docs/PLAN.md` (BRD-008 row)

## Decisions
- PNG and JPEG logos are drawn on a white tile (dark when the logo is near white); the primary colour is not used.
- Pillow is allowed by a one-package licence exception (MIT-CMU), not by widening the allow-list.
- SVG the generator would draw only partly is refused.
- BRD-008 stays `doing`: no product path calls the adapter.

## Open after CI
- `dependency-audit` is red: Pillow 13.0.0 has GHSA-rr9w-vmjp-9cg9 (published 2026-12-22; ImageMath integer divide on mode I, shown with TIFF input; no fixed release on PyPI, read 2026-12-24). The adapter opens PNG and JPEG only and calls no ImageMath. The audit is left as it is; the PR waits for a fixed release or a founder's decision.
- `web` lint failed on a quote in `favicon.test.ts`; fixed.

## Review round 1 (claude-opus-5-6 at 790fa302: 1 Blocker, 2 High, 7 Medium, 9 Low)
- All closed but the Blocker: SVG check moved into the child and judged from the XML tree; tile chosen by counting lost pixels; whole-answer check and empty environment for the child; limits per kind of file, SEC-018's number where the file passes with it; `cleaned_logo`; texts, docs, row, workflow path.
- Blocker stays: no released Pillow is free of GHSA-rr9w-vmjp-9cg9; 13.1.0 is planned for 2027-01-02. The PR stays a draft; the audit is unchanged.
- Measured (macOS, 4096 px PNG/JPEG: 0.6 s CPU, up to 274 MB resident; SVG: 2.2 to 5 s CPU).
- Tests: tokens suite and theme surfaces 393 passed, 1 skipped (Linux memory test); each guard taken out turns a test red.

## Tokens or cost
Unknown.

## Tests
- `test_tkn_icons.py`, `test_tkn_vendor.py`, `test_tkn_brand_tools.py`: 104 passed (Python 3.12, Pillow 13.0.0). The new tests were written before the code; no failing run was made first (test queue).
- Licence, inventory, engine-import, hygiene, docs and secret checks: pass. Web tests and the full suites: left to CI.

## Next step
BRD-008: Eldon to say whether the row closes now (SEC-006 owns the gate and the call, BAU-080) or stays open until the upload route calls `build_icon_set`.

## Re-check points (2026-12-25)
- Delegated: independent re-check of 38fd5140 (claude-opus-5-6): RULES 42 pass apart from the Pillow advisory; 1 Medium, 3 Low.
- SVG: a self-crossing path that leaves a hole under another shape is refused; a drawing with no area is refused as blank. Both tests red first.
- A test for the unknown warning from the child (red with the guard taken out). Share per company (at most 2 at once) named in the README, the docstring and the BRD-008 row, held by SEC-006.
- A pathological SVG of 3500 full-size paths now takes 18 s here and is refused by the 15 s processor limit on a machine this fast.
- Tokens and theme surfaces 399 passed, 1 skipped; docs tools and CI filter 35 passed; repo checks pass.
