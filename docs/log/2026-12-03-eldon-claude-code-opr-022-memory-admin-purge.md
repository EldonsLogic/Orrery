# Session log: opr-022-memory-admin-purge

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-022

## Summary
Part of OPR-022 (Tier 3): memory service admin listing with text withheld and audited reveal (Q-394), purge needing a second clock and a mass-purge cap with alert (Q-395). Row stays `doing`.

## Files touched
- services/operate/memory/service.py, store.py, errors.py: `admin_list`, `admin_reveal`, `store_clock`, purge guards
- services/operate/memory/tests/: fixture passes `store_clock`; memory suite is now 151 tests, all passing
- services/operate/memory/messages.py: plain-language text per refusal code
- docs/architecture/tenant-memory.md: rules updated (halt behaviour, host route requirements, limits)
- docs/PLAN.md: OPR-022 set to doing

## Decisions
- Review of PR 472 (13 changes) applied. Admin calls take an `AdminClaims` object (tenant, actor, role, step-up time) instead of a flag; the service checks tenant and step-up age.
- Purge cap counts rows per 24 hour window; a cap halt is sticky until an operator uses the audited, step-up, one-run `allow_one_purge`. Window totals are in process memory (accepted limit, durable store later).
- Halt alert once per tenant and reason; `MemoryConfig` validates its fields; reveal needs a reason and is limited to 20 per admin per hour; `admin_list` is newest first with `truncated` and `next_offset`; plain messages in `messages.py`. No ADR: all inside the OPR-022 row.
- Round 2 (delta review): operator override expires after 1 hour and is consumed by exactly the next purge run; doc matches the code on how a cap halt clears; new plan rows OPR-023 (human-only host routes) and OPR-024 (durable store and safeguard state); int checks in `MemoryConfig`; doc roles aligned; the real event sink drops `memory.*` types until PLT-036 (log line is the startup signal).
- Round 3 (partner round 2, 2026-12-04): deletion cutoff is the earlier of the service and store clock; the halt stands separately from its alert, a failed alert is logged and retried and `sweep` returns `SweepResult` (pending, halt, alert_failed); `admin_list` and `admin_reveal` accept the `admin` role only; `user_message(code, locale)` has English and Arabic (Arabic needs native review); OPR-023 now depends on PLT-036 and must wire a strict sink; OPR-024 must make the cap check and the delete atomic. Needs decision, not changed here: the ADR for the `AdminClaims` trust boundary (new docs/decisions path), the strict sink code (`runtime/memory.py`, outside this PR) and the `purge_cap_floor` approval (keep 10 or default 0).

## Tokens or cost
Not measured (Sonnet 5.5 sessions for the review changes, round 3 included).

## Next step
Remaining OPR-022 parts, not built: validator checks for assistant text, instructions key and export confirm, department retention (Q-163, Q-164, Q-165; blueprint validator is partner-lane or contract territory, check lanes); durable shared pending and proposal stores (Q-321); durable tenant-scoped idempotency store (Q-613); human-only owner memory endpoint (Q-391) and a DB-backed MemoryStore whose `store_clock` is database time.
