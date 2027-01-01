# Session log: plt-011-crash-charge-event

Date: 2027-01-01
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: PLT-011

## Summary
PLT-011 part 6 (migration 0010): a charged AI call owes exactly one usage event that fits contract 4 (events.md
0.13.0), the charge a sweep makes at the TTL too. Every usage event of a charge that had a hold names it (`hold_id`),
and `estimate: true` stands where no usable usage came back. The mark that a call is sent keeps the usage event such a
charge owes, and the sweep that charges the hold owes it in the same transaction. Also the count of kept releases: the
sweep and the reservations keep separate turn orders (#1253 review, Low). Built on part 5 (#1253).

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

## Fix round 1 (first read of #1268, one Medium and five Low)
- M1: the kept event's `event_id` must be a ULID (the same rule in both stores), and a unique index on it refuses a
  second hold keeping the same id while the first hold's row lasts; the mark checks and keeps the event before it
  takes the layer locks, so a mark waiting on that index never holds a layer a sweep needs. The in-process store keeps
  the same rule for as long as the other hold's record lasts.
- L1: token counts and the cost are whole numbers written as digits in both stores; tests for the counts below zero,
  the number and object types, PUBLIC's rights and the cleanup of a kept release's turn.
- L2: an estimate's usage event (the mark, a timeout or error after sending, an unreadable reply) carries the hold's
  cost (`CallUsage.held_cost_micro_usd`), in the event and in the meter's record, also after a price change.
- L3, L4: README and ADR-0138 wording (what the kept event holds, the founders' answers with their dates and comment
  ids, which `code` call has no hold).
- The kept event is at most 256 KiB of JSON text (both stores); an honest event stays far below it.
- Files: 0010, budget_store.py, metering.py, router.py, README.md, ADR-0138, tests (crash event, PostgreSQL crash
  event, late release).

## Checks
See the pull request text for the commands and counts of the final run.

## Tokens or cost
Unknown.
