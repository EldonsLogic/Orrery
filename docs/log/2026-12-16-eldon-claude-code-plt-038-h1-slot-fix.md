# Session log: plt-038-h1-slot-fix

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5 (advisor Opus 5.5)
Plan IDs: PLT-038

## Summary
Round-2 fixes for the partner review of PR #743 (CHANGES at 6013e475): H1 closed with the reviewer's fix (a), plus N1 and N2.

## Brief
From the coordinator: fix H1 fully plus the two new Lows of the round-2 review; the reviewer's failing scenarios become passing tests; change only `services/control-plane/reconciliation/**` (the matching tests in `services/control-plane/tests/reconciliation/` included, since the done criterion needs them) and a new session log; push `plt-038-scheduler` without force.

## Files touched
- `services/control-plane/reconciliation/scheduler.py`: `tick` reads the clock once (`slot_now`) and passes it to `_run`; the due check under the lease, `record_attempt` and `record_success` use it. The lease, the fence, `RunContext.now` and `run_job` keep the real time. Docstrings: the slot rule (N2 and the module text), and `missed_tolerance_seconds` is counted from the slot start, so it must cover the tick's time in the slot plus the whole queue (N1).
- `services/control-plane/tests/reconciliation/test_scheduler.py`: the reviewer's two scenarios (tick 23:00 UTC with t1 taking 70 min; 23:55 with 10 min; six nights, both tenants 6 of 6, run sees the real time, no missed alert at 00:30); a tick across midnight then one after it; a tick listed before midnight skips a job a later tick already ran. The two scenarios failed at 6013e475 and pass now.

## Checks
- `pytest services/control-plane/tests/reconciliation`: 110 passed.
- Security review (RULES 42), Sonnet 5.5, of 9cb66f88: no High or Medium. Lows: (1) two ticks either side of midnight can run a job twice within minutes, findings re-journaled and re-alerted, proposals dedupe by id (documented); (2) a run by a later tick in the next slot covers a job the earlier tick listed (deliberate, tested); (3) a tick longer than a slot uses a stale slot and can run a job again and stamp it back (needs the per-job time limit already required before real collectors); (4) the docstring promise holds only while a tick is shorter than a slot: fixed in the follow-up commit, which also adds the missed-check assertion it asked for. The follow-up changes a docstring and a test only.

## Decisions
- None new. N1 is documented, not changed: with the 1 h placeholder tolerance, a tick at 23:00 UTC (02:00 Riyadh) makes `check_missed` alert on healthy jobs for most of each day. The value is a founder decision (record-ownership.md section 8 point 1).

## Tokens or cost
Unknown.

## Next step
Partner fix-check of round 2; ADR-0031 line-by-line by the partner. Open items in the PLT-038 scheduler log still stand.

## Follow-up: tick overrun
- An independent read (coordinator) found that once real time is two or more slots past the tick's start, `_is_due(key, slot_now)` reads another host's newer attempt as a clock step back, reruns the job and moves the ledger back; a per-job time limit does not bound a whole tick.
- Fix: before each job, `tick` stops and alerts `tick_overran` (no tenant detail) once the real slot is two or more past the tick's slot; the remaining jobs are left to a current tick and `check_missed`. Module docstring corrected. Test `test_a_tick_two_slots_old_stops_alerts_once_and_leaves_the_ledger` failed first, passes now. 111 passed.
- Not covered: a lost `tick_overran` alert is not recorded anywhere (the missed check still alerts on the skipped jobs).
