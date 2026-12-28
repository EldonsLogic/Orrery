# Session log: bpl-047-join-main

Date: 2026-12-28
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: BPL-047

## Summary
#942 joined with `main`. Its version number is now 0.17.0, because `main` used 0.16.0 for the form of the VAT number by country (#1099, ADR-0170).

## The mapping of the label 0.1.0
The label 0.1.0 keeps `main`'s 0.16.0 file, byte for byte. ADR-0170 names this order, and the partner's yes of 2026-12-25 on #942 says that an old plan moves in one step.

- Five Blueprint files in the repo say 0.1.0: two contract samples, one fixture, the template and a screen fixture of the web app. None of them gets another verdict under the 0.15.0 rules than under the 0.16.0 rules.
- The difference is in new drafts, which all say 0.1.0. With the 0.15.0 file a right Egyptian number of nine digits would be refused again, and fifteen digits for Egypt or any fifteen digits for Qatar would be accepted. With the 0.16.0 file every verdict stays as it is on `main`.

## Files touched
- `contracts/blueprint-versions/blueprint-0.1.0.schema.json`, `contracts/blueprint-versions.json`: the frozen file taken again from `main`, with its sha256.
- `contracts/blueprint.schema.json`, `contracts/README.md`, `contracts/blueprint-modules.md`, the examples and tests of the version: 0.17.0; the first number that is too new is 0.18.0, and 0.16.0 is a number no document has.
- `services/blueprint/migrate/steps.py`: the one step is 0.1.0 to 0.17.0 and changes the label only.
- `services/blueprint/tests/migrate/test_migrate_vat_number.py` (new): a VAT number through the real migration.
- `services/blueprint/tests/migrate/test_migrate_control_plane_only.py`: `stepup.py` (#1002) added to the known files; it names the migration service in its docstring and calls nothing.
- ADR-0144 (Proposed), Q-87, Q-89, Q-141, the BPL-047 row, `docs/architecture/blueprint-versioning.md`: the new number, the reason for the mapping, and the partner's yes to the three points.
- Conflicts solved by hand: `contracts/README.md`, `contracts/blueprint-modules.md`, `services/blueprint/README.md` (both sides kept). `docs/PLAN.md` and `docs/decisions/INDEX.md` by `scripts/merge_bookkeeping.py`.

## Decisions
- None taken here. ADR-0144 stays Proposed.

## Tests
- The new tests were shown red in a copy: the 0.15.0 file under the label 0.1.0 (6 failed), a step that changes the number (3), a step that makes one up (7), no check before the first step (24).
- On the joined tree, each suite as CI runs it: `services/blueprint/tests` 6062 passed; `contracts/tests` and `scripts/tests` 3015 passed, 1 skipped; `services/control-plane/tests` 3164 passed; `services/operate/tests/toolapi` 1765 passed; `services/studio/tests` 5070 passed. `services/discovery` 3295 passed, 5 expected failures; the reports and document template tests of `services/operate` passed.
- `check_docs.py`, `check_repo_hygiene.py`, `check_plan_independence.py` and `check_contracts.py` pass.
- Not run here: the web suites, the engine suites, the evals, a real bench.

## Tokens or cost
Unknown.

## Next step
- BPL-047: Eldon's line-by-line review, and a security review of the new head by a different model.
- The text of #942 still says 0.16.0 and points at old lines.
- If `contracts/blueprint.schema.json` changes on `main` before this merges, the frozen file and its sha256 are taken again.
- Open from the review of #1099 (Low): a Qatari number that has not 15 digits gets two findings, one of which asks for 15 digits. It changes the shape of the contract, so it is not part of this label-only version.
