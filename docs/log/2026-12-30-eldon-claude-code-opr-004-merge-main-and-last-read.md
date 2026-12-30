# Session log: opr-004-merge-main-and-last-read

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-004

## Summary
#1011 takes in `main` (e1810fc3b, then c1d230b98) and answers our read of 7eb4a156f (claude-sonnet-5-6: one Medium, five Lows, RULES 42 passed). The rule and its code (`toolapi/made_of.py`, `metrics/rights.py`) do not change in this round, so no person sees anything different from 7eb4a156f.

## What changed
- **Medium, the red `python-tests`.** #1058 brought a kept sample company for the browser pass. Its 14 `get` tools now have `unread_by_role`, empty in each. The file was written again with the test module's own `pages_fixture_text()`; but for these keys it is the same, byte for byte.
- **Other recorded tool lists.** `web/app/src/records/fixture/tools.json` is trimmed by hand and has no schemas; no test compares it with real output, so it stays. The eval catalogue holds no field rules. The web app reads only `hidden_by_role` and `read_only_by_role` and passes over the new key; what is hidden is taken out by the service.
- **Low 4, a guard without a test.** `test_a_number_of_another_record_with_the_name_of_an_items_number_is_hidden`: a computed `vat_rate`, `reorder_level` or `total_stock` on an order or its lines is hidden from the keeper. Red in all three cases when `made_of in SHARED` is taken out of `made_of.py`.
- **Low 3, hides more than needed.** Left hidden. The plan does not prove what `paid_amount` is made of (`readOnly` alone), and `outstanding_amount` names it. ADR-0153 item 14 and the PR text name it as a thing to settle before `operate.tool_calls` is switched on.
- **Low 1 and 2, limits of today.** In plain words in ADR-0153 item 14 and the PR text.
- **PR text (Low 5).** Question 5 names the accountant's order totals; the count "shows more in 0" says for which plans it holds.

## The three failures at `os.fork` in CI (run 52659699915)
- Known: all three cases of `test_a_forked_process_does_not_wait_for_threads_it_does_not_have` failed in one test worker (gw1), in `os.fork` itself, before the forked code ran. The PR does not touch the test or the limiter. The same tests passed in five other runs that were looked at: the head before (30937c404), two of `main`, two of other PRs. Of the last 40 failed Tests runs (since 2026-12-27) no other one has this error. They pass here.
- Not known: the cause. The log holds no memory figure of the runner.
- Weight: the operate step took 297 s (8,043 tests) and 394 s (7,985) with this PR, 124 s and 208 s (7,537) on `main`. The toolapi folder alone, here, with two workers: 270 s of processor time against 58 s on `main`, and at most 261 MB in one worker against 83 MB. The join adds nothing to this: `main` brought no change under `services/operate`.
- The test is as it was.

## Checks
- Slow second reading on 600 random plans that also have days, whole numbers, choices, yes or no, lists of links and a second table: 44,504 questions, no difference (scratch run).
- Code of 30937c404 against this one on 1,200 such plans, 88,653 questions: 351 show more, in 30 plans. All are days and times, and whole numbers made of them, read through a link to a record that no tool reads, or on a document whose rows lead to one. Figures: 18 of 28,000 open more. The log of the round before says 0 of 12,944 and 0 of 4,240; that holds for plans without such days. It also names packs and price lists: the random plans have lines that reach the item through other records, under neither name.
- Suites here (Python 3.12): toolapi 2,249; `test_sharedlimit.py` 152; Tool API contract tests, simulator plan, accepted plans, assistants and marketing guards 1,721; studio 850 (the files that meet the tool set or the sample company); evals and CI filters 525; web records and settings 355, scripts of the browser pass 16. No failure.
- Not run here: the other operate folders (the read ran all of operate on 7eb4a156f with the same `main`, 8,020 passed), the rest of studio and blueprint, control-plane, gateway, discovery, PostgreSQL, engine and bench.

## Files touched
- `web/app/src/records/company.fixture.json` (generated), `services/operate/tests/toolapi/test_authorize_made_of.py`, `docs/decisions/ADR-0153-who-may-call-which-tool.md`

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
- OPR-004: a read of the new head by another model with RULES 42, the partner side's review, the founders' line-by-line read (Tier 3). Before the flag goes on: the paid and still due amounts of an invoice (ADR-0153 item 14).
