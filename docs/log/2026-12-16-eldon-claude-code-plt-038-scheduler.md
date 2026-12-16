# Session log: plt-038-scheduler

Date: 2026-12-16
Author: eldon
Tool and model: claude-code (Opus; security review by a Sonnet agent; Opus advisor)
Plan IDs: PLT-038

## Summary
Nightly reconciliation scheduler on fakes: one job per tenant, provider account and module. Each run takes a lease on its chain (tenant and account). A held lease refuses the run as an overlap. A lease lost mid-run is fenced before every append. A missed run is detected from a run ledger and alerted, and that check can run as a watchdog without the scheduler. Thresholds are config with cautious placeholder defaults (founder point 8.1 is still open).

## Brief and models (ADR-0031 condition 4, ADR-0102)
- Prompted by Eldon's coordinator session (Claude Opus 5.5) as a subagent. The first brief's text was not kept (UNVERIFIED); the coordinator log only records that PLT-038 was started as an Opus row session on 2026-12-16. In short, as the work shows:
  - Build the next PLT-038 slice after #692: the nightly scheduler on fakes (record-ownership.md sections 6.3 and 8). Keep thresholds open for the founders.
  - Work on branch `plt-038-scheduler`; commit, push and open a PR; state its tier.
- Round-1 brief (partner review): fix every finding of sayegh9's review at 771861b4 inside this PR. Change only the PR's files and its log. No new plan rows, no Docker. Run one security review with a different model before pushing. Call the advisor at most once. Never push main, force-push, merge or post a review or comment.
- Author: Claude Opus 5.5 (Claude Code). Advisor: the Claude Code advisor tool (Opus, from `"advisorModel": "opus"`; exact version not shown, UNVERIFIED). It only commented. It was called once in each round.
- Security review: a Sonnet agent (Sonnet 5.5) in each round.

## Files touched
- services/control-plane/reconciliation/scheduler.py: new. `ScheduleConfig`, `Lease` and `RunLedger` ports, `FencedJournal`, `Scheduler` (`enrol`, `due`, `tick`, `check_missed`).
- services/control-plane/reconciliation/fakes.py: `FakeLease`, `FakeRunLedger`.
- services/control-plane/reconciliation/reconcile.py: the docstring points to the scheduler config defaults; `run_job` ages only its own module's journal entries (shared chain); `run_nightly` says `Scheduler.tick` replaces it.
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

## Round 1: partner review (sayegh9, CHANGES at 771861b4)
Fixed at 51ebd734, 1927d76f with tests, each written to fail first; 13 guard removals in a scratch copy were each caught by a test:
- H1: a job is due once per slot (cadence from the epoch, UTC day), not 24 h after its last start. The slot is derived from the recorded attempt time. `tick` must be called at least once per slot.
- M1: `_run` checks again under the lease that the job is due (`not_due`). M2: an unreadable row now fails that job and alerts before the collector runs.
- M3: the collector gets the state only, not a journal.
- M4: a per-job time limit and a separate-process missed check are recorded as requirements before real collectors.
- M5: one test per listed guard. M6: brief added above. L8: files line corrected.
- L1: port says enrol keeps the first time. L2: job removal listed as not built. L3: lost alerts no longer stop the job's journal; the run ends `failed_alert_lost` with no success recorded.
- L4: `BaseException` is contained per job; `KeyboardInterrupt` still stops the tick. L5: malformed ledger keys alert `run_ledger_invalid` with no content. L6: grouping repeated alerts is left to the alert service. L7: `run_nightly` is marked as replaced; removing it needs `test_reconciliation.py`, outside this PR.
- Security review (Sonnet 5.5) of 771861b4..51ebd734: High, `check_missed` used 24 h plus tolerance, so a whole skipped night could go unalerted. It is now slot-based. Medium, a same-slot attempt a second ahead re-ran the job. It is now not due, and the clock is read again under the lease. Low, a bad `last_success` was echoed into the alert; `since` is now an int or None. All three were fixed in 1927d76f with tests.
- The re-check of 1927d76f (same Sonnet 5.5 agent) found no High or Medium. Low: two hosts with skewed clocks near midnight could run a job up to three times. Fixed in this round's last code commit: an attempt in the next slot is not due, and one two or more slots ahead still is. Low, recorded only: a never-run job counts its enrolment slot as covered, so a lost first-run alert is unflagged if the next run succeeds within the tolerance.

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
- before real collectors: a time limit per job, and `check_missed` in its own process
- removing a job and `run_nightly` with its tests
