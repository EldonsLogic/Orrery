# Session log: inf-006-curl-git-pypdf

Date: 2026-12-23
Author: partner
Tool and model: claude-code, Claude Opus 5.6 (side chat of coordinator 215)
Plan IDs: INF-006

## Summary
The engine image scan went red on 2026-12-23 with 8 new vulnerabilities (22 lines, one per package). Seven are removed from the headless image; one in OpenSSL has no fix and is waived for 30 days by the partner. Requested by the partner the same day ("check it now and get it fixed asap").

## What was found (Debian security tracker and GitHub advisory GHSA-vxwm-8m4v-3m2w, accessed 2026-12-23)
- curl: CVE-2026-8926 (rated Critical by the scan, "minor issue" by Debian), CVE-2026-111951, CVE-2026-115528 (Debian's curl is not built with wolfSSL, so not affected in practice), CVE-2026-124334, CVE-2026-87862, CVE-2026-87863. No Debian 12 fix.
- pypdf 6.21.4: GHSA-vxwm-8m4v-3m2w, a crafted PDF can use too much memory. Fixed in 7.2.0.
- OpenSSL: CVE-2026-120664, slow certificate checks, only in a program that accepts every certificate error. Unfixed in every Debian release.
- Updating the engine would fix none of them: `frappe/erpnext:v15.129.3` (2026-12-23) comes with a Frappe v15 that still pins pypdf 6.21.4, and curl and OpenSSL come from Debian 12.

## Files touched
- infra/dev/docker/Dockerfile: pypdf 7.3.1 by hash in both images; curl, git, git-man and the two libcurl packages removed from the headless image, with a build check that nothing else depends on them; `GIT_PYTHON_REFRESH=quiet`, because `bench` does not start without git otherwise.
- infra/image-scan-waivers.json: the 89 waivers for curl, git and libcurl removed (they would hide those packages if they came back); three added for CVE-2026-120664.
- infra/dev/docker/HEADLESS.md: one line on the missing tools.

## Decisions
- pypdf 7.3.1, not the newest 7.4.2: 7.4.2 is four days old.
- OpenSSL CVE-2026-120664: waived until 2027-01-22. Partner, 2026-12-23, verbatim "A" on the card "accept the openssl problem for now?" (A: accept it for 30 days, then re-check). It also needs Eldon's review (Q-27); the PR is that record.

## Tests
- Headless image built, then scanned with the CI scanner (Grype 0.122.1, database of 2026-12-23): 0 blocking, 312 waived, gate exit 0. Before the change CI showed 22 blocking lines (3 Critical, 19 High).
- `smoke_headless_engine.py` on the new image: ALL PASSED. The first try failed because `bench` stops without git; fixed with `GIT_PYTHON_REFRESH=quiet`.
- In the image: an Arabic PDF made, joined, encrypted and read back with pypdf 7.3.1; the three Frappe modules that use pypdf import.
- `infra/dev/docker/tests` (pins, manifest, build context, headless compose), the scan, licence gate and pin copy tests: OK.
- Not run here: the real-bench suite, the isolation suite and the development image scan (CI runs the first and the last). `pip check` reports that Frappe asks for pypdf 6.21.4; that is expected.

## Review round 1 (Claude Sonnet 5.5, at c06dcbcf): CHANGES, RULES 42 PASS
- High: pypdf had no row in the licence policy and register, so the required `licence-scan` failed. Fixed: `scripts/licence_policy.json` and `docs/legal/licence-register.md`. The first version of this log named the image licence gate tests as passing; `check_licence_inventory.py` had not been run.
- Low: the build check that curl is gone could not fail. Fixed. Wording on what uses git corrected; waiver rows put in order.
- Not changed: pypdf stays at 7.3.1 (7.4.2 was four days old); `libssl-dev` and orphan libraries stay, since they carry no blocking finding.

## Tokens or cost
Unknown.

## Next step
A review by a different model with RULES 42, then Eldon's review.
