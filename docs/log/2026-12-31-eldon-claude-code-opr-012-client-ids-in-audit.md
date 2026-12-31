# Session log: opr-012-client-ids-in-audit

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-012,OPR-045,OPR-047

## Summary
Ids chosen by a client can no longer affect whether an audit line is stored. Last points of the second model's read of PR 1053 (PASS at `6e13fb03a`).

## What changed
- `client_ref` in `services/operate/agui/ports.py` gives an id that a client chose a name of fixed form. The stream's run events, the loop's events and the chat's message events carry that name. The event registry and the contracts are unchanged.
- From an id to its lines: the same id always gives the same name. From a line to the id: the chat's message record holds the run id of the line, and the spans of a run hold the id and the line's audit id.
- Report read routes: every call with a verified session leaves its line; where the line cannot hold the report id, `target_id` is null.
- A failed audit write of the stream and of the read routes is logged with the code only (the stream also names the event), without the error's text.
- contracts/model-call.md, line "Also in 0.7.0" (PR 988): it says now that naming the two cases is our reading of the partner's answer.
- docs/PLAN.md, row OPR-045: what is left is both founders' yes to ADR-0160 as a whole. Status unchanged.
- ADR-0160 (Proposed) and docs/architecture/agent-runtime.md follow the code.

## Why a name of our own form
- Refusing ids at the edge would turn away clients whose ids are valid, and the edge would need a copy of the registry's rules that has to follow each change of them.
- With a fixed form the registry's rules stay as strict as they are, in every data class, and no text of a client stands in a log that is never rewritten.

## Checks
- Red first by planted faults: 7 of 7 turned the new tests red.
- Passed: Operate stream 604, read routes 266, chat 152, privacy 424, reports 758, runtime 1648 (without the real Valkey), agent behaviour and reading evaluations 92, the demo's online answers 69.
- Own security read of the diff: nothing opened.

## Not checked
- Only GitHub runs the full suites, PostgreSQL, Valkey, the web and the real bench.
- No second model has read this head.

## Decisions
- None beyond the reason above.

## Tokens or cost
Unknown.

## Next step
A second model's read of the new head, then the partner's review of PR 1053 (OPR-045). OPR-012 and OPR-047 stay open for their other work.
