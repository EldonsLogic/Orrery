# Session log: web-054-list-view-leak

Date: 2026-12-07
Author: eldon
Tool and model: claude-code (Sonnet 5.5)
Plan IDs: WEB-054

## Summary
This fixes the Medium from the partner's 15:12 UTC review of PR #585, fixed in the same PR per RULES 53 with the coordinator's go-ahead. `listModel.ts` `display()` labelled a linked record with its first string field and ignored the target's hidden fields, so a hidden name reached list cells, search, sort and counts. `optionNameField` moved from `formModel.ts` to `listModel.ts`, because formModel already imports from listModel and the reverse would make a cycle. `display()` now uses it, so list cells follow the same fail-closed rule as the dropdown.

## Files touched
- `web/app/src/records/listModel.ts`: `optionNameField` (moved, unchanged), `display()` uses it.
- `web/app/src/records/formModel.ts`: imports `optionNameField` from listModel.
- `web/app/src/records/records.test.ts`: a new list test covers the name hidden on list and on get, multi-role, missing `field_access` on list and on get, no list tool, search and sort.

## Checks
- Tests first: the new test failed on the old code (1 failed, 34 passed), then 35/35. Full `vitest run` 670 passed; `pnpm lint`, `pnpm typecheck` pass.

## Decisions
- A list cell now prefers a `_name` field, like the dropdown and the detail view; before, it took the first string field. The fixture is unchanged because `customer_name` comes first anyway.

## Open
- Reported, not fixed: `access.ts` `hiddenFields` treats a missing `field_access` as "nothing hidden" for an entity's own fields (form and list). This is the same class as the High; it is outside this review's findings.

## Tokens or cost
Unknown.

## Next step
Partner fix-check.
