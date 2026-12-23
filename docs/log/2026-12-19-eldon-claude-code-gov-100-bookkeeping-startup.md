# Session log: gov-100-bookkeeping-startup

Date: 2026-12-19
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: GOV-100

## Summary
Found why the `Merge bookkeeping` workflow ends in `startup_failure`: GitHub blocks `pull_request_target` in public repositories by default. The run page annotation says so, and the repo has no Actions policy (`GET /repos/EldonsLogic/Orrery/actions/policies` returned 0, read 2026-12-19). The fix is a repo setting that only Eldon can change.

## Findings
- Every run sampled since 2026-12-09 after 17:59 UTC is `startup_failure` (no runs listed 12-14 and 12-15).
- The one earlier `failure` run checked (48368392338) was not started because of a billing or spending limit problem.
- The checker run locally against PR heads 863, 870, 874, 877 and 878 executes and reports results.
- Source: https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target (accessed 2026-12-19); policy schema: https://docs.github.com/en/rest/actions/policies (accessed 2026-12-19).

## Founder action (Eldon)
Settings > Actions > Policies > new policy:
- enforcement: Active
- workflow path (include): `.github/workflows/merge-bookkeeping.yml` only
- rule "Restrict events": `pull_request_target`

Keep the workflow path limited to this file: the event list is read as an allow list (UNVERIFIED, inferred from the rule's name), so a repo-wide policy could stop the other workflows. Runs start on the next PR event (opened, new push, reopened).

## Files touched
- `.github/workflows/merge-bookkeeping.yml`: comment only (required policy, stale "private" wording).

## Decisions
- Trigger kept as `pull_request_target` (GOV-100 trust boundary, ADR-0102 item 7). `pull_request` would let a PR edit its own check.

## Tokens or cost
Unknown.

## Next step
After the policy is added, confirm a run starts on an open PR (GOV-100). A red result there for conflicts outside the bookkeeping files is the checker working. Optional, not done: pin this workflow's two actions to commit SHAs as most other workflows do.
