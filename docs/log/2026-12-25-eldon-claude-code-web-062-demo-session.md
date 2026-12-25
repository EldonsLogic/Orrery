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
