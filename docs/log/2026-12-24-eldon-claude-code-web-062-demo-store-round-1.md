# Session log: web-062-demo-store-round-1

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
Closed the partner's first review of #943 (head 347db1d94, RULES 42 FAIL because of H1) in one push. H1, M1, M4, L1 and L2 were reproduced on that head first.

## The partner's points
| Point | What changed | Test in `test_online_store.py` unless named |
|---|---|---|
| H1 | `settle` takes a whole number of zero or more, once, for an open hold; a cost above its hold counts in full. `hold` refuses a space without a row | `test_a_cost_that_is_no_whole_number...`, `test_a_hold_is_settled_once...`, `test_a_cost_above_its_hold...`, `test_a_space_without_a_row...` |
| M1 | One process has the file (`BEGIN EXCLUSIVE`, `locking_mode = EXCLUSIVE`); a second `Store` raises. Makes true: "one process serves everyone" (ADR-0141, Alternatives rejected). `journal_mode = TRUNCATE`, because under a kept lock SQLite's usual journal file keeps the deleted words | `test_one_process_has_the_file...` (four real processes, one killed) |
| M2 | A test for each of the nine breakages that survived | see Checks |
| M3 | The import guard covers `demo_phone` | `test_apphost_decide.py` |
| M4 | After Sign out `save` and `keep_practice` write nothing; both refuse a text over 400,000 characters | `test_nothing_is_written_after_sign_out...`, `test_a_text_over_the_cap...` |
| M5 | ADR-0141 item 11 (people's data) and the records it touches | none |
| L1, L2, L3 | File mode 0600; a deeply nested text reads as none; `erase` and `close_space` are one write each | `test_only_the_service_itself...`, `test_a_damaged_or_deeply_nested...`, `test_start_again_and_sign_out...` |
| L4 | Any database error in `hold` is `SpendRefused`, so no call | `test_a_full_disk...` |
| L6, L7 | "Who wrote and who read" below | none |
| L8 | ADR-0141 item 3: an end day that the service enforces | comes with the service |

The cap: ADR-0141 names 40,000 characters for the conversation and 400,000 for the practice company. `save` gets the conversation and the answers as one text. On the demo branch a full English conversation makes 44,057 characters and a full Arabic one 187,337 in the file (an Arabic letter takes six), so 40,000 for `save` would refuse ordinary judges. The store takes 400,000 for each of the two texts, counted as typed; the service keeps cutting the conversation at 40,000.

L5 (a clock moved back frees the day's 3 dollars) stays: the other three limits hold.

## Who wrote and who read
- Written: storage and test phone, first version and import guard: Claude Opus 5.5 (log of 21 December). Later changes to the storage: an Opus-class model (23 December, the log names no version) and Claude Opus 5.6 (24 December, and this push). The cut and the earlier corrections of ADR-0141: Claude Sonnet 5.6.
- Read on our side: line by line by Claude Opus 5.6, the security read by Claude Sonnet 5.6. Both had also written parts of this pull request, so neither was independent.
- The independent review is the partner's: Claude Sonnet 5.5, same vendor, wrote nothing here. This push needs that review again.
- The log of 21 December also names `apphost.py` and `demo_ai.py`. Those changes are on the demo branch, not in this pull request; where it says ADR-0140 it means ADR-0141.

## Files touched
- `services/studio/online_store.py`, `services/studio/tests/test_online_store.py`, `services/studio/tests/test_apphost_decide.py`
- `docs/decisions/ADR-0141-online-judge-demo.md`

## Checks
- New tests against the old store: 17 failed. After the change `test_online_store.py` and `test_apphost_decide.py`: 73 passed (2 workers, Python 3.12).
- Tried outside this pull request: 35 one-line breakages, the partner's nine among them, each turns a test red (`secure_delete` off survived first; the test now uses texts longer than a page of the file). The demo branch at 712900f4 with this store: 368 tests of the online service pass, after three small changes in its tests.
- Two older tests in `test_apphost_decide.py` (a foreign and a missing origin) sometimes fail on macOS with a reset connection, also on 347db1d94 (2 of 6 runs). The demo branch has the fix.
- `check_docs.py`, `scan_secrets.py`, `check_repo_hygiene.py`, `check_plan_independence.py`, `check_lanes.py`: pass. The full suites run on GitHub.

## Decisions
- ADR-0141 stays Proposed. Open for a founder: the ground in item 11, and who deletes the host after the end day (proposed: Eldon).

## Tokens or cost
No provider spend.

## Next step
The partner's re-review. The demo branch takes this store and ADR text over; its test helper has to close the earlier store at a restart, and its sign-in page has to show the notice before the passcode.
