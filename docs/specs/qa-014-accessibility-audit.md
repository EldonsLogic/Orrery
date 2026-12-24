# QA-014: Accessibility audit (WCAG 2.2 AA), web/app

Status: draft
Owner: eldon
Method: static review of `web/app/src` (ui library, shell, auth, chat, records, blueprint, factory, console). Base token contrast computed by hand (light: text on background 16.6, primary on surface 7.5, danger 5.9, warning 5.6, success 5.4; secondary text now 70% mix). The static review used no screen reader, browser or axe run; the axe run added later is described under Automated axe run.
Result: 20 findings (0 critical, 3 high, 10 medium, 7 low). 20 fixed. A-09, A-10, A-11 and A-13 are checked by unit tests only; the real-browser and screen-reader checks are pending (see Not verified).

| ID | WCAG | Where | Severity | Finding | Status / fix |
|---|---|---|---|---|---|
| A-01 | 1.4.3 | `components/chat/Chat.module.css:11-45` | High | Eleven CSS variables used here do not exist in the generated tokens (`--color-primary-label`, `--color-text-muted`, `--color-border`, `--color-border-control`, `--color-surface-raised`, `--color-disabled-*`, `--border-width`). The user bubble fell back to dark text on the primary blue (about 2.4:1), borders vanished, textarea border missing. The token lint does not catch undefined variables. | Fixed: mapped to existing tokens (`--color-background` on primary, `color-mix` of `--color-text`). Fixed: `web/scripts/check-css-vars.mjs` (in `pnpm lint`) fails on any `var(--x)` not defined in the tokens, a global stylesheet, a TSX inline style key or the same file; an explicit fallback is allowed. |
| A-02 | 3.3.1, 4.1.3 | `ui/Field.tsx:~46`, `ui/Checkbox.tsx:~35` | High | Field error text was linked by `aria-describedby` but never announced when it appeared. | Fixed: `role="alert"` on the error node. |
| A-03 | 2.1.2, 2.4.3, 4.1.2 | `components/records/ConfirmWrite.tsx:49` | High | `role="dialog" aria-modal` with no focus move, no Escape, no focus containment, focus not restored. | Fixed: focus moves into the dialog on open (its title since A-16), Escape cancels (not while busy), Tab wraps, focus restored on close. Background content is still not `inert` (see A-09). |
| A-04 | 1.4.3 | `ui/control.module.css` (placeholder) | Medium | Placeholder at 55% text colour is about 4.0:1 on the surface, below 4.5. | Fixed: 70%. |
| A-05 | 4.1.3 | `components/chat/Messages.tsx:15` | Medium | Live log re-announces on every streamed token (`aria-relevant="additions text"`). | Fixed: `aria-busy` while any message streams, so the final text is read once. Verify with VoiceOver/NVDA. |
| A-06 | 2.4.2 | `app/layout.tsx:11` | Medium | One static `<title>` for every route (login, chat, records, console). | Fixed: `components/RouteTitle.tsx` sets the title per route from `pwa.pageTitle.*` (en, ar) plus the product name. Static export keeps the default title in the HTML until hydration. |
| A-07 | 2.4.3, 3.2.2 | `components/chat/Composer.tsx:41,58` | Medium | Textarea and mode select are `disabled` while a run streams, so focus drops to `<body>` and is not returned when the run ends. `chat.test.tsx:53` pins `disabled`. | Fixed: textarea is `readOnly` + `aria-disabled`, mode select is `aria-disabled` and ignores changes, submit is blocked while running; test updated. |
| A-08 | 4.1.3 | `components/chat/Cards.tsx:13`, `ChatScreen.tsx:42` | Medium | Confirm and clarify cards appear after the user acts elsewhere with no announcement or focus move; a keyboard or screen-reader user may not find the pending confirmation. | Fixed: clarify and confirm cards sit in a persistent `aria-live="polite"` region in `ChatScreen`. Focus is not moved (left to a design decision). |
| A-09 | 2.4.11, 4.1.2 | `ConfirmWrite.tsx`, `shell/AppShell.tsx:92` | Low | Modal and open drawer do not make the rest of the page `inert`; drawer has no focus containment or outside-click close (Escape works). Fixed header could overlap focus only if sticky, which it is not. | Fixed: modal makes the rest of the page `inert` (`ui/inert.ts`) and restores it on close. The open phone drawer makes everything but itself and its menu button inert, Tab and Shift+Tab cycle through those, and a click outside or Escape closes it and returns focus to the menu button (`shell/drawer.test.tsx`). No dimming layer was added. |
| A-10 | 1.3.1, 2.4.7 | `blueprint/FlowDiagram.tsx:40` | Low | Focusable `role="group"` scroll container with the SVG `aria-hidden`; the text equivalent is the step list in `BlueprintView`. Acceptable, but name should say it is a visual diagram. | Fixed: the name is now "Visual diagram of the steps of {name}. The same steps are in the list that follows." and the Arabic equivalent (`blueprint.flows.diagram`; the Arabic needs a native read). Confirmed in code: the SVG is `aria-hidden` and the labelled ordered list of steps follows it in `BlueprintView`. |
| A-11 | 3.1.2 | chat bubbles, tables | Low | `dir="auto"`/`<bdi>` handle direction, but `lang` is not set on embedded text of the other language (screen readers mispronounce). Root `lang` and `dir` are correct and follow the locale (`Providers.tsx`, `layout.tsx`). | Fixed: `lang` set on chat bubbles by script (`textLang`, Arabic only or Latin only; mixed text inherits) and on tool names (`en`). Record tables and their phone cards now set `lang` the same way (`ui/LangText.tsx`): list and line cells of text or link kind, the export preview, and the import preview and file column headers. Tables outside records: department recent records, console tenant names (tenants, grants, audit), grant reasons and the design preview's customer column carry `lang` the same way; reports, blueprint price lines and settings show translated labels, and factory and pack-publishing tables show code identifiers, so they inherit. |
| A-12 | 1.4.3 | `Shell.module.css .navHeading` | Low | 12px headings at `opacity: .75`: about 8:1 on surface in light, fine; dark theme not computed. | Fixed: `web/scripts/check-contrast.test.mjs` computes 52 pairs (text, secondary text, links, on-primary/danger incl. hover, status tints, borders, focus rings, flow diagram) from the CSS modules in light and dark. Nav heading is 8.10:1 light and 8.51:1 dark. Only failure: control, secondary-button, textarea, date-toggle and flow-node borders at `--color-text` 45% on surface/background were 2.97:1 and 2.91:1 in light (need 3:1); fixed by using 50% in the CSS modules (3.45:1 light, 4.54:1 dark). No token pair fails; no known failures. Not tested: 25% borders on labelled buttons and the shell select, and 15% card or table dividers (decorative). |
| A-13 | 2.1.1 | `ui/Table.tsx` wrapper | Medium | The table wrapper scrolls (`overflow: auto`) but could not take focus, so a keyboard user could not scroll a wide table (found after the audit, PR #668). | Fixed in #668: the wrapper is `role="region"`, named by the caption (`aria-labelledby`, id from `useId`), with `tabIndex={0}` and a token focus ring; unit tests only. Open question for Eldon: every table now has one extra tab stop, even when it does not overflow; a tab stop only on overflow needs a resize observer. |

## Passed (static)
- Skip link to `#main`, one `<main>` per shell, `nav` labelled, `aria-current` on the active link, drawer `aria-expanded`/`aria-controls`.
- Focus ring on all controls (2px token ring, offset 2px); touch targets use `--touch-target` 44px (2.5.8 met) for buttons, inputs, nav links, date picker.
- Reduced motion: spinner animation disabled; other transitions are 150ms colour-only.
- Labels: every input has a visible `<label for>`; tables have captions and `scope`; alerts use `alert`/`status` by tone; spinner buttons set `aria-busy`.
- Colour is never the only signal (badges and alerts carry text).

## Not verified
Screen readers (VoiceOver, NVDA, TalkBack), real-browser keyboard pass, zoom/reflow at 320px and 400%, dark-theme contrast of every pair, marketing site (`web/marketing` not reviewed), `ui/DatePicker` grid semantics, Arabic text rendering. For A-09: drawer Tab order and tap-outside close on a real phone browser, iOS Safari included. For A-10 and A-11: how VoiceOver and NVDA read the diagram name and mixed-language tables. For A-13: how VoiceOver and NVDA announce the table region, and its tab stop in a real browser.

## Automated axe run
`web/app/src/ui/axe.test.tsx` runs axe-core 4.14.1 (WCAG 2.0 and 2.1 A and AA tags) over the three auth forms, the component preview and the four department homes, in English (LTR) and Arabic (RTL): 0 violations, with a control that proves it can fail. Not covered: colour contrast (jsdom has no paint; `web/scripts/check-contrast.mjs` covers the tokens), the `region` rule (off for every screen, the app shell ones included), and anything needing a real browser or screen reader.

The same file also mounts these screens in the browser DOM, in Arabic and English, after their data has loaded or the named state has been opened: 0 violations.

| Area | Screens |
|---|---|
| Shell | home (loaded), home without access, loading, signed out, session error, phone drawer open, workspace list open, user menu open, record list and record form inside the shell |
| Records | list skeleton, list with no matches, list denied, new record, document with lines, confirm dialog, export, import (upload, mapping, preview, confirm) |
| Chat | empty, answer with sources, confirmation card, approval waiting, clarifying question, error |
| Blueprint | owner view, approval confirm step, department view, no access |
| Reports | table report, dashboard, no visible reports, refused run |
| Console (inside the staff shell) | denied session; tenants (list, no matches, view audit pending and failed, entry refused, entered with grant banner, banner low and critical); grants (list, empty, without the request right, form errors, pending cap, request not sent, view audit pending and failed); audit (list, empty, view audit pending and failed) |

The console rows cover the screens in `components/console/`; the component request and pack publishing pages linked from the console navigation are built elsewhere and are covered by the screens added on 2026-12-24 (below).

Scope limits of the run. Tags used: `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`; left out: the axe best-practice rules and the WCAG 2.2 tags (`wcag22aa`). Axe "incomplete" (needs review) results fail the console cases and the screens added on 2026-12-24, and are dropped without a check elsewhere. The console navigation is tested without a current page. The auth, preview and department screens are tested as pre-live server output only; the screens in the table include the states listed there. All data is fixture data; live-data paths are not run. The component preview takes its locale from a seed on `Providers` (`initialLocale`), so the English run renders English text and the test asserts the date picker title in that language. axe-core 4.14.1 (MPL-2.0) stays a dev-only dependency, unmodified and never shipped.

### Screens added on 2026-12-24
`web/app/src/ui/axe.screens.tsx` adds these to the run, in Arabic and English. They also hold axe `heading-order` and `empty-heading`, at most one `h1`, no unexplained "incomplete" result, and keyboard focus where the table says.

| Area | Screens |
|---|---|
| CRM | pipeline, leads, lead (with and without activity), opportunity, not found, empty pipeline and leads, denied |
| Inbox | list, no match, empty, thread, blocked thread, not found, denied |
| Projects | board, timeline, calendar, empty, denied |
| Manufacturing | work orders, work order (with and without lines), BOMs, BOM, not found, empty lists, denied |
| Marketing | campaigns, campaign (with and without messages), segments, consent, not found, three empty states, denied |
| Email builder | library (and empty), builder, one block of each type selected, send step, send requested, not found, denied |
| Payroll | runs (and empty), run, approval step, send back step, payslip (both document languages), exports, Qatar WPS, Egypt forms, not found, denied |
| Settings | branding (loaded, colour refused, load failed, denied), document templates (loaded, buyer check failed, load failed, denied) |
| Onboarding | every step, focus after the last Next and after Back to the first step |
| Component requests (staff) | list, three request details, empty, failed, denied, view audit pending and failed, confirm prompt and cancel (focus) |
| Pack publishing (staff) | list, each draft, confirm step, confirm and cancel (focus), empty, failed |

| ID | WCAG | Where | Severity | Finding | Status / fix |
|---|---|---|---|---|---|
| A-14 | 2.5.3 | `payroll/PayrollViews.tsx` payslip link | Medium | Visible text "View"; accessible name "Open the payslip of {name}" did not contain it, so voice control could not target the link by what is on screen. | Fixed: `payroll.payslip.open` starts with the visible word in both languages. |
| A-15 | 1.3.1, 2.4.6 | `factory/RequestDetail.tsx` | Medium | A second `h1` on the component requests page for the open request (found by the added one-`h1` check). | Fixed: the record is `h2`, its sections `h3` and `h4`; `Factory.module.css` gives the record title the same style it had. |
| A-16 | 2.4.3 | `factory/ReviewActions.tsx`, `packpublish/PackDetail.tsx`, `records/ConfirmWrite.tsx`, `payroll/PayrollViews.tsx` | Medium | Asking for a decision turned the used button off and left focus behind the confirm prompt; Cancel removed the focused button, so focus fell to `<body>`. | Fixed: focus goes to the confirm prompt, a dialog named by its title, so a held Enter key cannot confirm; Tab reaches the confirm button, then Cancel. After Cancel or a refusal it returns to the button used; after an accepted decision, or if that button is off or gone, it goes to the heading. If the person has moved focus meanwhile, it stays where they put it. In the record confirm dialog (record writes and import) focus goes to its title, and in the payroll approval step to the question; Cancel on the payroll step leaves focus on the Send back button. |
| A-17 | 2.4.3 | `onboarding/OnboardingFlow.tsx` | Low | Next on the step before last and Back to the first step removed the focused control, so focus fell to `<body>`. | Fixed: focus moves to the step title. |
| A-18 | 2.5.3 | `chat/Messages.tsx` source link | Medium | Visible text "Sales order SO-00001"; accessible name "Open SO-00001" did not contain it. | Fixed: the link is named by its visible text. |
| A-19 | 2.5.3 | `shell/UserMenu.tsx` | Low | The button shows the initials; its accessible name did not contain them. | Fixed: the name contains the initials. |
| A-20 | 2.4.3 | `factory/FactoryScreen.tsx`, `packpublish/PackPublishScreen.tsx` | Low | On a phone, opening an item hid the list and Back removed itself, so focus fell to `<body>` both ways. | Fixed: focus goes to Back, and from Back to the row, or to the page title if the row has left the list. |

Not shown by this run:
- Open: after Cancel or Escape on the import confirm step, focus falls to `<body>` (the button that opened it is gone), as before the held-Enter change.
- axe cannot finish `label-content-name-mismatch` on a named link in jsdom (no canvas). The test compares the visible text with `aria-label` itself for every named link and button on the added screens.
- The same comparison is not applied to the earlier screens. All seven shell cases fail it, on the workspace switcher (`shell/WorkspaceSwitcher.tsx`), where the decorative letter is glued to the workspace name. The visible name is in the accessible name, so this is not treated as a fault; axe in a real browser still lists it. The plain text comparison also trips on the notification button, whose hidden text it cannot tell from visible text.
- Colour contrast in light and dark (token pairs only, `web/scripts/check-contrast.mjs`), layout, reflow, target size, drag and drop in the email builder (the up and down buttons are the keyboard way), and what a screen reader says.
