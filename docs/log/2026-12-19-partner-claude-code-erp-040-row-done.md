# Session log: erp-040-row-done

Date: 2026-12-19
Author: partner
Tool and model: Claude Code / Claude Opus 5.5 (coordinator 199)
Plan IDs: ERP-040

## Summary
Sets ERP-040 (one engine pin manifest) to `done`: its last PR is merged. Evidence log for a row finished outside this PR (ADR-0102 item 8).

## Evidence
- PR #840: manifest copies, verifier checks and the document guard. PR #856, merged 2026-12-19 14:36Z at ac46d978 with Eldon's approval and line-by-line record: the Dockerfile takes the base image from the manifest as a build argument with no default, the licence gate reads the manifest, and the pin-copy guard runs in CI when only `engine-pins.json` or a document it checks changes (the part the row still named as open).
- The images build from the manifest: workflow run 50494606041 (branch head b3b92722), step "Build the engine images" passed. The same run is red at the next step, the licence check, because packages without a licence register row remain. That is QA-044's work, not this row's.

## Files touched
- `docs/PLAN.md`: the ERP-040 row, text and status.

## Decisions
- None.

## Failed or not checked
- Two small follow-up edits were outside this PR's paths and are still to make: the "still copied by hand" sentence in `docs/architecture/engine-version-policy.md` section 2 (it still names the Dockerfile `FROM` line), and `engine-pins.json` in the local pre-commit hook `engine-image-licences` (CI already runs that gate on every PR).

## Tokens or cost
Unknown.

## Next step
Make the two follow-up edits in the next partner PR that touches the engine image files.
