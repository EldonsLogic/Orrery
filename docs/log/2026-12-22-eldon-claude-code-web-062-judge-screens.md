# Session log: web-062-judge-screens

Date: 2026-12-22
Author: eldon
Tool and model: claude-code, Opus-class
Plan IDs: WEB-062

## Summary
The online judge demo (ADR-0140, still Proposed) now works end to end on a developer's computer: sign-in, private space, interview, plan, approval with the test phone, Start again. Nothing is deployed and no PR is open.

## Files touched
- services/studio/online.py, online_labels.json, tests/test_online.py: the service (26 tests).
- services/discovery/interview/session.py: a finished interview that took usual settings such as "country_pack" can be loaded again. Before, it was refused, so a restart would have lost the plan.
- web/app/src/demo/, src/app/demo/: sign-in page, notice with Start again, test phone (16 tests). Built only with `NEXT_PUBLIC_DEMO_ONLINE=1`; a Vercel build with that variable fails.
- web/app/src/{lib/live,approval/live,chat/aguiPort}.ts: online requests use the session cookie and hold no token. Local live mode is unchanged.
- web/app/src/components/approval/OwnerApprovalView.tsx, src/approval/LiveApproval.tsx: the code field and any refusal now sit beside the send button, also in the local demo.

## Checks
- services/studio 279 passed; discovery interview 155 passed; web 1,656 passed; web scripts 273 passed; types, lint, token, RTL and CSP checks ok.
- Browser, with gunicorn and a scripted AI (no provider call, no cost): wrong passcode, sign-in, Khalid's example, plan, wrong code refused, right code approved, server restart, Start again; Arabic at 375 px up to the usual-settings question.
- Not checked: the real AI through this service, the approval screen in Arabic at phone width, any real host, several judges at once in browsers (covered by service tests only).

## Decisions
- None new. ADR-0140 waits for the partner.

## Known limits
- An approval lives in memory: after a restart the answers and plan are back, but the judge has to approve again.
- `DEMO_IP_HEADER` must name a header that holds exactly one client address set by the host. Without it every visitor counts as one address, and ten wrong passcodes would block sign-in for all of them for 15 minutes.

## Tokens or cost
No provider cost.

## Next step
WEB-062: security review of `services/studio/online.py`; licence rows for gunicorn and the AI library's dependencies; container file; one paid run with the real AI; then a PR once one of 896 to 899 is merged. Going online needs the partner's yes to ADR-0140 and a line-by-line review.
