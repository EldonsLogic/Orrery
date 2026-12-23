# Session log: web-029-button-focus

Date: 2026-12-23
Author: eldon
Tool and model: claude-code, Claude Sonnet 5.6
Plan IDs: WEB-029

## Summary
Closed three small findings from earlier reviews: the faded button's focus ring, and two weak spots in the CRM tests.

## Files touched
- web/app/src/ui/Button.module.css: a faded button that holds focus drops element opacity and draws the same 0.5 fade as a veil inside its border, so the ring is at full strength.
- web/app/src/ui/ui.test.tsx: CSS rule test for it.
- web/app/src/components/crm/crm.test.tsx: customer name escaped in the regular expression; `containerRules` joins every matching block.

## Focus ring contrast (from token values, ring against what is behind it)
| Theme | Backdrop | Before | After |
|---|---|---|---|
| light | background #F3F4F6 | 2.39 | 6.84 |
| light | surface #FFFFFF | 2.47 | 7.53 |
| dark | background #0E1117 | 2.75 | 7.64 |
| dark | surface #171B23 | 2.74 | 6.97 |

## Checks
- Both new tests failed before the change and passed after.
- lint, typecheck, vitest (1635 passed), node --test scripts/*.test.mjs (273 passed), check_docs (0 errors, 1 old warning), check_repo_hygiene: pass.
- `pnpm test` as written fails locally on Node 22.23.5 at `node --test scripts/` (module not found), so its two halves were run directly.
- Headless Chromium, secondary button, static page with the token and module CSS, light and dark: inside the ring the button looks the same before and after. Screenshots are kept outside the repo.

## Limits and open points
- The veil is the page background, so a faded button on a card takes a slightly different tint while it holds focus.
- `Button loading` sets native `disabled`, which drops focus in the browser; the live case is `aria-disabled` (the Reports refresh button). Not changed.
- `control.module.css` `.control[aria-disabled='true']` fades its ring the same way; inputs cannot carry a pseudo-element, so it is not the same one-line fix. No screen uses it today (searched web/app/src). Not changed.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-029: open the PR for branch web-029-button-focus-and-crm-tests when there is room under the PR cap.

## Review fixes (same day)
Review by Claude Opus 5.6; fixes by Claude Sonnet 5.6. Tests written first and seen failing.
- Flipped icons: the focused faded button isolates and the veil sits at `z-index: 1`, so the right-to-left arrow fades with the label.
- Card tint: the veil takes `--button-backdrop`, which `Card.module.css` sets to the surface colour; dialogs built on Card inherit it. This replaces the first point under Limits. The date picker popup uses its own buttons.
- `[aria-busy='true']:disabled` kept: Chromium drops focus there; Firefox and Safari were not tested, and support for dropping it is unconfirmed.
- Chat mode radios: while a reply runs, the mode names fade instead of the whole group, so the focused option's ring stays at full strength. The track and the chosen pill keep full strength.

| Radio ring | Before | After |
|---|---|---|
| light, on surface / on track | 3.07 / 2.86 | 7.53 / 6.66 |
| dark, on surface / on track | 3.35 / 3.08 | 6.97 / 6.02 |

- After merging main: lint, typecheck, vitest (1644 passed), node --test scripts/*.test.mjs (273 passed), check_docs (0 errors, 1 old warning), check_repo_hygiene: pass.
- Headless Chromium, busy focused buttons with an arrow, right to left, page and card, light and dark: looked at. Screenshots are kept outside the repo.
