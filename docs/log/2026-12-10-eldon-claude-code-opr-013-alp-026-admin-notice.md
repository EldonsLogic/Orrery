# Session log: opr-013-alp-026-admin-notice

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-013

## Summary
OPR-013 slice: a suspended schedule now notifies its tenant's admins (ALP-026) through an injected port with a fake; tenant-scoped, ids and codes only, i18n message key, retried until delivered, never changes the suspension. Tests first (11 new); whole `services/operate` suite passes (2217). Row stays `doing`. Tier 3 (ADR-0064, agent authority).

## Files touched
- services/operate/runtime/admin_notice.py: new `SuspensionNotice`, `AdminNotifier` port, `FakeAdminNotifier`.
- services/operate/runtime/schedule.py: optional `notifier`; `_suspend` queues a notice after deactivation; `tick` sends outside the lock; `pending_notices()`.
- services/operate/tests/runtime/test_schedule_notify.py: new tests (three reasons, tenant isolation, notifier down, no admins, audit down, no notifier, disable/resume silent).
- docs/decisions/ADR-0064-scheduled-agent-authority-and-budgets.md (Proposed): item 9 and the Consequences line.

## Decisions
- ADR-0064 item 9 (Proposed): notice of ids and codes only, sent outside the lock, retried; notifier optional until host wiring. No new audit type (would need `contracts/events.md`).

## Tokens or cost
Unknown.

## Next step
OPR-013: real notifier (PLT-005 admin lookup, channel delivery, i18n strings), owner notification, an audit type for a delivered notice, ALP-025.

## Review round 1 (same session)
- Fixed Eldon item 1 and partner M2: notice retry with doubling back-off (5 min to 1 day), never dropped, bounded logs, one failure per tenant per tick, 2 s send budget per tick; no notifier logs once. Items 2 to 4 and L3/L4: `pending_notices(tenant_id)`, fake dedups per tenant, `SuspensionNotice` validates itself and derives `message_key`. ADR-0064 item 9 and Consequences reworded (next tick that runs, past-event wording, per-recipient idempotence, required notifier at host wiring, catalogue strings, pending alert). 8 new tests.
