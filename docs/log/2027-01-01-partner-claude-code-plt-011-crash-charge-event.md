# Session log: plt-011-crash-charge-event

Date: 2027-01-01
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: PLT-011

## Summary
PLT-011 part 6 (migration 0010): a charged AI call owes exactly one usage event that fits contract 4 (events.md
0.13.0), the charge a sweep makes at the TTL too. Every usage event of a charge that had a hold names it (`hold_id`),
and `estimate: true` stands where no usable usage came back. The mark that a call is sent keeps the usage event such a
charge owes, and the sweep that charges the hold owes it in the same transaction. Also the count of kept releases: a
reservation's try no longer moves a release back in the sweep's turn (#1253 review, Low). Built on part 5 (#1253).

## Files touched
- services/gateway/migrations/0010_crash_charge_event.sql (new): refuses every version but 9, one transaction. The
  hold keeps `estimate_event`; `mark_sent_owing` checks the event (the tenant's, this hold's, marked, the hold's cost
  and tokens, no cached tokens), marks and keeps it; `owe_estimate_charged` (same signature, sweep only) also owes the
  kept event, stamped with the time of the charge, under its own `event_id`. The login gains `mark_sent_owing` and
  loses `mark_sent`.
- services/gateway/metering.py: `CallUsage.hold_id` and `CallUsage.estimate` (checked), written into the event; the
  meter's own reservation names its hold.
- services/gateway/router.py: the mark carries the estimate event (not buildable: nothing is sent, the hold is freed);
  a timeout, an error after sending and a reply whose usage cannot be read are estimates; every charge with a hold
  names it, the original hold also after its record was pruned.
- services/gateway/budget_store.py: `mark_sent(..., event=)` on the port; `check_crash_event`; the in-process store
  keeps the event and owes it in `sweep()`; a wall clock for its time.
- services/gateway/budget_postgres.py: the mark through `mark_sent_owing`; the role check knows it and refuses a
  database without it; the sweep and the reservations keep their own turn order for kept releases.
- services/gateway/README.md: the usage event of a crash charge (what is kept, how long), `hold_id` and `estimate`,
  upgrade 0009 to 0010, set-up list, the turn order and the waiting time of kept releases, the sentences that waited
  for #1229.
- docs/decisions/ADR-0138: decision 4, the sentences that #1229 and this part made untrue.
- docs/decisions/ADR-0138 decision 4 and services/gateway/README.md, by the coordinator (Claude Opus 5.6, text only):
  the founders' answers to Q-1042, Q-1044 and Q-1046 stand where the texts still called them open, and Eldon's answer
  of 2027-01-01 to the rule about kept releases that failed three times, with its condition (#1253 review, Low).
- Tests: test_plt_011_crash_event.py (new; its store tests also run on PostgreSQL), test_plt_011_postgres_crash_event.py
  (new); the existing suites mark holds with an event, see the crash charge's event beside its alert, and run the
  older gateways' version tests as the gateway of that version; one new test for the kept-release turn.

## Decisions
- The event is kept whole at the mark and stamped at the charge, so a sweep needs no request data and guesses nothing.
- It is owed under its own `event_id`, so a late reply's event of the same hold is owed beside it and never lost.
- A hold marked sent before 0010 owes its alert only: model, tier, purpose and token split were never stored.
- A new function name for the mark, so a gateway of version 9 refuses a version-10 database and never marks a hold
  without its event.

## Checks
See the pull request text for the commands and counts of the final run.

## Tokens or cost
Unknown.
