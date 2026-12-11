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

## Fix round 1

Round 1 review (Claude Haiku 5.5, not an author): PASS, one Medium note and Lows. This replaces the "Not on pull requests" decision and the first founder question above.

Partner decisions (PR #711 comment 7588131855, 2026-12-10):
1. Update the engine's underlying software: "A". Next engine update, starting with the four already being exploited. Not part of this PR.
2. Run the scan on pull requests: "B". Now, on every pull request, accepting a red scan for problems the pull request did not cause until the update lands.
3. Longest life of a waiver: "A". At most 90 days, then renew and review again.
4. How findings are counted: "A". As built; no change.

Changed:
- `.github/workflows/engine-image-vulnerabilities.yml:11`: `pull_request` trigger, no paths filter; header comments (lines 6-8, 31) updated. The existing concurrency group (line 17) is keyed on `github.ref`, which for a pull request is `refs/pull/<number>/merge` ([GitHub docs](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request), accessed 2026-12-10), so it already cancels an older run of the same pull request; not changed.
- `scripts/check_image_vulnerabilities.py:37-38,59,86-95`: required waiver field `granted`; exit 2 when it is missing, malformed or after today (UTC), or when `expires` is more than 90 days after it. Docstring updated (lines 11-22).
- `scripts/check_image_vulnerabilities.py:121,148-158`: report text is made printable before it reaches the job log. Control characters and `##[` are replaced, and finding lines start with `- `, because the runner reads a line starting with `::` after spaces as a command and `##[` anywhere ([ActionCommand.cs](https://github.com/actions/runner/blob/75697f7df6b1104a47f8109b276e38f700fd921f/src/Runner.Common/ActionCommand.cs), accessed 2026-12-10).
- `scripts/tests/test_check_image_vulnerabilities.py:117,134,174,184`: four new tests (granted; 90 and 91 days; missing report file; hostile report text). Line 219: the committed waiver file is now checked as of each waiver's `granted` day, because the old fixed past date would refuse every real waiver as granted in the future.
- `infra/image-scan-waivers.json`: unchanged, still empty.

Checks run:
- `python3 -m unittest scripts/tests/test_check_image_vulnerabilities.py`: 18 tests OK.
- pytest (throwaway environment) on that file and the five test files that mention workflows: 298 passed.
- `check_repo_hygiene.py`, `scan_secrets.py`, `check_lanes.py --base origin/main`: OK. `check_docs.py`: 0 errors, the same 1 warning in an older log.
- Re-judged the round-1 scan report of the headless image: counts unchanged (234 deploy-blocking, 1220 promotion-blocking).
- Not run on GitHub.

Open: the scan is not one of the five required checks on `main` (branch ruleset, read 2026-12-10), so GitHub will not block a merge on it. RULES 10 ("a PR whose checks pass"), AGENTS.md ("Tier 1 PR once CI is green") and the coordinator's merge helper, which wants every check green, would still hold merges while it is red. For the partner to settle before merge.

Model: claude-sonnet-5-5. Advisor calls in this round: 1.
