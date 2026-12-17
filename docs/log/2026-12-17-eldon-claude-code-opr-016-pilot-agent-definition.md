# Session log: opr-016-pilot-agent-definition

Date: 2026-12-17
Author: eldon
Tool and model: claude-code (Claude Opus 5.5, worker subagent)
Plan IDs: OPR-016

## Summary
OPR-016 slice 1: the first pilot agent definition (`receivables_reminder` v1, draft-only), its grant check, run gate with kill switch, and deterministic Arabic and English reminder drafts, tested on a synthetic Odoo-shaped sample for the Qatar pilot lead. The lead's real data stays outside the repo.

## Files touched
- services/operate/agentdefs/: definition JSON, `definition.py` (load, grant check, run gate, kill switch), `reminders.py` (drafts), `i18n/reminders.json`
- services/operate/tests/agentdefs/: 72 tests and the synthetic sample
- docs/decisions/ADR-0130 (Proposed) and INDEX; services/operate/README.md; docs/PLAN.md (OPR-016 doing)

## Decisions
- [ADR-0130](../decisions/ADR-0130-first-pilot-agent-draft-only-receivables-reminder.md) Proposed: role, tools, caps and kill switch chosen as the recommended option on Eldon's criteria (his word in chat, 2026-12-17); Tier 3 review pending.

## Tokens or cost
Unknown.

## Next step
OPR-016 later slices: wire to scheduled runs once OPR-013 lands, grant store and approval flow, review inbox, audit events; native review of the Arabic template.

## Review fixes (Sonnet review of head 38a37324, appended)
- Caps enforced in code: `UsageMeter` port (default `UnreachableMeter` refuses); per-run tool calls, per-day tool calls, rows, runs and drafts metered; a run at the cap is refused; usage recorded.
- `build_drafts` calls `check_run` itself (no skippable gate); session tenant must equal grant tenant; tools pinned to the three; default 14-day expiry via `issued_at`; unhashable tool entry gives a coded refusal; tenant id ASCII only; invoice name and customer id strict pattern, skipped names sanitised.
- Tests 72 to 107. Open: the real usage store comes with the scheduler slice (OPR-013), as ADR-0130 now says.

## Line-by-line fixes (head e404940f, appended)
- `build_drafts` reads the generated Tool API row shape (`id`, `outstanding_amount.{currency,value}`, `state`); the Odoo-shaped test converter now emits that shape, and a new test checks the fields against the generated schemas of the trading-distribution sample blueprint.
- A refused run still records the tool calls already made (per-run and per-day cap refusals).
- ADR-0130 Consequences: atomic reserve, check before read and Tool API counts, rows capped at fetch, field filter on customer reads, drafts after a mid-run kill, row shape and language default.
- Tests: `pytest services/operate/tests` 3375 passed, 13 skipped.
