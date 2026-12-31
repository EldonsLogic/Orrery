# Session log: bpl-061-compiler-fix-round-6

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W46 for coordinator coord-1231-0239)
Plan IDs: BPL-061

## Summary
Fix round on #1206 after the read at d72d9b70b (Claude Sonnet 5.6: one Medium, four Lows). The steps for the caller in 5.9, written in round 5, are taken out again, because they did not fit ADR-0060 and ADR-0087. The open part is Q-1036. #1198 and ADR-0187 are not touched.

## Files touched
- contracts/engine-adapter.md: 5.9 (shorter), two sentences in 5.6.6, ADP-C-082, 15.1, the 0.5.0 entry.
- docs/open-questions.md: Q-1036.
- services/blueprint/tests/adapter: conftest.py and test_adp_members_events.py.

## Findings
- Medium 1, fixed. 5.9 keeps what the adapter does with one call, and what the two accepted records say about who makes it, with their numbers. It states the requirement: a removal must not wait for a member it has nothing to do with, and no site goes live before that is solved. How is Q-1036, with three answers, what each one costs, and no recommendation.
- Lows 1 to 3 went with the steps. What was behind them stands in Q-1036 as what every answer has to solve.
- Low 4, fixed. On an adapter whose harness does not state `member_rules()`, every case now runs on that adapter. The 23 that need a new rule are expected to fail, strictly; the other 17 of the file pass there for real. An adapter that follows a rule without stating it turns the run red.
- Info: the ids of kept documents are in no log line, internal logs included; what `recovery_required` does to the company's other calls is for ADR-0039 items 7 and 20.

## Tests
- Expected failures: the same 23 on both harnesses of the engine adapter, here and in #1207 at e87dce3d. With an adapter that follows the rules and does not state it, all 23 turn red.
- Suites: see the pull request.

## Security look (by the author, before the push)
- The text gives no way to build a call that the store did not write and sign. The open gap is named and blocks going live. No adapter code changed.

## Tokens or cost
Unknown.

## Next step
Q-1036 needs both founders before the sync part of the role store is built. BPL-061, third change: the test adapter takes over 9.4 item 8 and 5.6.6.
