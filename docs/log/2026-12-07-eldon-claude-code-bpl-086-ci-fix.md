# Session log: bpl-086-ci-fix

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-086

## Summary
Made the Tests workflow green on #598: the conformance suite also runs against the engine adapter (change_engine and make_frappe_harness), which speaks only contract 0.1, so 55 ADP-C-074/076 cases that assumed contract 0.3 failed (on 98716638 too, not only after the line-by-line fixes). The cases now follow the ADP-C-072 pattern: an adapter that does not list contract 0.3 and artifact schema 0.3.0 must refuse a 0.3.0 artifact with unsupported_contract_version and no effect; an adapter that speaks 0.3 gets the full checks. No skips (conftest counts a skip as an incomplete run).

## Files touched
- services/blueprint/tests/adapter/test_adp_binding.py: speaks_03 and refused_as_unsupported helpers; ADP-C-074/076 cases branch on them.
- Merged origin/main (no conflicts).

## Decisions
- None new: follows ADR-0101 point 7 (sandbox and the engine adapter stay on 0.1 until ERP-046).

## Tokens or cost
Unknown.

## Next step
Partner Tier 3 review of #598. Local: 273 passed on the fake, change_engine and make_frappe_harness.
- Advisor (Opus): verdict OK; one minor defect fixed (sandbox apply case took its no-effect snapshot after the plan call).
