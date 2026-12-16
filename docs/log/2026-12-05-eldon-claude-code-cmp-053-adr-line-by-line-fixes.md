# Session log: cmp-053-adr-line-by-line-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code (Opus 5.5)
Plan IDs: CMP-053,CMP-054,CMP-059

## Summary
Applied the 10 change requests from Eldon's line-by-line review of PR #520 (ADR-0093, comment 7434579824, head 56d75eed): items 3, 4, 6, 8, 9, 10, 12, 13, 15, 19.

## Files touched
- docs/decisions/ADR-0093-tenant-upgrade-scheduling.md: hold reason merged into the Hold line (3); canary mandatory (4); advance actor wording (6); `rollback_blocked` alert pointer (8); late joiner between window end and first advance counts as left (9); racing PU-023 loses the step-up, PU-031 retry needs an idempotent consume, duplicate removed (10); hold escalates to the other founder after 48 hours, Q-760 resolved (12); hold entry carries its own reason ref, duplicate removed (13).
- docs/PLAN.md: CMP-054 row gets the reason-ref/step-up-ref/notification text (15), the `rollback_blocked` alert (8) and the 48-hour escalation alert (12); new row CMP-059 so `packupgrade` refuses a general-only schedule (4). CMP-059 is the next free CMP ID across origin/main and open PRs (CMP-055 to CMP-058 are on the GOV-088 PR).
- docs/open-questions.md: Q-760 to Q-762 get the owner, gate and refs cells (5 cells); Q-760 and Q-761 RESOLVED (19, 12).

## Decisions
- Eldon's review decisions: canary mandatory (Q-761), hold escalation to the other founder (Q-760). The 48-hour value is the writer's proposal for Eldon to confirm.
- origin/main not merged: #520 is stacked on #503's branch, which is also 95 commits behind main, so a merge would pull unrelated main changes into #520's diff. ADR-0093 and Q-760 to Q-762 are still free on main.

## Tokens or cost
Unknown.

## Next step
Eldon re-checks #520 and confirms the 48-hour value; CMP-059 after #503 merges; partner review.

## Fixes for Eldon's review at 9e87e010 (appended 2026-12-05)
- High 1: option (a) chosen (Eldon to confirm): roll-back step-up freshness judged once at `rollback` commit; mover checks stored approval presence and binding (ADR-0093 section 6, CMP-047 row). Permanent mover refusals (`compatibilityRange`, `migrationRequired`, target not allowed) end the tenant `rollback_blocked` (option b). Q-792 asks the partner to confirm CMP-044 reads ADR-0071 3.2 freshness at approval.
- Medium 2: `canary_empty` hold (sections 2 and 4, CMP-059 row). Medium 3: section 10 retry only while the window is open, else roll back then a new schedule; cost added to Consequences. Medium 4: compare-and-set on `expected_version` with a race test (section 6, CMP-047, Consequences).
- Lows: 48-hour proposal clause removed (section 10, Q-760); tenant-side `country_pack.pin_changed` from the mover (section 9, CMP-047); alert on `PU-030`/`PU-031` and PLT-015 named in CMP-054 (Item and Depends).
