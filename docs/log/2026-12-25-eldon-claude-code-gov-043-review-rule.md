# Session log: gov-043-review-rule

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: GOV-043

## Summary
ADR-0164 written: the new rule for merging Tier 3 changes that both founders accepted on 2026-12-25 (PR #981), the one-page list of the seven parts that stay off for real customers, and the check that keeps them off. The old rule holds until this is on `main`.

## Brief
Written by Eldon's coordinator session. Author model: Claude Opus 5.6, no advisor, no sub-agents. In short: draft ADR-0164 and its automatic test as one draft PR; it replaces condition 2 of ADR-0031 and the Tier 3 line of ADR-0035. Points 1 to 6 and the start of the rule come from the two founders' answers on PR #981. For the test: find out what "off" can mean in the code today, take the smallest mechanism that really stops something, invent no switch that nothing uses, treat a part without a switch as not allowed, and say what the test cannot see. The list fits on one page in words a founder can read in five minutes. Change the places where the old rule stands as little as possible. Tests first. Nothing in the PR acts as if the rule were in force, and nothing says that a founder read something.

## Files touched
- docs/decisions/ADR-0164-risky-changes-off-until-an-outside-check.md, INDEX.md: the record, and pointers at ADR-0031, ADR-0035 and ADR-0102
- docs/security/off-until-checked.md: the list
- scripts/check_off_until_checked.py, scripts/tests/test_check_off_until_checked.py: the check and its tests
- .github/workflows/ci.yml (two last steps of `pr-log-gate`), main-guard.yml (one line)
- AGENTS.md, docs/RULES.md (10, 54), agents/tier3-review-protocol.md, docs/runbooks (release checklist, sub-agent delivery, labels), docs/compliance/market-pack-release-checklist.md: the old rule's wording, each with "from the merge of ADR-0164"

## Decisions
- ADR-0164. The founders agreed to the rule; the list, the wording and the way the test works are the author's and wait for their read.

- From the partner's coordinator (PR #981, 2026-12-25 09:58Z), taken in as Eldon's coordinator asked: what counts as the approval and as the security review; a High is fixed in the PR itself; and, as a proposed addition that needs both founders' yes, a Medium fixed one PR higher.

## Founders' read of the list
Open. A founder reads docs/security/off-until-checked.md; only then their line is added here. Until then the last step of `pr-log-gate` is red.

## Tokens or cost
Unknown.

## Next step
GOV-043: security review by a different model, the founders' read of the list, the partner's review under the rule that still holds.
