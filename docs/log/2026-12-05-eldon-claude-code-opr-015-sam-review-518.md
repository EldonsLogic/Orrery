# Session log: opr-015-sam-review-518

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-015

## Summary
Sam's two reviews of #518 at 4eb9fa99 (round 1 COMMENT and the Tier 3 security review CHANGES). Fixed with tests first: blocking item 6 (binding `active is True`, finite clock, `verified_at` and `granted_at`, future consent refused), N1 (`consent_id` in audit rows), item 1 (envelope `event_id` plus required `ClaimStore`; redelivery refused as `duplicate`), item 2 (push cost 0 when free, floor 1 for WhatsApp only), item 5 (reservation released when the attempt audit fails), item 7 (cost clamp `whatsapp_max_cost_units`), item 8 (lint: rendered link exactly once, no other scheme, `//`, `www.` or domain-like token, glued or not), N2 (no tenant or user id to adapters), N3 (`AuditSink` protocol; `False` return is a failure), N5 (`granted_by` must equal the user). Docs: design section 13 (N6 not-built items, owed-before list for items 9, 10, 4, N3 retry, N5 text version). New error code `duplicate` in en and ar catalogs (Arabic UNREVIEWED). main merged in. Round 2 (same day, after an independent Opus check and the Fable review): `push_enabled` flag, consent id on every refusal after consent and a missing id refuses, claim released when nothing was sent, WhatsApp-only cost cap with a validated config, NFKC/IPv4 link lint, tenancy and address tests. Operate tests: 975 passed, 1 skipped (channels 159).

## Files touched
- services/operate/channels/{models,ports,service,templates,errors,__init__}.py, services/operate/tests/channels/{fakes,channel_helpers,test_channels,test_channels_review_fixes,test_channels_security_review}.py, docs/product/opr-015-messaging-channel.md, web/app/messages/{en,ar}.json

## Decisions
- A claim is released only when the channel refused before any send; once a send was attempted it is kept (at most once).
- `whatsapp_max_cost_units` = 10 is a placeholder until provider rates exist.

## Tokens or cost
Unknown.

## Next step
Eldon's line-by-line re-check (Tier 3); founders decide whether same-family security review suffices and record the design tier and approval; native Arabic review.
