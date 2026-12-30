# Session log: cmp-047-main-into-1090

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
PR #1090 takes in the new head of #1050, and with it #1021, main at `f91454ac2` and #1008 (Q-980).

## Solved by hand
- `contracts/README.md`: the Tool API error catalog 0.5.0 from main, the event stream 0.7.0 from this branch.
- `docs/PLAN.md`, row CMP-054: this branch's row, with main's words on the alert (Q-980).
- `docs/decisions/INDEX.md`: ADR-0154 from main and ADR-0166 from this branch, both kept.
- `docs/open-questions.md`: Q-971 and Q-972 as answered here, Q-974 and Q-980 as in main. This branch had reworded option (b) in the open text of Q-980; main's answered row stands as it is.

## Changed without a conflict
- `packupgrade/README.md`: what row CMP-047 still waits for. Q-980 is answered, and so are the partner's part of "without a schedule" and the row for the list of former accountants (CMP-045).

## Tests
Pack upgrade and registry 1016 passed; pack publisher and pack contracts 257 passed. No code was solved by hand here.

## Tokens or cost
Unknown.

## Next step
CMP-047: the partner's review of #1021, #1050 and #1090, from the bottom up.
