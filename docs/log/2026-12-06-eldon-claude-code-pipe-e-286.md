# Session log: pipe-e-286

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5, independent review by fable
Plan IDs: OPR-013

## Summary
Line-by-line delta review of #286 since 5ae05359. A huge int clock reading at settlement raised OverflowError out of _settled_at, so the spend row, hold and overlap mark were never cleared; the isfinite call is dropped (the range check already refuses NaN and inf). Test first (1 failed, then 953 pass).

## Files touched
- services/operate/runtime/schedule.py: settlement reading check.
- services/operate/tests/runtime/test_schedule.py: new test.

## Decisions
- None.

## Tokens or cost
Not measured.

## Next step
Partner re-review of #286. Open, accepted: the run's start reading is not bounded (fails closed), and an honest overrun also audits a clock fault.
