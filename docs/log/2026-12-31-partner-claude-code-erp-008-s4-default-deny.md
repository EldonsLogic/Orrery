# Session log: erp-008-s4-default-deny

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: ERP-008

## Summary
ERP-008 slice S4: the engine's built-in and automatic roles (`All`, `Guest`, `Desk User`, `Website Manager`) hold no right outside a reviewed list kept in the repo (empty in version 1). The adapter takes the rest away at site readiness and at every role write or disable, reads the whole site back and refuses a difference. Measured first on a throwaway bench (synthetic data): 106 rules in force on a fresh site, none after; a user with only `All` and `Guest` read Country, File, ToDo, notifications and its own contact before, nothing after; a member's managed role still reads its Customer.

Tests (synthetic data):
- Offline, before the join onto S2: `test_erp_008_default_deny.py` 21 passed; each of 15 guards, taken out in a scratch copy, turned a test red. After the join: 24 passed; on the joined code each of 18 guards, taken out in a scratch copy, turned a test red. The first-setup test of `test_erp_022_site_session.py`, red before the join (its fake engine has no rule reads), passes with its new stand-in.
- Bench: `test_erp_008_default_deny_real_bench.py` 6 of 6 on a fresh site and on cleaned sites; the trading-fixture class `TestBpl027FixtureRealAdapter` 33 of 33; on a cleaned fresh site the document reader, invoice email, act-as and act-as-document files 89 tests with only this class's own set-up error, fixed after (an address needs a template a fresh site lacks; it now uses a contact); the outgoing mail class fails its set-up on the base too (not measured).
- A company set up in the UAE after the clean-up gives `All` read and export on the two UAE VAT types again until the next role write (open point in ADR-0191).

Join onto S2 (fix round 1 of #1207): the three overlaps in `frappe_backend.py` were resolved by hand (S2's `try` blocks with the clean-up inside; S4's own read-back column check dropped, as S2 now reads only the engine's columns). The offline test of that dropped check now checks that the role write and the clean-up use exactly the engine's right columns. Three new offline tests show that a failed role write or disable clears the types the clean-up wrote, also part way. After the join, offline: the S4, S2 and S1 files 87 passed; the CI engine adapter step's files 99 passed; the role and fixture files 123 passed, 39 skipped (bench only). Real-bench job on a throwaway bench with the joined files (longer time limits only in a copy of the runner): CE-SEC-005 197 tests OK (10 skipped, as in CI; the S4 class 6 of 6 among them, first clean-up 6.0 s, 106 rules), ERP-046 6, ERP-014 live layer 7, ERP-015 live layer 10 and the trading-fixture class 33, all OK.

## Files touched
- `apps/engine/change_engine/change_engine/adapter/builtin_role_allowlist.py`: new; the list (empty), its checks (DENY-45), the roles and the named compliance record.
- `apps/engine/change_engine/change_engine/adapter/frappe_backend.py`: the clean-up and its read-back, called at provisioning (both paths), role upsert and role disable; the standard-rule copy moved into its own method. In a role write or disable the clean-up runs inside S2's `try`, before S2's read-back; a failed write also clears the cached rules of every type the clean-up wrote or had begun to write. The right columns are S2's `RULE_FLAGS` (S2's fix round 1 took `set_user_permissions` out and put `select` in), so this slice no longer changes S2's read-back.
- `apps/engine/change_engine/change_engine/tests/test_erp_008_default_deny.py`: new, offline (DENY-13, DENY-37, DENY-45, compliance record, guards).
- `apps/engine/change_engine/change_engine/tests/test_erp_008_default_deny_real_bench.py`: new, real bench (before and after, member control, second run, undo).
- `apps/engine/change_engine/change_engine/tests/test_erp_025_queued_invoice_email_real_bench.py`: test_18 showed the old file leak through the `All` rule on File; it now gives that rule back for its own run and puts it back after.
- `docs/decisions/ADR-0191-built-in-and-automatic-roles-hold-nothing-off-the-list.md` (Proposed) and its row in `docs/decisions/INDEX.md`.
- `docs/architecture/role-and-permission-mapping.md`: state of RM-004, DENY-13, DENY-37, DENY-45.
- `apps/engine/change_engine/change_engine/tests/test_erp_022_site_session.py`: a stand-in for the clean-up in the first-setup test (its fake engine holds only the state table), beside its stand-ins for the audit table and the discount rule.
- `.github/workflows/tests.yml`: the new offline file in the engine adapter step, the bench file in the bench comment list.
- `infra/dev/docker/run_real_bench_ci.py`: the bench file in the CE-SEC-005 bench run list.

## Decisions
- ADR-0191 (Proposed; Tier 3, needs the RULES 42 security review by a different model and Eldon's line-by-line review). Amends ADR-0051 item 3.

## Tokens or cost
Unknown.

## Next step
ERP-008: the fingerprint and hourly check (ADR-0039 items 9, 17, D-1); DENY-63; the ADR-0042 table names once they exist.

## Fix round 1 (RULES 42 read by Claude Sonnet 5.5), written 03:03Z, updated 03:14Z
- M1: a role disable, and a role write that only takes rights away (a hidden field included), now commit before the clean-up, which runs in a transaction of its own. A failing clean-up is rolled back, the types it touched are cleared, and an error line `automatic_role_cleanup_failed` with the tenant, site, role and reason is logged; the revoke stands and the apply answers `applied`. A disable first only clears the role's rules (no field moves); the field layout follows with the clean-up. Every other role write keeps one transaction with the clean-up inside (nothing it gives takes effect first). ADR-0191 decision 4 rewritten. Built on S2's fix round 2 (merged into this branch by the coordinator first).
- Lows: tests for seven guards (L1; two are equivalent today); each type's cache clear tried on its own, also after a disable (L2, the retry limit stated in ADR-0191); ADR-0191, the mapping document's DENY-45 row and the PR text corrected (L3, L4, L7); the clean-up rolls back on any failure, its list and column checks included, also at provisioning (L5); L6 in the PR's open list; a pointer at ADR-0051 item 3 (L8).
- Offline (synthetic data): the S4 file 47 passed. On the merged S2 and S4 code before this round 24 of its checks fail (12 revoke subtests, 12 tests); the widening tests pass there. 29 single-guard removals in a scratch copy: 27 turn a test red, two are equivalent today. With error logging shown, no group logs `automatic_role_cleanup_failed` outside the tests that expect it. S4, S2, S1 files 121 passed, 7 skipped (bench only); CI adapter step files 99; role files 96; BPL-068 and follow-ups 99; BPL-033 files 150.
- Real bench (synthetic sites, written 03:57Z): the full real-bench runner from a scratch copy of this branch, with longer timeouts set in the copy only; exit 0. CE-SEC-005 group: 198 tests OK, 10 skipped (offline classes). That includes the S4 bench class, 7 of 7 passed. Its new test_07: the clean-up is made to fail after a disable; the role stays disabled with its rules zeroed in the database, the member can no longer read, and the log names the site. A second disable then cleans the automatic roles, and the undo brings back the same rules in force. Later groups: 6, 7, 10 and 33 tests, all OK. Outside the tests that expect it, the bench log has no `automatic_role_cleanup_failed` line.

## It stands on #1207 (written by the coordinator, Claude Opus 5.6)
#1207 at `ba5d6596` is merged into this branch without a conflict; it carries #1206 at `767fa66c` and #1198 at `69a1d1a9`.

Cross-lane: approved by eldon (Eldon's side, on Eldon's general word of 2026-12-30, not read by him, #950 comment 8244486079: #1207 and the branches on it carry #1198 and #1206 unchanged; no edit of ours in that lane)

- Proof: `python3 scripts/check_lanes.py --base 767fa66cd0b8ee4fa9ee8e621dca65266aecceb5 --actor sayegh9` says "Lane check OK (partner: no edits in the other founder's lane)."
- After the join, offline: adapter suite 438 passed and 1 expected failure (ADP-C-085) with each harness; all ERP-008 files 136 passed, 19 skipped (bench only); ERP-046, BPL-012, ERP-012, SEC-022 and BPL-068 files 479 passed, 9 skipped.
