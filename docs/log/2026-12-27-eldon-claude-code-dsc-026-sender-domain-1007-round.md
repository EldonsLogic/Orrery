# Session log: dsc-026-sender-domain-1007-round

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: DSC-026

## Summary
PR #1070 takes in PR #1051 at `25a6318d9` (with #1007 at `8dee4d7e0` and main at `7fbad8c0f`), records the partner's answer on Q-976, and closes the small Lows of the partner side's read at `e61457722`.

## Files touched
- Merge, by hand: `connectors/email/README.md`, `contracts/connector-email.md` section 10, `docs/decisions/INDEX.md` (ADR-0161, ADR-0162, ADR-0163), `docs/open-questions.md` (Q-976 of this branch; Q-1003 and Q-1008 of main; Q-1004 joined: "Built with ADR-0163" of this branch and the difference in words from #1051). Every row was compared by its ID with both sides: none lost, none doubled.
- `docs/open-questions.md` Q-976, ADR-0163 (Proposed), contract, README: the partner's answer ([PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8120490804)). Open for Eldon: whether the 24 hours also hold when a company that is new there proves the holder's domain. The code is unchanged: at once.
- `limits.py` (a comment), ADR-0163 decision 8 and contract section 10: one registered domain can lie under another without a new list, and until when a mail counts for both.
- `contracts/connector-email.md`: a sentence on 0.3.0, and the audit record `email.sender_domain` in section 12.
- `connectors/email/README.md`: a removed domain must not stay `verified`.
- `connectors/email/tests/test_sender_domain.py`: the wait after a move holds to the second, and a mail counts at both places. Two one-line breakages that stayed green before are red now.

## Decisions
- None. The founders' answers are answers to questions: ADR-0163 stays Proposed.

## Left
- Lows of the partner side for the next slice: L1 (an answer from before the holder's record came back), L3 (warnings matched by an equal time), L5 (the caller's clock), L6 (the list is read once for each process), L7 (no limit on names), and an example that holds `failingSince`.

## CI
- `python-tests` was red on `e61457722` in one test outside this change: `services/operate/tests/runtime/test_sharedlimit.py::test_one_call_tries_a_store_that_rests_and_all_return_when_it_answers`. It waits until nine of ten threads are done and then expects the tenth to have reached the store; on a slow runner the tenth is still on its way. This branch changes nothing under `services/`. The run before it was red in `evals/tests/test_factory_drafting.py`, also outside this change.

## Tokens or cost
Unknown.

## Next step
Eldon's answer on the open case of Q-976, then a reader of a different model. DSC-026 stays `doing`.
