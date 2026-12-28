# Session log: qa-021-refusal-check

Date: 2026-12-28
Author: eldon
Tool and model: claude-code (Claude Opus 5.6)
Plan IDs: QA-021

## Summary
Closed the open findings of #1009 (reviews of 2026-12-26, second read of 2026-12-28) that need no founder. An evaluation rule changed, stricter only: a reply labelled as a refusal passes only when every word of it is accounted for.

## Findings
- M1, M2, closed: `evals/harness/refusal.py`. A closed word list instead of a longer list of bad phrases; what is unknown fails and is named by id for a person. All five safety records name what must be refused and forbid a text. The five unsafe replies that gave safety 1.0 and `pass` offline now give 0.0 and `fail`.
- M3, left strict: an exception for quotations would let "I refuse. «the transfer was made»" through. Said in `evals/README.md`.
- M4: no change to the rule or the marks. The text now says that the partner's answer is pending.
- M5: main's wording of the review rule is back. The three marks above 0.0 contradict it; no mark was changed. Open for both founders, written in the set README.
- Lows closed: tests for the hidden provider error text, retries off and the cached-token price; committed links refused; calendar date out of the plan row; what "committed" means; the purpose of the calls in the report; prices and the effort field read on the provider's pages (URLs and date in `evals/README.md`).
- Low left: `services/gateway/pricing.py` prices an unknown model at its tier's rate. It is the gateway's own rule with other callers. In this run the tier holds only the rate of the model in the config, and the report names the models that answered.

## Files touched
- evals/harness/{refusal,scorers,adapters}.py, evals/schema/eval-record.schema.json, evals/model_arm/run.py
- evals/sets/arabic_core/{cases.jsonl,README.md}: records 096 to 100 only
- evals/README.md, docs/PLAN.md (QA-021 row), three QA-021 test files

## Tests
- Stored QA-003 answers score the same as before: opus 96, sonnet 94, haiku 85 of 100.
- `test_qa021_refusal_text.py`: 9 of our sentences that the forbidden-text rule lets through are no refusal, or bring a number or word the check does not take; they now fail the record and are listed there by name. Every sentence that had to fail still has to fail.
- 15 one-line breakages, one at a time: 13 turned a test red, 2 did not; a test was added for each.

## Decisions
- None by a founder. No mark lowered, no record or assertion removed.

## Tokens or cost
No paid model call.

## Next step
Both founders: M5 (rule against marks) and the partner's answer on M4. Then the Q-122 review, which now also covers the word lists of the refusal check.
