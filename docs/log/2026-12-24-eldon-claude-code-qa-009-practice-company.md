# Session log: qa-009-practice-company

Date: 2026-12-24
Author: eldon
Tool and model: claude-code, Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: QA-009

## Summary
An approved plan now drives a practice build and a test month on the in-memory stand-in, by code only: `practise(blueprint, month)` and `release(blueprint, month, approved_ids)`. Nothing here is evidence about a real system, and every part of the output says so.

## Files touched
- services/studio/practice/__init__.py: the two calls
- services/studio/practice/build.py: the plan's build steps on the in-memory stand-in, the tool counts, size limit, plain errors, engine name guard
- services/studio/practice/month.py: checks the sample month, replays it with the real simulator, holds postings and orders, releases exactly the approved ids. Named `month`, because pytest collects a file called `test_month.py`
- services/studio/practice/mapping.json: copy of the rehearsal's interview mapping; a test keeps the two equal
- services/studio/tests/test_practice.py: 117 tests, 24 of them with the real sample month (four countries, VAT registered or not, prices with and without VAT, two limits)
- services/blueprint/simulator/simulated_port.py: `post_approved(record_id)`; VAT is rounded once per document and tax code (ADR-0033), it was rounded line by line
- services/datasets/plan_month.py, tests/test_plan_month.py: merged from `qa-009-plan-month` at b61f4a267, with its reviewer's two last changes: a shop name for the one private customer, and a test that reaches the month end
- services/blueprint/tests/simulator/test_sim_runner.py, sim_helpers.py: tests for both. The tolerance tests need a tenant that rounds each line (Q-362); the helper now names that fault, where the stand-in caused it by accident

## The sample company's plan (Al Noor Trading, UAE, two branches, not registered for VAT, orders above 75,000 need the owner)
Sample month from `qa-009-plan-month` at b61f4a267. Build: 86 steps, 110 of 110 checks passed, 91 tools (31 read only, 15 that only a person may release), one field left out (a file). With one branch the plan gives 84 steps and 108 checks.
Test month: 12 documents replayed, 16 orders checked against the plan's rules, verdict `pass_with_warnings`; after everything is released `pass`.

| Figure (AED) | Expected | Stand-in | Result | After release | Result |
|---|---|---|---|---|---|
| Money owed to suppliers | 6444.28 | waiting | blocked_by_approval | 6444.28 | match |
| Purchases (net) | 6444.28 | 6444.28 | match | 6444.28 | match |
| Money customers owe | 3202.75 | waiting | blocked_by_approval | 3202.75 | match |
| Sales (net) | 9604.68 | 9604.68 | match | 9604.68 | match |
| VAT on purchases | 0.00 | 0.00 | match | 0.00 | match |
| VAT on sales | 0.00 | 0.00 | match | 0.00 | match |

| Waiting for a person | Kind | Date | Party | Amount | Why |
|---|---|---|---|---|---|
| BILL-0001 | Supplier invoice | 2026-10-05 | Al Shorouk Distribution LLC | 2845.80 | The plan keeps this posting for a person. |
| INV-0001 | Sales invoice | 2026-10-06 | Al Ufuq Foodstuff Trading LLC | 150.00 | The plan keeps this posting for a person. |
| INV-0002 | Sales invoice | 2026-10-08 | Al Ufuq Foodstuff Trading LLC | 180.00 | The plan keeps this posting for a person. |
| BILL-0002 | Supplier invoice | 2026-10-12 | Al Mina Imports LLC | 2685.28 | The plan keeps this posting for a person. |
| INV-0003 | Sales invoice | 2026-10-12 | Al Sahab Office Supplies LLC | 2549.22 | The plan keeps this posting for a person. |
| INV-0004 | Sales invoice | 2026-10-12 | Al Yanabee Distribution LLC | 4872.40 | The plan keeps this posting for a person. |
| INV-0005 | Sales invoice | 2026-10-14 | Al Khaima General Trading LLC | 1306.80 | The plan keeps this posting for a person. |
| INV-0006 | Sales invoice | 2026-10-16 | Blue Window Grocery | 536.16 | The plan keeps this posting for a person. |
| PAY-0001 | Payment received | 2026-10-16 | Al Sahab Office Supplies LLC | 1529.53 | The plan keeps this posting for a person. |
| BILL-0003 | Supplier invoice | 2026-10-19 | Al Nada Packaging LLC | 913.20 | The plan keeps this posting for a person. |
| INV-0007 | Sales invoice | 2026-10-19 | Al Sahab Office Supplies LLC | 10.10 | The plan keeps this posting for a person. |
| PAY-0002 | Payment received | 2026-10-19 | Al Yanabee Distribution LLC | 4872.40 | The plan keeps this posting for a person. |
| SO-0012 | Sales order | 2026-10-26 | Al Khaima General Trading LLC | 75001.12 | Large sales order approval (Owner) |
| PO-0001 | Purchase order | 2026-10-27 | Al Mina Imports LLC | 100002.00 | Large purchase order approval (General manager, Owner) |
| SO-0014 | Sales order | 2026-10-28 | Al Khaima General Trading LLC | 419.19 | Discount approval (Owner) |

## Checks
- Datasets 190 passed, simulator 144, rehearsal 23, simulator accuracy 38, tool list 1,542, blueprint 4,486 (Python 3.12, macOS).
- Studio: 306 passed, 1 failed: `test_apphost_decide.py::test_a_foreign_origin_is_refused[origin0]`. An earlier run failed `test_a_missing_origin_is_refused` in the same file instead. The file then passed alone (35), and its origin tests passed ten times in a row. It happened on a heavily loaded Mac, nothing in that file or in `apphost.py` changed here, and the reason was not caught.
- Time and memory: one build 0.5 s and about 5 MB; 16 at once are all ready after 8.1 s, peak 112 MB for the process.

## Decisions
- VAT on the stand-in follows ADR-0033 (once per document). No new decision.
- Comparison tolerance is zero (Q-363).

## Open
- `services/blueprint/simulator/compare.py` and `docs/architecture/simulator.md` still say that the engine probably rounds tax per line (Q-242); the wording is out of date.
- Due dates are not tested: the plan's invoices keep payment terms in days and the stand-in works out no due date. The output says so.

## Next step
QA-009: one PR for the sample month and the practice company, then the practice pages read this output.
