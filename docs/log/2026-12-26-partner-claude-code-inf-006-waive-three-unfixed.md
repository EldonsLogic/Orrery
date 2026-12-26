# Session log: inf-006-waive-three-unfixed

Date: 2026-12-26
Author: partner
Tool and model: claude-code, Claude Opus 5.6 (the partner's DevOps thread)
Plan IDs: INF-006

## Summary
Six time-limited waivers for three new High findings in the headless engine image that Debian 12 has no fix for, after checking that the image cannot reach them. The scan was red on every pull request since 2026-12-26.

## Files touched
- `infra/image-scan-waivers.json`: 6 entries added in the file's sorted order (338 before, 344 after); no existing entry changed. Granted 2026-12-26, expires 2027-01-18, waived_by partner, reviewed_by eldon. `reviewed_by` is true only with Eldon's review of the PR, which merges only after it.
- This log.

## Decisions
- The partner chose "A" on 2026-12-26 (about 15:06Z): check first whether the engine can reach the faulty parts; if not, record them as accepted until 18 January 2027, with Eldon's review.

## Can the image reach them?
Looked at an engine image built from `infra/dev/docker` on 2026-12-23 with the same package versions as the scan report: every program file (1,262) read for the libraries it loads and the functions it names, and the Python code of the apps searched.

| Finding | What the fault needs | What the image has |
|---|---|---|
| CVE-2026-137326, libicu72 | a cloned text converter (`ucnv_setSubstString` or a clone call) | outside ICU's own files only the system `libxml2` loads it; it takes five functions from it (open, close, convertEx, two callbacks), none of them those |
| CVE-2026-144715, krb5 (four packages) | a Kerberos server (KDC or kadmind) with a damaged key entry | no `krb5-kdc`, `krb5-admin-server` or `libkdb5`, and none of their programs |
| CVE-2026-159452, libsqlite3-0 | a crafted FTS5 search table that is then searched | the framework ships a search module on FTS5, but no installed app registers a search class (`sqlite_search` hook), so no such table is made or read; the change engine's own SQLite files use no FTS5 |

A later app or hook that registers a search class would change the third answer.

## Sources (accessed 2026-12-26)
Debian security tracker, each showing bookworm as vulnerable with no fixed version in bookworm, bookworm-security or proposed-updates: https://security-tracker.debian.org/tracker/CVE-2026-137326, https://security-tracker.debian.org/tracker/CVE-2026-144715, https://security-tracker.debian.org/tracker/CVE-2026-159452. None mentions known use in attacks, and the scan's data marks none as known-exploited.

## Checks run
- Scan report of CI run 51963522539 (Grype database built 2026-12-26T06:18Z), headless: exit 0 with the new file (0 + 0 blocking, 318 waived); exit 1 with main's file (6 High).
- Dropping any one of the six entries blocks the gate again.
- `scripts/tests/test_check_image_vulnerabilities.py`, `check_docs.py`, `scan_secrets.py`, `check_repo_hygiene.py`: pass.

## Limits
- From 2027-01-19 the expired entries make the scan fail on every pull request until they are removed or renewed. The 18 waivers of 2026-12-19 end on the same day, so all 24 are looked at together.
- A waiver covers its CVE and package at every version. The build runs `apt-get upgrade`, so a Debian fix arrives with the next build and the entry then shows as unused.
- The image was not rebuilt for this; the PR's own scan job does that. Node carries its own copies of ICU and SQLite, which the scan does not report and which were not analysed.

## Tokens or cost
Unknown.

## Next step
INF-006: Eldon's side reviews (a different model), then merge. Recheck Debian before 2027-01-18.
