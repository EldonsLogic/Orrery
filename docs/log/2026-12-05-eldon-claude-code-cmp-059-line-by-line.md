# Session log: cmp-059-line-by-line

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: CMP-059

## Summary
Eldon's line-by-line of #527 (14 items) with an independent review of the Risky items. Restored the 107 main paths the rebuild commit 8c33e324 dropped (partner round 3 High 1), merged main and the #520 head twice (no force), and fixed the review's findings.

## Files touched
- services/control-plane/packupgrade/scheduler.py: a retry that finds the pin on the target is stored `moved` with `confirmed: false`, audited `tenant_move_unconfirmed`, and never counts as the canary test; stored schedules re-checked for the soak values (`soak_too_short`); no move starts after its window ends within a batch; comment "public holidays aside"; merge of #503's docstring.
- services/control-plane/packupgrade/README.md: the new rules; ADR-0093 sections 3 and 6 cited; merge of #503's text.
- services/control-plane/tests/packupgrade/test_packupgrade_canary_lbl.py: 5 tests (written first, 4 failed before the fix); test_packupgrade_soak.py: one-second-above test.
- docs/decisions/ADR-0093-tenant-upgrade-scheduling.md: section 4 gains `soak_too_short` and the unconfirmed-move rule (ADR is Proposed).
- docs/PLAN.md: CMP-059 row scope; the stored-schedule re-check moved out of CMP-054. docs/open-questions.md: Q-798.

## Decisions
- Soak values 24 h and 72 h kept as recorded in ADR-0093 section 2.1; a market with no canary tenant stays refused; one moved canary tenant is the test.

## Tokens or cost
Unknown.

## Next step
Partner re-review of the new head; #520 then #527 merge order.
