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

## Changes after the partner's first review (claude-opus-5-6)
main (127e785e1, with #898 and #899) is merged in; no conflicts. Then the partner's points on 70701c3c, in one push, tests first: 13 cases red with the old code, all green after. Each fix was taken out once more afterwards, one at a time (12 times): a test turned red every time.
- M1: without the switch `/demo/` is "page not found" (404), like the records page of #948. The `demo.*` texts still ship with every build: `web/app/src/i18n.ts` loads each language as one file, and the chat reads some of them, so there is no simple way to leave them out.
- M2: in the demo every message names the latest reply its page has shown whole (as `threadId`). The service takes a message as an answer only when that is its own latest reply; from a tab that was left behind, or after Stop, the question is asked again. This needs a change in `services/studio/online.py`, which is not in this pull request. The lines were tried on a copy of `web-062-online-service` at 712900f4d (`test_online.py`: 131 passed).
- M3: the notice stands above the passcode, then "If you open the demo, you agree to this.", then the help line with the address. It names the United States and gives 30 days, longer in some cases, with 2 years as an example. The error message stands beside the field, below the notice.
- L1: a request that opens the chat or belongs to the sign-in page ends after 20 seconds, and the page says so (the reply stream keeps its own limit of 60). L2: a signed-out visitor on /chat/ gets the link to /demo/. L6: tests for a mark that turns text around in a replayed message and for a step called `constructor`.
- L4: `access()` stays; on `web-062-online-service` it is used by `approval/live.ts`, `approval/tryOrder.ts` and `blueprint/LiveBlueprint.tsx`.
- L3 (plan, approval and reports pages) and L5 (`forgetVisit`) come with their own parts.
- The language check that waited for #898 is back in `demo.test.tsx`.

Source for the United States: `docs/security/data-residency-map.md` section 3.2 (https://platform.claude.com/docs/en/manage-claude/data-residency, accessed 2026-12-16, read again 2026-12-24: data is stored in the US only; the model itself may run elsewhere). The new Arabic sentences have not been read by a native reader.

Looked at in Chromium on development servers, with and without the switch, made-up answers: the sign-in page in English and Arabic, 375 and 1280 px, light and dark, a wrong passcode, and /chat/ signed out. The link in the help line had the browser's own blue, unreadable in dark; it has a colour token now. Not looked at: a static build, Safari, Firefox, a real phone, a screen reader.

## The notice in four points (claude-sonnet-5-6)
main (be2886c90, with #943) is merged in. Tests first, 8 red with the old code, then 60 of 60 in `demo.test.tsx`; `tsc` and `pnpm lint` clean. The notice is a list of four labelled points (`demo/DemoNotice.tsx`) and names the scrambled internet address the service keeps (`services/studio/online_store.py` on `web-062-online-service` at 29abb7a1); the Arabic has not been read by a native reader. The last refusal leaves the page while the next try runs, and after the end day the page says that the demo has ended. Looked at in Chrome on a development server: English and Arabic, 375 and 1280 px, light, and Arabic dark at 375 px. This push has not been read by a second model.

## Decisions
- None new. ADR-0141 comes with the storage pull request.

## Tokens or cost
Unknown.

## Next step
WEB-062: read of the last push by a model other than its author (RULES 42), then Eldon and the partner. Merge only after #943. The service lines for M2 go into `web-062-online-service`.
