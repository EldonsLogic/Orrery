# Session log: opr-046-load-harness-review

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: OPR-046

## Summary
Review round 1 of PR #936. The harness graded a cell in which every call failed at once as "pass", because the routes give a failed loader the time limit's codes. A refusal now counts as the time limit's own only when that call took the time limit; any other makes the cell INVALID. Developer-machine notes on a busy Mac, not gate evidence.

## Result: one row of the earlier table changes
Measured again with the corrected harness. No cell was INVALID and every time-limit refusal took at least the limit. The accounting home at 25,000 events, which passed in all three earlier repeats, failed in 3 of 4 runs today.

| route | passes at | fails at |
|---|---|---|
| run, report of 20 metrics | 1,000 | 2,500 |
| run, report of 4 metrics | 5,000 | 10,000 |
| department home, sales | 10,000 | 25,000 |
| department home, accounting | 10,000 | 25,000 (failed in 3 of 4 runs here; passed 3 of 3 in the first log) |

The harness change does not cause this: that cell had no refusal before and its grading rule for served calls is the same. The machine was busier (load averages below; one accounting call alone at 25,000 took 0.12 to 1.75 s, against about 0.11 s before). Whether it passes on a quiet machine is not checked.

## All volumes, one repeat
`load_harness.py`

```
Machine: Apple M2 (Mac14,7), 8 cores, 8 GB, macOS-27.2.1-arm64-arm-64bit, Python 3.12.13
Date: 2026-12-24  load average at start: (7.62646484375, 11.6572265625, 9.60107421875)
Caps: 4 per tenant, 16 process-wide, time limit 5.0 s; 5 waves of 16 calls per cell; 100 stored reports; repeats: 1
| route | events per tenant | alone | p50 | p95 | p99 | served of calls | refusals | longest slot hold | p95 under limit |
|---|---|---|---|---|---|---|---|---|---|
| list reports | any | 0.004 | 0.022 | 0.046 | 0.050 | 80 of 80 | none | no slot | pass |
| list departments | any | 0.000 | 0.003 | 0.007 | 0.009 | 80 of 80 | none | no slot | pass |
| run four | 1000 | 0.024 | 0.328 | 0.475 | 0.479 | 80 of 80 | none | 0.470 | pass |
| run twenty | 1000 | 0.072 | 2.048 | 2.638 | 2.669 | 80 of 80 | none | 2.660 | pass |
| home sales | 1000 | 0.009 | 0.047 | 0.086 | 0.091 | 80 of 80 | none | 0.089 | pass |
| home accounting | 1000 | 0.005 | 0.027 | 0.031 | 0.033 | 80 of 80 | none | 0.032 | pass |
| run four | 2500 | 0.034 | 0.940 | 1.170 | 1.177 | 80 of 80 | none | 1.165 | pass |
| run twenty | 2500 | 0.174 | 5.031 | 5.051 | 5.064 | 5 of 80 | RPT-007 75 | 5.223 | FAIL |
| home sales | 2500 | 0.020 | 0.527 | 0.739 | 0.751 | 80 of 80 | none | 0.751 | pass |
| home accounting | 2500 | 0.014 | 0.377 | 0.473 | 0.479 | 80 of 80 | none | 0.478 | pass |
| run four | 5000 | 0.068 | 2.422 | 2.771 | 2.782 | 80 of 80 | none | 2.767 | pass |
| run twenty | 5000 | 0.699 | 5.099 | 5.164 | 5.177 | 0 of 80 | RPT-007 80 | 6.016 | FAIL |
| home sales | 5000 | 0.195 | 2.870 | 3.349 | 3.362 | 80 of 80 | none | 3.347 | pass |
| home accounting | 5000 | 0.111 | 0.817 | 2.230 | 2.234 | 80 of 80 | none | 2.230 | pass |
| run four | 10000 | 0.231 | 5.188 | 6.692 | 6.694 | 0 of 80 | RPT-007 80 | 7.359 | FAIL |
| run twenty | 10000 | 1.260 | 5.100 | 6.980 | 6.982 | 0 of 80 | RPT-007 80 | 8.704 | FAIL |
| home sales | 10000 | 0.499 | 3.847 | 4.430 | 4.452 | 80 of 80 | none | 4.430 | pass |
| home accounting | 10000 | 0.454 | 2.613 | 2.881 | 2.891 | 80 of 80 | none | 2.858 | pass |
| run four | 25000 | 0.559 | 5.203 | 5.314 | 5.316 | 0 of 80 | RPT-007 80 | 7.076 | FAIL |
| run twenty | 25000 | 2.754 | 5.057 | 5.104 | 5.105 | 0 of 80 | RPT-007 80 | 7.366 | FAIL |
| home sales | 25000 | 0.526 | 5.224 | 5.364 | 5.370 | 0 of 80 | DEP-003 80 | 9.439 | FAIL |
| home accounting | 25000 | 1.751 | 5.715 | 7.435 | 7.876 | 0 of 80 | DEP-003 80 | 23.379 | FAIL |
Slot caps (stuck loader): {'RPT-007': 16, '5th of one tenant: rate_limited': 1, 'over the process cap: rate_limited': 1}; held after the time limits: 16, after the loads ended: 0, next call: served
Loader error: {'RPT-007': 8, 'DEP-003': 8}; held at end: 0
Load average at end: (10.70751953125, 11.1298828125, 10.107421875)
Verdict against 5.0 s at the concurrent caps: FAIL
```

## 25,000 events again, three repeats
`load_harness.py --events 25000 --repeat 3`

```
Machine: Apple M2 (Mac14,7), 8 cores, 8 GB, macOS-27.2.1-arm64-arm-64bit, Python 3.12.13
Date: 2026-12-24  load average at start: (6.92529296875, 10.7109375, 10.72216796875)
Caps: 4 per tenant, 16 process-wide, time limit 5.0 s; 5 waves of 16 calls per cell; 100 stored reports; repeats: 3
| route | events per tenant | alone | p50 | p95 | p99 | served of calls | refusals | longest slot hold | p95 under limit |
|---|---|---|---|---|---|---|---|---|---|
| list reports | any | 0.005 / 0.004 / 0.002 | 0.022 / 0.039 / 0.026 | 0.041 / 0.112 / 0.047 | 0.047 / 0.114 / 0.057 | 240 of 240 | none | no slot | pass / pass / pass |
| list departments | any | 0.000 / 0.000 / 0.000 | 0.005 / 0.005 / 0.005 | 0.010 / 0.010 / 0.009 | 0.012 / 0.011 / 0.011 | 240 of 240 | none | no slot | pass / pass / pass |
| run four | 25000 | 0.351 / 0.314 / 0.320 | 5.033 / 5.017 / 5.017 | 5.047 / 5.026 / 5.028 | 5.049 / 5.030 / 5.031 | 0 of 240 | RPT-007 240 | 6.249 | FAIL / FAIL / FAIL |
| run twenty | 25000 | 1.715 / 1.539 / 3.743 | 5.025 / 5.075 / 5.060 | 5.050 / 5.141 / 5.097 | 5.057 / 5.149 / 5.101 | 0 of 240 | RPT-007 240 | 7.835 | FAIL / FAIL / FAIL |
| home sales | 25000 | 0.299 / 0.290 / 0.776 | 5.042 / 5.118 / 5.038 | 5.113 / 5.487 / 5.057 | 5.114 / 5.488 / 5.059 | 0 of 240 | DEP-003 240 | 7.717 | FAIL / FAIL / FAIL |
| home accounting | 25000 | 0.304 / 0.122 / 0.133 | 5.005 / 5.007 / 4.410 | 5.203 / 5.043 / 4.930 | 5.206 / 5.049 / 4.936 | 152 of 240 | DEP-003 88 | 8.257 | FAIL / FAIL / pass |
Slot caps (stuck loader): {'RPT-007': 16, '5th of one tenant: rate_limited': 1, 'over the process cap: rate_limited': 1}; held after the time limits: 16, after the loads ended: 0, next call: served
Loader error: {'RPT-007': 8, 'DEP-003': 8}; held at end: 0
Load average at end: (11.60986328125, 12.4013671875, 11.52734375)
Verdict against 5.0 s at the concurrent caps: FAIL
```

## Review points
- H1 (every call failing graded "pass"): fixed. CI cases `test_a_cell_whose_loader_fails_is_invalid_never_pass` and `test_how_a_cell_is_graded`.
- M1: CI cases for FAIL (`test_a_cell_with_a_time_limit_no_call_meets_fails_and_counts_every_refusal`), INVALID (above) and one free slot (`test_a_cell_with_one_slot_left_free_stops_with_an_error`).
- L1: all volumes measured again with every slot held (above).
- L2: the verdict reads "pass, N refused"; `test_how_a_cell_is_graded`, `test_the_exit_code_follows_the_verdicts`.
- L3: the hidden timing is named, `STUCK_LIMIT_S` in `load_harness.py`. It remains a timing dependency.

## Files touched
- `services/operate/tests/readroutes/load_harness.py`: per-call time, grading, `STUCK_LIMIT_S`.
- `services/operate/tests/readroutes/test_load_harness.py`: the new cases.

## Tests run
- `test_load_harness.py`, Python 3.12: 7 of the new cases failed before the change; 28 passed three times in a row after it.
- One-line breakages, each caught: p95 over served calls only (3 failed), other refusals ignored (5), loads let go at 15 slots (1), the H1 rule removed (4).
- The rest of the operate suite was not run locally.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
OPR-046: decide the proposed change in the first log, then measure again on a quiet machine; switch-on stays off.
