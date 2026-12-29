# Session log: opr-013-words-after-the-third-read

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-013

## Summary
Words only after the read of PR #1098 at 5181590c (Claude Sonnet 5.6: review PASS, RULES 42 PASS, two Lows, two nits): the record and the comments say what the code does.

## Files touched
- `docs/decisions/ADR-0173-the-process-that-runs-scheduled-agents.md`: item 9 says that a call which waited has only the rest of its 2 seconds and what follows from that, that the thread of a kept record can be a 21st call, and gives each founder's answer as it is on record; one Consequence follows from the first point.
- `services/operate/runtime/limited.py`: the module text and two comments say the same. No code line changed (compared as a syntax tree without docstrings).

## Checks
- `services/operate/tests/runtime`: 1345 passed.
- `check_docs.py`, `check_repo_hygiene.py` and `check_plan_independence.py` pass.

## Decisions
- None new.

## Open, all Low, named in the PR
- With more than 20 calls of one company at once, the last one can be given up although the audit is well; and `later` can have a 21st call out.
- An audit that is back but slow keeps its own company refused while refused records come in faster than it writes them.
- `agui/rights.py:123`: the check that the owner of a paused agent still holds any role cannot be reached through the stream, and taking it out turned no test red (read of the partner's side, item 10).
- The other points in the log of `opr-013-last-lows-and-join`.

## Next step
- The partner's side reads the join and the changes since 142d623f; then the card.
