# Session log: qa-025-tier1-reader

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: QA-025

## Summary
Built the QA-025 reader: `scripts/read_tier1.py` reads `tier1` and `tier1_sha` for a PR head and voids the result when the PR touches `.github`; the screen workflow now publishes its result as one notice annotation so it can be read over the API. QA-025 stays `doing` until a live run on an eligible screen PR is logged.

## Files touched
- scripts/read_tier1.py: the reader (read-only `gh api` GETs; fails closed to `tier1=no`)
- scripts/tests/test_read_tier1.py: 100 tests, written first (every gap reads `tier1=no`)
- .github/workflows/screen-pr-review.yml: `if: always()` step that writes one `QA-025 result` notice annotation (`tier1`, `tier1_sha`, PR number, base ref), values whitelisted in shell; no new permission, action or secret
- docs/log/2026-12-09-eldon-claude-code-qa-025-tier1-reader.md: this log

## Decisions
- Result channel is a check-run annotation: job outputs and the step summary are not served by the REST API (checked on run 48401790735: check-run output summary null, no annotations). Rejected: upload-artifact (adds an action pin), log grep (finding text is in the log).
- The reader voids the result when the PR base is not the default branch. The run is bound to the PR only by data GitHub records, never by the annotation's text: on a non-main base the workflow file is PR-controlled and can print any `pr=`/`base=`. So the run's head branch and repo must equal the PR's, no other PR (any state) may share the head branch, and the run must be newer than the PR's last base-change event (`base_ref_changed`, seen live on #597; any event naming "base" counts). Cost: a PR retargeted to main reads `no` until its next push. The annotation's `pr=` and `base=` stay as a secondary check. The run object's `pull_requests` shows current PR data, not trigger-time data, so it is not used.
- The newest first-pass run on the head decides, never the newest green one.
- Line-by-line review on #646 (comment 7566700692), fixed in this PR, tests first:
  - S1: a second retarget defence that does not use the events list. A PR whose `updated_at` is at or after the run's `created_at` reads `no` until 300 s have passed since that update. Rejected: reading the events list twice with a gap, because it relies on the same source and slows every read. The coordinator asked for the choice to be recorded here. The review also suggested an ADR, which is left to the wiring row.
  - S2: the docstring now says to run the reader from main only (`git show origin/main:...` plus `python3 -I`) and to merge with `--match-head-commit`. The file cannot enforce this on itself, because a PR copy could drop any self-check.
  - S3: a head ref or owner outside `[A-Za-z0-9._/-]` voids the result, and both values are URL-encoded.
  - S4: a comment that `created_at` is used, plus re-run tests.
  - S5: whole-value `[[ =~ ]]` in the workflow.
  - S6: the `total_count` of jobs is checked.
  - S7: the `read()` docstring says it raises, with tests through `main()`.
  - S8: a PR that is not open reads `no`.
  - C1: the reason text names the path.
  - D1: the long comment is wrapped.
  - Staleness against a later reviewer-script change is left to the wiring (PR body). Superseded by M2 below.
- Partner review on #646 (APPROVE at 220e557a, 3 Medium, 6 Low), fixed in this PR, tests first:
  - M1: a base change must come at least 300 s before the run's `created_at`. Runs are created 3 to 5 s after their event, so a retarget just before the run may still have run the old base's workflow.
  - M2: a run is stale if it is not newer than the latest `merged_at` of the main PRs that landed the newest 10 commits of the workflow or `scripts/screen_pr_review.py`. Landing time is used, not commit date, because an early commit can land late. A gate file with no history, or a commit that did not land through a merged main PR, voids the result. Rejected: leaving staleness to the wiring, because the coordinator asked for it here.
  - M3: "now" comes from GitHub's `Date` header (`gh api -i rate_limit`), and `read()` refuses to run without it. Rejected: comparing it against the local clock, because GitHub's clock alone is simpler.
  - L1: an event without a string name voids.
  - L2: the final re-read also compares base, state and `updated_at`.
  - L3: the owner login must be a string.
  - L4: run and job ids must be int.
  - L5: tests for a slash branch, the 299 s and 300 s settle edges, M1 and M3.
- Process (L6): the author was Claude Opus 5.5 in Claude Code, as a coordinator subagent. The brief was "do the code part of plan row QA-025 (tier1 reader), leave it doing, Tier 3". An Opus advisor was consulted before the design and before done; it raised the binding gap that the second commit fixed. Tier 3 under ADR-0031: Eldon's line-by-line review (comment 7566700692) and the partner's review apply.
- Line-by-line delta 2 on #646 (comment 7570127648), tests first:
  - P1 (blocking): M2 is now bound by commit, not by time. The review step reads the script from the event's `base.sha`, which can trail main, so a time comparison proves nothing. The notice now also publishes `base_sha` (whitelisted to 40 hex in shell, otherwise `unknown`). The reader voids unless the workflow and `scripts/screen_pr_review.py` have the same blob id at `base_sha` as on main now (contents API; blob ids checked live against `git rev-parse`). A missing file, a missing `base_sha` or an old-format notice voids. This proves which review script ran, not which workflow file GitHub took for the run (still open, noted in the docstring). Rejected: keeping the landing-time check with a margin. It is replaced, so P2 (margin), P3 (10-commit window) and P4 (no-PR commit) no longer apply.
  - P5: the docstring says the caller's `gh` host and token are trusted inputs.
  - P6: a PR update less than 300 s before the run is also held for the settle period.
  - N4: the reason text names the two allowed character sets separately.

## Tokens or cost
Unknown.

## Next step
QA-025 (owed before `done`): merge this PR (Tier 3, line-by-line by Eldon, partner review); then open or wait for an eligible screen PR on main inside the allow-list (`web/app/src/ui`, `src/styles`, `messages`, or a module screen folder), run `python3 scripts/read_tier1.py --pr <n>` and log the live run; the PLAN flip goes in a separate docs PR. Live check today: `read_tier1.py --pr 640` printed `tier1=no` (base not main, no annotation), as expected.
