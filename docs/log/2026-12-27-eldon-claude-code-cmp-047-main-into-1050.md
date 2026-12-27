# Session log: cmp-047-main-into-1050

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
PR #1050 takes in the new head of #1021, and with it main at `f91454ac2` and #1008 (Q-980).

## Solved by hand
- `docs/PLAN.md`, row CMP-054: this branch's row, with main's words on the alert (Q-980).
- ADR-0093 section 6: this branch's text plus main's sentences on Q-980.

## Changed without a conflict
- `packupgrade/README.md`: a company whose settings did not fit can also go back alone on a founder's approval once they fit. The way back for one company asks the same check of the settings, so main's sentence about the next schedule was no longer complete here.

## Added
- Two tests in `tests/packupgrade/test_rollback_settings.py`: the way back for one company refuses while its settings do not fit and spends no sign-in, and works once they fit; another founder's approval of the rest does not ask a company again that ended `rollback_blocked`.

## Tests
Pack upgrade and registry 830 passed; pack publisher and pack contracts 151 passed.

## Tokens or cost
Unknown.

## Next step
CMP-047: the same join in #1090, then the partner's review.
