# Session log: inf-006-scan-waivers

Date: 2026-12-19
Author: partner
Tool and model: claude-code, Claude Sonnet 5.5 (implementation sub-agent of the partner's coordinator)
Plan IDs: INF-006

## Summary
Added 18 time-limited waivers for the headless engine image findings that have no Debian fix (8 Chromium CVEs in two packages, 2 SQLite CVEs in libsqlite3-0), so the newest scan report passes the gate.

## Files touched
- `infra/image-scan-waivers.json`: 18 entries added in the file's sorted order (406 before, 424 after); no existing entry changed. Granted 2026-12-19, expires 2027-01-18, waived_by partner, reviewed_by eldon. `reviewed_by` is true only with Eldon's review of the PR, which merges only after it.
- This log.

## Decisions
- No new decision. The partner approved these 18 pairs on 2026-12-19 14:15:53Z: accept them in writing for 30 days, with Eldon's review.

## Sources (accessed 2026-12-19)
Debian security tracker, `https://security-tracker.debian.org/tracker/<CVE>`; every page shows the source package as unfixed (fetched 14:37Z):
- CVE-2026-153128, -153232, -153233, -155242, -155247, -155248, -155252, -155255 (chromium). Newest bookworm-security package: 156.0.8078.149-1~deb12u1 (https://security-tracker.debian.org/tracker/source-package/chromium), the one in the image. The CVE texts name Chrome releases before 159.0.8154.107 or .112 as affected.
- CVE-2026-154739, -154740 (sqlite3, Debian bug 1158108). bookworm is at 3.40.1-2+deb12u2 (https://security-tracker.debian.org/tracker/source-package/sqlite3).

## Checks run
- Scan reports from CI run 50499355732 (newest when checked; a pull request run) and run 50496911212 (the approval's basis), downloaded outside the repo. Both block the same 18 pairs in the headless image with main's waiver file, and nothing else.
- `check_image_vulnerabilities.py` with the new file, default promotion gate, run 50499355732: headless exit 0 (0 + 0 blocking, 424 waived). Development exit 1 (13 Critical, 97 High, each with a fixed version listed); it is report only.
- `scripts/tests/test_check_image_vulnerabilities.py`: 18 passed. It does not pin the list, so it was not changed.
- Mutation checks on copies: the 18 added pairs equal main's headless blockers; dropping any one of them blocks the gate again; the file is accepted on 2027-01-18 and refused (exit 2) on 2027-01-19 and before 2026-12-19.
- `check_docs.py` (0 errors, 1 warning on an older log), `scan_secrets.py` (0 hits) and `check_repo_hygiene.py` (OK).

## Limits
- From 2027-01-19 the expired entries make the checker exit 2, so the scan job fails on every pull request until they are removed or renewed.
- A waiver covers its CVE and package at every version. The image build runs `apt-get upgrade`, so a Debian fix is picked up at the next build and the entry then shows as unused.
- Whether these flaws can be reached through the platform was not analysed.
- The image was not rebuilt locally; the reports are CI's. Grype's database in both reports was built 2026-12-19T06:18Z.

## Advisor
One call attempted before the change; the advisor was rate-limited and returned no advice. No advisor review of this work happened.

## Tokens or cost
Unknown.

## Next step
INF-006: RULES 42 review by a different model, Eldon's review, then merge. Recheck Debian before 2027-01-18.

## CI fix in the same PR (coordinator 199, Claude Opus 5.5)
This PR changes only `infra/` and a log, and `python-tests` went red on it: the dev bench step of `.github/workflows/tests.yml` imports the change engine adapter, which needs pydantic, and no earlier step runs (and installs it) on an infra-only PR. The step now installs `pydantic>=2` itself. Reproduced in two clean environments: without pydantic the same 2 errors as CI (167 tests), with it 176 tests and no error. The waivers did not change.
