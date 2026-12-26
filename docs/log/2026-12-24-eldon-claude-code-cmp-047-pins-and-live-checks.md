# Session log: cmp-047-pins-and-live-checks

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
Parts (a) and (b) of what README listed as open for CMP-047, and the check of the accountant's stored approval from part (d). A company's first country pack version now comes from the schedule its market's accountant approved. Every signed move is checked against the signed pack's own upgrade policy, the company's settings and the stored approval.

## Files touched
- services/control-plane/packupgrade/firstpins.py (new): `first_pin` and `repo_pin`.
- services/control-plane/packupgrade/repopacks.py (new): reads the draft packs that ship with the code.
- services/control-plane/packupgrade/approval.py: the check of the stored accountant approval; the approval statement moved here from the scheduler.
- services/control-plane/packupgrade/pinregistry.py: live checks (pack bytes, `compatibilityRange`, `migrationRequired`, company settings), everything read again just before the write, and findings of the #744 review.
- services/control-plane/packupgrade/scheduler.py: stores the request id with the accountant's approval; the two pack policy refusals end a roll-back `rollback_blocked`.
- services/control-plane/packupgrade/ports.py, fakes.py, README.md; tests under services/control-plane/tests/packupgrade.
- docs/decisions/ADR-0152-first-country-pack-version-of-a-company.md (Proposed) and INDEX.md.

## Decisions
- ADR-0152 (Proposed): where a first version comes from. It holds two founder questions; the code refuses in both cases until they are answered.
- Q-947 and Q-948 are not built here. `docs/open-questions.md` on main records both as answered with option (a) on 2026-12-24; the build is left for the next slice of this row.
- Findings of the #744 review closed here: 1 (site class by staff only), 2 (index read again before the write), 3 (a repo pin no longer holds the market), 4 and 10 (transient codes), 5 (README), 6 and 7 (guard tests), 8 (malformed index entries and rows refuse), 11 (the pin is checked before a row goes to production).

## Tokens or cost
Unknown.

## Next step
CMP-047, second PR on top of this one: cancel of a forward request by its id with the race against its answer, the `country_pack.pin_changed` event, and the open Low findings of #843 and #930.
