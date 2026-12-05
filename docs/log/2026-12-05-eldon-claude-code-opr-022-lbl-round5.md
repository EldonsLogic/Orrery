# Session log: opr-022-lbl-round5

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-022

## Summary
Eldon's line-by-line review of PR #472, round 5 (open points at 7131451a): a clock fault no longer replaces a standing cap halt; the cap, the override and its audit count only rows expired at the cutoff; ADR-0091 named as the trust-boundary ADR; an earlier session's log restored.

## Files touched
- services/operate/memory/service.py: `_purge_allowed` split into `_clock_cutoff` and `_cap_allows`; `_purge` intersects ready rows with `expired_ids(tenant, cutoff)` before the cap; `_halt` keeps a standing `cap_exceeded` and tracks a clock fault behind it apart (`_clock_halt`, `SweepResult.clock_halted`); a cap halt clears on "nothing waits" only at a reading not earlier than the one that set it (`_cap_since`); `alert_failed` = a standing reason without a delivered alert; a failed delete after the override keeps the grant and the halt; no second `expired_ids` call when the cutoff is the service reading.
- services/operate/memory/tests/test_memory.py: nine tests (three fail on 7131451a, four more fail on the first round-5 commit 8ebbb61f; 166 memory tests pass).
- The independent review of round 5 found the backward-reading, alert-bookkeeping and delete-failure gaps; all fixed here.
- docs/architecture/tenant-memory.md: cutoff counting, sticky cap halt under a clock fault, ADR-0091 (Proposed, PR #515).
- docs/PLAN.md: OPR-023 admin routes not built until ADR-0091 is Accepted.
- docs/log/2026-12-04-eldon-claude-code-opr-022-cap-floor-zero.md: restored to its 2a91c138 text (logs are append-only, RULES 24). `2026-12-05-...fix-472-recheck-e.md` keeps its template placeholders and lists the 12-04 log as touched; it is not edited (append-only); this note corrects it. The paragraph it had gained, recorded here instead: a standing cap halt retries an undelivered alert on each sweep; `allow_one_purge` is refused (`no_cap_halt`) unless a cap halt stands, and the run that uses the override is audited (`memory.purge_override_used`); `AdminClaims.role` is required; the strict `memory.*` sink is built in OPR-023 after PLT-036.

## Decisions
- Recorded in Eldon's review comment on PR #472; no new ADR (ADR-0091 is in PR #515).

## Tokens or cost
Unknown.

## Next step
Partner re-review of #472; ADR-0091 acceptance (#515) before OPR-023; OPR-024 durable safeguard state.
