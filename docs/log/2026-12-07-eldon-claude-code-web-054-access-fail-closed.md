# Session log: web-054-access-fail-closed

Date: 2026-12-07
Author: eldon
Tool and model: claude-code (Sonnet 5.5)
Plan IDs: WEB-054

## Summary
This is the same fail-open class as the PR #585 High, fixed in the same PR per RULES 53 at the coordinator's request. In `access.ts`, `hiddenFields` and `readOnlyFields` treated a tool with no `field_access` (or no map of that kind) as hiding or locking nothing. A tool that exists but lacks the map now covers every field, because the tool contract (`contracts/tool-api.md`) puts `field_access` on every entity tool. A tool that does not exist still has no say, and a role with no entry in a map still has nothing listed. Both functions now return a `FieldSet` (only `has`); every caller already used only `has`, so `exportModel.ts` and `importModel.ts` are unchanged. `optionNameField` dropped its own metadata check, since `hiddenFields` now does it.

## Callers checked
- List (`buildListModel`, link-cell names): no columns, no search hits on hidden values.
- Form (`buildFormModel`): no fields when hidden metadata is missing; every field read-only when the write tool's read-only map is missing.
- Export (`buildExportModel`): the id column only.
- Import (`buildImportPlan`): no fields and the import cannot run.
- With full metadata (the whole fixture), behaviour is unchanged: 673 web tests pass.

## Files touched
- `web/app/src/records/access.ts`, `web/app/src/records/listModel.ts`, `web/app/src/records/records.test.ts`.

## Checks
- Tests first: 2 new tests failed on the old code, then 38/38 records tests pass. Removing the new metadata check fails 4 tests.
- `vitest run` 673 passed; `node --test scripts/*.test.*` 179 passed; `pnpm lint` and `pnpm typecheck` pass.

## Decisions
- Missing metadata means hidden (or read-only) for every field, not an error. This matches deny-by-default in `access.ts`.

## Tokens or cost
Unknown.

## Next step
Partner fix-check.
