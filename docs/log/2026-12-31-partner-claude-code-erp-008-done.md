# Session log: erp-008-done

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-6
Plan IDs: ERP-008, SEC-024

## Summary
ERP-008 (Blueprint roles to engine roles and user permissions) is set `done`. Its last open part, the visible reason in the plan for each record type it withholds from a role with a branch, warehouse or department limit, moves into SEC-024, next to the limits that moved there earlier today. No plan row is added.

## The partner's word
- The card: the text that tells the owner which record types a branch- or warehouse-limited role cannot open (ADR-0039 item 4 class 3) moves with the limits into SEC-024, so ERP-008 closes; recommended: yes; the other option was to build it first inside ERP-008.
- The answer, typed in the coordinator thread on 2026-12-31 at about 17:29Z, verbatim: "A as recommended for the opened cards". Posted as [PR #950, comment 8260981736](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8260981736), point 6.

## Evidence for `done`
- On `main`: ADR-0039 accepted with the scope planner ([#1153](https://github.com/EldonsLogic/Orrery/pull/1153), [#1203](https://github.com/EldonsLogic/Orrery/pull/1203)); the member sync and default deny ([#1207](https://github.com/EldonsLogic/Orrery/pull/1207), [#1212](https://github.com/EldonsLogic/Orrery/pull/1212)); hidden fields never a filter or sort in list requests ([#1214](https://github.com/EldonsLogic/Orrery/pull/1214)). Each was reviewed in its own pull request; the earlier log of today lists what each one holds.
- Not built, and now in SEC-024: the branch and warehouse limits with the list guard that enforces them, and the visible reason. Until then a role with such a limit gets none of its rights, and no role with such a limit is applied to a live tenant.

## Files touched
- docs/PLAN.md: ERP-008 `done`, with the two parts that left it named; SEC-024 takes up the visible reason and its test.
- docs/log/2026-12-31-partner-claude-code-erp-008-done.md: this file.

## Decisions
None new: this records the partner's answer above.

## Tokens or cost
Unknown.

## Next step
SEC-024 carries the limits, the list guard and the visible reason.
