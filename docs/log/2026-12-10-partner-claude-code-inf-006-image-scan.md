# Session log: inf-006-image-scan

Date: 2026-12-10
Author: partner
Tool and model: claude-code / claude-sonnet-5-5
Plan IDs: INF-006

## Summary
Added a weekly and by-hand CI job that builds the engine images, scans them with Grype and applies the Q-27 thresholds with a time-limited waiver file; on today's image it is red.

## Files touched
- `.github/workflows/engine-image-vulnerabilities.yml`: new. Triggers `schedule` and `workflow_dispatch` only; GitHub-hosted runner; Grype 0.122.1 release archive checked by SHA-256; actions pinned by commit SHA; pushes no image, uses no secret; uploads the full reports.
- `scripts/check_image_vulnerabilities.py`: new. CRITICAL or known-exploited blocks provisioning and deploys, HIGH blocks promotion; exit 2 on a bad report, a malformed waiver file or any expired waiver.
- `scripts/tests/test_check_image_vulnerabilities.py`: new, 14 tests.
- `infra/image-scan-waivers.json`: new, no waivers.
- `docs/legal/licence-register.md`: new section 3b with the Grype row (Apache-2.0, accessed 2026-12-10).

## Checks run
- New tests and the three licence checker test files (they read the register): 129 passed. The four script test files that read workflows: 263 passed.
- `check_licences.py`, `check_licence_inventory.py`, `check_engine_image_licences.py` (static), `check_repo_hygiene.py`, `scan_secrets.py`: OK. `check_docs.py`: 0 errors, 1 warning in an older log not touched here. `check_lanes.py --base HEAD`: OK, but it sees committed changes only.
- The workflow's install, build and scan steps run locally, both targets (not on GitHub). Re-judged those reports after the severity change below. Result for each image: 234 findings block provisioning and deploys (195 have a fix listed, 4 are known-exploited), 1220 HIGH block promotion (883 have a fix listed), 0 waived.

## Decisions
- None needing an ADR. Grype chosen because its report carries the known-exploited (CISA KEV) flag, so one tool covers both Q-27 conditions.
- Severity is the highest rating any source in the report gives (advisor finding). The scanner's own rating alone would have let 17 findings past the deploy gate and 87 past the promotion gate.
- Not on pull requests: left to the founders.

## Open items
- Founder questions (PR body): pull request trigger; updating the engine base image; a maximum waiver length (Q-27 sets none); how strictly to count (highest rating, unreachable parts, unrated findings).
- No deploy or provisioning step reads the result yet, because none exists. Whoever builds it calls the script with `--gate deploy` or `--gate promotion` and must still let a security fix deploy (`docs/architecture/engine-version-policy.md` section 6).
- That policy section still calls the rules "PROPOSED and not ratified"; Q-27 is answered. Not edited here, nor is `docs/security/security-baseline.md`, which still lists container image scanning as not covered.

## Tokens or cost
Unknown. Advisor calls: 1.

## Next step
Coordinator: commit, open the PR, claim INF-006. After merge, start the workflow by hand once to confirm it runs on a hosted runner (disk space and run time are unchecked there).
