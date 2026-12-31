# Session log: opr-045-step-id

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-045

## Summary
PR #1053 takes in `main` at `e1810fc3b`, and the one open Low of its last review is closed: ADR-0160, the model-call contract and its schema now name the same single step id for a placeholder item.

## The step id
- `source` of a `placeholder` item ends with exactly `placeholder:highly_sensitive.v1`. Before, the schema and the contract took any step id, so the example with `placeholder:none` was valid.
- Refused now: another step, another version, a letter in place of the dot, a line break at the end, a second step after it. 12 new cases were red on the old schema. Each of the four parts of the new pattern, taken out alone in a copy, turns a test red.
- ADR-0160 lists the exact id among the rules that the gateway's own check must hold.
- No new contract version: 0.7.0 is new in this pull request, and the gateway and the stand-in for tests refuse it. Another step id later needs a new contract version; the contract says so.

## Main taken in
- **The clash:** `docs/PLAN.md` and `docs/decisions/INDEX.md`, joined by row with `scripts/merge_bookkeeping.py`; `scripts/check_merge_bookkeeping.py` passes for this join. `contracts/README.md` and `docs/open-questions.md` joined without a clash. Against `main` these four files differ only in the rows of this pull request.
- **Every code file** of this pull request is byte for byte as before the join; `main` changed none of them.
- **Contract version:** `main` still has model-call 0.6.0, so 0.7.0 is free.
- **The words for PR 988** (contract sections 1, 5, 6 and 8): `main` did not change the gateway's router, metering or redaction check since they were compared.

## Files touched
- `contracts/model-call.schema.json`, `contracts/model-call.md`, `contracts/tests/test_model_call_placeholder_contract.py`
- `docs/decisions/ADR-0160-model-call-0-7-0-placeholder-transform.md` (Proposed)
- the merge, and this log

## Checks
On the joined tree with the step id closed, on a Mac:
- `contracts/tests` with the gateway's redaction check: 1,568 passed. Drafting tests that read this schema (`services/blueprint`, `evals`): 433 passed.
- `services/operate`, every folder: runtime 1,421 passed and 1 failed (below); agui 591; toolapi 1,765; the other folders with the tenant memory 3,968. 202 skipped, among them the tests that need a PostgreSQL or Valkey server; those run on GitHub.
- **The one failure is not from this pull request:** `tests/runtime/test_valkeystore.py::test_nobody_there`, the same file as on `main`. It expects a refused connection from a port that nobody listens on. macOS lets such a connection time out (tried 20 times with plain sockets); on Linux the check `Limit store on Valkey 9.1` passes.
- `check_docs`, `check_repo_hygiene`, `scan_secrets`, `check_plan_independence`, `check_contracts`: pass.
- Not checked: the law question (Law 151/2020), any real gateway or model.

## Decisions
- None. Open as before: both founder questions of ADR-0160; the partner's yes to the words for PR 988; Eldon's own answer on case 2 of section 5.

## Next step
OPR-045: both founders answer ADR-0160. Then the gateway acceptance (PLT-043) and the wiring in Operate.
