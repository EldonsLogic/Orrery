# ADR-0196: Every change of an option list's members carries a derived reorder

Status: Proposed
Owner: eldon
Approved by: pending (Eldon answered the question on 2026-12-31, by button: a removed choice goes "back in its old place" on an undo; the partner's side recommended this option in comment 8258426345 on #950; neither has read this record)

## Context
ADR-0072 point 5 derives a reorder when a list has an add, or when the adapter's placement misses the target. A single removal has neither: the contract lets an adapter put one restored element back at its former index, so the compiler gave a quarantine forward and an add in the inverse. An adapter that writes the options on an engine as one ordered text has no former index there. #1233 runs the option steps on the engine and refuses this one case at plan, because it could not promise the old place after an undo.

## Decision
1. When an option list of a field that is in both revisions gains or loses an option, the compiler emits an `option.reorder` for it in the forward artifact and in the inverse. It has the form, the place (phase 6) and the complete `order` of ADR-0072.
2. When the diff has a `reorder` op for that list, the step of that op is the one reorder, in both directions, as before.
3. A list whose members stay as they are compiles as before. Field lists keep ADR-0072 point 5: a single field removal has no derived reorder.
4. engine-adapter.md 9.3, 9.4 and 9.6 say so, as contract 0.5.1. This is a patch: no schema, step kind, error code or adapter duty changes. The compiler emits a step the contract already has, in one more case.

## Alternatives rejected
- Both founders accept in writing that a single choice cannot be removed (option B of the question): an ordinary change would stay refused.
- The adapter keeps the former index itself and places the option without a step: each engine adapter would need its own rule, and the artifact a person approves would not show it.
- The same rule for field lists in this change: the engine adapter has to change first, see Consequences.

## Consequences
- A plan that removes one option has one more step, and the `exists` check that comes with it, in each direction. For an adapter without artifact schema 0.3.0 it is a 0.2.0 artifact instead of 0.1.0, so an adapter that speaks only contract 0.1 refuses it, as it already does for an added option (ADR-0072 point 7).
- An artifact that is already compiled is untouched and keeps its hash. The same change compiled again gets another `contentHash` and `artifactId`, so an approval of the old artifact does not cover the new one. An adapter that refused the old artifact still refuses it: it has to be compiled and approved again.
- Field lists come later, in a change of their own. The undo of a single field removal has no reorder either, and on the engine the restored field stands out of the Blueprint order until the next order write (known limit in the engine adapter's README, #985 H2). Eldon answered on 2026-12-31, by button, that field lists get the same rule ("Yes, same rule", comment 8260880749 on #950); the partner's answer is open. The order matters: the engine adapter refuses a field reorder on a type whose form layout a person has saved, so with the compiler first it could refuse a field removal that applies today. The adapter changes first, the compiler after it.
- BPL-050 (partner): the refusal in #1233 lifts by itself for a caller that names the adapter's artifact schemas (`artifact_schemas`); without the list a single removal is a 0.2.0 artifact, which the engine adapter does not list. A bench case with the rollback of a single removal closes the row.

## Supersedes
Two statements of ADR-0072, for option lists only: in point 5, "Artifacts with no add to a kept list keep the steps they had before, byte for byte", and in its consequences, "Initial builds, new entities, property changes and removals stay 0.1.0 and work as before". For field lists both stand, and so does the rest of ADR-0072.
