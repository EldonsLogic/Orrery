# Session log: opr-021-tool-calls

Date: 2026-12-17
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-021

## Summary
Slice of OPR-021 (Tier 3, tenancy and idempotency): the Tool API call service `toolapi/calls.py` with the durable deduplication store of Q-613 (`toolapi/dedup.py`, sqlite, tenant-scoped, bound to subject and input hash) and the 2-decimal quantity refusal of Q-557 (`toolapi/quantity.py`). No write route is registered; the engine, role check and audit sink are injected ports (synthetic data, local demo).

## Allowed paths (listed before editing)
- services/operate/toolapi/ (new: quantity.py, dedup.py, calls.py)
- services/operate/tests/toolapi/ (new test files)
- docs/PLAN.md (row OPR-021 text only), docs/log (this file), services/operate/README.md (one paragraph)
- scripts/lanes.json is read only; services/operate/ is already Eldon's lane. No web/, report, department-home or stream paths.

## Files touched
- services/operate/toolapi/{quantity,dedup,calls}.py: new
- services/operate/tests/toolapi/test_tool_calls.py: 48 tests, written first (they failed on import before the code existed)
- services/operate/README.md, docs/PLAN.md (OPR-021 row text): notes

## Tests
`python3 -m pytest services/operate/tests -q -n auto`: services/operate and evals: 3275 passed, 13 skipped, 22 xfailed.

## Not done
The recorded-approval store (agent R2 and tainted R1 are always refused). Audit records omit redacted arguments (hash only).

## Decisions
- Open items of OPR-021 checked on origin/main: Q-105, Q-108, Q-140 landed (#467, #650, #748, #611). Q-104 is still open (correction after the Opus review). Q-157/Q-162 wiring needs the OPR-004 compile path (OPR-004 depends on ERP-008, the partner's, todo): left. This slice does Q-613 and Q-557 only.
- Role and scope loading is OPR-004: an injected `Authorizer` port is called on every call and on every replay; missing or raising authorizer denies.

## Tokens or cost
Unknown.

## Next step
Q-157/Q-162 once OPR-004 lands; ERP-041 covers the importer and adapter side of Q-557.

## Review round 1 (Opus security review of #767)
Fixed all 13 findings in this PR. Tests first: 28 of the new tests failed before the fix (red count observed), then 78 passed. Human tainted calls: tool-api.md 4.1 (lines 120-121) ignores `tainted` for humans, section 10 still refuses tainted ledger, tax and external-send writes for every caller; both are applied. Transition tools are refused as a whole until per-transition rules are enforced. Not done: durable audit spool for the final record (gateway rows).

## Review round 2 (Opus delta review, APPROVE with N1 to N6)
N1: no code change; Q-900 in docs/open-questions.md records the 4.1 versus 10 conflict (Owner Eldon, before any route binds). N2: a pending key older than `stuck_after_s` answers non-retryable `upstream_timeout_unknown`; `ToolCallService.stuck_pending` is the alert hook. N3: the unknown outcome is `engine_error` with `details.reason: upstream_timeout_unknown` (that reason is not an id in the error catalog). N4: audit records carry `record_id`; the sink must be idempotent on it. N5: non-string audit fields are capped or replaced by their type name. N6: floats in engine results become strings. 8 of the new tests failed before the fix; 95 pass.

## Review round 3 (Fable second opinion, F1 to F7)
F1: risk floor for every caller: R3, R4 and `approval.decide` refuse with `approval_required`; tainted human refused on effect tools and R2 and above (Q-900 option c keyed on risk class, recommended in the entry). F2: `agent_class`, `tainted` and `agent_creatable` must be exactly False or True (anything else is agent, tainted, not creatable). F3: any engine exception on a write is a stored unknown outcome; only a typed `EngineRefused` is a plain failure. F4: a read needs kind read, R0 and no effect. F5: fullmatch and lower-case UUID keys. F6: duplicate tool names refused; private deep copies of tools and arguments, ports get their own copies. F7: BaseException writes a terminal record and re-raises; audit records carry `agent_class` and `tainted`. Tests first: 46 failed before the fix (sweep over both generated sets x four caller classes); mutating the floor line fails 14. 594 pass in test_tool_calls.py.

## Review round 4 (guarded copy, case-insensitive gate)
The argument deep copy now runs inside the guarded region: an uncopyable value (a lock) writes the terminal audit record and returns `internal_error` with no execution. The `approval.decide` gate compares the normalised (trimmed, lower-case) name. Tests first: 3 failed before the fix; 598 pass in test_tool_calls.py.

## Review round 5 (Fable delta read of #767, N1, N2, N4 and Q-900)
N1: an unknown outcome row now has its own state (`unknown`): it never expires, is counted by `stuck_pending`, answers the same key with the unknown outcome and never re-runs the engine; audit records carry `outcome` and `reason`. N2: `role_ids` that is not a list or tuple of text is refused before the engine, and a terminal audit record is attempted even if the full record cannot be built. N4: quantities use `fullmatch`, an object under a quantity key is refused. Q-900: `export` counts as an effect (code and answer text); (c) depends on the runtime confirm card for tainted R1, (a) alone holds. Tests first: 14 failed before the fix, 614 pass in test_tool_calls.py. Not done: N3 (a new key after an unknown outcome runs again, by design, belongs with Q-611).

## Review round 6 (Opus round 4, L1 and L2)
L1: when the terminal audit record fails after the engine ran (a write that is done or of unknown outcome), `audit_unavailable` is now `retryable: false` and the stored outcome answers the same key; a failure before the engine ran stays retryable. L2: the export permission action is compared trimmed and lower-case, and any `effects.export` value other than exactly `false` (or absent) counts as an export effect. Tests first: 7 failed before the fix; 623 pass in test_tool_calls.py, 3239 in the operate suite.
