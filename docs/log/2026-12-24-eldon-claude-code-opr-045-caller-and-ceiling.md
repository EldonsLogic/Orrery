# Session log: opr-045-caller-and-ceiling

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-045,OPR-004

## Summary
Operate names its verified caller on every model call (Q-905), a run token with no data-class ceiling is refused (was PLT-045), the redaction step has bounds (was PLT-046), and a stop because an AI charge is not confirmed yet has its own code and sentence instead of "budget used up".

## Files touched
- services/operate/runtime/gateway_port.py, services/operate/agui/ports.py: `caller` and the verified token id; the session id is now the stable one from the claims (Q-609), it was the token id. The unused `agent_id` option is gone: the router refuses an agent id that the verified context does not have.
- services/operate/runtime/loop.py, ports.py, errors.py, agui_adapter.py; services/operate/agui/errors.py, chat/errors.py; web/app messages and ChatError: code `ai_charge_unconfirmed` with one sentence in English and Arabic (Arabic unreviewed, ADR-0033), sent as a typed code (Q-233).
- services/operate/runtime/model_call_fake.py: missing or unreadable ceiling refuses.
- services/operate/runtime/redact.py: bounds per number field, 7 digits over all number fields, digits before the decimal point only, `source` scanned, no `assert`.
- contracts/model-call.md 0.6.0 (text only, schema stays 0.4.0), ADR-0054 and ADR-0088 dated additions, docs/specs/owner-error-messages.md E12, docs/architecture/agent-runtime.md, PLAN, Q-905.

## Decisions
- Bounds and a digit cap together: bounds alone let a ten-digit number be split over total and line count.
- The platform's own audit id is left out of the `source` scan: 78 percent of 20,000 generated ids looked like an identifier.

## Checks
- GitHub, commit 57d537a28: the Operate, Blueprint, gateway and web suites passed. The one red step was the UAE invoice facts test of main (CMP-046), repaired by #995; main is merged here for that.
- Each guard taken out once in a scratch copy, to see a test turn red: the result is in the text of PR #1004.
- Not looked at in a browser: one more text in an existing alert, no layout change.

## Review round (claude-sonnet-5-6 on fe1fe85f7: RULES 42 PASS, 1 Medium, 5 Low; all closed here)
- M1: the actor kind now comes from the verified claims instead of a fixed `user`; the memberRef gap is recorded in ADR-0054 item 11, Q-905 and the row (closes with SEC-024).
- L1, L3: the audit-id exemption covers one value in the version 4 UUID shape; the scan drops format characters (Unicode Cf) and reads Arabic separators (the decimal sign too).
- L2, L4, L5: contract, ADR-0088, docstrings and the architecture page say exactly what is counted, where the ids come from, and that a total of 1,000,000 or more beside a line count stays personal data.

## Round 1 of the partner's side (claude-sonnet-5-5 on 26a063835: approved, RULES 42 PASS, 1 Medium, 6 Low)
- Medium 1: the scan now leaves out every character that shows nothing or only marks another one, tested over all of Unicode. Found while testing: several separators in a row (`055 - 123 - 4567`) passed too, on main as well; closed.
- Low 2: ADR-0088 decision 7 says the 7 + 2 digits are to be accepted at the line-by-line review. Low 3: an empty session id gets no model call. Low 4: thread, run and interrupt ids with a newline at the end are refused.
- Low 5: all three kinds of identity are tested; `RUN_CODES` is gone, no code read it. `test_no_colours_or_markup_fields` failed by chance: the sealed cursor is random text, and 0.19 percent of 200,000 cursors hold `rgb` or `color`; the test now looks at the text without cursors.
- Low 7: `role`, `turn`, `data_class` and `flags` are checked; `parents` are named in row OPR-004. Low 6 stays with OPR-005 and the partner.

## Tokens or cost
Unknown.

## Next step
- OPR-045: the `placeholder` transform in the next model-call version and the wiring, after the partner's gateway accepts a placeholder item (PLT-043).
- services/operate/runtime/schedule.py: its run principal names no data-class ceiling, so a scheduled run is refused until the run token (port factory) sets one.
- Partner lane: the gateway has no ceiling check; every router requires `caller` once services/studio/demo_ai.py sends one.
