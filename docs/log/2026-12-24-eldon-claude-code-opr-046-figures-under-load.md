# Session log: opr-046-figures-under-load

Date: 2026-12-24
Author: eldon
Tool and model: claude-code (claude-opus-5-6, worker subagent of the coordinator)
Plan IDs: OPR-046

## Summary
Report runs and department homes compute the same figures with much less work, and the metrics now read event times with milliseconds, which both of our event writers stamp. ADR-0126 item 15 (g) stays open: this is a note from a developer machine with a loader in memory.

## Why
- The load measurement of PR #936 failed: at the caps (4 per tenant, 16 process-wide) a 20-metric run passes 5 s from 2,500 events per tenant. The main cost was `strptime`, which takes one lock for the whole process per date; the same metric was also computed again for every repeated entry of a report.
- One event stamped `...59.999Z` made every figure that reads its type refuse with `MET-006`. The event contract (`services/blueprint/events/schemas/envelope.schema.json`, `occurred_at`) allows 1 to 6 decimals; `services/blueprint/events/evstream/build.py:38` and `apps/engine/change_engine/change_engine/adapter/record_events.py:125` write three.

## Files touched
- `services/operate/metrics/registry.py`: a time in the contract's form is read with `fromisoformat`; every other form still goes to `strptime`, so the same odd forms count and the same are refused. The dates read stay with the request.
- `services/operate/metrics/service.py`: an uncached figure is computed once per request and kept on the request's own `EventSnapshot`, together with the definition that made it. The caller, role, parameter and tenant checks are unchanged and run before every answer.
- `services/operate/tests/metrics/test_metrics_one_pass.py`, `test_metrics_event_times.py`: new.
- `docs/product/semantic-layer.md`: one sentence in section 4 and one in section 5.

`reports/builder.py` is untouched (PR #931 is open there).

## Same figures
- First commit against main at 55e8599ed: 60,000 random event sets (doubled ids, also across types; month and day borders; odd and broken dates; wrong currencies; missing fields; mixed roles, parameters, cached and uncached reads), 345,211 outcomes of `get`, `ReportBuilder.run` and the run and home routes. Every figure, count, watermark, `cached` flag, refusal code and route answer is identical.
- Second commit: 60,000 more sets with 30% of the times carrying a fraction, 345,070 outcomes, identical to the old code asked for the same events with the fraction cut off.
- Dates alone, 1,000,000 altered strings (other digits, spaces, signs, leap days, 24:00, seconds 60 and 61, time zones, line breaks, subclasses of `str`, other types): the first commit answers all as before (271,321 accepted, 728,679 refused). The second newly accepts 193,400, each one in the contract's form with a fraction and each read to the exact microsecond; every other string is answered as before.
- The comparison scripts stayed outside the repo.

## Measured
The harness of PR #936 at b26905698, laid over a copy of main (55e8599ed) and a copy of this branch, one after the other in one run. Apple M2 (Mac14,7), 8 cores, 8 GB, macOS 27.2.1, Python 3.12.13, 2026-12-24; the machine was busy (load average 8.5 at the start, 6.4 after the last cell with the limit). One repeat, 5 waves of 16 calls per cell, every wave with all 16 slots taken, time limit 5 s. 95th percentile in seconds:

| route | events per tenant | before | after |
|---|---|---|---|
| run, 4 metrics | 1,000 | 0.90 | 0.11 |
| run, 4 metrics | 2,500 | 2.07 | 0.12 |
| run, 4 metrics | 10,000 | 4.96 | 0.45 |
| run, 20 metrics | 1,000 | 4.23 | 0.10 |
| run, 20 metrics | 2,500 | FAIL, 80 of 80 refused at 5 s (5.66 without the limit) | 0.11 |
| run, 20 metrics | 10,000 | FAIL, 80 of 80 refused at 5 s (22.51 without the limit) | 0.33 |
| sales home | 1,000 | 0.37 | 0.03 |
| sales home | 2,500 | 0.73 | 0.03 |
| sales home | 10,000 | 3.64 | 0.12 |
| accounting home | 1,000 | 0.25 | 0.04 |
| accounting home | 2,500 | 0.29 | 0.03 |
| accounting home | 10,000 | 1.85 | 0.16 |

With the fix every cell served all 80 calls and passed. The values "without the limit" come from 2 waves of the same harness code with the limit out of the way; there the fixed code needed at most 0.34 s in any cell. One single run of 20 metrics at 10,000 events, with no other call: 0.59 s before, 0.02 s after.

The harness spreads its events over ten years and stamps whole seconds; many events in one month cost more.

## Tests run
- New tests written first: four of the first file and eight of the second failed on the code before each change.
- 19 rules broken one at a time on a copy, each one turned at least one named test red (tenant, role, parameters, definition, a caller changing an answer, figures or dates shared between requests, watermark, cached reads, one read per date, one computation per metric, no `strptime` for a usual date, odd forms, decimals, comma, time zones).
- The speed tests count date reads, passes and computations. No test reads a clock.
- `services/operate/tests` in one run, `-n 2`, Python 3.12: 3988 passed, 1 skipped (76 of them new). `services/operate/memory/tests` and `services/studio/tests/test_apphost_reports.py`: 182 passed.
- `check_docs.py`, `check_repo_hygiene.py`, `check_plan_independence.py`, `check_lanes.py` against the merge base, `scan_secrets.py`: passed.

## Looked for the same mistake elsewhere
- `services/operate`: `occurred_at` is read in one place only, `metrics/registry.py`. The department and report routes and the chat's metric tool all go through it, so they are fixed with it. `agentdefs/reminders.py:58` reads a due date without a time; `runtime/schedule.py:541` only writes a time. There is no digest or forecast code that reads event times.
- Outside: `services/discovery/quote/generate.py:92`, `services/control-plane/packupgrade/scheduler.py:111` and `services/blueprint/component_request/pipeline.py:136` also refuse a fraction, but they read stamps their own code writes in whole seconds.

## Found on the way
- `finance.receivables_outstanding` subtracts `payment.created` events, but `payment` is a reserved domain in `services/blueprint/events/schemas/types.json` (since 703848ede), so `build_event` refuses that type with `EVS-TYPE-001`. The engine's writer reports no payments either (`RECORD_ENTITIES`, `record_events.py:27-34`). Read from our own events, receivables would never go down when a customer pays. It belongs to Q-670 (partner lane); no change here.

## Decisions
- None that needs an ADR. The kept figures live on one request's snapshot and end with it; a run still writes nothing to the metric cache (ADR-0126 item 16 (b)).

## Not covered
- No real loader, database, HTTP layer or server; no latency under the item 7 rate limits; more than 10,000 events not measured here.
- The harness is not on this branch: it was laid over copies of main and of this branch from PR #936.

## Tokens or cost
Unknown.

## Next step
OPR-046: review of this PR, then a measurement with a real loader before switch-on.
