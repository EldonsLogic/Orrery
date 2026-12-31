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

## Fix round 2 (Claude Opus 5.5, the last round)
- The open Medium of the round-2 check: the engine's `commit()` runs queued after-commit jobs after the SQL commit, so it can raise when the rows are already kept. `sync_members` now takes a failed commit down the failed-clear path: roll back (drops rows a commit that failed early did not keep, and the jobs still queued), clear every written user, set every written user disabled by a plain update, commit, raise the first error. Left: if that update or its commit fails too, the users stay as the database holds them.
- The same hole in the role write: a commit that raises after keeping a wider rule left it usable while the apply sat in `recovery_required`. `_upsert_role` now sets every rule row of that role to zero by a plain update, commits and clears the touched types. A refused read-back zeroes nothing. A role disable that fails at the commit leaves fewer rights only; left as it is.
- Tests: the S2 file has 48 (39 before): a failed commit after and before keeping the rows, every commit failing, the role write's failed commit after and before keeping, a refused read-back that zeroes nothing, and the four guards the check named as untested. Each guard was taken out once in a scratch copy and turned a test red.
- Real engine, own bench: `test_bpl_068_real_bench` and `test_erp_008_scope_real_bench` 21 OK; a probe made the first queued after-commit job raise inside a member sync's commit (rows already committed at that moment): round-1 code left both users enabled, this round leaves both disabled and the same call enables both. The same probe on a widening role write: round-1 code kept the wider rules, this round zeroes them, and the next write of the role writes them again. A role write's commit does queue after-commit jobs (cache clears), so the role case has a real trigger.
- After the second advisor call: the type clear after a role write's commit moved inside its guarded block, so a failed clear there also ends in the zeroing, and the zeroing clears each type on its own. Two more tests (a failed clear after a failed commit raises the commit's error; a failed type clear after a role commit zeroes the role). The S2 file has 50 tests; 14 guards taken out, each red. Measured on the bench: after a failed widening role write, act-as a member holding the role listed Item on round-1 code and is refused now. At adapter level the site is then blocked, so the role gives no right until a person resolves it. The BPL-027 bench class (33 OK) ran before this last change; the probe and `test_bpl_068_real_bench` (9 OK) ran again on the final files. Offline, 27 related files: 751 passed, 56 skipped.

## Contract 0.5.0, section 5.9 (Claude Opus 5.5, after #1206 at 0c575107 was merged in)
Written at 03:00Z (`date -u`), in the order the work was done.
- started. Read 5.9, ADP-C-082 and ADP-C-084, the error schema, the test adapter and Eldon's side's message on #1207. Baseline of both adapter suite runs: 409 passed, 23 expected failures each (the member rules were not stated).
- two ranges on one engine type now answer `scope_conflict` (not retryable, no `reasonCode`, `details.fields` `["/members/roleIds"]`), with every such member of the call in `details.conflicts`, sorted by `memberRef`, and the Blueprint entities sorted, the first 100. Two entities kept in one engine type count as one, and every Blueprint id of that type the member's roles grant is named (review M2). Other planner refusals stay `invalid_request` with their `reasonCode` and the first member's index, and come before a conflict.
- a member listed twice refuses the call first (`invalid_request`, `details.fields` `["/members/memberRef"]`), before the site look-up, the key and the version. The old "last entry wins" is gone.
- the in-memory action probe says no for an active member with no role; the harness states `member_rules()`.
- a failed clear or commit after the engine write already answers `engine_unavailable`, stores no result and leaves the version unused (the store transaction rolls back and the key is released). A new test shows that a new `full` (new key, next version) then lets everybody act, one counted `unchanged` included. No code change was needed for that.
- both adapter suite runs 432 passed, nothing expected to fail, nothing skipped. The S2 file has 55 tests. The seven new or rewritten tests fail on the code before; the eighth (new `full` after a failed clear) passes on it by design and turns red when unchanged members are not written. Eight guards were taken out once each in a scratch copy, and each turned a test red; with `member_rules()` saying no, 23 suite cases turn red.
- mapping document rows RM-010, RM-015 and DENY-34 updated.

## A `full` call reaches every shadow user (Claude Opus 5.5, check point 4 of the round-3 check)
- The gap: the engine commit of a new member succeeds, the store's own commit fails (or the worker stops), the member is removed before any retry, and the next `full` leaves them out. The user stayed enabled and could act, because a `full` call visited only listed and stored members.
- `sync_members` (`full` only) now reads every shadow user on the site in one query (name, enabled, number of roles), inside the store's transaction and site row lock, after the refusals and before any write. Each one the store does not know is disabled with no role if it is enabled or holds a role; every one is cleared from the cache after the commit and takes the failure paths of a written user. Only a whole name of the adapter's form is touched. A failed read fails the call with nothing written. A `delta` call touches none. The answer counts only stored members (5.9 is silent on such accounts).
- The simulated engine answers the new read (add only).
- Tests: the S2 file has 65 (55 before): the adapter-level gap (store commit lost after the engine commit, then a `full` without the member), a `delta` that leaves it, a `full` that lists it again, a failed read (version unused, the same call then works), every left-out shadow user switched off and no other account (Administrator, Guest, a person's user, an agent name, seven look-alike names), one read for 1000 members and none for a `delta`, a failed clear cleared again by the next `full`, and the zeroing after a failed role commit touching only its own role. Seven fail on the code before; nine mutants each turned a test red, a zeroing of every role among them.
- The BPL-027 real-adapter bench test 21 now also writes a user the store does not know and checks the next `full` switches it off. Not run here: our bench was in use by another run, so the new read (a LEFT JOIN with GROUP BY) has run only on the simulated engine. GitHub's real-bench job runs it.
- Other runs: role scopes, BPL-012 and ERP-012 51 passed; SEC-022 role files, BPL-068 child grants and ERP-046 452 passed; the other files that call `sync_members` (BPL-033 nothing ignored, ERP-022 site state, ERP-026 PR 126 fixes, SEC-004, ERP-008 scope bench offline part) 122 passed, 27 skipped (bench only); BPL-027 offline part 9 passed; adapter suite 432 passed with each harness. Docs, hygiene, secret and import checks clean.
- The response schema gives `disabled` no description and 5.9 does not say whether such accounts count, so the counts were not changed.
- Mapping document: RM-007, RM-010 and RM-015 corrected ("until the next successful update" only for calls that list them; the garbled path list; the allowlist refusal comes after `scope_conflict`; the zeroing touches only its role; a save that fails before the commit switches nobody off).

## It stands on #1206 (written by the coordinator, Claude Opus 5.6)
#1206 at `767fa66c` (which holds #1198 at `69a1d1a9`) is merged into this branch without a conflict.

Cross-lane: approved by eldon (Eldon's side, on Eldon's general word of 2026-12-30, not read by him, #950 comment 8244486079: #1207 and the branches on it carry #1198 and #1206 unchanged; no edit of ours in that lane)

- Proof: `python3 scripts/check_lanes.py --base 767fa66cd0b8ee4fa9ee8e621dca65266aecceb5 --actor sayegh9` says "Lane check OK (partner: no edits in the other founder's lane)."
- Limits of that agreement: a conflict or a needed change in one of Eldon's files goes to Eldon's side; #1198 and #1206 reach `main` first; it ends when both are on `main` and is no precedent.
- After the join: adapter suite 438 passed and 1 expected failure (ADP-C-085) with each harness, S2 files 89 passed.
