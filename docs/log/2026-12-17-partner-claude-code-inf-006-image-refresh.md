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
