# Session log: opr-045-join-q904-q906

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-045

## Summary
PR #1053 takes in `main` at `5186212e4` once, and the model-call contract gets the two sentences for Q-904 and Q-906. ADR-0160 (Proposed) records them and the founders' answer on the law. Text only; no code changed.

## Main taken in, by hand in two files
- `contracts/README.md`: the row "Compiled artifact" is `main`'s (0.5.0), the row "Model-call interface" is this pull request's (0.7.0).
- `docs/open-questions.md`: Q-926 and Q-927 are `main`'s; Q-922 is `main`'s row with the two sentences that this pull request added on 2026-12-25 put back in their place.
- `docs/PLAN.md` and `docs/decisions/INDEX.md` joined without a clash. Against `main` these four files differ only in this pull request's own rows.
- `scripts/check_merge_bookkeeping.py` is red for this join, because `contracts/README.md` is outside its three files, and still red for the older `8ffb59ed2`.

## The two sentences
- **Q-904** (contract section 6 item 2): when the shared platform layer does not fit, the call is refused and the limit is not lowered.
- **Q-906** (contract section 1 rule 2; the table of section 2, section 8 and one description in the schema follow): the audit id is the verified session's `correlation_id`; the body's value is neither used as the audit id nor compared.
- Who decided: see ADR-0160. For Eldon's side the coordinator (an AI model) on Eldon's general word; Eldon has not read them.
- Compared with `services/gateway/router.py` on `main`: both are true there. `_reserve` lowers the limit with the headroom of the tenant's own layers only, and `_check_caller` does not compare the body's value; the usage event takes `correlation_id` from the verified context (`metering.py`).
- Contract version: still 0.7.0, which is new in this pull request; the words are in its change list.

## Found on the way, not changed here
- **Q-906 does not reach its goal yet.** `services/operate/runtime/gateway_port.py` fills the verified context's `correlation_id` with the run id, and the client sends that id (`services/operate/agui/request.py`).
- The router copies `ModelCallRequest.audit_id` to `trace.audit_id`; Operate does not fill it today.
- The fake port `services/operate/runtime/model_call_fake.py` follows the old wording in both points.
- `docs/architecture/model-gateway.md` (sections 3.3, 7 and 9.2) still has the old wording of both.
- ADR-0160 question 1 still says "open", and EG-RD1 and O9 of the real-data checklist do not name the acceptance, although both founders answered on 2026-12-30.

## Files touched
- `contracts/model-call.md`, `contracts/model-call.schema.json` (one description), `contracts/README.md` (join)
- `docs/decisions/ADR-0160-model-call-0-7-0-placeholder-transform.md`, `docs/open-questions.md` (Q-904, Q-906, Q-922)
- the merge, and this log

## Checks
- On the joined tree, on a Mac: both model-call contract test files, the gateway's budget and caller tests (`test_plt_011_slice2.py`, among them `test_the_shared_platform_layer_never_sets_the_limit`) and redaction check, Operate's fake port and caller tests: 257 passed.
- No test sends two different `correlation_id` values to the router; that part of Q-906 was read in the code.
- `check_docs` (1 old warning), `check_repo_hygiene`, `scan_secrets`, `check_plan_independence`, `check_lanes`, `check_contracts`: pass.
- The full suites run on GitHub only. Not checked: the law, any real gateway, database or model.

## Decisions
- ADR-0160 (Proposed): two points added, question 2 answered by both founders on 2026-12-30.

## Next step
OPR-045: a second model reads this head. Then both founders decide on ADR-0160.
