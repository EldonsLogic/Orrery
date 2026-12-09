# Session log: bpl-086-canonical-adapter-id

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-086

## Summary
Made #598 follow main's canonical adapter id rule (BPL-047, Q-53, ADR-0016; `test_adp_canonical_adapter_id.py` since c2b40181 and 54bf9d6c). After main was merged in, the 0.1.0 samples and the example Blueprint name `change_engine`, but the three 0.3.0 samples were still bound from the old `frappe` samples, so 6 CI tests failed (60 locally, incl. the derived binding cases). Regenerated the 0.3.0 samples with the repo's own derivation, `bind(t.sample(name))` in `test_adp_binding.py` (bind, then `testkit.seal`), written in the files' existing format (indent 2, sorted keys). Only `engineTarget.adapter`, the Blueprint base/target hashes, diffHashes, contentHashes and artifactIds change. No test, check or contract text changed; no code path names the id.

## Files touched
- contracts/examples/compiled-artifact-v0-3-{add-field,remove-field,add-workflow-state}.json: re-derived and resealed.

## Decisions
- None new: follows ADR-0106 point 7 (0.3.0 samples are the 0.1.0 samples bound by `bind()`) and ADR-0086 (canonical id).

## Tokens or cost
Unknown.

## Next step
Partner re-review of #598 (Tier 3). Local: services/blueprint/tests 3685 passed; adapter suite 363 passed on change_engine and make_frappe_harness each; contracts/tests 1068 passed; evals e2e rehearsal 22 passed; check_contracts, check_docs, check_repo_hygiene pass.
