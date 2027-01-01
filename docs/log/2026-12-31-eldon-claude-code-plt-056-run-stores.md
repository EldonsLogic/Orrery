# Session log: plt-056-run-stores

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5-6
Plan IDs: PLT-056

## Summary
Built the durable store for agent grants, confirmed schedules and runs on PostgreSQL, with a witness against restored old copies. The token of an ended run is now refused at once. No route accepts a run token, and no chat run can be started.

A first version on SQLite (commit ebf4ca641) was replaced after the partner side's reading of the row (comment 8255217716 on PR #950). It said that only the gateway's budget store has a database server. That was wrong: the channel stores of OPR-015 have one.

## Files touched
- services/control-plane/identity/migrations/: new, store and witness, forward and back
- services/control-plane/identity/agent_store.py (port and fake), agent_pg.py (client): new
- services/control-plane/identity/agent_tokens.py, run_registry.py: owner, expiry and terms on a grant; session id or schedule id on a run; verify reads the run
- services/control-plane/requirements.txt: new, asyncpg 0.32.0, which the repo already uses
- services/control-plane/tests/identity/: one contract test on fake and PostgreSQL, a PostgreSQL test, their harness; the run token tests got the new fields
- .github/workflows/tests.yml: one step with a real server; .github/dependabot.yml: watches the new requirements.txt
- services/control-plane/README.md, docs/decisions/ADR-0120-agent-run-tokens.md (stays Proposed), docs/PLAN.md, NOTICE.md, docs/legal/licence-register.md
- contracts/model-call.md, words only: section 6 item 3 (a hold whose release is written down is not charged, Q-1040, checked against migration 0005 on main) and section 1 rule 2, section 3 and one description in model-call.schema.json (the tool grant comes from the grant store); docs/architecture/model-gateway.md, one row with the same fact; docs/open-questions.md: Q-1040, answered by both founders

## Decisions
- model-call.md is 0.8.0 (additive: two optional fields on the usage event), events.md 0.13.0.
- A kill belongs to the agent: it outlives the grant, and any new grant of that agent needs a release. A schedule that somebody else than its owner stopped needs a release too. Both are asked for again after a restore. In ADR-0120 item 7 (Proposed), not read by Eldon.
- ADR-0120 item 7 (Proposed): PostgreSQL, three logins held by identity, a witness for each company, confirmation of the whole schedule. Chosen by the coordinator on Eldon's general word; not read by him.
- Two pull requests. The check of who asks, the owner's confirmation and the scheduler's side are the second.
- PLT-056 stays `doing`.

## Security review of the own diff
- The SQL is parsed on this machine and run on GitHub only. First real run at e8e081faf: 95 passed.
- Review by another model (Claude Sonnet 5.6) of e8e081faf: changes asked, one Medium, six Lows, three notes. All are fixed here:
  - one due moment runs once, whatever the version, a cancelled run included; the run keeps its moment
  - a restore raises schedule versions, and nothing due before the reopening runs
  - the regular check tells the witness of a write that it missed
  - a confirmation ends with the owner's session version
  - a killed or suspended grant comes back only as a release
  - a login with a function too many is refused; two unused rights are gone
  - row-level security has a test; the clock is read after the wait; the 2 s promise names its exceptions
- Found on the way and fixed: a pause after a kill would have opened a way around the release, and a restore turned a kill into a suspension.
- `test_each_rule_refuses_and_nothing_else_would` makes a database without each rule in CI and shows that the probe then fails.

- Second reads, both of bf9b772f0 and both without a Blocker, High or Medium: ours (Claude Sonnet 5.6, three Lows) and the partner side's (Claude Sonnet 5.5, eight Lows). Done here:
  - in code, tests first: a kill stays with the agent; a schedule stopped by others needs a release; a start compares the owner of the grant with the owner of the schedule; `behind()` reports old copies also when the witness takes no news
  - tests for guards that nothing held: a second person confirming an existing schedule, a confirmation on a stopped grant, the unique index of moments, search paths and rights read from the catalog
  - in words: the real price of the session version, a clock that ran ahead, a start or a kill during a witness outage, what the confirmation does not cover, how long a token lives after the sweep, the number of the contract text

- Second read by us at cc0ab46f0 (Claude Sonnet 5.6): approved, two new Lows. Done here:
  - in code, tests first: a release names the number of the stop it lifts, so one that was decided before a later kill, suspension or stop is refused; a repeated kill or suspension gets a new number
  - in words: a stop of a schedule holds for its id only. There is no stable key for "the same schedule" (random ids, the work is not in the confirmation, the start can move by a second); the way out is to suspend the grant or kill the agent
  - README restore step 4: a confirmation needs the release as well

- Contract only, asked for by the coordinator for PLT-011: `estimate` and `hold_id` on `meter.ai_usage` (contracts/events.md 0.13.0, its data schema, three examples, tests, model-call.md section 8, ADR-0054 item 12). Eldon and the partner said yes to the mark; `hold_id` was added so that a charge with an estimate and a real cost is not counted twice. The mark stands on every charge at the held amount without usable usage: no reply after sending, unreadable usage, a hold past its time limit. The gateway code is the partner's

- Joined with main after #1053, #1215 and #1231. Conflicts: contracts/model-call.md (main's 0.7.0 text kept, this text on top as 0.8.0, with the sentence for #1231), docs/open-questions.md (main's rows, Q-1040 answered by both founders), test_agent_run_tokens.py (main's `_drop_membership`, this branch's `runs` argument)
- The partner said yes to the content of ADR-0120 item 7 as of bf9b772f0 and to three later points; two more points of item 7, `hold_id` and the wider meaning of `estimate` are asked and open

- Read of 7c17b508f (Claude Sonnet 5.6): approved, one new Low. Done here, tests first: after a restore a later suspension no longer hides `agent_restored` from the person who releases; the number is still that of the last stop. Two rules on PostgreSQL, one test on the fake
- contracts/model-call.md section 6 item 3: one sentence on caps and bill after the hold's record is gone, asked for by the partner side's builder and checked against the gateway (it charges only what is above the held amount). It says "for that call in total", because the two amounts can fall on different days
- Joined with main again after #1235, #1240 and #1241, no conflict
- Read of 5682245f1 (Claude Sonnet 5.6): approved, one new Low. Done here, test first: a suspension of a held agent moves the number of its hold, so a release that was read before it stays stale after a revoke and after a kill. `max(x.n) OVER ()` is gone. One table in test_agent_store_contract.py says what an agent is after each of restore, suspend, kill, revoke and release; one test follows all 312 orders of up to four events that begin with a kill or a restore, on both stores. Before the fix 45 were wrong on the fake. The SQL has not run on this machine; written out as a small model outside the repo it was wrong in 49 before and in none now, also in all 7812 orders of up to six events
- Left as it is: a write that the witness did not hear of can get its number again when an older copy is restored and reopened before the regular check

## Left open
- See the README section and "Still owed" in ADR-0120. No open plan row owns a lasting chat store.

## Tokens or cost
Unknown.

## Next step
PLT-056: re-review of this head by another model, then the second pull request, which has to pass `release` (with the number that was shown) and `by_owner`, and check who may.
