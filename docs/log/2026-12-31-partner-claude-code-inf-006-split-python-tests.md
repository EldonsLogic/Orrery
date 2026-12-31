# Session log: inf-006-split-python-tests

Date: 2026-12-31
Author: partner
Tool and model: claude-code, Claude Opus 5.6
Plan IDs: INF-006

## Summary
The required check `python-tests` was stopped at its 60-minute limit on several pull requests and once on `main`. Its suites now run in three parts side by side, and a closing job keeps the name `python-tests`.

The partner decided the split on 2026-12-31. Eldon's side had recommended the same on pull request 950.

## Files touched
- `.github/workflows/tests.yml`: a first job picks the suites (the same shell as before); `tests-services`, `tests-studio` and `tests-engine` run them; `python-tests` always runs and passes only when each of the four jobs has passed. Only job headers and the first steps of each part were put in: no test command was moved, changed or removed.
- `scripts/tests/test_services_ci_filter.py`: one test rewritten and three added. They hold the closing job, the list it waits for and the hand-over of the choice.

## Decisions
- No ADR: the name and the meaning of the required check stay, and so does the rule set on `main`.
- Each part may take 40 minutes, less than the 60 of the one job. No limit was raised.
- A part has no condition of its own. With no suite chosen it runs and passes, so a skipped part always counts as a fault.
- A part fails when the choice of suites arrives empty or incomplete. Before, a lost choice would have left a suite out without a word.

## Checks
- The tests of every suite that reads the workflow file: 515 passed.
- 23 faults planted one at a time in copies of the workflow: the tests noticed each of them.
- The first full run took 18 minutes: `tests-engine` 17 min 41 s, `tests-services` 14 min 47 s, `tests-studio` 10 min 22 s.
- The counts of passed and skipped tests against the old workflow, and the runs that show the closing job red: in the pull request.
- Review by Claude Sonnet 5.5 (same vendor, a different model): pass, with one Medium and four Low findings and a Nit, all fixed in this pull request. The Medium: a part took over a choice with a suite missing from it. Now it asks for all 13.

## Tokens or cost
Unknown. The runners are free for a public repository.

## Next step
INF-006: when a part comes near its 40 minutes, cut it between two sections; the head of the workflow says how. `tests-engine` is the slowest today.
