# Session log: opr-004-engine-port-round2

Date: 2027-01-01
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: OPR-004

## Summary
The partner's first full read of #1252 (head `43f2c2e5`) approved it with six Low and two Nit. #1252 was merged on that approval, so the fixes come with the next change of this row. All eight are fixed, the failing test first.

1. The port judges only with a plan copy of the same revision as the tool; another revision is a `conflict` (`denied_by` `plan`), before any look at the record.
2. A write is proven by its state too: `submitted`, `cancelled`, the move's state, or the same state for an edit. The test store moves the state.
3. The sentence for a `conflict` fits the record, a named record and the plan; the contract says that a try after it needs a new key.
4. Two new sentences per language for `engine_error`: nothing saved, and outcome unknown.
5. A file id that is sent back unchanged stays refused: nothing here can prove which files a record holds. The answer says what to leave out. A change that sends rows of a table with a file column is refused too, because a row sent without its file would lose it.
6. Tool API 0.10.2 and error catalog 0.8.1: `record_already_submitted` and `record_already_cancelled` are `guard_failed`, so a state has one class and one retry advice.
7. A master record without a workflow is not deleted through the port.
8. Tests for the exact type of the store's "not written" and for the order of the named records.

The open points of that read on duties 3 to 7, 10 and 11 stand as short sentences in the duty list.

## Files touched
- `services/operate/toolapi/engine_port.py`, `authorize.py`, `calls.py`, `errors.py`, `i18n/refusals.json` (Arabic unreviewed).
- `services/operate/tests/toolapi/test_engine_port_proof.py` (new), `test_engine_port.py`, `test_authorize_files.py`, `test_errors.py`, `live_records.py`.
- `contracts/tool-api.md`, `contracts/tool-api-error-catalog.json`, `contracts/README.md`, `contracts/tests/test_tool_api_refused_writes.py` (new) and the four tests that name a version.
- `docs/decisions/ADR-0153-who-may-call-which-tool.md` (Proposed), W1 to W4; `services/operate/README.md`, the duty list.

## Tests
Local, Python 3.12, all passed: `services/operate/tests/toolapi` 2441, `contracts/tests` 1743, and the tests that read the error catalog (`tests/reports`, `test_metric_tool.py`, `test_receivables_reminder.py`) 890. Each new or named guard was switched off once: 15 of 15 turned a test red. Not run: anything on a real engine.

## Decisions
- ADR-0153 W1 to W4 (still Proposed) hold the decisions above. The founders' open questions there (Q-796, attached files) are unchanged.

## Tokens or cost
Unknown.

## Next step
OPR-004 stays `doing`. #1252 is merged without this commit, so it goes out with the next change of this row, on `opr-004-schedule-role`.
