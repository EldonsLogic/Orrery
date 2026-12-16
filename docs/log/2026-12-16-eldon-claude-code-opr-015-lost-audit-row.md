# Session log: opr-015-lost-audit-row

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-015

## Summary
OPR-015 slice: an audit row lost after a send attempt (`sent`, `adapter_failed`, `spend_record_failed`) is retried, then alerted through a required `AuditAlert` port, then logged at CRITICAL; never a second send. `Outbound` carries the attempt id as the provider idempotency key. Confirmed on origin/main (f701e754) and open PRs that no earlier work covered it.

## Files touched
- services/operate/channels/service.py: `_write_durable` (retry same row, alert, CRITICAL log), `audit_retries` config, required `alert` port, idempotency key set
- services/operate/channels/ports.py, models.py, __init__.py: `AuditAlert` port, `Outbound.idempotency_key`
- services/operate/tests/channels/test_channels_lost_audit_row.py (new, written first), channel_helpers.py (Rig alert)
- docs/product/opr-015-messaging-channel.md: section 13 status lines

## Decisions
- Idempotency key is the attempt id, not a hash of tenant/user (nothing tenant-linked leaves for the provider). Advisor (Opus) consulted before the approach.

## Tokens or cost
Unknown.

## Next step
OPR-015: receiver behind `AuditAlert` (page + durable replay), back-off between retries, metering-trust note, adapters pass the idempotency key.

## Delegated tasks
- Security review (Sonnet agent, read-only) of the diff: 0 high, 2 medium, 3 low. Fixed: alert must return literal True and differ from the sink (M); retries capped at 10 and sink/alert time bound documented, back-off left open in section 13 (M); extra cost charged before rows (L); incomplete row keeps validated ids (L); BaseException in sink still alerts then propagates, with no false CRITICAL page and the spend_record_failed row still written (L; second issue found by the Opus advisor). Tests added for each.
