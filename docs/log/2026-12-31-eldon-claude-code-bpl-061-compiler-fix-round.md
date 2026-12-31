# Session log: bpl-061-compiler-fix-round

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W40 for coordinator coord-1231-0058)
Plan IDs: BPL-061

## Summary
Fix round on #1206 after the first read (Claude Sonnet 5.6, head 30950ac6b: one Medium, two Lows, Info): what comes back with a module is now named in full, checked in the adapter's reference, and compared by the compiler as far as it can see it. Files only: no adapter lists 0.5.0. #1198 is not touched.

## Files touched
- contracts/engine-adapter.md: 5.6.6 (rights while a module is off), 9.4 item 8 ("Takes a module back as it was", `roles.view`), ADP-C-079, ADP-C-081, the 0.5.0 changes entry (a new duty of the adapter; what the compiler does now).
- contracts/engine-mapping.md: rule 11, settings and `marketingAudience`.
- services/blueprint/compiler/mapping.py: `mapping_conflicts` compares settings and `marketingAudience` whenever the mapping without the module still has them, and for a module that neither revision has.
- services/blueprint/tests/compiler: `returned_conflicts` in module_samples.py checks entries, operations, `unmapped` lines, grants with masks, settings, `marketingAudience` and the module node; tests in test_cmp_module_samples.py and test_cmp_modules.py; docstring of test_cmp_modules_refused.py.
- docs/decisions/ADR-0079 and ADR-0187 (both Proposed): outdated sentences; ADR-0187 point 1 says that it is built and lists the same parts.
- services/studio/session.py: one comment line.

## Findings
- Medium 1: fixed. The three probes of the read (a grant back with more actions and without its mask; a setting at another engine field; a consent flag gone) were red first. A role that the Blueprint changed while the module was off: the newest revision wins, action by action and field by field, and nothing comes back wider.
- Low 2: the four outdated sentences are corrected.
- Low 3: 5.6.6 says that taking a right away on an entity that stays needs a plan of its own; a test pins both refusals with their messages, and the plan before and after.
- Info: `roles.view` is in the text; the comment at session.py says when the comparison holds.

## Choices of the author, for the partner's read
- A `role.upsert` while the module is off: the grants stay alone, except for what that step itself takes away, which takes effect at once. Leaving everything alone would let a right that the owner took away live on. What the step adds is blocked while no mapping entry says how; its undo gives back exactly what it took.
- A mapping that still has a setting of a module that is off is held to it, so one more kind of plan is refused.

## Tests
- 25 tests red before the change. Each new check broken once in a scratch copy (37): 30 red at first, tests added for the other seven, then all red.
- Suites: see the pull request.

## Security look (by the author; a second model reads it afterwards)
- The compiler change only refuses more: every setting and audience that was compared before is still compared. Tried: a side left out in each direction, a setting given twice, a module that neither revision has.
- The reference refuses a grant that is wider in an action or a mask, also when another part of the same role changed; 1 and true are two values.
- Not provable here: that an adapter carries this duty out. None lists 0.5.0. Found nothing else to fix.

## Tokens or cost
Unknown.

## Next step
BPL-061, third change: the test adapter lists 0.5.0 and takes over 9.4 item 8, `returned_conflicts` included. It must not list 0.5.0 before that.
