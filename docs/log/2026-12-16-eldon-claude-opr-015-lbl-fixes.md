# Session log: opr-015-lbl-fixes

Date: 2026-12-16
Author: eldon
Tool and model: claude (Opus, worker subagent)
Plan IDs: OPR-015

## Summary
Applied Eldon's line-by-line items 13 and 2 on PR #745: an interrupt in the extra WhatsApp charge no longer skips the `sent` row; the bounded-time sentence says it is not enforced by the service.

## Files touched
- services/operate/channels/service.py: `_record_sent` writes the `sent` row (with its retry and alert path) in a `finally` around the charge; `spend_record_failed` is written whenever the charge did not complete, interrupts included.
- services/operate/tests/channels/test_channels_lost_audit_row.py: test that KeyboardInterrupt or SystemExit in `charge` still writes `sent` and `spend_record_failed`, propagates, and a redelivery is refused as `duplicate` (one send).
- docs/product/opr-015-messaging-channel.md: "(not enforced by the service)" and one sentence on the charge interrupt.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
PR #745 review continues (OPR-015).
