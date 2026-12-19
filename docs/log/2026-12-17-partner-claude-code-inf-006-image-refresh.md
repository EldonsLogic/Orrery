# Session log: inf-006-image-refresh

Date: 2026-12-17
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (subagent of the partner's coordinator; advisor consulted twice)
Plan IDs: INF-006

## Summary
The engine image vulnerability scan went from 290 deploy-blocking and 1385 promotion-blocking findings to 13 and 97 on each image. The changes: a newer engine base image in the same v15 line, a Debian security upgrade at build time, removal of the unused restic, a pinned npm 11.21.3, and 406 time-limited waivers for findings with no fix. The 110 findings left all have an upstream fix but sit in the engine's own JavaScript dependencies or in the npm that ships with Node, so they are neither fixed nor waived here. That needs a founder decision.

## Files touched
- `infra/dev/docker/Dockerfile`: FROM moves to the v15.129.2 image digest. A root step runs `apt-get upgrade` (Debian 12 security fixes) and purges restic. A second step installs npm 11.21.3, which is build tooling only.
- `infra/dev/docker/engine-pins.json`: base_image digest; frappe 15.126.0 -> 15.131.0, erpnext 15.124.5 -> 15.129.2 (commit and tree); node 22.23.4 -> 22.24.0. HRMS 15.64.8 and Python 3.11.18 are unchanged.
- `infra/image-scan-waivers.json`: 406 waivers covering every (vulnerability, package) pair that is CRITICAL, HIGH or known-exploited, with no fixed version in the Grype database (built 2026-12-17). Waived by partner. Reviewed_by eldon is a placeholder until Eldon reviews the PR. Granted 2026-12-17, expires 2027-03-17 (90 days).

## Sources
- Docker Hub tags for frappe/erpnext: `v15.129.2` = `version-15` = `v15` = sha256:b0f7ac10e470aa2450c8e6272773be5b35902d969f2bb6a8d9452f04c7d32883, pushed 2026-12-17 (https://hub.docker.com/v2/repositories/frappe/erpnext/tags, accessed 2026-12-17). The same digest appears in `docker inspect` RepoDigests.
- Tag commits and trees from the GitHub API (https://api.github.com/repos/frappe/frappe/git/ref/tags/v15.131.0 and https://api.github.com/repos/frappe/erpnext/git/ref/tags/v15.129.2, accessed 2026-12-17). The source trees inside the image match them exactly, computed the way verify_dev_bench.py does.
- The base image reports Debian 12.15. Chromium 156.0.8078.149-1~deb12u1 (scan fix 156.0.8078.108). nginx 1.22.1-9+deb12u12 (fix deb12u11).

## Checks run
- Both targets built locally as in CI. Grype 0.122.1 (hash checked) and check_image_vulnerabilities.py run on both. Before: 290 + 1385 blocking. After, with waivers: 13 + 97 blocking, 406 waived, exit 1. No boot or smoke test was run; the real-bench CI job is the proof.
- Tests passed: test_erp_040_pin_manifest (4), test_engine_entrypoint (8), test_check_engine_image_licences (65), test_engine_image_inventory (12) and test_check_image_vulnerabilities (18). test_hrms_build_pin was skipped by its own guard.
- Runtime licence gate: it already fails on main (about 159 lines). This change adds 2 lines: the register rows for Frappe and ERPNext record the old versions.

## Decisions
- None taken. Open for the founders:
  - what to do with the 110 remaining fixable findings (frappe node_modules 53, esbuild Go runtime 35, tar bundled inside npm 22);
  - the licence-register version update;
  - follow-ups outside this lane: contracts/engine-rigid-fields.json and the code comments and tests that name frappe 15.126.0 / erpnext 15.124.5, including apps/engine/change_engine/change_engine/tests/test_ce_sec_005_real_bench.py.

## Tokens or cost
Unknown.

## Next step
INF-006: Eldon reviews the waivers. The founders decide on the remaining 110 findings. test_ce_sec_005_real_bench.py needs the new frappe and erpnext versions before real-bench can pass. Someone in the owning lane updates the licence register and the rigid-field contract pins to the new versions.
- Follow-up by the coordinator: `apps/engine/change_engine/change_engine/tests/test_ce_sec_005_real_bench.py` expected versions updated to frappe 15.131.0 and erpnext 15.129.2 to match the new base.
- Real-bench follow-up (Opus 5.5 subagent at low reasoning effort, 2 advisor calls): a local real-bench run on this branch reproduced all 7 CI failures. All 7 come from upstream changes; none is a gap in our guards. No code was changed.
- SEC-021 (6 failures): frappe 57c9bb6aaf and 7299d6854a (in v15.126.0...v15.131.0) now evaluate a virtual field's `options` with only `frappe.utils` data helpers and a read-only `doc`. `frappe.enqueue`, `frappe.call` and `frappe.get_doc` no longer exist there, and `doc.queue_action` is refused. Upstream now refuses these before our guard runs, and the twins' jobs survived in every case. The positive controls cannot run any more. Our code cannot make them pass without widening the sandbox again.
- ERP-015 test_9 (1 failure): erpnext f99f303fdb (in v15.124.5...v15.129.2) merges later queued item reposts into the running one and marks them `Skipped`. Locally, each `Skipped` repost was listed in a `Completed` repost's `items_to_be_repost`. Every other test_9 check passed in a scratch run: ledger, forced-exact, GL per voucher, transfer net zero, and the b4 reversal. The E15-XFER values are covered by test_1, which passed.
- Keeping the old engine (old base image plus this PR's OS and npm steps) is feasible. Its scan shows 13 + 109 blocking findings instead of 13 + 97, and all of them have a fix. The 12 extra findings are 8 in Node 22.23.4 and 4 in frappe's socket.io-parser and engine.io. It would also give up the upstream expression hardening.
- Decision needed: the SEC-021 positive controls and the ERP-031 `Skipped` rule in the tests need rework. The tests are in the partner's lane, are security tests, and were out of this task's paths. Full result: coordinator state file w86/inf006-bench-fix.md.
- Test fix after the partner's decision "A" (keep the new engine), Claude Opus 5.5 subagent, advisor Opus 5.5 (2 calls). Test files only; no engine or guard code changed.
  - SEC-021 (`test_ce_sec_005_real_bench.py` callbacks, Redis client, cleanup alias; `test_ce_sec_005_live_http.py` test_11):
    - On the virtual-field route, the test accepts our refusal or upstream's exact refusal (type and full message). Upstream's are `AttributeError "module has no attribute '<name>'"` and `DocumentAccessNotAllowedError` for `queue_action`.
    - The positive controls now evaluate the same expressions with the full exec globals (`safe_eval` with `get_safe_globals()`, what the field had before frappe 15.131). There our sink must refuse, our callback check must refuse, and the alias must delete only this site's job.
    - `queue_action`'s job is handed in as a value there, because upstream now refuses `doc.queue_action` in every `safe_eval`.
  - ERP-015: `repost_problems` passes a `Skipped` repost only when a `Completed` repost's `items_to_be_repost` names it, with the same name, item, warehouse and posting date (erpnext f99f303f). The probe now returns `name` and `items_to_be_repost`. 14 new offline cases.
  - Tests:
    - Local full real-bench `inf006fix2`, exit 0: CE-SEC-005 57/57, ERP-046 6/6, ERP-014 7/7, ERP-015 10/10, BPL-027 10/10. The stack was then torn down with `down -v`.
    - Offline run of the three changed test modules: OK.
    - Scratch mutation check: with our sink, our callback check or the exact cleanup switched off, the changed tests fail (the twins' jobs are deleted, or the callback is not refused).

## Image strip (Eldon item 5)
Builder Claude Opus 5.5 (subagent), advisor Opus 5.5 (2 calls).
- What changed: `infra/dev/docker/Dockerfile`, a last step in the `headless` stage, run as `frappe`. It removes:
  - frappe's `node_modules`, esbuild and its Go binary included. Kept: the five packages the Desk loads at runtime from `/assets/frappe/node_modules` (ace-builds, frappe-gantt, html5-qrcode, js-sha256, qz-tray);
  - erpnext's `node_modules`;
  - npm, corepack and yarn, with their command shims, and the npm cache.

  The npm step's comment now says this tooling is removed from headless and kept in development. The FROM digest is unchanged and the last user is `frappe`. The files stay in the base image's lower layers. Copying only runtime files into a fresh stage would drop the digest pin and fail the licence gate's layer check.
- Verified locally with the pinned Grype 0.122.1 (hash checked) and the branch's waivers, scanning before and after against one database:
  - headless before: 13 Critical and 97 High unwaived (as in CI);
  - headless after: 0 unwaived, 406 waived, and no finding that was not there before;
  - development: still 13 + 97, because this change does not touch it.
- Also verified:
  - the headless live smoke test passed (`smoke_headless_engine.py`: new site with erpnext and change_engine, offline install, route guard and Redis checks);
  - hrms installed on that site, on the stripped image;
  - the licence gate fails identically before and after the change: the same 160 lines of existing pip register gaps, none caused by this change;
  - the Dockerfile tests pass (70 passed, 1 networked test skipped);
  - repo hygiene: OK.
- Not done:
  - the `engine-image-vulnerabilities` job still fails on the `development` image, which needs a founder decision;
  - real-bench was not re-run, because it builds `development`;
  - the five kept Desk packages were not exercised in a browser;
  - engine features that call Node now fail in headless. One is the custom Website Theme compile (`node generate_bootstrap_theme.js`, which needs sass). The route guard blocks website routes, and the Dockerfile comment says this.

## Real-bench test fix, round 2 (Eldon item 4)
Builder Claude Opus 5.5, advisor Opus 5.5 (2 calls).
- test_11 has a new HTTP positive control: a read whose expression the expression globals allow answers 200 with its value. So the 500s are refusals of the expressions, not a read that fails anyway.
- The callback test now checks that no job with a callback stored by name was queued, before it checks the refusal.
- These test edits are in commit 564602e1.
- Rerun of the full local real-bench (`inf006fix3`) on 564602e1, exit 0: CE-SEC-005 57/57, ERP-046 6/6, ERP-014 7/7, ERP-015 10/10, BPL-027 10/10. The stack was then torn down with `down -v`.
- The mutation check was repeated, and each guard switched off fails the changed tests. With the callback guard off, the new queued-job check catches the stored name.

## Live isolation suite fix (RULES 42 review M1)
Builder Claude Opus 5.5, advisor Opus 5.5 (3 calls).
- `live_sec_004_bench_attacks.py` `test_virtual_field_options_spare_the_prefix_twins_failed_job` now expects the new engine's own refusal. All three expressions are refused by upstream before they run: the cleanup alias through `frappe.call` and through `frappe.enqueue`, and the job's Redis client. The read must answer 500 with exactly `AttributeError: module has no attribute 'call'` (or `'enqueue'`). Both the twin's job and the actor's own job must survive. A new positive control reads back an allowed expression (200 with its value). Our sink and the exact cleanup stay tested in-process (real_bench, live_http test_11).
- Live run 1 (`sec004-inf006lf`, frappe 15.131.0): the virtual-field test passed. `test_low_role_principal_cannot_cross_tenants_or_escalate` failed because frappe 15.131 now sends the exception line only to system users. Now, when the line is absent, a low-role `register_runtime_policy` call must answer 500 with `exc_type` exactly `PermissionError`. An admin read must also show the policy was not registered. The shared helpers are unchanged.
- Live run 2: 33/33 OK, exit 0, and the stack was torn down.

## Vulnerability gate scoped to headless (partner decision)
Built by Claude Opus 5.5, advisor Opus 5.5 (2 calls).
- Partner decisions of 2026-12-17, verbatim: "1. A" on the development-image card (block only on the customer-facing headless image, and report the development image without failing) and "2. A" on the Node-stripped headless card.
- The CI security gate `engine-image-vulnerabilities` now blocks on the headless image only, and reports the development image.
  - Development is still built and scanned. Its findings, and any failure to scan it, go to the job summary, a warning annotation and the report artifact. Its step is `continue-on-error`.
  - The headless step has the same scanner, the same script call (default `promotion` gate, so unwaived Critical, known-exploited and High all block) and the same waiver file. Nothing about the headless gate was loosened.
  - No gate script changed (`scripts/check_image_vulnerabilities.py` is untouched), and no waiver was added.
- Local simulation with a stub scanner and the real gate script:
  - a Critical in development only: the job passes, with a warning;
  - a Critical in headless: the job fails;
  - the scanner crashes on headless: the job fails;
  - the scanner crashes on development: the crash is reported and does not block.
- Eldon's review item L2 (make headless the default build target) was assessed and not done in this PR. It would need these changes:
  - a reorder of the Dockerfile stages;
  - `target: development` in `docker-compose.dev.yml` and in the isolation overlay's worker;
  - an edit to `test_erp_020_headless_compose.py`, whose dev and headless build equality check would break;
  - a rerun of real-bench and of the isolation suite.
  Suggested as a follow-up row.

## Eldon's line-by-line conditions (review at e7a4a082)
Built by Claude Opus 5.5, advisor Opus 5.5 (2 calls).
- Eldon's conditions, verbatim from his line-by-line at c362668d: "(item 5/L1) the comment on the five kept packages in the headless image says they are kept as a precaution; (items 7, 8) add one fail-closed line to the ERP-015 repost rule: a carried repost dated before its merger does not count, with a test; (item 18/19) run sec-004-live-isolation.yml by hand on this branch before merge; (L3) refresh the PR description."
- Item 5/L1, done. The Dockerfile comment now says the five packages (ace-builds, frappe-gantt, html5-qrcode, js-sha256, qz-tray) are kept only as a precaution: the headless route guard blocks `/app` and `/assets`, so nothing serves them, and they carry no scan findings. Comment only; the `RUN` step is byte-identical.
- Items 7 and 8, done. `_carried_by_completed_reposts` in `test_erp_015_inventory_valuation.py` now drops a carried row dated before its merger's own posting date. It fails closed: a merger or a carried row with a missing or unreadable date vouches for nothing. A carried row on the same date as its merger still counts, as in the real-bench run.
  - New cases in the table: carried repost dated before its merger, merger without a date, merger with an unreadable date, carried row without a date. All four must fail.
  - One new positive case: a carried repost dated after its merger passes. It catches a reversed comparison.
  - The four new cases failed before the line was added, and pass after it.
  - Mutation check on a scratch copy: `<=` in place of `<`, a reversed `>`, the skip removed, and the merger date forced to the earliest date. Each one fails the test.
  - The module and function docstrings now state the date rule.
- Residual, not covered: the rule compares dates only. A carried row on the same day as its merger but at an earlier time is not told apart, because the probe does not read the repost's posting time.
- Tests run: the ERP-015 file as CI runs it (`PYTHONPATH=apps/engine/change_engine python3 -m unittest ...test_erp_015_inventory_valuation.py`): 20 tests, OK, 10 live tests skipped (no bench). Also run: the Dockerfile tests `test_build_context`, `test_erp_040_pin_manifest` and `test_hrms_build_pin` (1 skipped), and `test_erp_031_real_bench_valuation` (31): all OK.
  - Not run locally: the live ERP-015 layer (`test_9`). The real-bench CI job on the next push runs it, and the tighter rule applies there.
- Item 18/19, not done here: the by-hand run of `sec-004-live-isolation.yml` on this branch is left for the partner's coordinator.
- L3: a refreshed PR description is drafted for the coordinator to post.
- L2 (the future deploy job names the headless target) is proposed for a follow-up plan row, not this PR. The partner's coordinator records the row and asks Eldon to object if he disagrees.
- Item 18/19 follow-up: the by-hand run 50111384760 was inconclusive (tenant A's `default/finished` RQ Job page full at 20 rows; the list shows one fixed page). The SEC-004 suite now deletes the reader's own finished jobs only (exact `<site>::` ids; a foreign id or another tenant's marker on the page fails as a leak; rows with this run's markers stay) and then rescans; the 20-row full-bucket refusal is unchanged. Proof waits on the next by-hand run (Opus 5.5).
