# Session log: erp-008-s2-sync-hardening

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author; sub-agent of the coordinator). Two advisor calls.
Committed and published by the coordinator (claude-code / claude-opus-5-6). Fix round 1 of 2026-12-31: author claude-opus-5-5, two more advisor calls (advisor Opus 5.6).
Plan IDs: ERP-008

## Summary
Slice S2 of ERP-008 covers the engine side of ADR-0039 that needs no open founder point:
- export is off on masked and limited grants, with a read-back;
- a member without a role gets a disabled user;
- cached rights are cleared after the commit;
- a member sync refuses mixed scopes and grants outside the engine allowlist before anything is written;
- named offline tests for the denied cases this slice can show.

It stands on S1 with both of its fix rounds.

## Files touched
- `apps/engine/change_engine/change_engine/adapter/mapping.py`: `rule_flags` takes the role's scope. `export` is set only on an unmasked `company` grant (ADR-0039 items 23 and 24). Report and print stay never set.
- `apps/engine/change_engine/change_engine/adapter/frappe_backend.py`:
  - A role write passes the scope to the flags.
  - An action outside the Blueprint action table refuses (DENY-08).
  - After writing a role's rules, the stored rules are read back and compared with the target before the commit. A difference refuses (`postcondition_failed`) and rolls back.
  - The touched types' caches are cleared after the commit.
  - `sync_members`:
    - a user is enabled only while the member is active and holds a role;
    - a disabled user holds no engine role, and a stale role of a removed or paused member is no longer resolved;
    - every written user's cache is cleared after the commit, and a failed clear fails the call.
  - New `check_role_grants` runs the role-write allowlist (`_grant_doctype`) on every entity a held role grants.
- `apps/engine/change_engine/change_engine/adapter/engine.py`: `_op_sync_members` does two checks before any store or engine write, so one bad member refuses the whole call:
  - it plans every role set an active member is given through the S1 planner (`scope_conflict`, empty place values, odd scopes);
  - it runs the allowlist check;
  - it plans from the stored roles, never from the step the engine was given (that step can carry the engine-only `_quarantinedHides` key, which the planner refuses), and holds place values to the id grammar, as the gateway does (review 6567657782 on #1203).
  - A member left with no role, or paused, is never judged, so a removal is never blocked.
- `apps/engine/change_engine/change_engine/tests/test_erp_008_sync_hardening.py` (new, 23 tests): each denied case stands beside an allowed control, including the same-version replay of a stale snapshot, DENY-25 (`subject_in_use`), DENY-03 on a read the caller's own role decides, DENY-02 on the artifact side, and one member per role of the trading fixture applied through the real backend (no false refusal).
- `test_bpl_027_fixture_real_adapter.py` lines 427-429 and `test_bpl_033_unenforced_settings.py` line 772: the lines that pinned the old export flag now expect items 23 and 24. `test_bpl_027_fixture_real_adapter.py` lines 2131-2132 (a real-bench test): a paused member's user now holds no role (RM-007); not run here, it needs the bench.
- `.github/workflows/tests.yml`: the new test file is in the step "Engine adapter unit tests (BPL-012, ERP-012)".
- `docs/architecture/role-and-permission-mapping.md`: the state of RM-007, 009, 010, 015 and DENY-01, 02, 03, 05, 06, 08, 09, 11, 12, 18, 19, 20, 24, 25, 26, 34, 40, 41.
  - Each names its offline test. Existing tests are named instead of written twice.
  - Where offline shows only stored rules, the row says the engine's own denial needs the bench.

## Decisions
- None made.
- `scope_conflict` and the allowlist reasons go in `reasonCode` under `invalid_request`, because the contract's error codes have no `scope_conflict` yet (Eldon's contract follow-up, ADR-0039 item 24).
- The six ADR-0039 points Eldon's side took on his general word are not built on.

## Checks
- Related engine suites: 1690 passed, 72 skipped. The full offline run gives the same failures and errors as the base commit; none is new.
- Each new guard was taken out once in a scratch copy, and each turned a test red.
- The stale-snapshot guard has a second guard behind it (the store's compare-and-set of the version). Only with both taken out does the same-version replay turn red.

## Tokens or cost
Unknown.

## Next step
ERP-008 S3, the place guard inside the site. It compares each site's metadata with the S1 table, writes class 1 rows, and runs DENY-18, 19, 20, 26 and 66 on a bench. Eldon's contract follow-up adds `scope_conflict`. Scope conflicts are judged only at sync: a later role change that alters a role's scope or adds a type is re-judged for members already synced only at their next sync, so RM-020 (a full sync after every role-touching apply) closes that gap.
