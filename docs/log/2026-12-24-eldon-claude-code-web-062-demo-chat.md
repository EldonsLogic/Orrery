# Session log: web-062-demo-chat

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
Cut the sign-in page and chat of the online demo into its own pull request on main (second of the series), from `web-062-online-service` at 2cb9d67a4 (the demo branch was written with Claude Opus 5.6 and in part Claude Sonnet 5.6). Two small points of the third security review are fixed here, tests first:
- L1: a 401 on `sign-out` means the session is already gone, so it counts as done; `restart` needs a 200.
- L5: the notice says "Backups are gone after 7 days." The Arabic sentence has not been read by a native reader.

One check waits for #898: the language mark on each chat line (`demo.test.tsx`, `lang` of a reply; `Messages.tsx:75-77`). Until #898 is on main, an Arabic demo reply would be laid out left to right; the demo is off on main, so nobody can see it. The check comes back in this pull request if #898 is merged first, else in the plan-page pull request (P3).

## Files touched
- `web/app/src/demo/`, `web/app/src/app/demo/page.tsx`: sign-in, requests of the demo, next steps.
- `web/app/src/components/chat/`, `web/app/src/chat/`, `web/app/src/lib/live.ts`: the chat that comes back, cookie instead of token.
- `web/app/next.config.mjs` and its test: the demo switch is refused on Vercel.
- `web/app/messages/en.json`, `ar.json`: `demo.*`, `chat.approval.body`.
- `docs/log/`: three logs of the demo branch, copied, and this one.

## Checks on this machine
- The three test files (`demo.test.tsx`, `patient.test.ts`, `chatDesign.test.tsx`): 79 passed. `tsc --noEmit`: clean. `next-config-live-guard.test.mjs`: 3 passed.
- Red before the fixes: 3 cases (401 on sign-out; the notice in en and ar).
- `check_docs.py` 0 errors, `scan_secrets.py` 0 hits, `check_repo_hygiene.py` OK.
- Full suites, lint and build: GitHub's runs on the pull request.
- The first `web` run stopped at lint: the cut of `patient.test.ts` had left an unused constant (`live`, line 7). The line is removed; the plan-page pull request brings it back with its tests. ESLint, the four style checks and `tsc` then passed here.

## Changes after the line-by-line review (claude-opus-5-6)
Five changes in one push, tests first (12 failed with the old code, then 146 of 146 passed in `src/demo`, `src/chat` and `messages.test.ts`; `tsc`, ESLint and three style checks clean):
- Typing no longer moves the page: the height of the message box is `--dock-block` on the chat's `<section>`, read by `scroll-margin-block-end` on links, buttons and summaries in the messages.
- After the passcode the chat replaces the sign-in page, so Back leads to the page before it.
- The notice names Frankfurt, both buttons that delete, and the copy at the AI provider. The Arabic has not been read by a native reader.
- In the demo's own connection a 401 reads "You are signed out", with a link to /demo/, and the daily limit says so and holds no button.
- In the copied logs of 22 and 23 December, ADR-0140 means the demo's decision, which is now ADR-0141; ADR-0140 on main is about document labels.

Looked at in Chromium 159, on a demo build and a normal build of this code with made-up answers, English and Arabic, 375 and 1280 px: typing while scrolled up moves the page 0 px (with the old setting put back by script: 43 to 45 px per letter); Tab through the messages of the normal chat leaves 0 of 18 links and buttons behind the box (without the distance 3 or 7); Back after the passcode shows no passcode field; the notice is 13 lines of 16 px text in English and 11 in Arabic at 375 px, nothing runs off the side. Two builds and this look ran here in the queue. Not looked at: Safari, Firefox, a real phone, a screen reader.

## Decisions
- None new. ADR-0141 comes with the storage pull request.

## Tokens or cost
Unknown.

## Next step
WEB-062: read by a model other than the authors (RULES 42), Eldon's walkthrough, then the partner. Restore the `lang` check as described above.
