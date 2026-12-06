# Session log: recheck-d-507

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: SEC-030

## Summary
Eldon's re-check item 12: `Tamperer.set_anchor` added (protocol and fake); the non-canonical, deep and float body tests now move the anchor too, so only the body check can refuse them (mutation: with the body check off, 5 tests fail). The five ADR-0092 2.6 vectors are added to `conformance.KNOWN_ANSWERS` (hashes match the ADR). Not done: the copy-to-another-tenant test (ADR-0092 2.6 note) and the shallow-copy re-check; both left for SEC-008.

## Files touched
- services/control-plane/auditstore/conformance.py, fake.py

## Decisions
- None.

## Tokens or cost
Not measured.

## Next step
SEC-008: copy-to-tenant test.
