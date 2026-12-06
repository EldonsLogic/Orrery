# Session log: opr-027-review-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-027, OPR-028

## Summary
Line-by-line review of PR #559 (Recommended option on every item, items 12 and 16 changed by an independent read) and fixes for the defects it found. Correction to the earlier log: the OPR-027 row stays `doing` (fakes only, route never run under FastAPI, endpoint off); the earlier "row set to done" line is wrong.

## Files touched
- services/operate/agui/updates.py: cursor now `seq.issued.mac`; the MAC covers tenant, subject, surfaces, sorted roles, seq and issue time (JSON, no joined string); cursors expire after `cursor_ttl_seconds` (86400); key must be at least 32 bytes; seq digits widened to 30 so a 19-digit feed seq gives an accepted cursor (D1, D3); each item is checked and framed in a try, so a failing item is dropped with reason `malformed` and the stream goes on (D2).
- services/operate/agui/notifications.py: `clean_text` also drops surrogate, private-use and unassigned characters; `check` does not raise on an unhashable surface (D2).
- services/operate/tests/agui/test_updates.py: failing-first tests for D1, D2, D3, expiry and key length (run against the old code first: all failed).
- docs/PLAN.md, docs/open-questions.md: OPR-028 extended (thread budget, slot release on disconnect, per-tenant sequence or opaque cursor (D4), body cap, tenant_mismatch counter); Q-804.

## Decisions
- None needing an ADR; open design question Q-804.

## Tokens or cost
Unknown.

## Next step
OPR-028 (feed, client, thread budget); partner review of PR #559.
