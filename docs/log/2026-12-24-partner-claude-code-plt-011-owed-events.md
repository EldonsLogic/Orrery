# Session log: plt-011-owed-events

Date: 2026-12-24
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: PLT-011

## Summary
PLT-011 slice C1a, stacked on #971: usage events and alerts that are owed are kept in the budget store in the same transaction as the charge that owes them (`owed`, migration 0004) and are sent automatically by whichever gateway process comes first, once in the store's terms and at least once at the sink.

## Files touched
- services/gateway/migrations/0004_owed_events.sql: new. Table `owed`; trigger on `hold` that owes a commit's alerts (commit, charge without a hold, replay); trigger on `unsettled` that moves a recorded usage event into `owed`; `commit_owing`, `charge_owing` (the gateway's role loses `commit_hold` and `charge_unreserved`), `claim_owed`, `ack_owed`, `owed_of`. Refuses a database not at version 3. No earlier function replaced.
- services/gateway/budget_store.py: port gains `event`/`owed_by` on commit and charge, `claim_owed`, `ack_owed`, `owed`, `OwedItem`, `CommitOutcome.owed_backlog`; the in-process store does the same under its lock.
- services/gateway/budget_postgres.py: calls the new functions, checks every owed row; N1 of #971 (a refusal logs the driver error's type and code).
- services/gateway/router.py: each commit carries its event and is claimed by the call's operation id; the call acknowledges what it sent, sends a tenant's backlog, and `deliver_owed` sends what is owed (to run on a schedule in slice D). A failed meter write with a built event no longer latches.
- services/gateway/metering.py: `send_event` for an owed event.
- services/gateway/tests: `test_plt_011_owed.py` (both stores), `test_plt_011_postgres_owed.py` (killed processes, two deliverers, lost answer, migration, N3 of #971); helpers and five existing expectations updated where behaviour changed on purpose.
- services/gateway/README.md (budget part), docs/decisions/ADR-0138 (dated text, still Proposed).

## Decisions
- No new founder decision. Design choice recorded in ADR-0138 decision 4 (dated 2026-12-24): an owed event that was built no longer latches its tenant, because it is now sent without a person.

## Tests
- Own PostgreSQL 17.12 container (CI digest, 512 MB), behind the quiet lock, removed at the end.
- Whole gateway suite with PostgreSQL: 836 OK (1 expected failure, as before). Operate gateway tests: 20 passed.
- 22 one-line breaks of the new checks in a scratch copy: 20 caught (one only after a test was added for a deliverer that acknowledged an alert it failed to send); 2 survive as redundant guards (the owed row's tenant checked again in Python; `setdefault` in the in-process store).
- `check_docs.py`, `scan_secrets.py`, `check_repo_hygiene.py`, `check_plan_independence.py` pass in the worktree.
- Second advisor pass: a commit that landed but lost its answer left its event owed after the meter wrote it (a second send with the same id); the router now acknowledges that copy (test added). Whole gateway suite with PostgreSQL: 838 OK.

## Tokens or cost
Unknown.

## Next step
PLT-011 slice C1b (crash charge event and alert, estimate marker), then C2 (durable retry of a failed release; pruning finished unsettled rows), then D (wiring with no cloud).
