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

## Fix round 1 (coordinator 232)
Builder: Claude Opus 5.5; advisor consulted twice. Points from the round 1 review (Claude Sonnet 5.5) and Eldon's #922 notes.
- H1 closed: one-part `apply` refuses `IMP-CONFLICT` when a staged claim of the tenant holds its batch id
  (`batch_id_staged`, placed after the opening block and before the plan-hash compare, so masters-only
  batches are covered); `withdraw_parts` is refused only when this claim posted (`opening_posted`: tenant,
  company, batch id). The cross-company refusal equals an ordinary reuse in code and text (whole `to_dict`).
  Staging already had the mirror check (one batch id per tenant); now tested the same way.
- L1: `"name_check": "per_part"` in the parts preview only (not in the plan, hashes unchanged); README and ADR text.
- L2: ADR-0046 names withdraw as an addition. L3: named in the README, no code.
- D20: `derived_rate` runs for each stock row at 9 price decimals (UNVERIFIED, bench proof in the posting
  slice); a refusal names the row (`where`, with `parts` in a claim). D19: line-twin text for TrialBalance,
  AR, AP and Stock (Arabic unreviewed). D8: a store that cannot be written gives `IMP-RECOVERY` and closes.
- D4 and D13 left whole for the next slice. Q-946: the three left-out items added, no answer.
- New tests sit in the files CI already runs (`test_erp_013_opening_parts.py`, `test_erp_013_review_fix1.py`).
- One-part digests and plan hashes: unchanged (pinned test passes).
- Breaks, one at a time in one scratch copy (deleted after):
  - H1a apply batch-id check removed -> CAUGHT by test_batch_id_of_a_staged_claim_is_refused_for_another_company_without_saying_why, test_masters_only_batch_under_a_staged_claims_id_is_refused_and_withdraw_still_works[2,3]
  - H1b check moved inside the opening block -> CAUGHT by test_masters_only_batch_under_a_staged_claims_id_is_refused_and_withdraw_still_works[2,3]
  - H1c withdraw back on any journal -> CAUGHT by test_withdraw_is_refused_only_when_this_claim_posted
  - H1d withdraw lookup without company -> CAUGHT by test_withdraw_is_refused_only_when_this_claim_posted
  - H1e withdraw posted check removed -> CAUGHT by test_staging_and_withdraw_after_posting_are_refused
  - H1f staged lookup on the wrong batch id -> CAUGHT by the three H1a tests
  - L1 name_check removed -> CAUGHT by test_preview_of_parts_says_names_are_compared_per_part
  - D20 call removed -> CAUGHT by test_stock_row_whose_price_does_not_give_the_value_back_is_named, test_stock_price_refusal_in_parts_names_the_part_and_row
  - D20 row number fixed at 1 -> CAUGHT by test_stock_price_refusal_in_parts_names_the_part_and_row
  - D20 parts pointer skipped -> CAUGHT by test_stock_price_refusal_in_parts_names_the_part_and_row
  - D20 where dropped in apply recheck -> CAUGHT by test_confirm_and_the_recheck_in_apply_keep_the_named_row (missed at first; test added)
  - D20 where dropped in confirm -> CAUGHT by test_confirm_and_the_recheck_in_apply_keep_the_named_row
  - D20 where dropped in the parts paths -> CAUGHT by test_stock_price_refusal_in_parts_names_the_part_and_row
  - D19 text choice -> CAUGHT by test_twin_lines_of_an_opening_list_get_their_own_text, test_twin_lines_across_parts_get_the_line_text, test_balance_rows_twice_for_one_account_or_party_name_both_rows
  - D8 IMP-RECOVERY removed -> CAUGHT by test_write_protected_store_without_meta_fails_closed
  - D8 close removed -> CAUGHT by test_write_protected_store_without_meta_fails_closed

## Fix round 2 (coordinator 234)
Builder: Claude Opus 5.5; advisor consulted twice. Eldon's line-by-line of #932 (items 26, 50, 12, 33) and our own N1, N2.
- Eldon 26: `stage` refuses `IMP-LIMIT` before storing when the stored parts plus this one exceed `max_rows`,
  counted from the stored part sources inside the same `BEGIN IMMEDIATE` transaction as the store (no new column,
  no migration). A repeat of a stored part still answers `already_staged`; the check in `prepare_parts` stays.
  The rows wrapper of DSC-019 is unwrapped by one shared helper (`dataset_rows`), so a wrapped list counts its rows.
  Two parts sent at once on two connections: one `staged`, one `IMP-LIMIT` (race test).
- Eldon 50: test (a) two tenants with the same company name and batch id; it also closes our N1 (breaking the
  tenant out of `batch_id_staged` or out of `opening_posted` turns it red). Test (b) a posted claim's hash sent
  for Other Co gives `IMP-CONFLICT`.
- Eldon 12: new code `IMP-PARTS-WAITING` with his sentence (Arabic unreviewed), at the one-part apply and at
  staging, only while the waiting set has not posted; a posted opening keeps `IMP-OPENING-CONFLICT`. The batch-id
  refusal (`IMP-CONFLICT`, says nothing) is unchanged. Only a caller of that company and tenant can reach it.
- Eldon 33: `IMP-PRECISION` with `where` gets his stock price sentence (Arabic unreviewed); the code stays.
- N2: one-part `apply` first looks for an exact retry of a posted batch (same user, plan hash, company and source
  digest, journal applied), computing the source digest from phases A and C only, so a stock batch posted before
  the price check answers `already_applied`. Anything else falls through to the old path unchanged (codes recorded
  at HEAD and asserted after: other content gives `IMP-PRECISION` or `IMP-CONFLICT` as before).
- One-part digests and plan hashes: unchanged (pinned test passes; the digest code moved into one shared function).
- Eldon's "Next slice" list (11, 27, the other six tests of item 50, the waiting-set number) is left whole; README names it.
- Tests: ERP-013 suites 715 passed (707 before, plus 8 new tests).
- Breaks, one at a time in one scratch copy (deleted after), all caught:
  - M1 stage limit check removed -> test_part_over_the_per_entity_limits_is_refused, test_row_limit_counts_stored_parts_sent_with_the_rows_wrapper, test_two_parts_sent_at_once_cannot_both_pass_the_row_limit
  - M2 limit also counts a repeat -> test_part_over_the_per_entity_limits_is_refused
  - M3 stored rows ignored -> the same three as M1
  - M4 wrapper counted with len(dict) -> test_row_limit_counts_stored_parts_sent_with_the_rows_wrapper
  - M5 prepare_parts limit removed -> test_part_over_the_per_entity_limits_is_refused
  - M6a apply: posted gate dropped -> test_posted_opening_in_parts_keeps_the_opening_conflict
  - M6b stage: posted gate dropped -> test_posted_opening_in_parts_keeps_the_opening_conflict
  - M6c never WAITING -> 4 tests (the three Eldon named plus test_waiting_set_has_its_own_sentence_and_tells_other_companies_nothing)
  - M7 WAITING at the batch-id refusal -> the three H1 tests
  - M8 tenant out of batch_id_staged -> test_two_tenants_with_the_same_company_and_batch_id_keep_their_claims_apart
  - M9 tenant out of opening_posted -> the same test
  - M10 apply_parts company check removed -> test_posted_claim_hash_sent_for_another_company_is_refused
  - M11 stock price sentence removed -> test_stock_price_refusal_has_its_own_sentence
  - M12 to M15 N2 shortcut removed, its user gate, its plan hash and its digest compare -> test_exact_retry_of_a_stock_batch_posted_before_the_price_check_is_already_applied
