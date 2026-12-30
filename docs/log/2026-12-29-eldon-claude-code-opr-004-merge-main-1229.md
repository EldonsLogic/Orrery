# Session log: opr-004-merge-main-1229

Date: 2026-12-29
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-004

## Summary
#1011 joins `main` at b7a53a29d, and two sentences now say exactly what the code does (the one open Low of both reads of 0c027b2d). No behaviour changes.

## What changed
- **Join.** One clash, `docs/decisions/INDEX.md`: solved by `scripts/merge_bookkeeping.py`, the rows of both sides kept. Outside `docs/`, the lines of this PR against `main` are the same before and after the join.
- **ADR-0153 item 7 and the head comment of `metrics/rights.py`.** They said that no figure opens whose parts the tool calls keep from a person. That is wider than the code. When a company role and a narrower one both read a record type with different scopes, the single record is refused (item 4) and the company role's figure still opens, if no other rule closes it: no field is hidden and no scopes are added up. Shared items are the exception: `get` and `list` of an item are not refused for different scopes.
- **#1016 (phone link and inbox) read against the authorizer.** It adds no tool, no tool call and no route, and nothing in the product calls it yet. The inbox and the phone link take the person from signed session claims through the identity service, and an inbox item holds a kind and a number, no record. So nothing in it has to pass the authorizer. The list that a link leads to is not part of #1016; if it is read by a tool call, the authorizer decides there.

## Files touched
- `docs/decisions/ADR-0153-who-may-call-which-tool.md` (item 7), `services/operate/metrics/rights.py` (comment), `docs/decisions/INDEX.md` (join)

## Checks
- `services/operate/tests` in full: 7,946 passed, 134 skipped, 2 failed. The two are timing tests of the scheduler's process (`test_runner.py`, a hanging agent; `test_schedule_host_side.py`, a Ctrl-C) while two suites ran beside each other. Both files are those of `main`; run again by themselves, three times, all 39 tests pass. 132 of the skipped need a PostgreSQL server and run on GitHub.
- Contracts and the marketing guards: 3,041 passed. `services/studio/tests`: 5,338 passed. Web, practice tools and messages: 76 passed.
- `rights.py` without its head comment is the same program as before (syntax trees compared).
- `check_docs.py` (0 errors, 1 warning on an old log), `check_repo_hygiene.py`, `check_plan_independence.py`: pass.
- Not run here: the rest of the blueprint suite, control-plane, gateway, discovery, engine.

## Decisions
- None new.

## Tokens or cost
Unknown.

## Next step
- A short read of the join and the two sentences by another model (OPR-004), then the merge.
