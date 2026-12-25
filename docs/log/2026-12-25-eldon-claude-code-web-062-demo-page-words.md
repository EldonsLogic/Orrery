# Session log: web-062-demo-page-words

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
Cut the words and small changes of the pages into their own pull request, from `web-062-online-service` at 1ffcd63d3: what the sample pages say in the online demo, names in place of codes, the invoice on a phone. The third of three; it stands on `web-062-demo-menu`.

## Files touched
- Only in the online demo: `email-builder/Builder.tsx`, `packpublish/PackDetail.tsx`, `factory/ReviewActions.tsx`, `settings/branding`, `settings/documents`, `samples/FileCheck.tsx`, `onboarding/OnboardingFlow.tsx`, `inbox/InboxViews.tsx`, `payroll/ExportViews.tsx` (all under `web/app/src/components/`).
- In every build: `factory/requestName.ts`, `FactoryScreen.tsx`, `RequestDetail.tsx`, `marketing/MarketingViews.tsx` (names in place of codes); `samples/DocumentSamples.tsx` (the whole invoice on a narrow screen); `chat/follow.ts`, `ChatScreen.tsx` (the answer button in sight); `records/detailModel.ts` ("It needed no approval"); `ui/Select.tsx` (one arrow for choice fields); `crm`, `updates` styles.
- Tests: `shell/onlineWords.test.tsx`, `heldEnter.test.tsx`, `ui/machineWords.ts` (finds words a person would not say).
- Messages in both languages: the staff console says customer, the sentences of the demo.

## Decisions
- None.

## Checks on this machine
- The touched test folders: 1,577 tests pass; types, ESLint and the four style checks clean. Whole suite, builds and Python: GitHub's runs on the pull request.
- The test that keeps markup of a component request out of the page takes the arrow of a choice field out by its whole markup, as often as there are choice fields. With the status of the request let through as markup it is red.
- Seen on the demo branch in both languages at 1280 and 375 px, except the arrow of the choice fields and the new resting place of the chat, which are measured in tests only.

## Left
- The words of the pages that need open pull requests: the plan page and Home (#981, #1036), the approval page and the example of the chat (#983), and in `heldEnter.test.tsx` the two cases of the bar (#1067).

## Tokens or cost
Unknown.

## Next step
WEB-062: the menu entries and pages that stand on #981, #1036 and #1038.

## After the first review (claude-sonnet-5-6)
- A test holds what makes a request's name safe to show: it is cut, and direction signs appear as text. Without either the test is red.
- The history of a request says customer, not the stored word, in both languages.

## One line more
- The history of a record says "You approved the invoice" (or the payment) where the service names the document whose approval moved it on, in both languages. #1069 has the service's part; without it the line reads as before.

## After the partner's review of 2026-12-25 (2 Medium, 5 Low, claude-opus-5-6)
- #1061 at 465dc30f is in, and with it `main` at 1aa1271f. Conflicts: the export page is `main`'s file as it is; `payroll.exports.later` and `demoMarkets` are gone; `approvedNow` keeps "entered", beside `main`'s new `required`; the email builder test takes the language and the words of the frame.
- M1: the question before a sample staff decision says that the fresh check is not connected to this screen yet, in both languages.
- M2: the export page of the demo has no sentence and no filter of its own any more. The test compares its tiles with the pages in `payroll/exports/`.
- L1: a request's name is one line; a name of spaces only falls back to what was asked for.
- L5: `payroll.test.tsx` of `main` holds that a normal build links all four files.
- Not changed: L2, L3, L4 and the `data-code` mark; the reasons are in the answer to the review.
- Six one-line breaks of the changed lines: each turns a test red.
