# Session log: bpl-047-review-fixes

Date: 2026-12-24
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: BPL-047

## Summary
The findings of the security review of #942 (RULES 42, read by Claude Sonnet 5.6: PASS, 1 Medium, 6 Low) closed in one push. L3 stays as a written condition.

## Files touched
- M1: ADR-0144 decision 5 and open point 3, Q-87, the BPL-047 row, `docs/architecture/blueprint-versioning.md`: no stored plan is migrated until the build state machine can take a migrated revision. `test_bs_migrated_frozen.py` holds the refusal, `test_migrate_control_plane_only.py` holds that nothing calls the control plane's migration.
- L1: `services/blueprint/migrate/core.py`: a document already at the target passes the whole validator or is refused.
- L2: `services/blueprint/diff/bpdiff/engine.py`: a diff with a version on one side only is refused; the readers without a version check are named in the row and in ADR-0144.
- L4: `services/blueprint/validator/schema_step.py`: NaN and Infinity are refused with their place.
- L5: `services/blueprint/migrate/__main__.py`: half a surrogate pair is unreadable input, no traceback.
- L6: `contracts/tests/test_blueprint_versions.py`: a hash of the current shape and rules, so a change without a new version is red.
- L3: ADR-0144, a condition before the first step that changes content.

## Decisions
- None taken. ADR-0144 (Proposed) has a third open point for the founders: how a migrated plan can be approved again. Recommendation: one recorded `migrated` event that only the control plane can write.

## Found on the way
- A strict one-sided rule in the diff would have refused every first build: the compiler compares with an empty start that has no `meta`. The exception is now named in the call (`from_empty=True`).
- The older test for "fits the schema, breaks a rule" used a document that also broke the schema, so it did not prove the full check after the last step. It now uses one that breaks a rule only.
- Seen and left alone: the diff raises `IndexError` in `bpdiff/classify.py` when one side lacks the whole `entities` list. Such a plan is invalid, and the code is older than this PR.

## Tests
- Red first: 13 of the new cases (L1, L2, L4, L5) failed on the code before the fix. The three cases for M1 passed there: they hold a refusal that exists. The L6 test was shown red by changing a limit in the schema.
- Touched test files and those around them (migration, diff, metrics, build state, validator input, version registry, three compiler files): 596 passed and one failed, a mistake in that new test; it and the chain tests again after the correction: 95 passed. Contract version tests: 33 passed.
- 12 rules broken one at a time in a copy; each turned a named test red. One break first went unnoticed (the full check of a document already at the target); the test was corrected.
- Not run here: full suites (CI), a real engine.

## Next step
Round 1 of the partner on #942 and Eldon's answers to the three open points of ADR-0144.

## Second round: the fix-check
Read at dd189e0b by Claude Sonnet 5.6: PASS, 4 Low. All four closed in one push, with main merged again (#995 is in it).
- The text about approval said too much. A plan the build state machine has already recorded cannot be approved after a migration; one it never recorded can. ADR-0144 (decisions 5 and 6, open point 3), Q-87, the BPL-047 row and `blueprint-versioning.md` say it that way now. `test_bs_migrated_frozen.py` holds both cases.
- The search for code that migrates (`test_migrate_control_plane_only.py`) looked for the control plane's names only. It now finds imports of the migrate package, `python -m migrate` and its folder, in Python and in scripts and workflows, and names the four files that may do it.
- `bpdiff/classify.py`: a plan without the `entities` list is compared and no longer ends in an `IndexError`. The whole list added is `data_shape`, removed `destructive`.
- Seen, older and left alone: other whole lists follow no such rule. When a plan drops the key `workflows`, `components` or `locations`, or an entity drops or gains `relations`, `components` or `fields` as a whole, the diff calls it `config`; the same change item by item is `destructive` or `data_shape`.

## The three founder points of ADR-0144
Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. This holds for all three points; the answers were sent to the partner in [#924](https://github.com/EldonsLogic/Orrery/pull/924#issuecomment-8045077854).
1. Production accepts only the newest format once the templates, the samples and the way of a live plan are ready, not before (Q-89).
2. Old plans move in one step in place of a chain (Q-141).
3. The move of a recorded plan is its own recorded step that only the control plane can write, and the owner approves the plan again (Q-87). Built as its own change; until then no stored plan is migrated.

The partner's yes is pending for all three: no word of the partner on them was found on GitHub or in the logs. What is on record is the approval of #371, which holds Q-89 (production accepts only the current version) and Q-141 (a chain of steps) in their first wording. ADR-0144 stays Proposed.

## Next step now
The partner's yes to the three points, and round 1 on #942.

## Third round: the delta check
Read at a907e7de by Claude Sonnet 5.6: PASS, 3 Low. Closed in one push, with main merged again.
- The search for code that migrates also looks into files without an ending (Dockerfile, Makefile, a script), and finds `migrate/__main__.py` by its short path. It is a tripwire for the usual ways: a name put together at run time passes.
- "Partner pending" now also stands at point 1 in `blueprint-versioning.md` and in the BPL-047 row.
- The older gap of the second round is closed: a whole list of locations, components, entities, workflows, or of an entity's relations or components, counts as `destructive` when removed; an entity's whole list added is `data_shape`, a whole list of workflows, components or locations added stays `config`, as its items are. The review showed that the old label let no weaker approval through. An entity's whole `fields` list stays `config`: a plan without it is not valid.
- The PR text has the full reading order, 33 items.

## Fourth round: round 1 of the partner's side (2026-12-25)
A model's read for the partner at 15589215 (Claude Sonnet 5.5, https://github.com/EldonsLogic/Orrery/pull/942#pullrequestreview-6501802450): no Blocker, High or Medium, 3 Low, RULES 42 PASS. The partner's own line-by-line read and the yes to the three points are still open.
- L1: `validator/versions.py` resolves every path of the version list and refuses one that leads out of the list's folder (`../`, an absolute path, a link). The current file gets no hash at run time: its wording may still change, and a forgotten hash would stop every plan; the contract tests pin its shape.
- L2: Q-87, Q-89 and Q-141 say "PART PENDING (partner)" at the front.
- L3: the PR text names the merge order with #1006 and #1002. Found on the way: `test_0_16_0_changes_only_the_version_label` compared the wording too, although the current file may get other words without a new version. With this PR merged first, the one wording line of #1006 would have turned `main` red, and the frozen file may not be touched. The test now compares the two files without their wording; the frozen file stays held by its sha256.
- Left alone: `accountant_view/view.py` builds a validator per call (speed only).
