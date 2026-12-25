# Session log: web-062-demo-service

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The online demo's service itself, cut from the demo branch (part C2 of four): sign-in, one private space for each visitor, the interview, the plan's approval, the practice company and everything that is worked out from it.

## Files touched
- services/studio/online.py, online_answers.py, online_practice.py and seven test files (new).
- services/studio/tests/test_notify.py, test_digests.py, test_apphost_decide.py: the tests that need the service.
- services/blueprint/tokens/brand_tools.py: two threads that load the brand tools for the first time at one moment no longer get a half loaded one.
- docs/decisions/ADR-0141-online-judge-demo.md: accepted by both founders on #943; items 3, 5, 6 and 8 say what the service does now.
- services/studio/README.md: the service's addresses, answers and limits.
- .github/workflows/tests.yml, scripts/tests/test_services_ci_filter.py: the studio tests also run when a file they compare with changes.

## Decisions
- ADR-0141 (accepted, #943). Nothing goes online with this change.

## Tokens or cost
Unknown. No AI call; the AI in the tests is a fake.

## Next step
WEB-062: C3 (container, rehearsal, load run) stands on this branch.
