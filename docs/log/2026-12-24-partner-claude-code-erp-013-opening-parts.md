# Session log: erp-013-opening-parts

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder, coordinator 230); advisor consulted twice
Plan IDs: ERP-013

## Summary
ERP-013 slice 2 builds Q-550 option (a): one opening claim in several parts, with
nothing posted until every part is staged and one overall check has passed. It is
stacked on PR #922 and works offline only. Live use stays refused.

## Files touched
- `apps/engine/change_engine/change_engine/importer/validation.py`: `prepare` split into
  phases (shape and numbers, then DSC-019) with no change in behaviour; `part_header`,
  `stage_part` (a part checked on its own within the per-entity limits, then fingerprinted)
  and `prepare_parts` (every stored part checked again, then one overall check of twins,
  references, balance and reconciliation over the merged rows; twins name their parts).
- `importer/engine.py`: `stage`, `preview_parts`, `apply_parts`, `withdraw_parts` (recorded in `import_claim_withdrawals`); the shared `_write`
  (detail keys count rows over all parts); a one-part opening is refused while a claim
  in parts holds the company.
- `importer/backend.py`: tables `import_claims`, `import_claim_parts` and `import_claim_withdrawals`,
  `claim_parts`, `stage_part`, `withdraw_parts`; `claim_opening` refuses while another claim in parts holds the company.
- `importer/errors.py`: `IMP-PARTS` (Arabic not yet reviewed by a native reader).
- `importer/entry.py`: the part stages pass through the raw-body, identity-first entry.
- `importer/README.md`, `docs/decisions/ADR-0046-...`: the claim text (still Proposed).
  ADR-0045 is unchanged, because slice 1 already holds the Q-551 text.
- `change_engine/tests/test_erp_013_opening_parts.py` (new, 42 tests) and its line in `.github/workflows/tests.yml`.

## Checks
- ERP-013 suites: run results are in the result file. One-part `source_digest` and
  `plan_hash` are pinned to the HEAD e6c521f2 values, and the tests show them unchanged.
- 26 new checks were broken one at a time in scratch copies. Three were at first
  covered only by a second layer, so direct tests were added; each break and the
  test that caught it:
  - 1 header count >=2 -> CAUGHT by test_bad_part_header_is_refused[header2]
  - 2 part name groups refused -> CAUGHT by test_part_with_near_duplicate_names_is_refused
  - 3 claim max_rows -> CAUGHT by test_part_over_the_per_entity_limits_is_refused
  - 4 part meta/position consistency -> CAUGHT by test_overall_check_refuses_parts_out_of_order
  - 5 part pointer -> CAUGHT by test_twin_across_parts_names_parts_and_rows
  - 6 same number other content -> CAUGHT by test_part_for_another_context_or_with_other_content_is_refused[content-IMP-CONFLICT], test_two_stagers_of_one_part_one_wins
  - 7 claim date/currency -> CAUGHT by test_part_for_another_context_or_with_other_content_is_refused[change0-IMP-CONFLICT]
  - 8 claim part count -> CAUGHT by test_part_for_another_context_or_with_other_content_is_refused[count-IMP-CONFLICT]
  - 9 other claim same company -> CAUGHT by test_part_for_another_context_or_with_other_content_is_refused[change3-IMP-OPENING-CONFLICT], test_two_stagers_of_one_part_one_wins
  - 10 staging after posting -> CAUGHT by test_staging_and_withdraw_after_posting_are_refused
  - 11 all parts present -> CAUGHT by test_missing_part_posts_nothing, test_thousand_customers_in_parts_post_once
  - 12 recomputed digest -> CAUGHT by test_part_changed_in_storage_after_approval_is_refused
  - 13 approval hash parts -> CAUGHT by test_thousand_customers_in_parts_post_once, test_withdraw_unlocks_a_refused_claim_and_voids_the_old_approval
  - 14 one-part refused while parts held -> CAUGHT by test_one_part_and_parts_hold_the_company_in_turn
  - 15 claim reference keys -> CAUGHT by test_raw_body_entry_runs_the_part_stages
  - 16 apply_parts confirmed_by -> CAUGHT by test_thousand_customers_in_parts_post_once
  - 17 apply_parts journal retry -> CAUGHT by test_thousand_customers_in_parts_post_once, test_two_callers_at_once_one_wins
  - 18 merged detail index -> CAUGHT by test_process_killed_during_posting_posts_nothing, test_thousand_customers_in_parts_post_once
  - 19 staging refused after posted opening -> CAUGHT by test_one_part_and_parts_hold_the_company_in_turn
  - 20 batch id unique per tenant -> CAUGHT by test_part_for_another_context_or_with_other_content_is_refused[change1-IMP-CONFLICT]
  - 21 store claim_opening vs parts -> CAUGHT by test_one_part_and_parts_hold_the_company_in_turn
  - 22 apply_parts takes the opening claim -> CAUGHT by test_failure_during_posting_leaves_nothing_then_retry_posts[claim_opening]
  - 23 claim needs opening rows -> CAUGHT by test_claim_without_opening_rows_is_refused
  - 24 withdraw refused after posting -> CAUGHT by test_staging_and_withdraw_after_posting_are_refused
  - 25 withdraw only own claim -> CAUGHT by test_withdraw_unlocks_a_refused_claim_and_voids_the_old_approval
  - 26 withdrawal recorded -> CAUGHT by test_withdraw_unlocks_a_refused_claim_and_voids_the_old_approval
- Stop points: between parts and between check and posting (store closed and reopened);
  failures injected in the opening claim, in the middle of the writes and in the journal;
  a process killed with `os._exit` halfway through posting 1,000 customers; two appliers,
  two stagers of one part and two claims for one company racing.

## Decisions
- No new ADR. A claim with no opening rows is refused, so a claim made only of masters cannot hold the company; withdraw unlocks any refused claim.

## Tokens or cost
Unknown.

## Next step
- ERP-013 slice 2b: owner confirmation of near-duplicate names within a part.
- Then slice B, the live adapter, and slice C, the bench evidence. See the result file in coordinator state.
