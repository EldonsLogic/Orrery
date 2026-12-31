# Session log: qa-018-tenant-bench

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (writer W24 for coordinator coord-1230-2035; review round 1 by writer W30, Claude Opus 5.6, for coordinator coord-1230-2330)
Plan IDs: QA-018

Cross-lane: approved by partner (2026-12-30 19:02Z, #950 comment 8231591221)

## Summary
The tenant acceptance test on the real engine: four companies on fresh sites and five wrong setups that must be caught by name, in a CI job of its own.

## Steps
1. Read the plan (coordinator's brief), the runner, the ERP-013 bench runner, the ERP-014 probe, proofs 2 and 5, the ledger settings step, and the engine source at the pinned tags (frappe 15.131.0, erpnext 15.129.2).
2. Wrote the offline tests, then the port, the in-bench program, the runner, the overlay and the workflow.
3. Stopped before the first commit: `scripts/check_no_engine_imports.py` refuses the in-bench program under `evals/` (ADR-0080 point 3). The coordinator allowed the one new file in `apps/engine/change_engine/change_engine/tests/`, on the partner's words quoted by the line above ("the automatic bookkeeping test per company. New files only, plus one step in the checks").
4. Moved the program there, joined main at ac75ef892, ran the offline tests again.
5. Pushed (1 of 3) and opened #1200. The engine image scan is red there: it lists High CVEs in system packages of the pinned image with no fix listed. It is red on other branches the same evening, and this change does not touch the image.
6. Read the first bench run (https://github.com/EldonsLogic/Orrery/actions/runs/52837814261/job/163563496366, head 972a3b571, 1064 s). It is red, for one company:
   - `golden_sar`, `discount_sar` and `half_away_and_cancel` match the hand-worked figures.
   - All three faults are caught by name: `SI-1 Sales: engine [[0, 10]], expected [[0, 11]]`; `txn 3 (deliver DN-2): status posted, expected rejected`; `cancelled ledger row: SI-1 Sales`.
   - `kwd_three_decimals` differs on `SI-1`. By hand: receivables 16.625, sales 16.625. Engine: receivables 17.000, sales 16.625, Round Off 0.375 (credit). The invoice reads net 16.625, grand 16.625, rounded 17.000; the currency's smallest fraction is 0.
   - The other companies have the same setting. Their totals do not show it: 150.00 and 135.00 are whole, and 0.11 rounds to 0.00, where the engine posted the exact 0.11.
   - The hand-worked figure stays. The partner's open #1199 (CMP-046, ADR-0188 Proposed) sets the fraction to 0.001 for KWD at install, which should make this company match; not run together yet.

### Review round 1 (Claude Sonnet 5.6 at 701655a9f, one High, two Medium, four Low; all closed in this PR)
7. High 1, a company left on FIFO passed. `discount_sar` gets a second lot at another cost (30 at 14.00 on top of 90 at 10.00, average 11.00) and a delivery of 20: 220.00 by moving average, 200.00 by first in, first out. The settings read back are now compared with hand-written ones too (valuation method as the engine applies it to the item, rounding, immutable ledger, negative stock, decimals). New fault site `fifo_valuation`.
8. Medium 2: `components/**` starts the job. The offline test reads the folders the engine mounts and wants each of them in the list.
9. Medium 3, a whole-unit total showed only in the Kuwaiti company. `golden_sar` gets a sale of 7 at 15.05 = 105.35. New fault site `whole_unit_totals` (the riyal's smallest fraction set to 0): receivable 105.00.
10. Low 4: the customer of each receivable row, no customer on any other row, and the posting date are checked; a second customer who buys nothing is on every site. Low 5: the program's header and the PR text say that the test sets perpetual inventory and five default accounts itself. Low 6: `duplicate` submits the draft as it was open before the first submit, then the posted document. Low 7: before the first write the program refuses any site that is not one of the runner's own, holds another company or holds postings.
11. The further steps and their working stand in `evals/harness/tenant_bench/port.py` (`MORE`), beside the unchanged `tenants.json`: that file and its reference ledger, which holds one lot per item, are not among this PR's files. The offline tests use a reference ledger with lots.
12. Seventeen planted code faults, one or more per new check, each turned an offline test red. The new steps and the two new fault sites have not run on the real engine before this push.
13. Expected of the next bench run, until #1199 is on main: red on exactly `kwd_three_decimals` SI-1 and `golden_sar` SI-3 (total rounded to a whole unit), and nothing else. Nothing is skipped or loosened for them.

## Files touched
- evals/harness/tenant_bench/: the port, the runner, the compose overlay
- apps/engine/change_engine/change_engine/tests/qa_018_bench_books.py: the program that runs in the bench (partner's lane, new file)
- evals/harness/tenant_acceptance.py: the offline runner and its reference ledger
- evals/sets/tenant_acceptance/tenants.json: the further steps of two companies and their figures
- evals/tests/test_tenant_bench.py, evals/tests/test_tenant_acceptance.py: offline tests
- .github/workflows/tenant-acceptance-bench.yml: the CI job
- docs/PLAN.md: the status of QA-018
- docs/log/: this log

## Decisions
- Eldon, by button, 2026-12-30 (#950 comment 8234567846, posted by the coordinator): asked whether sample sales on four sample companies, each on its own fresh system and compared with hand-worked books, are enough to close QA-018, he answered "Yes, four sample companies (Recommended)". It is a click, not a read of the code. The row closes only when the four companies match on the real bench. A new customer's own setup is not tested by this row.
- The row's text says "per configured tenant". What is built is narrower: four fixed sample companies on every engine change. It rests on Eldon's answer above; the row's text is not changed, and the row is not set done here.

## Tokens or cost
Unknown.

## Next step
QA-018: after #1199 is merged, join main and run the bench again. The row stays `doing` until all four companies match in the same run that catches the five faults by name.

## Round 2, 2026-12-31: main joined after #1199 (writer W72, Claude Opus 5.6)
1. #1199 (exact totals) is on main at 11bdc03a6. Joined with a merge commit; no conflict, so no file was joined by hand.
2. Second bench run ([run 52848919684](https://github.com/EldonsLogic/Orrery/actions/runs/52848919684), head fb44b692d, before the join): 7 of 9 as wanted, red on exactly the two sales of step 13. The review at that head (Claude Sonnet 5.6) approved the code and noted that `whole_unit_totals` proved nothing there: the clean site had the fraction 0 too.
3. The further steps of `golden_sar` and `discount_sar` moved from `port.py` into `evals/sets/tenant_acceptance/tenants.json`, with their sums under `working`. No amount changed in the move. The offline runner now checks them too, so its reference ledger adds a later lot to the first one. `kwd_three_decimals` SI-1 stays 16.625, as it always was.
4. The offline golden path test compares the steps of the spec (OPEN-1, DN-1, SI-1) with the spec's trial balance; two new tests hold the trial balances with the further steps.
5. A fault site that already has its wrong setting is now an error of the run. `whole_unit_totals` can therefore only be caught on a site that had the exact totals setting first.
6. Partner's lane: in `qa_018_bench_books.py` one line reads the companies from the shared loader, with its import. The file is new in this PR and falls under the yes quoted at the top ("New files only"). No existing file of that lane is touched.
7. The row stays `doing`. Eldon's answer (8234567846) ("Yes, four sample companies (Recommended)") makes four sample companies enough. The note posted with his answer says: "The row closes only when the four companies match on the real bench." That run starts with this push. When it is green (four companies match, five faults caught by name), the row can be set done.
8. Tests before the push: the new tests on the old code, 10 red; five planted code and figure faults, each red. Then `evals/tests` 1,000 passed, 22 expected failures (83 of the passed are in the two tenant files); the bench-runner tests that read workflows, 76 passed. Security read of this round's own diff: test code and synthetic figures only, no new input, secret, network call or permission; the workflow is unchanged.

## Round 3, 2026-12-31: row done (writer W72, Claude Opus 5.6)
1. The real bench is green at d08effe04 ([run 52948227945](https://github.com/EldonsLogic/Orrery/actions/runs/52948227945)): 9 of 9 as wanted. All four companies match (`golden_sar` SI-3 105.35, `kwd_three_decimals` SI-1 16.625), and all five faults are caught by name. `whole_unit_totals` is red on SI-3 with 105.00, beside a clean `golden_sar` whose smallest fraction reads 0.01.
2. That meets the condition in the note posted with Eldon's answer (#950 comment 8234567846): "The row closes only when the four companies match on the real bench." QA-018 is set `done`; no other word of the row is changed. "Per configured tenant" stands for four sample companies, on that answer.
3. The review at d08effe04 (Claude Sonnet 5.6) approved with one note: no offline test pinned the value of the whole-unit fault. A test now does; it is red when the value is 0.01.

Closes: QA-018

## Round 4, 2026-12-31: the partner's review at 9fb2b48ae, five Lows (writer W72, Claude Opus 5.6)
1. Lows 1 and 2: a crashed clean site could have been read as clean if the runner or the in-bench program had swallowed the crash, because the judge looked at the list of failures only. The judge now also wants the postings, the trial balance and the stock of `tenants.json` in every clean result; an empty, missing or different part is a failure. The program hands on its trial balance for that.
2. Tests: one crashed clean site, a clean site that only says `{"failures": []}`, a ledger query that returns no rows, each missing or shortened part. The handler of a crash in the in-bench `main` is checked from its source, because nothing under `evals/` may load that file (ADR-0080).
3. Lows 3 and 4: corrected in this log, in place: the sentence on the four companies matching stands in the note posted with Eldon's answer; five wrong setups; the full list of files.
4. Low 5: whether `tenant-acceptance` becomes a required check is a decision of both founders and is left to them.
5. Joined main at 1c613dab6 (`python-tests` in three parts); no conflict.
