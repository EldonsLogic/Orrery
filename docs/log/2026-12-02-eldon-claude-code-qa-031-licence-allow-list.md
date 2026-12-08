# Session log: qa-031-licence-allow-list

Date: 2026-12-02
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: QA-031

## Summary
CI licence allow-list from the agreed module expansion (ADR-0076 item 9, PR #392; the partner's condition 2): any dependency outside the list fails the PR unless an exception names a licence-register row.

## Files touched
- scripts/check_licences.py, scripts/licence_policy.json: the check and its policy (allowed list, OFL for `@fontsource/*` only, never-allowed list, exceptions, the Python licence map).
- scripts/tests/test_check_licences.py: 11 tests (allowed, unknown, never-allowed, AND and OR expressions, fonts, LGPL with and without a register row, missing licence, Python requirements and pyproject, dot folders skipped, the repo passes).
- .github/workflows/ci.yml: Python check in the repo-hygiene job. .github/workflows/web.yml: npm check after install; runs when the script or policy changes.
- docs/legal/licence-register.md: section 1d, the four exceptions found today (sharp-libvips LGPL, BlueOak, argparse Python-2.0, caniuse-lite CC-BY-4.0).
- docs/PLAN.md: QA-031 (doing).

## Decisions
- The four exceptions above are recorded as acceptable (reasons in the register). QA-031 delivers QA-027 from PR #407 under the ADR-0076 wording.

## Tokens or cost
Unknown.

## Next step
- Transitive Python dependencies are not checked (no lockfile); revisit when services get a lockfile.
- The import rule (ADR-0080 points 2 and 3) is QA-022 (PR #413) and QA-024 (partner).
