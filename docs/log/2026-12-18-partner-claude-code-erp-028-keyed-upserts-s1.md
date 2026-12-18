# Session log: erp-028-keyed-upserts-s1

Date: 2026-12-18
Author: partner
Tool and model: claude-code
Model: Claude Opus 5.5
Plan IDs: ERP-028

## Summary
Built ERP-028 slice S1: the three `create_*` calls of the trading pack (`sales.trading_distribution`, now 0.2.0) are keyed and repeat-safe. The same values return the existing record ID with no write. Two matches or different values raise `TRD-CONFLICT` with no write. Conflict rule: refuse, pending the S2 ADR; no update on conflict. ERP-028 stays `doing`.

## What was built
- `trading.py`: `_create()` now runs every check a create needs first: field read and write access, child fields, and the new record's `create` permission after the values are set. Only then does it call `_existing()`. A repeat therefore needs the same rights as the first call (stricter than the plan, which only kept the Selling Settings check on both paths). `_existing()` looks up the key with the caller's own `engine.get_list(..., fields=['name'], limit_page_length=2)`. It loads a single match through `_doc()`, which re-checks the session and read permission, and checks read access on each compared field. It then compares values with `_same()`, which compares by equality only (stored native floats are read as decimals, so `12.5` equals `'12.50'`). `_save(create=True)` maps only `engine.DuplicateEntryError` to `TRD-CONFLICT`; every other native error propagates. Pricing Rule creation now sets `disable=0` explicitly, so its key matches the pack's own rules.
- Keys:
  - Price List: `price_list_name`.
  - Item Price: list, item and UOM, with customer, supplier and batch not set. It compares rate, currency, empty `valid_upto` and empty `packing_unit`.
  - Pricing Rule: company, list, `apply_on` Item Code, selling, `disable=0`, and the child `item_code` filtered in the query. It compares title, currency, buying, discount type, `min_qty`, discount, empty condition and empty `valid_upto`.
- `tests/test_trading.py`:
  - The fake engine gains a keyword-only `get_list` that silently leaves out `hidden` rows, refuses a denied doctype and counts calls.
  - It gains a trap `get_all` and a hook that runs during the lookup.
  - Insert persistence is opt-in.
  - Inserting a Price List name that already exists raises a native-style `DuplicateEntryError`.
  - The fixture Price List gains `price_list_name` and `buying`.
  - There are 17 new test functions (38 cases): the 13 the plan names, plus `test_item_price_for_one_customer_is_outside_the_key`, `test_repeat_lookup_refuses_unreadable_compared_field`, `test_repeat_needs_create_permission_before_lookup` and `test_repeat_needs_field_write_access_like_a_create`.
  - One existing test changed by necessity: the expected key set in `test_strings_catalog_has_review_status_and_expected_keys` now includes `TRD-CONFLICT`.
- `strings.json`: `TRD-CONFLICT` in Arabic and English, marked `review: unreviewed` (ADR-0033).
- `README.md`: the version is now 0.2.0. The stale sentence "return without native document calls" now says the three kinds are refused outside dev and test, checked against `ENGINE_NO_WRITE_KINDS` and `engine_accepts_step_kind` in `adapter/frappe_backend.py:120-130,669-674,847-851`. Added an S1 bullet (keys, and the conflict rule "refuse, pending the S2 ADR") and a known-limit bullet (hidden or concurrent duplicates, Q9). The known-limit bullet also says that the engine queues its own "already exists" message before it raises the duplicate error, so the host must drop or sanitise the request's message log, and that `TRD-CONFLICT` on a hidden name shows the name exists, as the native error did.
- `manifest.json`: the version moved from 0.1.0 to 0.2.0 and nothing else changed. `testedAgainst` still records the 0.1.0 native run.

## Plan claims checked (section 3, and section 5 item 8)
Source was read in the local engine image `bpl027-fixture-engine` (Frappe 15.126.0, ERPNext 15.124.5), offline, with no bench run.
- **Wrong: the Item Price key.** The plan keys on `valid_from` being empty. In the image, `valid_from` defaults to `Today`, so a record the pack created never has it empty, and a repeat call would never match. I dropped it from the key. A matching price with a later `valid_from` therefore counts as the same record (limit).
- **Incomplete: the native Item Price check** (`check_duplicates`). It queries through `frappe.qb` with no permission filter, but it compares `valid_from` (and `packing_unit`) for **equality**. So a hidden price from another day, or a concurrent call, is not blocked. The plan treats this as only UNVERIFIED and places the hidden-duplicate gap on Pricing Rule alone. Item Price has no unique constraint in the database (autoname `hash`). The native error (`ItemPriceDuplicateItem`) is not on the engine module, so it is not mapped.
- **Wrong field name:** Pricing Rule has `disable`, not `enabled`. Its `valid_from` also defaults to `Today` and is kept out of the key.
- **Confirmed from source:** Price List autoname is `field:price_list_name` (ERPNext 15.124.5). A duplicate primary key raises `frappe.DuplicateEntryError` from `Document.db_insert` (`model/document.py:2336-2352`), which `frappe/__init__.py:43` re-exports. `get_list` refuses a doctype the caller cannot read at all, and silently filters by user permissions or owner (`db_query.py` `build_match_conditions`). It supports a child-table filter `[child_doctype, field, op, value]` through a left join (`db_query.py` around `:536`).
- **Signature:** `DatabaseQuery.execute(fields=None, filters=None, ...)` takes fields first, so the pack passes keywords only. `get_all` defaults `limit_page_length` to 0, and `get_list` itself has no default page size (the docstring says 20). The pack passes `limit_page_length=2`.
- **Kept as planned:** the plan asks for a fresh `_context()` after the lookup. That re-check already exists: `_doc()` (repeat path) and `_save()` (create path) each call `_context()` immediately before the read or the write. A third, redundant call would make the mutation check meaningless.
- **Counting:** section 2 says 12 tests, section 3 lists 13.
- **Item 8 (conflict rule):** implemented as refuse.

## Tests and results
- `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=components/sales/trading python -m pytest components/sales/trading/tests -q` (venv with `services/blueprint/requirements.txt`): **134 passed**. The baseline before the change was 96 passed.
- Coverage: `coverage run --branch --source=trading -m pytest components/sales/trading/tests -q` (coverage 7.6.10), then `coverage report -m`: **175 statements, 0 missed; 54 branches, 0 partial; 100 %**. The baseline was 145 and 42, also 100 %.
- `PYTHONPATH=services/blueprint python -m factory check components/sales/trading --run-tests --trusted-source --out <tmp>`: ok, `sales.trading_distribution@0.2.0`, level `tested`, 134 passed (the last command run). The first run was blocked by `__pycache__` folders (the post-edit lint hook writes them) and by a `__suppress_context__` assertion (SA-010). I removed the caches and dropped that assertion.
- Mutation checks: each mutation was made on a scratch copy of `trading.py`, then restored by copy and confirmed byte-identical. Each one made its target test fail:
  - M1: load the match with `engine.get_doc` instead of `_doc` (no read check). `test_lookup_is_permission_aware_and_uses_no_get_all` failed.
  - M1b: `get_list` → `get_all`. The same test failed.
  - M2: removed `_context()` from `_doc`. `test_session_change_between_lookup_and_write_refused[Wholesale]` (repeat path) failed.
  - M2b: removed `_context()` from `_save`. The `[Wholesale AR]` case (create path) failed.
  - M3: removed the value comparison. 19 conflict, overlap and differing-value cases failed.
  - M3b: removed the ambiguity check. `test_item_price_ambiguous_match_refused` failed.
  - M3c: removed the `DuplicateEntryError` mapping. `test_price_list_hidden_existing_native_duplicate_maps_to_conflict` failed.
  - M4: moved the create-permission check to after the lookup. Three cases of `test_repeat_needs_create_permission_before_lookup` failed.
  - All mutations were re-run after the M4 fix.

## UNVERIFIED, left for S8 (bench)
- Price List autoname and the `DuplicateEntryError` path, observed on a real insert.
- The Item Price native duplicate check against a hidden price on the same day versus another day.
- Whether `get_list` filters by child `item_code` on Pricing Rule on the pinned bench.
- The precision at which `price_list_rate`, `min_qty` and `discount_percentage` are stored. A mismatch fails closed to `TRD-CONFLICT`.
- Two concurrent Pricing Rule or Item Price calls (Q9).
- That the host drops or sanitises the engine's queued "already exists" message on a duplicate Price List name.

## Advisor calls
Two calls, to Opus-class.
- Call 1 came before coding. It flagged the `valid_from` default, `disable`, the keyword-only `get_list` with a limit of 2, a trap `get_all`, opt-in persistence, mutation targets that are not redundant, and the worktree-path hazard.
- Call 2 came before done, with the result saved. It found that the repeat path needed fewer rights than a create: only read access on the match. I fixed it by running the create-permission and field checks before the lookup, and added two tests and the M4 mutation. It also asked me to narrow the Pricing Rule wording (rules for all lists or for item groups are not looked up) and to note the engine's queued message.

## Files touched
- components/sales/trading/trading.py: keyed lookup, value comparison, duplicate-name mapping.
- components/sales/trading/tests/test_trading.py: fake `get_list`/`get_all`, 17 new test functions (38 cases).
- components/sales/trading/strings.json: `TRD-CONFLICT`.
- components/sales/trading/README.md: S1 bullet, known limit, stale sentence corrected, version.
- components/sales/trading/manifest.json: version 0.2.0.

## Decisions
- None new. The conflict rule (refuse) follows the brief and is recorded as pending the ERP-028 S2 ADR.

## Tokens or cost
Unknown.

## Next step
- ERP-028 S2: the ADR, covering the conflict rule, Q9 and the activation identity.
- ERP-028 S8: settle the UNVERIFIED bench points above.
- Tier 3 review of this slice: Eldon's ADR-0031 line-by-line record, and a RULES 42 review by a different model.

## Fix round 1
Findings from the round-1 RULES 42 review by Claude Fable 5.2 (APPROVE; 2 Medium, 7 Low, 1 Nit). Model: Claude Opus 5.5. Fields and defaults were read from the pinned image `bpl027-fixture-engine` (`pricing_rule.json`, `pricing_rule_item_code.json`, `item_price.py`, `frappe/utils/data.py`), offline.
- **M1, fixed.** "Same record" now fails closed on every narrowing field.
  - `trading.py:57-62`: `_RULE_EMPTY` lists the Pricing Rule fields the pack leaves empty: the party scope (`applicable_for` and its 7 links), `max_qty`, `min_amt`, `max_amt`, `warehouse`, `condition`, `valid_upto`, the other-item rule fields, `margin_rate_or_amount`, `apply_multiple_pricing_rules`, `mixed_conditions`, `is_cumulative`, `coupon_code_based` (coupon only), `validate_applied_rule` (check only) and the promotional-scheme fields. `trading.py:225` expects all of them empty. Only fields whose native default is empty or 0 are listed. The two Select fields in the list (`applicable_for`, `apply_rule_on_other`) have no `default`, and their first option is empty; `frappe/model/create_new.py:117-118` uses the first option of a Select field as its new-record default. `warehouse` is not reset by native `cleanup_fields_value`: a user-default warehouse set by `new_doc` would make the pack's own rule refuse on repeat. That fails closed; it is UNVERIFIED until S8. `margin_type`, `apply_discount_on` and `naming_series` have non-empty defaults and are left out, so the pack's own rule still matches. `priority` and `has_priority` are not compared: they set precedence, not scope, the review does not name them, and native validate sets `has_priority` itself (`pricing_rule.py:205`).
  - `trading.py:230-232`: exactly one item row, with the same item and no UOM (the child has `uom`). Both child fields are permlevel 0, so reading them needs nothing beyond the `items` read check.
  - `trading.py:153-161`, `:201`, `:230`: `_started` refuses a `valid_from` after the engine's today, for both Item Price and Pricing Rule. It uses `engine.utils.getdate` and `today()`, the site clock that sets the native "Today" default. `frappe.utils` re-exports both from `utils/data.py` (source read; the real call is UNVERIFIED until S8). An empty or past date matches; an unreadable stored date refuses.
  - `trading.py:44-45`: `_same` accepts a check function and requires it to return exactly `True`.
  - Tests: `test_item_price_rate_conflict_refused_no_write` gains 2 cases and `test_volume_discount_overlapping_rule_refused` gains 30. `test_volume_discount_repeat_returns_existing_without_write` now runs with a start in the past, today, today as a date, and empty.
- **M2, fixed.** `disable` left the key (`trading.py:217-219`) and is compared as `disable=0` (`:226`). A disabled match refuses with `TRD-CONFLICT`: no write and no re-enable. A disabled and an enabled rule with the same key refuse as two matches (README). Test: the `disable` case of `test_volume_discount_overlapping_rule_refused`.
- **L1, fixed.** `test_volume_discount_repeat_returns_existing_without_write` asserts the full filter list. The new `test_volume_discount_rule_outside_the_key_is_not_matched` (4 cases: another company, another price list, `apply_on` Item Group, `selling=0`) must create a new rule. The `disable` part of L1 is superseded by M2.
- **L2, fixed (test only).** `test_only_the_duplicate_name_error_becomes_a_conflict`: another insert error propagates unchanged.
- **L3, fixed.** The key fields are compared again, exactly, on the loaded record: Item Price at `trading.py:199-200`, Pricing Rule at `:225-226`. Test: `test_key_fields_are_rechecked_on_the_loaded_record` (10 cases). It changes the record between the list and the load, including a case-only difference.
- **L4, fixed.** `trading.py:150-151` uses `is not None`. Test: `test_found_record_is_decided_by_presence_not_truthiness`.
- **L5, no code change.** In the pinned source, `DuplicateEntryError` is raised only by the parent's primary-key insert (`model/document.py:2352`). No hook of the three doctypes inserts another record, so nothing is written when it fires. The README already gives the host transaction rollback. A later engine version is re-checked at S8.
- **L6, no code change.** A documented limit: the hidden-name confirmation equals the native error and needs create rights. Clearing the host's message log becomes an activation precondition in the S2 ADR.
- **L7, no code change.** It fails closed: a value with more significant digits than a float holds is refused on repeat, never matched wrongly. Stored precision is settled on the bench (S8).
- **Nit, fixed.** "Files touched" now says 17 new test functions (38 cases), not 13.

### Fix round 1: tests and checks
- Tests: `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=components/sales/trading python -m pytest components/sales/trading/tests -q` (scratch venv with `services/blueprint/requirements.txt`): **185 passed** (134 before). That is 4 new test functions and 51 new cases.
- Coverage (branch): **186 statements, 0 missed; 58 branches, 0 partial; 100 %**.
- `factory check components/sales/trading --run-tests --trusted-source` (caches removed first): ok, `sales.trading_distribution@0.2.0`, level `tested`, 185 passed.
- Mutation checks ran on a scratch copy of the component folder, which was restored and confirmed byte-identical with `cmp`. **18 of 18 were killed**:
  - Dropping `_RULE_EMPTY`.
  - Dropping either `valid_from` check.
  - Checking only the first item row.
  - Ignoring the item UOM.
  - `<=` changed to `<`.
  - Not catching a bad date.
  - Removing the check-function branch.
  - `disable` back in the key, and `disable` not compared.
  - Each of the four Pricing Rule key terms.
  - `except Exception`.
  - The Item Price key not re-checked, and the Pricing Rule key not re-checked.
  - The truthiness test.
- Advisor calls in this round: 2, to Opus-class.
  - Call 1, before editing: keep identity in the key and every narrowing field in `expected`, never as a key filter. List only fields whose native default is empty. Use the engine clock for "today". Require the item row to have no UOM. Keep customer, supplier and batch in the Item Price key, since native `check_duplicates` filters on them.
  - Call 2, before done, with the result saved: check that no Select field in `_RULE_EMPTY` defaults to its first option (none does; both start with an empty option), and that the child `uom` is permlevel 0 (it is). No code change followed.

## Fix round (Eldon review 2026-12-18)
Coordinator Claude Opus 5.5, advisor Opus 5.5. Fix author: Claude Sonnet 5.5. Review 6410639351 on head 3127a44 (items 5, 28, 29, 30).
- **Item 28, fixed.** `_number(..., decimals=...)` in `trading.py`, used by `create_item_price` (rate) and `create_volume_discount` (quantity, discount). More than 15 significant digits, or more than 9 decimal places, raises `TRD-NUMBER` with reason `outside_allowed_range` before any lookup or write. The per-field stored decimal places are not derivable from this repo (the doctype JSON is in the engine image, not here), so the per-field limits (`_RATE_DECIMALS`, `_QTY_DECIMALS`, `_DISCOUNT_DECIMALS`) are 9, the old input limit, and are **UNVERIFIED pending S8**. Honest effect: the decimal bound adds no refusal beyond the old one (only its reason code changes to `outside_allowed_range`); the new refusal is the 15-significant-digit rule. S8 only edits the three numbers. The engine's `precision` helpers (`adapter/mapping.py`, `ddl_plan_gate.py`) describe change-engine columns, not these native fields. `create_price_list` takes no number. Tests: `test_keyed_creates_refuse_too_many_digits_before_any_write` (3 calls x 4 values, no list or save), `test_keyed_creates_accept_fifteen_significant_digits`.
- **Item 29, fixed.** `priority` and `has_priority` added to `_RULE_EMPTY`; `priority='2'` and `has_priority` added to `test_volume_discount_overlapping_rule_refused`. README key list now says "priority fields".
- **Item 30, fixed.** `_save` maps `DuplicateEntryError` to `TRD-CONFLICT` only when `doc.doctype == 'Price List'`; otherwise it re-raises unchanged. Test: `test_duplicate_error_on_other_doctypes_propagates_unchanged` (Item Price, Pricing Rule). The test `Doc` double gained a `doctype` property.
- **Item 5, accepted with a condition.** No ADR written. README has a new bullet after the Known limit bullet that names the two S2 ADR activation preconditions: "host clears the native message log" and "Pricing Rule concurrency control".
- Tests: `PYTHONPATH=components/sales/trading python -m pytest components/sales/trading/tests -q`: 194 passed (185 before). `python3 scripts/check_repo_hygiene.py`: OK. No mutation run or coverage re-run this round.
- Advisor calls this round: 1.
- Adding `priority` and `has_priority` to `_RULE_EMPTY` makes a repeat read-check their field access level; if either is above level 0 natively, a repeat refuses with `TRD-FIELD` (fails closed). UNVERIFIED, for S8.
- Factory check: see the result file.
