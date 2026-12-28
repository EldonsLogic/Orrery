# Session log: plt-028-retire-and-destroy

Date: 2026-12-28
Author: partner
Tool and model: claude-code (Claude Opus 5.5, effort as configured; advisor: 2 calls)
Plan IDs: PLT-028

## Summary
PLT-028 slice 7 covers the local half of leaving `failed_closed`, built against files on disk and a fake store:
- the 4.5 retirement probe and its per-tenant twin (ADR-0069 5.5);
- 7.4 step 3 (destroy) and step 4 (release keys);
- GLB-T75, the spool half of GLB-T44 and the second half of GLB-T87.

None of it is wired into the gateway, and the ADR-0040 deprovisioning workflow is not built.

## Files touched
- services/gateway/spool/retire.py (new):
  - `probe` answers one of two questions: `deps(k)` with `key_id=`, or a tenant's rows with `tenant_id=`.
  - It visits every place of the inventory and reports every refusal.
  - It asks attached instances, and reads any other folder under its `flock`, never creating the lock, with `readonly_shm=1`.
  - It refuses on an empty inventory, an unreachable folder, or a file that is not there unless the inventory records it as destroyed.
  - It also refuses on: a side file or marker without its main file; `.destroying` or `.corrupt`; a held or missing lock; `file_guard`, `quick_check`, schema or owner failures; fewer rows than the checkpoint says; unread `-wal` bytes; a late `-wal` with no commit; an unknown spool name.
  - `retire_key` calls the key administrator only on a clear probe, and never for the current key.
- services/gateway/spool/destroy.py (new). A look that fails (`lstat`) is never taken as "not there":
  - `destroy` runs for one stream per call.
  - Facts passed in: the drain's report of that file, a `DestroyApproval`, and a spool-admin operator with step-up.
  - Every run goes to the platform stream (`spool_destroy`).
  - It refuses by name unless the drain finished, read everything, and the files' digest is unchanged since the drain.
  - It also refuses a `.corrupt` file and a file with a second name.
  - Order: `.destroying` first (fsynced); each main file before its side files, with a folder fsync after each; the late file; the other markers; the platform stream told; `.destroying` last.
  - "Gone" is reported only after a last listing. A stopped run is safe to run again. Unknown names are never deleted.
- services/gateway/spool/drain.py: the report carries `instance_id`, `stream` and `files`, a SHA-256 of the main file and `-wal` (and the late pair) taken under the drain's locks.
- services/gateway/spool/file_guard.py: `files_digest`.
- services/gateway/spool/spool.py, constants.py: a start refuses a file with `<name>.destroying` (`destroy_marker_present`), and writes nothing.
- services/gateway/spool/reads.py: `tenant_dependents(tenant_id)`, the live accessor for the per-tenant probe; it counts the tenant's buffered records first, then the file.
- services/gateway/spool/README.md: condition 11 now points to the new condition 21, which holds our readings and the questions.
- docs/runbooks/gateway-audit-spool-markers.md: a row for `.destroying`, and a section on destroy and key release.
- services/gateway/tests/test_plt_028_audit_spool_slice7.py (new, 12 tests).

## Decisions
No founder decision was taken. Our readings, marked provisional (P), are listed in README condition 21:
- A `.corrupt` file is neither destroyed nor counted.
- An empty folder counts as 0 only where the inventory records the destroy.
- A drain that left something unread blocks the destroy, with no override.
- The `.lock` files stay.
- Rows are counted whether their MAC verifies or not.
- `used_keys` does not count in `deps(k)`.
- The late `-wal` must hold a commit.

## Tests
- All `test_plt_028_audit_spool*.py` files: 816 passed (12 new). `test_edge_gateway.py`: 46 passed.
- 65 one-line breaks of the new lines, on a copy outside the repo, each red by a named test. In the first run of 50, two were green (the last listing before "gone", and a `.destroying` marker cut short); tests were added for them. After the review fixes, 15 more were added (the buffer in `tenant_dependents`, a failed look read as "not there", a lock opened for writing, `lock_unseen`, `lock_not_regular`, `place_malformed`, `probe_failed` and the new refusal rows of `destroy`), and all 65 were run again: all red.
- `check_docs` 0 errors, `check_repo_hygiene` OK, `scan_secrets` 0 hits. No ruff here: compileall, an unused-import check and a 120-column check only.

## Tokens or cost
Unknown.

## Next step
The coordinator joins this with the fix round of #1133 and opens the pull request, then asks for a review by a different model. Questions for the spec owner are in README condition 21 (a) to (f). By the row's closing text (partner, 2026-12-28), T78 (the power-cut test) and the speed measurement move to PLT-031, T82 and T98 (route registration) to PLT-029, and the workflow half of T44 to the ADR-0040 work. Still open on PLT-028 itself: Medium 1 of the read of #1133 (which file's report opens the sign-in window), waiting for Eldon.

## Fix round 1 of #1145 (Claude Opus 5.5; advisor: 2 calls)
The read of #1145 (Claude Sonnet 5.5) found one Medium and seven Lows. Each one below is fixed with a test that is red when its line is broken, except L4, which is a question for the founders, and L6, which is README text only.
- M1, a run after a stop skipped every first check:
  - While the main file is there, every run now runs all the first checks again and needs a drain report.
  - Once the main file is gone, the run goes on without a drain only under a whole `.destroying` of the same instance, stream and approval.
  - `.destroying` now holds each file's own digest (`file_guard.file_digests`). Every file still there must keep that digest and have one name.
  - A marker that is cut short or written by hand is never taken for a whole one.
  - The every-step test now also checks another approval, a run with no drain, a second name on each file still there, and the rename.
- L1: the probe lists the folder again at the end, under the tenant lock. A change refuses (`folder_changed`).
- L2: a live file must be of its own stream and instance (`instance_file_mismatch`).
- L3: a rerun under another approval is refused (`destroy_approval_differs`).
- L5: a folder holding nothing of the file is refused before any lock file is made.
- L6: README condition 21 names what the probe cannot see. No refusal was added.
- L7: `.destroying` is renamed to `<name>.destroyed.<SHA-256 of the instance id>`, and a start of that id refuses (`instance_destroyed`). The inventory owner must still never give an id again.
- The read's green breaks: tests were added for B03, B04, B05, B06, B07, B08, B09, B11 and B12. B10 needs none: a stream that cannot be called is still refused as `destroy_unaudited` at the first call.
- The run book's `signin_window_open` and `signin_window_closed` rows now say that the store and the reports are the `tenant` file's (W1 of the fix-check of #1133).
- L4 waits for the founders: which approval may count or destroy a file the drain read but could not prove whole.

## Fix round 2 of #1145 and the join of #1133 (Claude Opus 5.5; advisor: 2 calls)
The fix-check of round 1 (Claude Sonnet 5.5) passed it, with three new Lows (N1 to N3) and two nits (N4, N5). This round closes them and joins the second fix round of #1133 (Q-1025).
- N2: a `<name>.destroyed.<64 hex>` name counts as the marker only when it is a small plain file with one name holding the marker's own content, its instance id hashing to the name (`file_guard.tombstone_at`). The probe and the destroy both use it. A database file, a link, a pipe or an edited marker under that name now makes the probe refuse (`unknown_spool_name`) and the destroy report it as left, as before round 1.
- N4: closed by N2. A file already at the marker's own name when the run lists the folder before the rename is left, so the run is never "gone" and the rename never replaces it. A side effect, failing closed: a second name of `.destroying` makes the marker it becomes not one, so that run is not "gone" until the second name is removed (run book step 3; a test pins it).
- N5: tests for the marker's hex check, its approval type check and the file names inside the joined digest. `_read_marker` now uses the same shape check as `tombstone_at` (`file_guard.marker_whole`).
- N1, wording: README condition 21, the `destroy.py` docstring and run book step 3 now say that a file moved out of the spool's names after a stop, the main file included, counts as removed, and that the run then says "gone" while that copy lives on. No small check closes it: nothing in the folder tells a file moved to another folder or volume from one unlinked, and a progress record would only narrow the case while adding new places a run can stop. Two tests pin the limit (the `-wal`, and the main file moved away before the first unlink).
- N3, wording: the same places now name the digested files (the main file, its `-wal`, the late file, its `-wal`). The `-shm`, `.failed` and `.wt_stopped.*` files hold no row and are removed whatever their bytes. A test pins it.
- The join: the run book rows `signin_window_open` and `signin_window_closed` take #1133's text (a missing report of either file opens the window, Q-1025); the words "an open question" and round 1's "the `tenant` file's" are gone. README condition 8 is #1133's; nothing else of #1133 changed. The "Still open" line under Next step above is now answered by Q-1025.
- One test of round 1 was tightened: the probe's "marker alone" case now uses a real marker, not an empty file (an empty file is now refused).
- Tests: all 37 `test_plt_028_audit_spool*.py` files and `test_edge_gateway.py`, in three groups side by side: 910 passed, then the two slice 7 files again after the last tests were added. 18 one-line breaks of the guards this round adds or newly tests, all red.
- L4 still waits for the founders.
- Low 1 of the fix-check of #1133 (6533803479): the GLB-T91 row of the spec now says the backlog of both files, as 4.6 and the code do (one sentence, coordinator, Claude Opus 5.6).
