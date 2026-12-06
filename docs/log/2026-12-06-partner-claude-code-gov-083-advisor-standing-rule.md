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
