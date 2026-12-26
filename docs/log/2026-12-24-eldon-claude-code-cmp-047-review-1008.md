# Session log: cmp-047-review-1008

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
Fixes for the security review of PR #1008 (Claude Sonnet 5.6, at `8a884e2f`): 2 High, 1 Medium, 4 Low. Main is merged in. Each fix has a test that was red on the old code first.

## Findings and fixes
- High 1, a changed accountant blocked every new company: `first_pin` now takes the first schedule that passes every check. A completed one that gives nothing any more no longer hides the open one that waits.
- High 2, a roll-back said `rolled_back` while a company with a first pin stayed on the pack: the scheduler now asks the registry for every company still on that content, ends `rollback_blocked`, and names and audits each one.
- Medium 1, a company in production in one market could get an unsigned draft in another: refused. The other way round, a production row for a company that is on a draft elsewhere, is refused too; the review did not name it.
- Low 1: the accountant or a founder can replace the schedule's own `tenant_unpinned` hold with their own.
- Low 2: refused first pins and draft pins that point to a changed record get one audit entry.
- Low 3: README says that Q-947 and Q-948 are answered and not built; Q-835, the loader's pin read and the two questions of ADR-0152 are tracked.
- Low 4: the list of the open schedule and the company's rows are read again just before a draft pin is written. The moment between that read and the write stays, and README names it.
- Added in the same round, found by the author of #1014: identity's session ids can begin with `-` or `_`, about one in 32, and a `ref` cannot, so the scheduler and the registry would refuse those people at random. `session_ref` writes the same `jti:` form as #1014. Nothing in the product builds an actor here yet, so nobody was hit. `rollback_pin` in `packpublish/workflow.py` has the same check and is not part of this PR.

## Decisions
- ADR-0152 stays Proposed. Questions A and B carry the answer from Eldon's side, given on a general word, with the limits of the review. The partner's yes is pending (Q-971, Q-972), and the code refuses both cases until then. The ADR lists what changes on that day.
- ADR-0152 now has a written rule for a missed canary window of a market's first version.

## Tokens or cost
Unknown.

## Next step
CMP-047: the review's findings on the stacked PR #1021, then Q-947 and Q-948.
