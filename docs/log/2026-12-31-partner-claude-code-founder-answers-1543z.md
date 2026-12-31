# Session log: founder-answers-1543z

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-sonnet-5-5
Plan IDs: ERP-046,ERP-008,ERP-053,BPL-056,SEC-024,PLT-043

## Summary
The partner's answers of 2026-12-31 (15:43Z) go into the plan. The open questions (Q-1040, Q-1041, Q-661) follow after #1215, which edits the same lines. The two clean-up jobs of ERP-046 move to ERP-053; ERP-046 stays `doing` with one last check left. ERP-008 stays `doing`: its branch and warehouse limits move to SEC-024, but one named part is not built. No plan row is added; the plan still has 618 rows.

The partner's words, typed in the coordinator thread on 2026-12-31 at 15:43Z, verbatim: "A for all cards as recommended". Our post with every answer: [PR #950, comment 8258661285](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8258661285).

## ERP-046: what is built and what moved
- The row's work is on `main`: the engine adapter's component check (#674), the bench case (#761) and the last refusal on by default in every build (#1232, merged as `afd5ca3e2`). Offline tests, the bench case and ADP-C-074 to ADP-C-076 pass as the row says. The row is not closed in this change; its last check is named in the row.
- The two jobs left from ADR-0106 (the old 0.1.0 sample files moved or regenerated; every caller names the artifact form it wants, `artifact_schemas`) move to ERP-053 under RULES 53, with no new row. Source: the partner's answer above, the line "ERP-046 closes; its two clean-up jobs of ADR-0106 go into ERP-053; no new row" of comment 8258661285.

## ERP-008: what moved and what did not
- The partner's answer says the branch and warehouse limits go to SEC-024 on Eldon's three conditions ([comment 8254876676](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8254876676)): the row names the limits and how they are tested; ERP-008 says where they went; until they are built a role with such a scope stays as today. SEC-024 and ERP-008 say so now.
- As today means: a role with a branch, warehouse or department scope is applied with all its grants withheld, so it gets none of its rights (`adapter/frappe_backend.py` note `role_scope_withheld`; `adapter/role_scopes.py`, class 3). It is not refused at plan.
- On `main` for the rest of the row: ADR-0039 accepted ([#1153](https://github.com/EldonsLogic/Orrery/pull/1153), [#1203](https://github.com/EldonsLogic/Orrery/pull/1203) with the scope planner); the member sync and default deny ([#1207](https://github.com/EldonsLogic/Orrery/pull/1207), [#1212](https://github.com/EldonsLogic/Orrery/pull/1212)); hidden fields never a filter or sort in list requests, DENY-63 ([#1214](https://github.com/EldonsLogic/Orrery/pull/1214)).
- Not on `main`: the plan does not show the reason for each record type it withholds from a role. ADR-0039 item 4 class 3 says "That visible reason is not built"; the adapter keeps a code and an English sentence in its own list, and nothing under `web/` or `services/` shows it. The place list guard that enforces a warehouse limit does not exist either (`GUARDED_ENTITIES` is empty, `SCOPE_GATES_PASSED` is false). The list guard is moved with the limits to SEC-024; the plan reason is not placed in any row.
- So the flip of ERP-008 to `done` is not made. It waits for a founder to say where the plan reason goes (BPL-085 covers BPL-068 only, ADR-0039 item 4).

## Files touched
- docs/PLAN.md: ERP-046 says the two jobs moved and one last check is left (status `doing`); ERP-053 names the two jobs; ERP-008 says where its limits went and what stays open; SEC-024 names the limits, their tests and the interim; BPL-056 takes up artifact 0.4.0 and 0.5.0 before its first engine write; PLT-043 names the three inputs its wiring needs and that model-call 0.7.0 stays refused (first read of #1053, finding M1).
- docs/log/2026-12-31-partner-claude-code-founder-answers-1543z.md: this file.

## Decisions
- None new: this records the partner's answer of 2026-12-31 and Eldon's answer of comment 8256932119.
- Q-975 (fourth question) is not edited here: Eldon's side writes it together with the build of that answer (comment 8258861101).

## Tokens or cost
Unknown.

## Next step
A founder decides where the plan reason for withheld record types goes, so ERP-008 can close. ERP-053 and SEC-024 carry the rest.
