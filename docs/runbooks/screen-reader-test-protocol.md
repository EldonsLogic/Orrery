# Screen-reader and keyboard test protocol (WCAG 2.2 AA, Arabic RTL)

Status: draft
Owner: eldon
Gate: G3 (plan row QA-042; closes the "Not verified" item of [QA-014](../specs/qa-014-accessibility-audit.md))

## Purpose
QA-014 was a static code review. It could not say what a screen reader actually announces or whether a real browser keyboard pass works. This protocol is what a person runs, once per release candidate of `web/app`, to check that. It is a protocol only: nothing here is automated, and no result is recorded until a person runs it and fills in the results template (section 9).

## Scope and rules
- Screens: sign-in, chat, approval, records, Blueprint view, console (section 5).
- Languages: English (`en`, LTR) and Arabic (`ar`, RTL), every task in both.
- Standard: WCAG 2.2 AA, [W3C WCAG 2.2](https://www.w3.org/TR/WCAG22/) (UNVERIFIED: not re-fetched for this document; access date 2026-12-06 is the date of writing). Success criteria are cited by number only.
- Use a dev or staging host with synthetic data only (AGENTS.md). Never real customer data, never real credentials in the results.
- Strings below are quoted from `web/app/messages/en.json` and `ar.json` at the commit of this PR. A string change is not a failure if the meaning is the same; record the new wording. A string that is missing in one language is a fail.
- "Announcement" means what the screen reader speaks or shows in its speech viewer. Exact word order and voice differ by product and version; the check is that the listed name, role, state and text are all present and none is wrong or missing.
- Findings go to a new plan row or the QA-014 table. Do not fix code in the session that runs this protocol.

## 1. Test matrix
| ID | Screen reader | Browser | OS | Languages |
|---|---|---|---|---|
| M1 | VoiceOver | Safari | macOS (current) | en, ar |
| M2 | NVDA | Firefox | Windows 10 or 11 | en, ar |
| M3 | TalkBack | Chrome | Android (current) | en, ar |

Minimum for a release: M1, M2 and M3 each in both languages. Record the exact versions in the results template. Install sources and current versions are UNVERIFIED here; check each vendor's own page when setting up (Apple VoiceOver user guide, NV Access NVDA download page, Google Android Accessibility Help for TalkBack).

Arabic voice: install an Arabic voice for each screen reader before the run (macOS Spoken Content, a Windows Arabic speech pack or NVDA synthesiser voice, Android Text-to-speech language data). If no Arabic voice is available, mark every Arabic row `blocked`, not `pass`.

## 2. Setup (every run)
1. Fresh browser profile, extensions off, zoom 100%, no forced colours.
2. Set the app language with the in-app language control, not only the OS language. Confirm `<html lang>` and `dir`: `en`/`ltr` or `ar`/`rtl` (check with the browser inspector once per run).
3. Turn on the screen reader's speech viewer or log so announcements can be copied into the results.
4. Sign in with a synthetic test user for the role named in each task (owner, accountant, staff console user). Test credentials come from the dev seed, never from this file.
5. Reload between tasks that change state, so each task starts clean.

## 3. Key commands
UNVERIFIED: written from memory of each product's documented defaults, not re-checked this session. If a command differs in your version, use the product's help and note it in the results.

| Action | VoiceOver (macOS) | NVDA (Windows) | TalkBack (Android) |
|---|---|---|---|
| Start and stop | Cmd+F5 | Ctrl+Alt+N (start), NVDA+Q (quit) | Volume keys held, or Settings > Accessibility |
| Next and previous item | VO+Right and VO+Left (VO = Ctrl+Option) | Down and Up arrow in browse mode | Swipe right and left |
| Next heading | VO+Cmd+H | H | Reading controls set to headings, then swipe up or down |
| Next landmark | Rotor (VO+U), Landmarks | D | Reading controls set to landmarks |
| Next form field | Rotor, Form Controls | F or Tab | Reading controls set to controls |
| Activate | VO+Space | Enter or Space | Double tap |
| Read all | VO+A | NVDA+Down | Reading controls, Read from top |
| Stop speech | Ctrl | Ctrl | Touch the screen with two fingers |

Keyboard-only pass (no screen reader) uses Tab, Shift+Tab, Enter, Space, Escape and arrow keys in each desktop browser: Safari, Firefox and Chrome.

## 4. Pass and fail marks
| Mark | Meaning |
|---|---|
| pass | Task completed and every expected announcement was heard. |
| pass-note | Completed; wording differs slightly but name, role, state and meaning are right. Write the wording. |
| fail | Task blocked, or an expected announcement is missing, wrong, in the wrong language, or announced twice or more for one event. Record the WCAG criterion. |
| blocked | Could not run (no Arabic voice, screen unreachable, test data missing). Not a pass. |
| n/a | The screen does not exist in this build. Give the reason. |

Severity of a fail: High (task cannot be completed or a decision is made on wrong information), Medium (completed with real confusion or a workaround), Low (cosmetic or verbose). A release is blocked by any High fail on any cell of the matrix.

## 5. Tasks per screen
Each task lists the steps, and the expected announcement in English and Arabic. Task IDs are stable: `<screen>-<n>`. Run every task on M1, M2 and M3 in both languages (a task that is desktop-only says so).

### 5.1 Sign-in (`/login`, `/reset-password`)
**SI-1 Sign in with an error** (WCAG 1.3.1, 3.3.1, 3.3.3, 4.1.3)
1. Open `/login`. Read the page by heading, then by form field.
2. Submit with a wrong password.
3. Listen for the error, then move to the first field.

| Expected | English | Arabic |
|---|---|---|
| Page title and heading | "Sign in", heading | "تسجيل الدخول"، عنوان |
| Fields, each with its label and type | "Email", edit; "Password", secure edit | "البريد الإلكتروني"؛ "كلمة المرور" |
| Error announced without moving focus, as an alert | "Could not sign in" then the text starting "The email or password is not correct" | "تعذّر تسجيل الدخول" ثم النص الذي يبدأ "البريد الإلكتروني أو كلمة المرور غير صحيحة" |
| Submit while busy | "Signing in" (busy) | "جارٍ تسجيل الدخول" |

Also check: the password value is never spoken; the `Forgot your password?` / `هل نسيت كلمة المرور؟` link is reachable by Tab and named.

**SI-2 Reset request** (3.3.1, 4.1.3)
1. Follow the forgot-password link. Submit an email.
2. Listen for the result.

| Expected | English | Arabic |
|---|---|---|
| Heading | "Reset your password" | "إعادة تعيين كلمة المرور" |
| Result, announced as status | "Check your email" | "تحقّق من بريدك" (`auth.reset.sentTitle`; record the wording heard) |

### 5.2 Chat (`/` after sign-in)
**CH-1 Send a message and hear the reply once** (WCAG 4.1.3; re-checks QA-014 A-05 and A-07)
1. Tab to the message box. Note the announced name.
2. Type a prompt (or pick a suggested prompt) and send with Enter.
3. Do not touch anything while the reply streams. Count how many times the reply is read.
4. When the reply ends, check where focus is.

| Expected | English | Arabic |
|---|---|---|
| Message box name and hint | "Message", multi-line edit; hint "Enter sends, Shift+Enter starts a new line." (`chat.composer.hint`) | "الرسالة"؛ التلميح "Enter للإرسال وShift+Enter لسطر جديد" |
| Log region | "Conversation", log | "المحادثة"، سجل |
| Sender before each message | "You" then text; "Assistant" then text | "أنت" ثم النص؛ "المساعد" ثم النص |
| While streaming | "The assistant is working"; reply not read token by token | "المساعد يعمل"؛ الرد لا يُقرأ كلمة كلمة |
| End of reply | Final text read once; focus still in the message box | النص النهائي يُقرأ مرة واحدة؛ يبقى التركيز في مربع الرسالة |

Fail if the reply is read more than once, or focus is lost to the page body.

**CH-2 Mode select and stop** (4.1.2)
1. Open the mode control. Move through Discover, Ask, Act, Change.
2. Start a reply and use the Stop button.

| Expected | English | Arabic |
|---|---|---|
| Control | "Mode", then the selected option, for example "Ask" | "الوضع"، ثم الخيار، مثل "سؤال" |
| Stop | "Stop" button; then "Stopping" | زر "إيقاف"؛ ثم "جارٍ الإيقاف" |

**CH-3 Confirm card** (2.1.1, 2.4.3, 4.1.3; re-checks A-08)
1. In Act mode, ask for a change that needs confirmation.
2. Listen when the confirm card appears. Find it by keyboard or swipe.
3. Cancel once, repeat, then Confirm.

| Expected | English | Arabic |
|---|---|---|
| Card appears and is announced politely, without stealing focus | "Confirm before it is written" then "The assistant wants to run <tool> (risk <level>). Check what will change." | "أكّد قبل الكتابة" ثم "يريد المساعد تشغيل <tool> (الخطورة <level>). راجع ما سيتغيّر." |
| Each change line | "<field>: <before> to <after>" | "<field>: من <before> إلى <after>" |
| Buttons | "Confirm", "Cancel" | "تأكيد"، "إلغاء" |

Fail if there is no way to reach the card by keyboard or swipe, or Confirm is reachable but unnamed.

### 5.3 Approval (owner plan approval)
**AP-1 Review and approve a plan** (1.3.1, 2.4.3, 4.1.2, 4.1.3)
1. As the owner, open the approval screen for a draft plan.
2. Move by headings through the sections, then reach the three decision buttons.
3. Press Approve. If a step-up or confirmation dialog opens, check focus, Escape and focus return.
4. Open a plan that has a blocker (for example a changed plan) and check the blocker text.

| Expected | English | Arabic |
|---|---|---|
| Page heading | "Approve your plan" | "اعتمد خطتك" |
| Notices read before the buttons | "Approving is not an order. It does not commit you to pay anything." | "الاعتماد ليس طلب شراء. ولا يلزمك بدفع أي مبلغ." |
| Decision buttons, in this order | "Approve", "Ask for changes", "Reject" | "اعتماد"، "طلب تعديلات"، "رفض" |
| Blocker (disabled or refused approval) is announced with its reason, not only a dimmed button | "The plan changed. It must be saved as a new version first." (example) | "تغيرت الخطة. يجب حفظها كنسخة جديدة أولًا." (`ownerApproval.blocker.stale`; record the wording heard) |
| Dialog | Dialog name read; focus moves in; Escape closes; focus returns to the opening button | نفس السلوك بالعربية |

Fail if a blocked decision cannot be explained by the screen reader (button disabled with no reason announced).

### 5.4 Records (list, record form, import and export)
**RC-1 Filter and sort a list** (1.3.1, 4.1.2, 4.1.3)
1. Open a list (for example sales orders). Read the table caption, then the header row.
2. Search, set a status filter, change the sort, go to the next page.

| Expected | English | Arabic |
|---|---|---|
| Table | Caption = entity name; column headers announced with each cell; "No.", "Status" | العنوان = اسم الكيان؛ رؤوس الأعمدة تُقرأ مع الخلية؛ "الرقم"، "الحالة" |
| Search and filters named | "Search", "Filter by Status" (template `records.list.filterBy`) | "بحث"، "تصفية حسب الحالة" |
| Result count update announced | "<n> records" or "No records match." | العدد بالصيغة العربية الصحيحة (مثل "سجلان")، أو "لا توجد سجلات مطابقة." |
| Paging | "Page 2 of 5", Previous and Next buttons | "الصفحة 2 من 5"، "السابق"، "التالي" |

**RC-2 Create a record and fix an error** (3.3.1, 3.3.2, 4.1.3; re-checks A-02; QA-014 A-03 for the write-confirm dialog)
1. Press the New button. Leave a required field empty and save.
2. Listen for the error, fix the field, save again.

| Expected | English | Arabic |
|---|---|---|
| Required fields marked in the name | "<label>, required" | "<label>، مطلوب" |
| Error is announced as an alert and linked to the field | "<label>: " then the error text, field marked invalid | رسالة الخطأ بالعربية مع الحقل غير صالح |
| Result of save | text of `records.form.result.*`: "This action cannot be run from here." when refused (`refused`); "Not connected yet: nothing was saved. Changes start working when the platform gateway is connected." before the gateway exists (`waiting_for_gateway`) | "لا يمكن تنفيذ هذا الإجراء من هنا." (`refused`)؛ "لم يتم الربط بعد: لم يُحفظ شيء. ستعمل التغييرات عند ربط بوابة المنصة." (`waiting_for_gateway`) |

**RC-3 Import wizard and export dialog** (2.1.2, 2.4.3; desktop only for the focus checks)
1. Open Import, step through column mapping with the keyboard. Open Export.
2. Check the dialogs trap and release focus correctly.

| Expected | English | Arabic |
|---|---|---|
| Mapping rows: select named by the file column; skip option | "Skip this column" (`records.import.map.skip`) | "تجاهل هذا العمود" (`records.import.map.skip`) |
| Dialog | Name read, focus inside, Escape closes, focus returns | نفس السلوك |

### 5.5 Blueprint view
**BP-1 Read the Blueprint by structure** (1.3.1, 2.4.1, 2.4.6; QA-014 A-10)
1. Open the Blueprint page. List headings (one level per section) and landmarks.
2. Use the "On this page" links to jump to a section. Listen to the section text.
3. Find the flow diagram and decide whether you can get the same facts without seeing it.

| Expected | English | Arabic |
|---|---|---|
| Heading | "Business blueprint", level 1; "Version <n>" | "مخطط الأعمال"؛ "الإصدار <n>" |
| Table of contents | "On this page", navigation; links named by section: Company profile, Places, Roles, ... | "في هذه الصفحة"؛ روابط بأسماء الأقسام بالعربية |
| Read-only statement | "You can read everything here but not change it on this page." | "يمكنك قراءة كل شيء هنا دون تعديله من هذه الصفحة." |
| Unverified badge | "UNVERIFIED" (text, not colour only) | "غير موثّق" |
| Flow diagram | Named as a visual diagram; the step list gives the same facts | مسمّى كرسم مرئي؛ قائمة الخطوات تعطي الحقائق نفسها |
| Mixed-language names | Arabic names spoken with the Arabic voice inside an English page (and the reverse) | الأسماء الإنجليزية داخل الصفحة العربية تُنطق بصوت إنجليزي |

Fail if the diagram is the only place a fact appears, or if the keyboard focus lands on the diagram with no useful name.

### 5.6 Console (staff)
**CO-1 Console access and navigation** (2.4.1, 2.4.7, 4.1.2)
1. Sign in as a staff test user with the staff realm. Check the skip link, the navigation list and the current-page announcement.
2. Open Tenants, Support access, Audit trail in turn.
3. Sign in as a customer user and open the console address.

| Expected | English | Arabic |
|---|---|---|
| Heading | "Team console" | "وحدة تحكم الفريق" |
| Navigation | "Console", navigation; items "Tenants", "Support access", "Audit trail", "Component requests"; current item announced as the current page (wording is the screen reader's own for `aria-current`; not an app string) | "وحدة التحكم"؛ "المستأجرون"، "وصول الدعم"، "سجل التدقيق"، "طلبات المكوّنات"؛ العنصر الحالي يُعلن كصفحة حالية (صياغة قارئ الشاشة نفسه) |
| Customer user is refused with a readable reason | "Console access denied" then "This session is not a staff session. Customer sign-ins cannot open the console." | "تم رفض الوصول إلى وحدة التحكم" ثم "هذه الجلسة ليست جلسة موظف. لا يمكن لتسجيل دخول العملاء فتح وحدة التحكم." |

**CO-2 Tenant list and audit trail** (1.3.1, 4.1.3)
1. In Tenants, search by name, set the Status filter, read the table.
2. Open the Audit trail. Page through entries.

| Expected | English | Arabic |
|---|---|---|
| Table caption and headers | "Tenants" caption; Status, Region, Health headers | "المستأجرون"؛ الحالة، المنطقة، الصحة |
| Filter default | "Any" | "الكل" |
| Empty result | "No tenants match" text | "لا يوجد مستأجرون مطابقون." (`console.tenants.empty`) |
| Customer data | No tenant business data is spoken (metadata only); see the intro text | لا تُقرأ بيانات أعمال العميل |

## 6. Keyboard-only checks (no screen reader, every screen)
Run in Safari, Firefox and Chrome on desktop, in both languages (WCAG 2.1.1, 2.1.2, 2.4.3, 2.4.7, 2.4.11, 2.5.8).
| ID | Check | Pass when |
|---|---|---|
| K-1 | Tab through the whole screen from the address bar | Order matches the visual reading order in each language (right to left in Arabic); nothing skipped, nothing trapped |
| K-2 | First Tab on any page | "Skip to main content" link appears and moves focus to `main` |
| K-3 | Focus indicator | Visible on every control, not hidden under a sticky element |
| K-4 | Dialogs and the navigation drawer | Focus enters, Tab stays inside, Escape closes, focus returns to the opener |
| K-5 | Arrow keys in the Arabic layout | Left and Right arrows in tabs, date pickers and menus move in the visual direction (Right moves to the next item in RTL) |
| K-6 | Target size | Controls can be hit without a precise pointer (24 by 24 CSS pixels at least, WCAG 2.5.8; the app aims for 44) |
| K-7 | Zoom 200% and a 320 px wide window | No horizontal scrolling of the main content, no clipped text (1.4.4, 1.4.10) |

Not covered by this protocol (still open from QA-014 "Not verified"; a run of this protocol does not close them):
- Reflow at 400% zoom (WCAG 1.4.10); K-7 checks 200% and 320 px only.
- Dark-theme contrast of every colour pair (1.4.3, 1.4.11).
- `ui/DatePicker` grid semantics (role, labels and arrow-key model of the day grid; 1.3.1, 4.1.2). K-5 checks arrow direction only.
- Arabic text rendering (shaping, diacritics, line height and clipping of Arabic glyphs). Section 7 checks what is spoken, not how it is drawn.

## 7. RTL-specific checks (Arabic runs)
- Reading order: swipe or arrow order follows right to left; icons that point (back, next, arrows) mirror, and "Previous" and "Next" announce correctly.
- Mixed text: an English product name, number or email inside an Arabic sentence is read in the right order and, where the voice allows, with the right voice. Numbers, dates and currency amounts are spoken as written, not mangled. Record the digit set shown (Western or Eastern Arabic digits) and that it is spoken correctly.
- Punctuation: the Arabic comma and question mark are not read aloud as symbols.
- `lang` on embedded text of the other language is present (QA-014 A-11); a missing one shows up as wrong pronunciation.

## 8. Handling results
- A `fail` with High severity is raised the same day as a plan row (Quality, owner assigned) and blocks the release.
- Medium and Low fails are added to the QA-014 findings table as new IDs, or to a new audit file, with the matrix cell, task ID and WCAG criterion.
- Re-run only the failed cells after a fix, and the whole matrix at each gate exit and after any change to chat, forms or the shell.
- Log the run in a session log under `docs/log/` and link the filled template. Raw recordings and screenshots are not committed (AGENTS.md); keep them outside the repo.

## 9. Results template
Copy this block into the session log or a working note for each run.

```
Run date:
Tester:
Build (commit):
Host (dev or staging):
Versions: VoiceOver/Safari ____ | NVDA ____ / Firefox ____ | TalkBack ____ / Chrome ____
Arabic voice installed (per reader): yes/no ____

| Task | Matrix | Lang | Mark | Heard (short) | WCAG | Severity | Note or ticket |
|---|---|---|---|---|---|---|---|
| SI-1 | M1 | en | | | | | |
| SI-1 | M1 | ar | | | | | |
| ... one row per task, per matrix cell, per language ... |

Keyboard (K-1..K-7): Safari ____ | Firefox ____ | Chrome ____ (en and ar)
High fails: ____   Medium: ____   Low: ____   Blocked cells: ____
Release blocked: yes/no
```

Coverage: 12 tasks (SI-1, SI-2, CH-1..3, AP-1, RC-1..3, BP-1, CO-1, CO-2) times 3 matrix cells times 2 languages = 72 cells, plus the 7 keyboard checks.

## Verification
The protocol itself is checked by reading: every screen in section 5 has at least one task and each task has an expected announcement in English and Arabic. Quoted strings come from `web/app/messages/en.json` and `ar.json`; re-check them when those files change. Where a string was not quoted, the task names its message key so the tester records the wording heard.

## Open items
- Key commands in section 3 and tool versions are UNVERIFIED until a person checks them against each vendor's documentation during the first run.
- iOS VoiceOver with Safari is not in the matrix (M1 is macOS only). It stays open until a plan row adds it as a matrix cell; until then iOS screen-reader behaviour is untested.
- The QA-014 items listed at the end of section 6 (400% reflow, dark-theme contrast, DatePicker semantics, Arabic rendering) are outside this protocol and stay open.
- First run is not done. Until it is, QA-014 "Not verified: screen readers" stays open.
