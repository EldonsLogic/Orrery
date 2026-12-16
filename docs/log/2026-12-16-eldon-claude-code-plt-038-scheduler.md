# Session log: plt-038-scheduler

Date: 2026-12-16
Author: eldon
Tool and model: claude-code (Opus; security review by a Sonnet agent; Opus advisor)
Plan IDs: PLT-038

## Summary
Nightly reconciliation scheduler on fakes: one job per tenant, provider account and module. Each run takes a lease on its chain (tenant and account). A held lease refuses the run as an overlap. A lease lost mid-run is fenced before every append. A missed run is detected from a run ledger and alerted, and that check can run as a watchdog without the scheduler. Thresholds are config with cautious placeholder defaults (founder point 8.1 is still open).

## Files touched
- services/control-plane/reconciliation/scheduler.py: new. `ScheduleConfig`, `Lease` and `RunLedger` ports, `FencedJournal`, `Scheduler` (`enrol`, `due`, `tick`, `check_missed`).
- services/control-plane/reconciliation/fakes.py: `FakeLease`, `FakeRunLedger`.
- services/control-plane/reconciliation/reconcile.py: docstring now points to the scheduler config defaults.
- services/control-plane/tests/reconciliation/test_scheduler.py: new tests, written first. They cover the nightly run per tenant, overlap refused, the lost-lease fence, missed-run alerts and per-tenant isolation.

## Task trail
- Advisor (Opus) on the approach: lease per chain rather than per module, a fence on every append, a run ledger kept outside the journal, a separate missed check. Followed.
- Security review (Sonnet agent), fixed here with tests:
  - H: a clock stepped back hid a job from both due and missed.
  - H: one unreadable ledger row stopped every tenant's tick; enrol could leave a half-enrolled job.
  - M: approvals were not fenced by the lease or the tenant.
  - M: a lost missed-run alert went unreported (now `alert_lost`).
  - L: one module's match cleared another module's aged item on a shared chain (`run_job` now ages its own module only).
- Recorded rather than fixed (real-store requirements, in the scheduler docstring):
  - the fencing token must be enforced inside the append transaction
  - the store must use its own clock and random tokens
  - provider ids appear in alert keys (existing core behaviour; humans need them to act)
  - there is no per-job timeout yet

## Decisions
- None new. Defaults are placeholders: cadence 24 h, missed tolerance 1 h, grace 1 h, skew 5 min, aged alert 24 h, lease 2 h. Founder decision on grace and alert age (record-ownership.md section 8 point 1) still open.

## Tokens or cost
Unknown.

## Next step
PLT-038 still needs:
- a real lease store and a durable run ledger
- tenant time zones for the nightly slot
- the `journal_head` audit entry at the end of a run (SEC-040)
- read-only behaviour under a money kill
- the founder thresholds
