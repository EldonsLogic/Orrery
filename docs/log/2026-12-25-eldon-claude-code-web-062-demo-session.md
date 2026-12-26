# Session log: web-062-demo-session

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
Cut the check of the session, the bar with Start again and Sign out, and the wait for a busy service into their own pull request, from `web-062-online-service` at 7d3c26c3d. The second of three; it stands on `web-062-demo-menu`.

## Files touched
- `web/app/src/demo/DemoArea.tsx`: the gate, the bar, the line that says the demo is busy. `DemoSignIn.tsx`: the page after the end of the demo, the way to the passcode, the records typed by the last visitor are deleted at sign-in. `Demo.module.css`.
- `web/app/src/demo/patient.ts`: only a page that is read is asked for again, for half a minute, each time later.
- `web/app/src/approval/live.ts`: a decision that met a busy service has its own words.
- `web/app/src/components/records/DemoScreens.tsx`: the frame says that the data is made up. `shell/DemoConsole.tsx`: a comment.
- Messages in both languages: `demo.busy`, `demo.signIn`, `demo.notice`, `demo.help`, `ownerApproval.error.busy`.

## Decisions
- None. ADR-0141 holds what the notice may say; both founders read its three open sentences before the demo goes online.

## Checks on this machine
- The touched test folders: 953 tests pass; types, ESLint and the four style checks clean. Whole suite, builds and Python: GitHub's runs on the pull request.
- Eleven rules were taken out, one at a time, and each turned a named test red: a page drawn without a session; a "not signed in" taken as signed in; the Back button, another tab, and a tab looked at again (three rules); deleting without the second question; moving on after a failed deletion; typed records left after Sign out, and left for the next sign-in; a decision sent again to a busy service; a busy decision without its own words.

## Left
- `demo.draft` and the tests of a tried order (#983) and of a question (#1038) in `patient.test.ts` come with those pull requests, the time limit of each try with #981.

## Tokens or cost
Unknown.

## Next step
WEB-062: the words of the sample pages (third pull request).

## After the first review (claude-sonnet-5-6)
- Start again on a session that is already gone, or after the demo's last day, deletes what the tab holds and opens the sign-in page. Before, it said "try again" for ever.
- "Keep them" gives the focus back to the button that asked.
- Each try and each wait of a busy service has a time limit of its own (`demo/api.ts`), so the half minute that the page speaks of is used in full. Before, 20 seconds held for all of them.

## After the partner's review of 2026-12-25 (2 Medium, 7 Low, claude-opus-5-6)
- #1061 at 465dc30f is in, and with it `main` at 1aa1271f.
- M1: a sign-in tells the other tabs, as Start again and Sign out do, also when its answer was lost. The other tab forgets its records, goes blank and is read again with the session of now. A page that opens without a session forgets them too. `demo/visit.ts` holds the signal.
- M2: `demo/patient.ts` waits 15 seconds at most when the service names a time. For a longer one the page has the busy answer at once and offers "Try again". Only whole seconds count as a time.
- L1: any 401 means signed out, and one question about the session runs at a time. No clear answer still throws nobody out. L2: the waits are spread by up to a quarter, and nothing is asked again after a minute. L3: `demo/BusyLine.tsx` stands in the gate and on the sign-in page too; a busy service has words of its own there, with "Try again"; the page "This demo has ended" takes the focus to its title. L4: after a lost answer the bar says that we cannot tell whether everything was deleted, after a busy one that nothing was; the words are a new alert, and the focus is on the button. L5: both questions say that some things are deleted later and point to "More". L6: tests for the cookie, for no redirect, and for the busy line as a status. L7: `seshna.practice.seen` goes with the visit; the passcode field gets the focus as soon as it is on.
- The build check of #1061 M2: `web/scripts/check-demo-gate.mjs`, the last step of the app's build. A demo build fails when one of its pages is drawn without the check of the session. Tried on a real demo build of this branch: 130 pages, passes; with the mark taken out of one page it fails.
- Twenty-one one-line breaks of the changed lines: each turns a test red (the focus of the ended page only after a test was added).
- GitHub's first run at ec1fb477 was red in one test that came in with #1061 (`onceSaid.test.tsx`): it read the first element of the block above the page, and on this branch the bar stands there. The test now reads the last one, the line that says whose data it is.
