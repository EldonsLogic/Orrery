# Session log: dsc-022-licence-row

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: DSC-022

## Summary
Fixed the licence-scan failure on PR #394: the CI install of `rfc3339-validator` had no licence-policy row.

## Files touched
- scripts/licence_policy.json: python row `rfc3339-validator`, MIT, no pinned version (outside the PR's original files)
- docs/legal/licence-register.md: section 1e row with source URLs and access date 2026-12-05 (PyPI metadata MIT, version 0.1.4; dependency `six` MIT)

## Decisions
- None. Licence verified at pypi.org/project/rfc3339-validator (MIT) on 2026-12-05.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Confirm CI licence-scan is green on #394; DSC-022 review continues as before.
