# Session log: cmp-047-q-980-roll-back-settings

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
Q-980 is built in PR #1008 as both founders answered it on 2026-12-26 (option A). It closes M2 of the partner side's review.

## Findings
- `scheduler.py`: a roll-back that the registry refuses because the older version does not allow one of the company's own settings ends this company `rollback_blocked`. It stays on its version and is named in the schedule and in its own audit entry (`company_settings_not_allowed`). The others go back, the schedule ends, and the market can get a corrected pack.
- `pinregistry.py`: only a plain `False` from the settings check says that they do not fit. Any other unclear answer is now `registry_unavailable`: the roll-back holds and a release tries again.
- A forward move with the same refusal holds `move_failed`, as before.
- Own security review: no open finding. Known and accepted with option A: a company with such a setting stays on the taken-back rules until a next schedule. The alert to both founders is part of CMP-054.

## Decisions
- None new. Q-980, ADR-0093 section 6, ADR-0152, the README and the CMP-054 row say what is built; both ADRs stay Proposed.

## Tests
- `test_rollback_settings.py`: 10 cases were red before the code. Eight one-line breakages in a copy each turned a test red.
- Not run: a real store or settings source; none exists yet.

## Tokens or cost
Unknown.

## Next step
CMP-047: a read of this change by another model (RULES 42) and the partner side.
