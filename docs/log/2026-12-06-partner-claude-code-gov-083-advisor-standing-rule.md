# Session log: gov-083-advisor-standing-rule

Date: 2026-12-06
Author: partner
Tool and model: claude-code / Claude Sonnet 5.5
Plan IDs: GOV-083

## Summary
Turned the GOV-073 advisor checkpoint trial into a standing rule with a cap by task type (the partner's option A), as a versioned rules PR for Eldon to agree or object.

## Files touched
- agents/routing.md: section "Advisor checkpoints" is now a standing rule (GOV-083): one call before done for normal tasks, two for security or tax work and reviews of them, extra calls on a twice-failed fix or doubt about correctness, rate reviewed at each token check-in.
- docs/PLAN.md: GOV-083 row set to `doing` with a note on the partner's choice and the done condition.
- docs/log/2026-12-06-partner-claude-code-gov-083-advisor-standing-rule.md: this log.

## Decisions
- The partner chose option A on 2026-12-06 ("Proceed with the recommendations"). Both founders must agree; the row stays `doing` until Eldon agrees in the PR.
- No other file referenced the trial text (grep of agents/, docs/RULES.md, AGENTS.md, CLAUDE.md for GOV-073 and "advisor"); `scripts/lanes.json` puts agents/ and docs/PLAN.md in shared paths, so no cross-lane line is needed.
- Open point for Eldon: agents/team-protocol.md section 9 says "promote only measured gains". The comparison shows cost and clean quality guards, not a measured benefit; the PR says so plainly.

## Tokens or cost
Unknown for this session.

## Advisor calls
- One, before done (work committed first). It caught: the log did not record the advisor call, the option B sentence went beyond the brief and was moved to the PR body, and the PR must state the tier and the open points for Eldon. Token cost unknown.

## Next step
Eldon reviews the PR and agrees or objects; on agreement the partner sets GOV-083 `done`. Re-check the advisor rate at the next token check-in against 2 calls per 100 steps (option B is the fallback).

## Round d29fdb95 (Gemini round-1 Lows, entry added 2026-12-08)
- Commit `d29fdb95` (2026-12-06) answered Gemini's round-1 Lows on #553 at `d84d989a`: defined check-in and step, extra calls per event on any tier, widened the two-call row to "security, tax, ledger or compliance". Model: Claude Opus 5.5 (the partner's coordinator). Advisor calls in that round: not recorded (UNVERIFIED).
- Models of the original round (`e2326b8c`, `d84d989a`): author Claude Sonnet 5.5 (default effort); its one advisor call (above) has no recorded model (UNVERIFIED; the coordinator's result file and handoffs do not name it). If it was Fable, Eldon's Fable review does not count as a different model (ADR-0102) and another model must review.

## Review round 1 (Eldon review 6229698677, 2026-12-08)
Partner decision on finding 1, verbatim choice 2026-12-08: "Accept Eldon on both". GOV-083 is accepted as a trial (Eldon's decision comment 7477524356 of 2026-12-07, "Accept as a trial"), not a standing rule.
- 1 (High): fixed. `agents/routing.md:29` heading "(trial, GOV-083)" and the trial acceptance; `agents/routing.md:41` restores that the trial becomes a rule only by a new versioned PR after the comparison against GOV-038; the same line names the review point (G1 exit, the partner compares and records a row in `agents/benchmark-log.md`, Eldon agrees or objects on that PR); `docs/PLAN.md:466` "accepted as a trial by Eldon on 2026-12-07", done tied to the review point. PR title and body rewritten (coordinator applies them).
- 2 (Medium): fixed. Models named in this log (sections above and below) and the PR body; `agents/routing.md:43` "Record each advisor call, its model, what it caught and its token cost".
- 3 (Medium): fixed. `agents/routing.md:30` says the orchestrator sets the task type and the subagent never changes it; the rows at `:33-34` define what counts (first-round reviews only; re-reviews and fix-checks are normal); `:37` says the figures were measured under these labels since 2026-12-05 and earlier rows used a wider security label.
- 4 (Medium): fixed. `agents/routing.md:39` says where the rate comes from (the partner's `measure.py`, outside the repo, partner sessions only) and that each check-in appends a row; new section "Advisor checkpoint trial (GOV-083)" in `agents/benchmark-log.md` with the starting figures, including the later check-ins at 3.2 and 3.8 calls per 100 steps (above the aim of 2).
- 5 (Low): corrected here. Lines 9, 12 and 17 of this log are out of date: the section is a trial (GOV-083), not a standing rule, and the two-call row covers security, tax, ledger or compliance work as defined in `agents/routing.md`, not "security or tax work".
- Info: no action.

Models in this round: fixer Claude Sonnet 5.5 (high effort); coordinator Claude Opus 5.5; reviewer of the round Claude Fable 5.2 (Eldon's).
- 5 (Low), continued: line 28 ("on agreement the partner sets GOV-083 `done`") is also out of date; the row now closes on the review point in `docs/PLAN.md:466`.
- Change to the rule text, stated for Eldon to accept or object: the two-call row now covers a first-round review of security, tax, ledger or compliance work, not every review of it; re-reviews and fix-checks get one call. This matches the labels the figures were measured under, but differs from the text Eldon accepted as a trial at `d29fdb95`.
- `agents/benchmark-log.md`: a new section with its own table instead of one row, because the existing columns (one delegated run each) do not fit check-in rates. After the advisor call two of its unmerged rows were corrected in a follow-up commit: the quality guards moved to the check-in that measured them (3.6), and the baseline row no longer claims to be a GOV-038 row or that no advisor rule existed (the GOV-073 trial text merged 2026-11-26 in #341).
- Review point moved from "at G1 exit" to "at the last token check-in before the G1 exit run": `scripts/phase_exit_check.py` needs every G1 row `done`, so a done condition at the exit itself could never be met.

Advisor calls this round: one, before done, with the work committed. Model: the partner's Claude Code settings name `advisorModel: "fable"`, so Claude Fable (version not shown to the fixer; UNVERIFIED). This conflicts with the triage note "no Fable advisor" and makes Fable an author of this round under ADR-0102, so a Fable re-review of this round would not count as a different model. The original round's advisor may have used the same setting (UNVERIFIED). It caught: the missing advisor record for this round, quality guards on the wrong benchmark row, two unsourced baseline cells, the review point that could never be met at G1 exit, and the stale line 28. Token cost unknown.
