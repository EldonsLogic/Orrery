# Session log: bpl-047-repair-round

Date: 2026-12-28
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: BPL-047

## Summary
Repair round of #942 after the read of 38f24433 by Claude Sonnet 5.6: joined with `main`, the open Lows closed, the PR text written again.

## Files touched
- Join with `main` at 4fd4b947e. The one conflict, `docs/decisions/INDEX.md`, solved by `scripts/merge_bookkeeping.py`.
- `contracts/tests/test_blueprint_versions.py`: the shape hash leaves out `$id` and `version` at the top of the schema only, and `title` and `description` in schemas only. A nested `$id` changes it now. The pinned hash is the same, because the current schema has no nested `$id`.
- `services/discovery/template_flow/` (Low 2 and 3 of the review of #1099): the correction flow takes `remove` for one case, a VAT number stored in a draft for a country that has none (Qatar, `null` in `registry.json`). The view says `removable` per item. The README says what `editable` and `removable` mean. One new label in English and Arabic.
- ADR-0144 (Proposed): the removal as a consequence, since ADR-0170 decision 5 says such a number can only be seen.
- `docs/PLAN.md` (BPL-047), `docs/architecture/blueprint-versioning.md`, Q-141, ADR-0144: what the founders' answers were. Eldon's side is a general word. The partner answered a question that named 0.1.0 to 0.16.0.

## Decisions
- None taken here. ADR-0144 stays Proposed.

## Left out: the golden exception of the compiler
Moving `cost_price` and `selling_price` to `unmapped` and deleting `GOLDEN_EXCEPTION` reaches the engine adapter, so it is not in this PR. Tried in a copy:
- `CONTRACT_NATIVE_FIELDS` in the adapter's `mapping.py` is pinned to the contract example by `test_the_adapter_table_matches_the_contract`, which goes red when the two fields move.
- With the two rows taken out of that table, `test_sales_rep_cannot_read_native_valuation_rate` goes red ("the native cost field is readable"), and the grant that hides `selling_price` is no longer withheld. The adapter needs its own rule for the two fields first, in the partner's lane and with a security review.
- The practice mapping of the studio and the interview mapping of the evals use the same exception and are refused without it. Rule 8 of `contracts/engine-mapping.md` and ADR-0121 name the exception, so the contract text changes too.

## Tests
- Red first: 5 cases of the shape hash and 23 of the correction flow failed before the change. Four rules of the flow broken one at a time: each turned named tests red.
- On the joined tree with all changes, Python 3.15: `contracts/tests` 1473 passed; `services/blueprint/tests` 6062; `services/discovery/tests` 2804 and 5 expected failures; the accountant view, gap analysis, quote and template flow tests 514; `services/control-plane/tests/blueprintmigration` 90; `scripts/tests` 1548 and 1 skipped.
- `check_docs.py`, `check_repo_hygiene.py`, `check_plan_independence.py`, `check_contracts.py`, `check_lanes.py`, `scan_secrets.py` and `check_no_engine_imports.py` pass. `check_merge_bookkeeping.py` passes for the merge of this round and stays red for b13848536, the older join.
- The author's own security pass: a document nested 3,000 and 20,000 levels deep is refused (`BP-INTERNAL-001`) and does not crash the validator; `main` accepts it in a field's `default`.
- Not run here: the web, engine, evals, studio and operate suites, a real bench.

## For the merge order
#1093 (open) and #942 meet in `services/blueprint/validator/schema_step.py` without a text conflict, but a line of #1093 uses `DEFAULT_SCHEMA_PATH`, which #942 takes out. The validator would then refuse every plan. The PR text of #942 says what the second one changes.

## Tokens or cost
Unknown.

## Next step
- BPL-047: a security review of the new head by a different model (RULES 42), then Eldon's line-by-line read of #942.
- Low 1 of the review of #1099 (a Qatari number that has not 15 digits gets two findings, one of which asks for 15 digits) changes the shape of the contract and needs the next Blueprint version.
- The label "Remove this" in Arabic needs a native reader.
