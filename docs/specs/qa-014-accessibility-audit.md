# QA-014: Accessibility audit (WCAG 2.2 AA), web/app

Status: draft
Owner: eldon
Method: static review of `web/app/src` (ui library, shell, auth, chat, records, blueprint, factory, console). Base token contrast computed by hand (light: text on background 16.6, primary on surface 7.5, danger 5.9, warning 5.6, success 5.4; secondary text now 70% mix). The static review used no screen reader, browser or axe run; the axe run added later is described under Automated axe run.
Result of the static review: 20 findings (0 critical, 3 high, 10 medium, 7 low), all fixed. The real-browser pass added later is described below (A-21 to A-37); the screen-reader checks are pending (see Not verified).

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
- Focus ring on all controls (2px token ring, offset 2px); touch targets use `--touch-target` 44px (2.5.8 met) for buttons, inputs, nav links, date picker (under 23rem wide the calendar days are narrower, never under 24px).
- Reduced motion: spinner animation disabled; other transitions are 150ms colour-only.
- Labels: every input has a visible `<label for>`; tables have captions and `scope`; alerts use `alert`/`status` by tone; spinner buttons set `aria-busy`.
- Colour is never the only signal (badges and alerts carry text).

## Not verified
Only what a person must do:
1. Screen readers (VoiceOver, NVDA, TalkBack): the script below and [screen-reader-test-protocol](../runbooks/screen-reader-test-protocol.md) (QA-042).
2. A real phone (iOS Safari, Android Chrome) and Firefox and Safari on a desktop: tap outside the drawer, the on-screen keyboard, focus rings.
3. A native reader looks at the Arabic on screen (shaping, line height, clipping of glyphs) and reads the Arabic flow diagram name (A-10).

## Real-browser pass (2026-12-25)
`web/scripts/a11y-browser/run.mjs` drives an installed Chrome over the DevTools protocol (no new dependency) over the exported `web/app` and `web/marketing` and the rendered `web/public` pages. Run by hand on Google Chrome 159.0.8154.113 (macOS, headless); the Web check runs it on every pull request with one fixed Chrome for Testing (159.0.8154.112, version and checksum in `.github/workflows/web.yml`; a newer one is a change of its own with a full run). Before the pages, it proves on broken pages that these can turn red: colour contrast, positive tabindex, going back up the page, missing focus style, covered focus (a button, and a select and a field behind a box at the foot of a phone), mouse-only control, trap, skip link (that it is the first stop, and that it leads into the main area), Escape, a button that opens nothing, focus dropped on leaving a menu (also a menu that closes on the way and takes what followed it, and a menu at the end of the page whose script takes the Tab), sideways scrolling, cut-off text, a field without a label, and each condition of the confirm dialog on a page where only that one is broken (it opens with the focus outside, Tab leaves it, Escape does not close it, the focus is not given back, its button is off, faint text inside it; a sound dialog gives no finding); one page for each kind that must not count as checked (blank, no main area, not found, crashed, crashed and caught by the app, still loading, did not load, signed out, sent elsewhere, showing something else than its address asks for); and that a date field, a menu behind the last control (also one that gives the focus back to its button as it closes) and a page with nothing to focus in its main area stay quiet. The language check, a site or route without pages and a stale entry of `open.mjs` have unit tests (`web/scripts/a11y-verdict.test.mjs`, `web/scripts/a11y-demo-answers.test.mjs`).

| Check | How |
|---|---|
| Keyboard reach, order, traps | Real Tab keys through every page: every control reached, no trap, no positive tabindex, Tab never goes back up the page, nothing that only a mouse can use |
| Visible focus, not obscured | The control looks different with focus; part of it is on top (2.4.7, 2.4.11), at 1280 x 800 and 320 x 256, and on the app's pages at 360 x 640 too |
| The page itself | It has a main area with text, throws no error, is the address asked for, and does not show an error, "page not found" (the 404 pages excepted), signed-out or loading screen. The app's screens say which they are (`data-page-state`: `error` also stands for "approve your plan first" and "no access"); spinners count as loading, except on the component preview, which shows them as examples |
| Skip link | Where a header or navigation comes before the content: first Tab stop, and using it moves into `#main` |
| Dialogs, menus, drawer | Every button with `aria-expanded` opens with Enter, closes, and keeps or returns focus; the import confirm dialog keeps Tab inside, closes with Escape and gives focus back, and axe reads it while it is open |
| 320 px and 400 % zoom | Viewport 320 x 256 (1280 x 1024 at 400 %): no sideways page scrolling, nothing cut off, only tables scroll sideways |
| axe in the browser | WCAG 2.0 to 2.2 A and AA rules, colour contrast and target size included, light and dark |

Pages: one for each route of `web/app` (new routes are picked up from the page files). The pages that are "not found" or blank in a normal build (the demo pages and `/login/preview/`) are taken from a second build with `NEXT_PUBLIC_DEMO_ONLINE=1` and `NEXT_PUBLIC_LOGIN_PREVIEW=1` (`build-demo.mjs`). The demo pages ask the demo's server for what they show. The pass answers in its place (`demo-answers.mjs`) with files that the tests keep: the practice company, its records and figures (`records/company.fixture.json`, real output of the service, whose shape a test of the service compares), the tools, accountant, search and reminders answers (the same), and the web's own sample plan and review. `/demo/` is visited signed out; `/approval/` with a plan that waits for the owner and `/approval/try/` with an approved one; `/records/` as the overview, an order list, an order, a new customer and a new order with its lines; each of these four must show something only that view has, or it does not count. A question to the demo's server that `demo-answers.mjs` has no answer for is a finding of the page that asked. The pages the product has too (`/home/`, `/chat/`, `/blueprint/`, `/approval/`, `/reports/`, `/departments/sales/`) are visited in both forms. `/ask/` is checked before a question is asked. The tablet rail is walked at 853 x 533 on home, the customer list and the accounting department. Every marketing page with `--all` (the run in the Web check takes one article of each kind), the addresses of both sitemaps confirmed as exported; The app's `/` only redirects to `/preview/` and is not visited by itself. `web/public` pay, unsubscribe, accept (before and after sending), store, not found and a broken link. English and Arabic (RTL). The hosted Linux runner draws a 15 px scrollbar inside the 320 px, which found A-30 and A-31.

Earlier versions of this pass counted pages it had not seen: first 11 app pages that showed "page not found" or nothing, then 6 that showed a "did not load" screen (the product's `/reports/` among them, visited in the wrong build). After the demo began to ask for a session (#1067) every demo page showed only "could not ask for the session"; stale entries of `open.mjs` turned the run red, and that screen now says what it is. The count in the run's summary is now only of pages that showed their content.

Not checked:
- In the demo: what follows a press or an answer (a question asked, an order tried, an item approved, a sign-in refused), and the screens for a busy, silent or refusing server. The sample answers stand in for the server; the pass does not run it.
- The demo's chat is checked as an empty conversation, and no page shows next steps: those answers are empty.
- Whether the sample answers are what the service would say today. The session, the origins of the plan's values, the conversation and the next steps are written by hand in `demo-answers.mjs`. The web's sample plan and review are compared with nothing the service makes. For the practice company the test of the service compares names and types only: a changed value (a state, an id) stays unseen.
- Kinds of finding without a broken page of their own: a control that takes the focus off the screen, a disclosure that neither Escape nor its button closes, a popup that closes and leaves the focus elsewhere, and in the 320 px check everything but text cut off in its own box and a page that scrolls sideways.
- The demo's sample plan in `/blueprint/` and `/approval/` is not the plan of its practice company, so the figures of these pages need not agree in the pass.
- One record of each route: other record types, most new-record forms and Qatar payroll are not visited; an order form with lines is visited in the demo's form only.
- Pages are checked in the state they load in (fixture data); empty, error and denied states are covered by the jsdom axe run below, not by keyboard or reflow.
- What axe cannot decide (mostly contrast of text over pictures or gradients, seen on home, chat, Blueprint and the marketing home): the run prints the number; a person looks at those.
- The demo pages of pull requests that are not on main.
- The status 404 on the host (see Open).
- `/design-system` (a static viewer of the design files).

### Findings of the pass
The first full run listed 1,952 lines (the same fault counted on each page, language and theme).

| ID | WCAG | Where | Finding | Status |
|---|---|---|---|---|
| A-21 | 2.5.3 | `shell/WorkspaceSwitcher` | The workspace letter was part of the button's visible text | Fixed: drawn by CSS |
| A-22 | 2.4.1 | `console/ConsoleShell` | No skip link on the staff console | Fixed |
| A-23 | 2.4.11, 1.4.10 | `shell/Shell.module.css` | At 400 % zoom the sticky bar and the fixed dock covered focused controls | Fixed: room under the bar and above the dock when scrolling to a control; the bar is not sticky on screens under 30rem high |
| A-24 | 1.4.10 | switcher name, console navigation, CRM and marketing tabs, Blueprint contents, Home, chat composer, design preview table, DatePicker | Sideways scrolling or cut-off text at 320 px | Fixed: they wrap or stack; the preview table scrolls in its own region; calendar days shrink to no less than 24 px |
| A-25 | 1.4.3 | branding preview panels | The colour code and note used the page theme's muted colour on the other theme's panel (1.97:1) | Fixed |
| A-26 | 2.4.7 | `ui/Checkbox` | An invalid checkbox looked the same with focus | Fixed |
| A-27 | 2.5.3 | marketing `LocaleSwitch` | The accessible name did not contain the visible word | Fixed: the visible word, in its own language, is the name |
| A-28 | 2.4.3 | marketing `SiteHeader` | Escape in the phone menu dropped focus to the page | Fixed: focus goes to the menu button |
| A-29 | 1.4.3 | marketing home, approval step | "Approved" at 4.3:1 | Fixed |
| A-30 | 1.4.10 | marketing `body` | A 320 px minimum width scrolled sideways where a scrollbar takes part of the 320 px (seen on Linux) | Fixed |
| A-32 | 2.2.2 | marketing home, approval pipeline | The animation looped with no pause | Fixed: plays once; still with reduced motion |
| A-31 | 1.4.10 | inbox list | The message preview line was cut off at 320 px (seen on Linux) | Fixed: it wraps |
| A-33 | 2.4.7, 2.4.11 | `shell/Shell.module.css`, tablet rail | At 853 x 533 focused and pointed-at links of the side navigation were below the screen | Fixed: the rail scrolls under 60rem high; its hover tooltips are off there |
| A-34 | 3.1.1 | marketing 404 | The framework's own page: English only, no `lang`, no site around it | Fixed: `/en/404/` and `/ar/404/`; the English one is also `404.html` and links to the Arabic one; status 404 on the host is to be proven (below) |
| A-35 | 2.4.11 | demo "Files", `samples/Samples.module.css` | The sticky box that says why a row is marked covered focused row buttons, at 400 % zoom and in Arabic at 1280 x 800, and the whole "Show" select on a 360 x 640 phone | Fixed: scrolling to the select or a button stops above the box; on screens under 30rem high the box stands below the rows |
| A-36 | 2.4.3 | `settings/documents/DocumentTemplatesScreen` | "Use the logo from Branding instead" and "Load the newest version" go away when used, and the focus fell to the page (found by reading the code, not by the pass) | Fixed: focus goes to the logo switch and to the page title |
| A-37 | 1.4.10 | `email-builder/EmailBuilder.module.css`, the block rows | At 320 px the preview line of a block was cut off | Fixed: on phones the line stands under the block's kind and wraps |

Open:

| What | Why |
|---|---|
| Marketing: an unknown address under `/ar/` is answered with the English page (which links to the Arabic one) | The host serves `404.html` by itself. A `routes` rule would answer in Arabic, but the host applies it before `headers`, so pages would go out without the `Content-Security-Policy`. Not proven here: on a preview deploy, `curl -i /nothing` answers 404 with that header |

### Two answers
**The marketing 404 page:** one 404 page for each language, with its own `lang` (built; which of the two the host serves for an unknown address is in the open table).
> Eldon, 2026-12-26, about 23:09Z, asked "Do these nine points stand as they are?", answered "Yes to all 9" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8105903731)). Point 6 of that table: "The website has its own 'page not found' page in each language." What it means: "An unknown Arabic address may still show the English page."
> Partner, 2026-12-28 at 18:03:09Z, shown "Website: own 'page not found' page per language, and a home animation that plays once?", A: "Yes to both; Eldon agreed", answered "A for all" ([#1058](https://github.com/EldonsLogic/Orrery/pull/1058#issuecomment-8159528020)).

**The home pipeline animation:** it plays once and then stands still, and does not move with reduced motion (built).
> Eldon, 2026-12-26, about 23:09Z, asked "Do these nine points stand as they are?", answered "Yes to all 9" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8105903731)). Point 7 of that table: "The animation on the home page plays once and then stops." What it means: "Easier for people who are bothered by movement." The table does not name reduced motion: open for Eldon.
> Partner, 2026-12-28 at 18:03:09Z, shown "Website: own 'page not found' page per language, and a home animation that plays once?", A: "Yes to both; Eldon agreed", answered "A for all" ([#1058](https://github.com/EldonsLogic/Orrery/pull/1058#issuecomment-8159528020)).

## Screen-reader script (for a person; open)
Run with VoiceOver and Safari, or NVDA and Firefox, once in English and once in Arabic (set the language in the app, or open `/ar/` and `/en/`). Write what was heard next to each line; the full app tasks, devices and results template are in the [protocol](../runbooks/screen-reader-test-protocol.md). These are the steps for what this audit changed or could not judge.

| # | Page and steps | Hear (English) | Hear (Arabic) |
|---|---|---|---|
| 1 | `/login/`: submit empty, then a wrong password | The field or form error, announced by itself (A-02) | الخطأ يُقرأ دون البحث عنه |
| 2 | `/chat/`: send a prompt, wait | "Message"; the reply read once at the end (A-05) | "الرسالة"؛ الرد مرة واحدة |
| 3 | `/records/customer/`: Tab to the table, arrow through cells | The table's name, then region; Arabic names in the Arabic voice (A-11, A-13) | اسم الجدول ثم "منطقة"؛ الأسماء الإنجليزية بصوت إنجليزي |
| 4 | `/records/customer/import/`: choose a CSV, Next, Next, then Escape | A dialog named by its title; after Escape, the "Next" button | مربع حوار باسم عنوانه؛ بعد الإلغاء زر "التالي" |
| 5 | `/blueprint/`: move to the flow diagram | "Visual diagram of the steps of ... The same steps are in the list that follows." then the list (A-10) | "رسم توضيحي لخطوات ... الخطوات نفسها في القائمة التالية." |
| 6 | `/preview/`: open the calendar, arrows, Enter | "Choose a date" dialog; each day with weekday, month and year; today marked as current date | "اختر تاريخًا"؛ اليوم باليوم والشهر والسنة |
| 7 | Any app page: first Tab, Enter; open the workspace list and the account button | "Skip to main content"; "Workspace, Sample Trading Co"; "Account: ..." | "انتقل إلى المحتوى الرئيسي"؛ "مساحة العمل"؛ "الحساب: ..." |
| 8 | `/console/`: first Tab | "Skip to main content" | "انتقل إلى المحتوى الرئيسي" |
| 9 | Marketing home: first Tab; the language link; open and close the phone menu | "Skip to content"; "العربية" in the Arabic voice; "Open menu" again after closing | "تخطَّ إلى المحتوى"؛ "English" بصوت إنجليزي؛ "فتح القائمة" |
| 10 | Marketing contact form: submit empty, then filled | Each problem with its field, then the status after sending | كل خطأ مع حقله ثم رسالة الحالة |
| 11 | A pay, unsubscribe and accept link on a preview deploy | Heading, the one button, then the result read as a status | العنوان ثم الزر ثم النتيجة |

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
- axe cannot finish `label-content-name-mismatch` on a named link in jsdom (no canvas). The test compares the visible text with `aria-label` itself for every named link and button on the added screens.
- The same comparison is not applied to the earlier screens. All seven shell cases fail it, on the workspace switcher (`shell/WorkspaceSwitcher.tsx`), where the decorative letter is glued to the workspace name. The visible name is in the accessible name, so this run does not treat it as a fault. The real-browser pass did; fixed (A-21). The plain text comparison also trips on the notification button, whose hidden text it cannot tell from visible text.
- Colour contrast in light and dark (token pairs only, `web/scripts/check-contrast.mjs`), layout, reflow, target size, drag and drop in the email builder (the up and down buttons are the keyboard way), and what a screen reader says.
