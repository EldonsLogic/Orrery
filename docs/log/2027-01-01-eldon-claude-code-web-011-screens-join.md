# Session log: web-011-screens-join

Date: 2027-01-01
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W94 for the coordinator of Eldon's side)
Plan IDs: WEB-011

## Summary
Part 2 of WEB-011 is joined with main after the merge of #1249, the three Lows of the last read are fixed, and the row is set to `done`.

## Files touched
- `web/app/src/access/pages.ts`: a record id has the letters and the length that the server takes, and none that starts with the name of a page beside the record. A record type that no role with the chat reads closes the figures that count it, once the plan hides any field.
- `web/app/src/access/plan.ts`: reads `canUseChatActions` of a role, as the Blueprint contract has it.
- Tests in `pages.test.tsx` and `screens.test.tsx`: the letters of a record id, every page address written in other ways, and the rule for the figures.
- `web/app/README.md`, the comments in `pages.ts`, ADR-0159 (the partner's answer), `docs/PLAN.md`.

## Decisions
- No new decision. Both founders have said yes to "before the plan is approved only the first owner gets in" ([PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8281570045), point 2); ADR-0159, the README and the comment say so now.

## Findings
- The merge of main had no conflict.
- The table's answers on the four figures were compared with the server's own code: 1,500 made-up plans, each with 16 sets of roles, 96,000 answers. Looser: 102, all of a value made through a link, the one case that the README names. Stricter: 2,395 beside a role for a part of the company, and 63 in plans where the chat may act for no role at all.
- The row's text was checked against the code before it was set to `done`. Its three gaps stay named in it.

## Tests
See the pull request. Not checked: a real session, the real hosting, a screen reader by hand, the build of the online demo.

## Tokens or cost
Unknown.

## Next step
A read of the new head by a different model and the partner's read. OPR-011 waits for this row.
