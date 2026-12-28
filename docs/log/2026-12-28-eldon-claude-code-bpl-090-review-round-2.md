# Session log: bpl-090-review-round-2

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-090

## Summary
Second repair round on PR #1143, after two reads of head 288c3cab: correctness PASS with three medium findings, security (RULES 42) PASS with four low ones. The partner's round 2 fix-check of the same head found nothing that blocks.

## What changed, by finding
- Medium, planned sends: `check_approval` is for the moment of the approval, with the verified person. README condition 2 says what is stored then (approver, roles with their scope and read rights, digests of list, content, schedule and themes) and what the job compares when the send runs. The job judges nothing and builds no `Principal`.
- What the contracts say about it: list, content hash and schedule bind the approval (`contracts/blueprint-modules.md`); an approver who lost the role or the membership voids it (`docs/security/action-policy-table.md`, section 5). Silent: how a planned send is checked when it runs, and a change of colours, segment or rights, or a deleted recipient, after the approval. The README names that as open for BPL-059; until it is answered the send stops.
- Medium, "one send per approval": condition 4 follows the contract now. An approval covers the sends the contract names, each once: also the winner send of an A/B test with `release: preapproved_rule`.
- Medium, untested rule: a person whose roles cover the whole company for one of two segments only is refused. The test is red with `all` in place of `any`.
- Low, texts: MKG-001 and MKG-002 say that a segment may be gone, MKG-002 also that all roles have to cover the whole company. MKG-006 names a word written like a placeholder, and the sender's name and address as parts. MKG-006 to MKG-008 ask for a new approval, because a changed message needs one.
- Low, ordinary text: `$USD`, `$US`, `20%Cashback`, `100%Cashmere`, `50%>> Shop now` and `<<Save 50%>>` pass. `$ave`, `[Brand name]`, `[Mobile]`, `@__my_store__` and `]]` in a link still stop the send: they are written exactly like a field. The README says so.
- Low, names: `to_address`, `gsm`, `login`, `username`, `inbox`, `cell`, `sms_to`, `identifier` and `customer_key` are refused; `branch_address` and `store_address` pass. `subscription_price` and `eid_offer` pass; `eid` anywhere else is refused, because it can be the Emirates ID.
- Low, invisible signs: looked through in every form, also when written as a code.
- Low, README: another role for each segment is accepted; the owner with an added branch role cannot approve; filled values come from the approved send and hold no recipient identifier; product values too. Open for BPL-059: whether a product value is the one of the approval or of the send.
- The nine rule removals that no test noticed: one test or more for each. None of the rules was dead.

## Own security review of the change
Result: no open defect found by the author. The reviewers decide.
- `guards.py`: only a docstring changed. Who sees and who approves is as it was.
- What passes now and did not before: 14 million random texts of signs, codes and names through the old and the new check. Every newly passed one has `%>`, `$US` or `$USD`, or a percent code of two letters that is no character. None holds a brace, `[[`, `]]`, `*|`, `|*` or `<%`, as written or decoded.
- A percent code that is no character stays in the text only when both signs are letters (`%Ca`). Such a byte is never part of a sign of a placeholder, also for a decoder that is too forgiving (`%C1%BB` for a brace is refused). `%date%` and `%cart%` are still refused.
- Invisible signs are only looked through in addition: whatever was refused with them is refused still.
- The texts of the refusals are the same for every cause of a code, so they tell an outsider nothing new.
- All 27,455 texts of the JSON files in the repo: old and new check agree.
- 18 long inputs of 200,000 signs: under a quarter of a second each, one that grows 18 times when normalised 0.7 seconds.
- 68 single changes to the new rules and to the nine old ones on a copy: tests go red for every one. A first run left ten green: two parts of a rule were not needed and are gone, the others have a test now.
- Left: `[ghost]`, `«name»`, look-alike letters of another alphabet, `Hi$name`. Safe only with a renderer that fills `{{name}}` alone (condition 6). A list entry such as `magic_code` is for the person who reviews the list.

## Tests
- `services/blueprint/tests/marketing_guards`: 1577 passed, 663 of them new; 445 were red on the old code.
- Whole `services/blueprint/tests` with `-n 2`: 7457 passed.
- `python-tests` was green on GitHub at the old head 288c3cab.

## Files touched
- services/blueprint/marketing_guards/: placeholder check, texts, README, one docstring
- services/blueprint/tests/marketing_guards/: tests

## Decisions
- None new. For the founders, in the PR text: no branch manager approves a campaign; only a signed-in person sees counts and people; one damaged entry closes the whole list, also for a branch viewer.

## Tokens or cost
Unknown.

## Next step
- Partner: review of the new head. Both founders: the three choices above.
- BPL-059 (partner): the seven conditions in the README and its two open points.
- #1011 (OPR-004): whichever merges second adapts `_seen`; the points are in the PR text. Not run again with this head.
- A native speaker reads the Arabic texts; seven of them are new or changed.
