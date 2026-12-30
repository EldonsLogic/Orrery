# Session log: cmp-047-merge-main-1228

Date: 2026-12-28
Author: eldon
Tool and model: claude-code, Claude Opus 5.6
Plan IDs: CMP-047, PLT-039, WEB-062

## Summary
PR #1090 is joined with `main` (786818bb), the open gaps of the staff desk are closed, and answered points are written into the plan and the questions.

## Files touched
- Join: `contracts/events.md` and `contracts/README.md` by hand (0.11.0 of #1098 and 0.12.0 of this PR, both kept), the decision index by the helper.
- `services/control-plane/packpublish/workflow.py`: the evidence and the review reference are fixed for the whole version, whatever its content and its kind of change; nothing is fixed before the audit entry `country_pack.sign_off` is written. `ports.py`: the description only.
- `web/app/src/packpublish/model.ts`: the list is read again after `PP-023` and `PP-026`. `en.json`, `ar.json`: the `PP-023` sentence. No native speaker has read the Arabic.
- ADR-0150, ADR-0152, ADR-0166 (all Proposed), two README files: the same facts.
- `docs/PLAN.md`: CMP-047 and PLT-039 `done`; WEB-062 carries the partner's condition on PR #981. `docs/open-questions.md`: Q-775, Q-971, Q-976.
- `docs/legal/licence-register.md`: `lucide-react` 1.96.0, as the lockfile has it since #1137.

## Decisions
- None new. The answers are quoted with their links in Q-775, Q-971 and Q-976.

## Tokens or cost
Unknown.

## Next step
Before the merge of PR #1090: both founders answer the three questions on the stricter readings of ADR-0152 (in the PR text), and another model and the partner's side read what came after fe49b367.
