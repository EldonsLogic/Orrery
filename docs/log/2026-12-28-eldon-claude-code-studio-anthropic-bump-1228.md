# Session log: studio-anthropic-bump-1228

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / sonnet-5.6
Plan IDs: WEB-062

## Summary
PR #1136 (dependabot, anthropic 2.23.0 to 2.25.0 in `services/studio/requirements-ai.txt`): `web` and `repo-hygiene` were red for one cause, `scripts/check_licences.py` ("anthropic==2.25.0 is not a recorded version"). The recorded version in the licence policy now matches.

- Licence: Apache-2.0 for 2.25.0 (https://pypi.org/pypi/anthropic/2.25.0/json, read 2026-12-28). Required dependencies are identical to 2.23.0.
- Changelog 2.23.0 to 2.25.0 (https://raw.githubusercontent.com/anthropics/anthropic-sdk-python/v2.25.0/CHANGELOG.md and https://github.com/anthropics/anthropic-sdk-python/compare/v2.23.0...v2.25.0, read 2026-12-28): no breaking change found for the calls in `services/studio/demo_ai.py` (client construction, `models.retrieve`, `messages.create` with `output_config`, the three error types, `usage`, `stop_reason`). A new stop reason `schema_enforcement_failed` is handled: anything but `end_turn` gives no output. The studio tests use a stand-in for the library, and no real call was made.

## Files touched
- scripts/licence_policy.json: anthropic recorded version 2.25.0

## Decisions
- None

## Tokens or cost
Unknown

## Next step
WEB-062: `docs/legal/licence-register.md` (anthropic row) still reads "pinned 2.23.0"; update it to 2.25.0 (outside this session's allowed paths).
