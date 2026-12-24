# Session log: opr-046-load-harness

Date: 2026-12-24
Author: eldon
Tool and model: claude-code (claude-sonnet-5-6, worker subagent of the coordinator)
Plan IDs: OPR-046

## Summary
Added the load harness ADR-0126 items 7 and 16 ask for and ran it three times. **The 5 s limit does not hold at the concurrent caps** once a tenant has more events than the table below allows, so switch-on condition (g) of item 15 is not met. This is a note from a developer machine, not gate evidence.

## Result
Largest tested events per tenant at which every repeat passed (next size tested failed in every repeat):

| route | passes at | fails at |
|---|---|---|
| run, report of 20 metrics (the most a definition may hold) | 1,000 | 2,500 |
| run, report of 4 metrics | 5,000 | 10,000 |
| department home, sales (3 figures) | 10,000 | 25,000 |
| department home, accounting (1 figure) | 25,000 (largest tested) | not found |

The two list routes read no events and pass. Refusal counting, both caps, the three rate limits and slot return after time limits and loader errors behaved as the ADR says.

## Full output of one command, three repeats
`heavy.py -- python services/operate/tests/readroutes/load_harness.py --repeat 3`. The machine was busy with other jobs (load averages in the output).

```
Machine: Apple M2 (Mac14,7), 8 cores, 8 GB, macOS-27.2.1-arm64-arm-64bit, Python 3.12.13
Date: 2026-12-24  load average at start: (8.54833984375, 8.61376953125, 9.12353515625)
Caps: 4 per tenant, 16 process-wide, time limit 5.0 s; 5 waves of 16 calls per cell; 100 stored reports; repeats: 3

Seconds; a value per repeat, separated by /. alone: one call with nothing else running.

| route | events per tenant | alone | p50 | p95 | p99 | served of calls | refusals | longest slot hold | p95 under limit |
|---|---|---|---|---|---|---|---|---|---|
| list reports | any | 0.007 / 0.005 / 0.005 | 0.006 / 0.010 / 0.006 | 0.054 / 0.037 / 0.066 | 0.063 / 0.089 / 0.095 | 240 of 240 | none | no slot | pass / pass / pass |
| list departments | any | 0.001 / 0.001 / 0.001 | 0.001 / 0.001 / 0.001 | 0.011 / 0.009 / 0.004 | 0.016 / 0.011 / 0.008 | 240 of 240 | none | no slot | pass / pass / pass |
| run four | 1000 | 0.028 / 0.025 / 0.014 | 0.434 / 0.275 / 0.297 | 0.555 / 0.459 / 0.492 | 0.568 / 0.472 / 0.508 | 240 of 240 | none | 0.564 | pass / pass / pass |
| run twenty | 1000 | 0.080 / 0.059 / 0.063 | 2.115 / 2.168 / 1.949 | 2.794 / 2.305 / 2.778 | 2.879 / 2.311 / 2.801 | 240 of 240 | none | 2.852 | pass / pass / pass |
| home sales | 1000 | 0.009 / 0.008 / 0.008 | 0.046 / 0.044 / 0.044 | 0.199 / 0.287 / 0.158 | 0.211 / 0.290 / 0.160 | 240 of 240 | none | 0.289 | pass / pass / pass |
| home accounting | 1000 | 0.006 / 0.005 / 0.005 | 0.019 / 0.024 / 0.021 | 0.041 / 0.088 / 0.091 | 0.054 / 0.094 / 0.098 | 240 of 240 | none | 0.097 | pass / pass / pass |
| run four | 2500 | 0.036 / 0.036 / 0.033 | 0.877 / 0.783 / 1.019 | 1.085 / 1.107 / 1.678 | 1.122 / 1.114 / 1.715 | 240 of 240 | none | 1.696 | pass / pass / pass |
| run twenty | 2500 | 0.170 / 0.233 / 0.192 | 5.006 / 5.009 / 5.005 | 5.048 / 5.052 / 5.014 | 5.058 / 5.092 / 5.028 | 9 of 240 | RPT-007 231 | 5.298 | FAIL / FAIL / FAIL |
| home sales | 2500 | 0.058 / 0.021 / 0.021 | 0.812 / 0.557 / 0.211 | 1.150 / 0.983 / 0.395 | 1.161 / 0.994 / 0.407 | 240 of 240 | none | 1.160 | pass / pass / pass |
| home accounting | 2500 | 0.013 / 0.012 / 0.011 | 0.066 / 0.384 / 0.464 | 0.507 / 0.493 / 0.593 | 0.509 / 0.496 / 0.599 | 240 of 240 | none | 0.598 | pass / pass / pass |
| run four | 5000 | 0.090 / 0.063 / 0.074 | 2.384 / 2.025 / 2.040 | 3.263 / 2.651 / 2.378 | 3.295 / 2.678 / 2.386 | 240 of 240 | none | 3.287 | pass / pass / pass |
| run twenty | 5000 | 0.322 / 0.314 / 0.317 | 5.005 / 5.005 / 5.010 | 5.012 / 5.011 / 5.029 | 5.042 / 5.013 / 5.044 | 0 of 240 | RPT-007 240 | 5.515 | FAIL / FAIL / FAIL |
| home sales | 5000 | 0.040 / 0.040 / 0.039 | 0.780 / 1.068 / 0.980 | 1.508 / 1.331 / 1.603 | 1.521 / 1.357 / 1.610 | 240 of 240 | none | 1.601 | pass / pass / pass |
| home accounting | 5000 | 0.022 / 0.021 / 0.021 | 0.572 / 0.497 / 1.033 | 0.689 / 0.679 / 1.289 | 0.693 / 0.682 / 1.292 | 240 of 240 | none | 1.290 | pass / pass / pass |
| run four | 10000 | 0.134 / 0.145 / 0.130 | 5.009 / 5.010 / 4.441 | 5.043 / 5.015 / 5.009 | 5.050 / 5.015 / 5.012 | 70 of 240 | RPT-007 170 | 6.989 | FAIL / FAIL / FAIL |
| run twenty | 10000 | 0.592 / 0.602 / 0.606 | 5.010 / 5.009 / 5.009 | 5.013 / 5.014 / 5.013 | 5.014 / 5.017 / 5.017 | 0 of 240 | RPT-007 240 | 5.933 | FAIL / FAIL / FAIL |
| home sales | 10000 | 0.100 / 0.081 / 0.083 | 2.497 / 2.763 / 2.393 | 2.762 / 3.073 / 2.612 | 2.785 / 3.076 / 2.661 | 240 of 240 | none | 3.071 | pass / pass / pass |
| home accounting | 10000 | 0.044 / 0.043 / 0.049 | 1.744 / 1.410 / 1.375 | 1.937 / 1.922 / 1.723 | 1.942 / 1.930 / 1.731 | 240 of 240 | none | 1.941 | pass / pass / pass |
| run four | 25000 | 0.346 / 0.312 / 0.316 | 5.012 / 5.012 / 5.011 | 5.121 / 5.042 / 5.080 | 5.151 / 5.058 / 5.095 | 0 of 240 | RPT-007 240 | 6.403 | FAIL / FAIL / FAIL |
| run twenty | 25000 | 1.477 / 1.610 / 1.517 | 5.010 / 5.008 / 5.010 | 5.027 / 5.012 / 5.013 | 5.085 / 5.013 / 5.028 | 0 of 240 | RPT-007 240 | 6.999 | FAIL / FAIL / FAIL |
| home sales | 25000 | 0.213 / 0.191 / 0.196 | 5.029 / 5.018 / 5.023 | 5.121 / 5.023 / 5.031 | 5.125 / 5.030 / 5.033 | 2 of 240 | DEP-003 238 | 7.216 | FAIL / FAIL / FAIL |
| home accounting | 25000 | 0.110 / 0.106 / 0.109 | 3.390 / 3.422 / 3.286 | 3.584 / 3.566 / 3.534 | 3.597 / 3.568 / 3.539 | 240 of 240 | none | 3.596 | pass / pass / pass |

Slot caps (stuck loader): {'RPT-007': 16, '5th of one tenant: rate_limited': 1, 'over the process cap: rate_limited': 1}; held after the time limits: 16, after the loads ended: 0, next call: served
Loader error: {'RPT-007': 8, 'DEP-003': 8}; held at end: 0
Rate limit, runs, one user: {'served': 20, 'rate_limited': 1}
Rate limit, reads, one user: {'served': 60, 'rate_limited': 1}
Rate limit, calls, one tenant: {'served': 600, 'a further user: rate_limited': 1}

Load average at end: (4.482421875, 6.42041015625, 7.7958984375)
Verdict against 5.0 s at the concurrent caps: FAIL
```

## Not covered
- In process only: no HTTP layer, sockets, database or engine. The loader returns a list already in memory and the audit store is in memory, so real figures are higher.
- Event volumes are my choice; neither the ADR nor the code caps a tenant's event count. No real tenant volume is known.
- Five waves of 16 per cell per repeat (80 calls), so p99 is close to the slowest call. 100 stored reports (the list's cap; the code caps no stored count).
- Python 3.12 (CI's version). Not run on a quiet machine or on a server.

## Likely reason
- One event load per request, then a full pass of it per metric: `services/operate/metrics/service.py:83-90`, called once per report entry at `services/operate/reports/builder.py:122-131`. Every pass re-parses each date with `strptime` (`services/operate/metrics/registry.py:44`, reached from lines 75 and 121).
- A definition may name the same metric many times (`builder.py:221` caps entries at 20 and does not ask for distinct ones), and a run does not cache (ADR-0126 item 16 (b)), so 20 entries cost 20 passes.
- The work is pure Python, so the 16 slot threads (`services/operate/readroutes/guards.py:74`) share the interpreter lock and each call waits for the others.
- The deadline is checked only between metrics (`builder.py:129`, `core.py:333-359`), so a slot can be held past 5 s (longest hold in the table).
- A one-off `cProfile` of one 20-metric run at 10,000 events (script outside the repo) put most of the time under `strptime`.

## Proposed change (not made; product code is untouched)
1. In one request, prepare the snapshot once (parse each date once, or replace `strptime` at `registry.py:44` with `datetime.fromisoformat` on the already fixed format, keeping the same refusals) and compute each distinct metric and parameter set once, reusing it for repeated entries. Re-run this harness.
2. Then decide with the figures: a lower process-wide cap (16), or an event volume the switch-on is limited to, or pre-aggregated figures. A cap or limit change needs a new ADR.

## Files touched
- `services/operate/tests/readroutes/load_harness.py`: the harness (script and helpers).
- `services/operate/tests/readroutes/test_load_harness.py`: the fast version for CI, no timing assertions.

## Decisions
- None. Choices inside the harness: event mix and volumes, cold metric cache per wave, pass rule as ADR-0126 item 15 (g) (p95 under the time limit).

## Tests run
- `services/operate/tests` in one run, `-n 2`, Python 3.12: 3922 passed, 1 skipped (includes `test_load_harness.py`).
- `check_docs.py`, `check_repo_hygiene.py`, `check_plan_independence.py`, `check_lanes.py` against the merge base, `scan_secrets.py`: passed.
- After the three measured repeats one line of the harness changed: the stuck-load probe waits 0.25 s instead of 0.05 s before its time limit, so a busy CI machine cannot free a slot early. The latency cells are unaffected.

## Tokens or cost
Unknown.

## Next step
OPR-046: decide the proposed change, then repeat this measurement; switch-on stays off until it passes.
