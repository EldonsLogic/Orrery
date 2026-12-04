# Session log: plt-041-model-call-redact

Date: 2026-12-04
Author: eldon
Tool and model: claude-code (Sonnet 5.5; design reviewed by an Opus advisor)
Plan IDs: PLT-041

## Summary
Model-call contract 0.4.0 adds the `redact` transform and a deterministic, default-deny redaction step (`services/operate/runtime/redact.py`) that the fake port uses to decide whether PD is cleared (Q-674). Tier 3: Eldon line-by-line review needed.

## Files touched
- contracts/model-call.md, model-call.schema.json: 0.4.0, `redact` valid only under 0.4.0, needs parents and pd_none; 0.3.0 requests still valid
- contracts/examples/model-call-request-redacted.json: new example
- contracts/tests/test_model_call_redact_contract.py: schema tests
- services/operate/runtime/redact.py, model_call_fake.py; services/operate/tests/runtime/test_redact.py, test_model_call_fake.py (two assertions updated for 0.4.0)
- docs/PLAN.md: PLT-041 done

## Decisions
- Advisor (Opus) review changed the design: reviewed profiles instead of caller allowlists, typed fields (no free strings), no arrays, raw number token scan, profile id in lineage, never mask-and-clear. No ADR; ADR-0054 untouched (another session owns PLT-042).
- Schema accepts 0.3.0 and 0.4.0 so the BPL-017 drafter keeps working.

## Tokens or cost
Not measured.

## Next step
- Eldon line-by-line review (Tier 3). Follow-ups outside this task's paths: contracts/README.md still lists model-call 0.3.0; the real gateway (PLT-009, partner lane) must implement the same checks; ADR-0054 wording is PLT-042.
- Real profiles per tool (only `order_summary.v1` exists as a fixture-grade profile).
