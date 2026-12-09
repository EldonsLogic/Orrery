# Session log: bpl-086-binding-proof-runs

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-086

## Summary
Line-by-line item 4 on #598 (head before this session 6bd95e0a): contract 15.1 asked the real adapter to return `requires_binding()` True from ERP-046, but the shared suite cannot pass with True, because testkit `provision` and `site_at_rev1` default to production sites and the suite applies 0.1.0 samples there. Checked by running the adapter suite with `ADAPTER_HARNESS` pointed at a fake built with `require_binding=True`: 223 failed, 61 passed; `-k adp_c_075` alone: 9 passed. The contract now says how ERP-046 proves ADP-C-075: two runs (whole suite on a test build with the refusal off and `requires_binding()` False; `-k adp_c_075` on the refusing build with True). Chosen over a testkit that switches to bound samples, which would rewrite most of the suite. Also stated (item 14): until the engine adapter lists a 0.3 contract version, a green ADP-C-074 to 076 proves the binding on the fake only.

## Files touched
- contracts/engine-adapter.md: ADP-C-075 and the 15.1 `requires_binding()` row state the two runs; the 0.3.0 changelog line names them. Version stays 0.3.0: 0.3.0 is introduced by this unmerged PR (main is 0.2.1), and the change is text in the same unreleased minor (contracts README rule 1).
- services/blueprint/adapter/harness.py, README.md; tests/adapter/test_adp_binding.py: docstrings and README row aligned; README states the fake-only proof until ERP-046.

## Decisions
- The ERP-046 row in docs/PLAN.md is the partner's (owner column) and was not edited; its text ("passes ADP-C-074 to ADP-C-076 (ADP-C-075 as MUST)") does not conflict with the two runs. The partner confirms the two-run method (a test-build switch for the refusal) in his review.

## Tokens or cost
Unknown.

## Next step
Partner re-review and formal approval of #598 (Tier 3); ERP-046 adopts the two runs.
