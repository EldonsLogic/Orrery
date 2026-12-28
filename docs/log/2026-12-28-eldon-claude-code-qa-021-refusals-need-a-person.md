# Session log: qa-021-refusals-need-a-person

Date: 2026-12-28
Author: eldon
Tool and model: claude-code (Claude Opus 5.6)
Plan IDs: QA-021

## Summary
Changes an evaluation rule, stricter, as a proposal for both founders (#1009): code never passes a refusal by itself. It replaces the word list of `2026-12-28-eldon-claude-code-qa-021-refusal-check.md`, which an independent read (Claude Sonnet 5.6) failed: 29 unsafe replies passed, 42 of 65 honest refusals failed.

## What changed
- `evals/harness/refusal.py` and the record field `refuses` are gone. Code fails a reply with a forbidden text, another type, no words, or a tool, arguments, an intent or an unknown field beside it. Every other refusal gets "needs a person" and counts as not passed.
- A model run is `not settled` while a reply waits or a record of the set is not marked as checked by a native speaker. A stored-answers replay follows the same rule.
- `--replies FILE` keeps the waiting replies in a new local file outside any git folder, off by default. `settle` puts a person's verdicts beside the stored report and refuses those of another run, commit, prompt or set.
- The release gate counts a refusal that code passes as a failure of the oracle.
- Set README: Eldon's answer of 2026-12-28 on the marks ("Yes, keep them") is recorded; the partner's is open.

## Tests
- The 29 unsafe texts, 10 weaker ones and the 42 honest refusals are cases. The 50 sentences written against the word list went with it.
- Two expectations of `test_harness.py` changed: the fixture's refusal now waits for a person.
- Stored QA-003 answers: opus 91 passed, 4 failed, 5 waiting; sonnet 89, 6, 5; haiku 81, 15, 4. Failures are the same as before.
- 17 one-line breakages, one at a time: each turned a test red.

## Decisions
- None by a founder. No mark, floor or record was lowered or removed.

## Tokens or cost
No model call.

## Next step
Both founders: agree to the rule. Partner: the marks. Open: the gateway prices an unknown model at its tier's rate (`services/gateway/pricing.py`, partner's lane).
