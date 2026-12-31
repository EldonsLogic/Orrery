# Session log: bpl-061-compiler-module-steps

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W35 for coordinator coord-1231-0017)
Plan IDs: BPL-061

## Summary
Second of three changes for BPL-061: the compiler builds the module steps of artifact 0.5.0 and holds a mapping for each revision (ADR-0187 Proposed), tests first. Files only: no adapter lists 0.5.0, so every module change is still refused for each adapter that exists.

## May this start
- Both founders said yes to compiling modules into files: Eldon by button on 2026-12-30 ([comment 8230154294](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8230154294)), the partner on 2026-12-30 with the letter "A" ([comment 8231591221](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221)).
- The mapping rule is Eldon's side of ADR-0187, open point 1, taken by the coordinator on Eldon's general word ([comment 8236432489](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8236432489)); Eldon has not read it. ADR-0187 is not accepted.
- Stacked on #1198 at 69a1d1a94. It merges after #1198.

## Files touched
- services/blueprint/compiler/modules.py (new): the three step kinds, order, what cannot be undone, references, ledger flag, the artifact checks.
- services/blueprint/compiler/mapping.py: `mapping_conflicts` (CMP-MAP-013). core.py: `base_mapping`, when 0.5.0 is made. steps.py, incremental.py, plan.py, artifact.py, backward.py, __init__.py: the hooks and docstrings.
- contracts/engine-mapping.md 0.5.0: rule 11; contracts/README.md: its version. The mapping schema keeps its shape and its version 0.3.0.
- services/studio/session.py: the one caller that compiles a change gives the mapping of the base.
- services/blueprint/tests/compiler: test_cmp_modules.py (new); module_samples.py and test_cmp_module_samples.py, where the comparison is now the compiler's. services/studio/tests/test_studio_incremental.py: one test.
- docs/decisions/ADR-0079 (Proposed): three outdated lines, each checked on main (ADR-0076 is accepted by Eldon; BPL-060 is done; Q-725 is answered by Eldon, partner to confirm).

## Decisions
- None new. In the rule for an entry that goes with its module, everything that names its entity goes too: operations, grants with their field masks, `unmapped` lines (review of #1198, L2). One that stays behind is refused.
- A change of modules without a base mapping is refused, so that a caller cannot forget it.

## Not in this change
- ADR-0187 open point 2 (team review for plans that change no module) waits for the partner; the test that pins today's rule is unchanged.

## Tests
- Red first. The compiler's output for the four samples equals the files byte for byte; between all 30 pairs of valid module sets its steps equal the separate reference in module_samples.py.
- Each new rule was removed once in a throwaway copy (68): a test noticed all but two, and those two change no result because an older rule sets the same flag.
- Suites: see the pull request.

## Security look (by the author; a second model reads it afterwards)
- Fail closed: without 0.5.0 in the adapter's list, without `splitLinkCycles`, without a base mapping, or with a fifth module there is no artifact.
- Review flags: `manufacturing`, an entity it binds, projects that bills hours, and a ledger component on a module or its entities set the ledger flag and team review in both directions. On and change always ask for the storage gate; off gets it from the diff.
- Mapping: a changed engine field, record, ledger effect, approval flag, grant or field mask of something both revisions have is refused, also when an entry is given twice, and 1 and true are two values. A grant cannot stay behind without its mask.
- An undo that does not mirror its forward part, a wrong `reversible` flag, and concepts that differ in either direction are refused by `art.check`, which the release step of the Tool API runs too.
- Not provable here: that the base mapping is the one the site was built with (an artifact does not name its mapping), and that an entry comes back unchanged (engine-adapter.md 9.4 item 8 gives that to the adapter).
- Tried by hand: secret-like key and engine name inside a module, empty and malformed base mapping, a node 3,000 levels deep, a revision that goes back. All refused.

## Tokens or cost
Unknown.

## Next step
BPL-061, third change: the test adapter lists 0.5.0 and takes over the duties of engine-adapter.md 9.4 item 8.
