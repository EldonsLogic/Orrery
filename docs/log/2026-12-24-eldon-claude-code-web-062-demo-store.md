# Session log: web-062-demo-store

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
Cut the storage part of the online judge demo and ADR-0141 from `web-062-online-service` at 2cb9d67a4 onto main, as one draft PR.

In the WEB-062 demo logs of 21 to 23 December, ADR-0140 means ADR-0141.

## Files touched
- `services/studio/online_store.py`, `services/studio/demo_phone.py`, `services/studio/tests/test_online_store.py`: copied as they are. Nothing starts the store.
- `services/studio/tests/test_apphost_decide.py`: only the import guard, which now lets `demo_phone.py` use `demo_identity`.
- `docs/log/2026-12-21-eldon-claude-code-web-062-online-service.md`: copied.
- `docs/decisions/ADR-0141-online-judge-demo.md`, `docs/decisions/INDEX.md`: copied, then corrected where the text differed from what the demo branch does.

## Corrections in ADR-0141 against the demo branch
- Item 5: a typed question to the practice company has a prompt of its own.
- Item 6: a plan sent back is held at the price it was shown with; only a rejection holds at any price.
- Item 7: the product's sign-in and password pages are not served; plan pages carry no group line; a typed question reaches the service and, when code cannot place it, the AI.
- Item 8: the promise to neighbours at one address holds for the request rate, not for requests being answered at once.
- Item 9: logs also hold counts, timings and the start of a space's id.
- INDEX row: four groups.
- After the security read of the same day: item 7 lists what a typed question sends to the AI, and item 8 gains the rule for questions, reminders and Sign out. Both hold only with the fix made on the demo branch.
- After the line-by-line draft and a second read (claude-sonnet-5-6): five text changes in ADR-0141 (what this pull request brings, the full AI exception and the provider's copy, what is not built yet, what the masking covers, who deletes what at the end).
- Two more changes in ADR-0141: Start again also ends the hold on a rejected or sent-back plan, and the founder who deletes the host is proposed, not agreed.

## Checks
- `test_online_store.py` and `test_apphost_decide.py`: 43 passed (2 workers).
- `check_docs.py`, `scan_secrets.py`, `check_repo_hygiene.py`, `check_plan_independence.py`, `check_lanes.py`: pass.

## Decisions
- ADR-0141 stays Proposed. The demo branch needs the same text (merge this branch into it).

## Tokens or cost
No provider spend.

## Next step
Read by another model, Eldon's walkthrough, then the partner (Tier 3). The next parts of WEB-062 follow the recut plan.
