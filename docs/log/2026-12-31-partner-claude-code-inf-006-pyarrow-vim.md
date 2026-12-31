# Session log: inf-006-pyarrow-vim

Date: 2026-12-31
Author: partner
Tool and model: claude-code, Claude Opus 5.6
Plan IDs: INF-006

## Summary
The engine image scan has been red on every pull request since 2026-12-29, with 7 lines that no exception covers. Four of them are removed here: the Critical one (pyarrow) and three for vim. The three for OpenSSL have no fix yet and need the partner's decision.

## What was found (GitHub advisory, Debian security tracker, PyPI and the Frappe repository, accessed 2026-12-31)
- pyarrow 25.0.1: GHSA-9v8h-qqgm-4m35 (CVE-2026-111497), a write outside a buffer in the Brotli decoder it bundles. Critical, and on CISA's list of exploited flaws. Fixed in 26.0.1.
- vim: CVE-2026-160591 (High), a crafted file can run commands when it is opened. No Debian 12 fix.
- OpenSSL: CVE-2026-72896 (High), a program that sets a CCM key before the nonce length can use one nonce twice. No Debian 12 fix.
- Updating the engine would not fix pyarrow: the newest Frappe v15 (`version-15` branch) still asks for `pyarrow~=25.0.0`.

## Files touched
- infra/dev/docker/Dockerfile: pyarrow 26.0.1 by hash in both images; vim, vim-common and vim-runtime removed from the headless image, under the build check that already guards curl and git.
- infra/image-scan-waivers.json: the 99 waivers for vim removed (they would hide the package if it came back). None added.
- scripts/licence_policy.json, docs/legal/licence-register.md: pyarrow, Apache-2.0.
- infra/dev/docker/HEADLESS.md: vim named with the other missing tools.
- scripts/tests/test_services_ci_filter.py: closes the Low of Eldon's side's review of #1216 (the split of `python-tests`, merged today at 1c613dab): a condition on the first steps of a part, above all on the one that takes over the choice of suites, now turns the tests red. Its own fix-check found that a quoted `if` or one with a space before the colon got through; the tests now allow one spelling only. 30 planted conditions were noticed.

## Decisions
- pyarrow 26.0.1, not the newest 27.0.0: the smallest step that carries the fix.
- vim removed, not waived: nothing in the runtime uses an editor. The development image keeps it, and its scan only reports.
- OpenSSL: open. The partner has been asked for an exception of 30 days.

## Tests
- Headless image built here. pyarrow 26.0.1 and DuckDB 1.4.5 work together (a query over a table, a Brotli round trip), and the three Frappe modules that use pyarrow import. Our own code uses neither. Frappe needs them only for its optional DuckDB copy of the ledger, which some ERPNext reports can read when it is switched on; we do not switch it on.
- In the image: no vim, vi, curl or git. `pip check` reports that Frappe asks for pyarrow 25.0 and pypdf 6.21.4; that is expected.
- `smoke_headless_engine.py` on the new image: ALL PASSED.
- `infra/dev/docker/tests` (271 tests), the scan, licence gate, licence inventory and pin copy tests: OK.
- Not run here: the scan itself and the real bench (CI runs both).

## Review (Claude Sonnet 5.5, same vendor, a different model, at 6c3ef780): PASS, RULES 42 PASS
- No Blocker, High or Medium. CI's scan of the headless image: 0 Critical, 3 High, all three OpenSSL. The other four lines are gone.
- Low: the report on the development image names vim again, because its waivers are gone and that image keeps vim. That report never fails the job.
- Corrected after it: the first text said that only Frappe's own DuckDB modules use pyarrow; four ERPNext reports can read that copy too.

## Tokens or cost
Unknown.

## Next step
INF-006: the OpenSSL exception once the partner has answered. The waivers of 2027-01-18 and 2027-01-22 need their re-check in the first half of January.
