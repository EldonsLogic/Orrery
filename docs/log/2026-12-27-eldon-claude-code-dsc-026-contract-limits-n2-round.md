# Session log: dsc-026-contract-limits-n2-round

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: DSC-026

## Summary
PR #1051 takes in PR #1007 with the fix of the Medium N2 (a waiting event is settled for one address only), and the words of the contract and of ADR-0158 now say what that code does. No code of this pull request changed.

## Files touched
- The merge, three clashes joined by hand: `connectors/email/README.md` (the words of this branch, with Q-729 answered), `memory_store.py` (the list of tables of both sides), `contracts/connector-email.md` section 3 (Q-729 as in #1007).
- `contracts/connector-email.md` section 5, rule 2: an event without a time, or more than 300 seconds ahead, ends no wait; which entry settles a wait, and for whom; an event id that comes back with other content; an event that names several recipients.
- The same file, rule 3: a bounce, complaint or unsubscribe about a recorded send is applied whatever its time says, and one that needs the fallback of rule 2 is not, if it has no time or one too far ahead. And the one case in which an address stays closed although the person's opt-in is newer.
- ADR-0158 (Proposed), decision 10 and the founders' points: the same rules, and that the step to unblock one address is still to be built before real email is connected.

## Checks
- Each new sentence was compared with `webhook.py` and `gate.py`; the cases about time and about the older complaint were also run.
- Email connector 2,327 passed, all contracts 1,401, messaging connector 234.

## Decisions
- None. No new question for the founders came up.

## Left
- The step to unblock one address (Q-1005, point 2) is not built.

## Tokens or cost
Unknown.

## Next step
A reader of a different model reads the words since `1c93052e1`. DSC-026 stays `doing`.
