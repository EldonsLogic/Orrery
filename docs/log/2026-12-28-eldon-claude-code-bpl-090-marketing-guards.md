# Session log: bpl-090-marketing-guards

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-090

## Summary
The four marketing guards of the row, as one small package the marketing component (BPL-059) calls.

## Assumptions, written before the code
- Home: `services/blueprint/marketing_guards/`, beside the validator that owns the contrast function and the segment rules.
- The rule on a person's places is the shared one in `services/operate/agui/rights.py` (roles that read a record type, one scope for all of them, is this record inside it). It is imported, as `component_request` imports from Operate.
- The caller hands in a `plan(tenant_id)`, as for the live feed, with `tenant_id`, `tools` and also `blueprint`, all of one revision. People are the feed's `Record` (owner and places, read now).
- The contract names no placeholder and no way to write one; the Blueprint schema says the list belongs to the marketing component. So that component hands in its list, a placeholder is written `{{name}}`, and everything else that looks like one is refused.
- No contract file changes. The texts live in the package's own `labels.json`, as in the other Blueprint packages; the Tool API catalogue is a contract file.

## Readings, the stricter one each time
- One role of the person has to be named by the segment and read its record type. If the person's roles that read it have different scopes, nothing is shown (the shared rule).
- A frozen list opens only for a role that the segment named when the list was frozen and names now. The frozen list and the reach are cut to the person's scope too.
- Approving needs a role that covers the whole company, because the approver has to see every recipient. The answer does not depend on who is in the list, so a refusal tells nothing about it.
- A segment that changed after the freeze (all but its name) stops the approval.
- A person who holds a role the setup does not have gets nothing.

## What happened
- Tests first: 2 files, red because the package was missing, then the code.
- Own security pass on the diff: wrong, mixed-case, unknown and malformed roles, a list of roles that is a text, two branches, roles with different scopes, a segment changed, widened, narrowed, renamed or removed after the freeze, a role narrowed after the freeze, a record type bound anew, broken and foreign lists of people, a failing permission source, placeholders in nested braces, other case, percent codes, HTML codes, wide characters and two layers of codes, in every text field and in the path, query and fragment of a link.
- It changed two things: a segment without a list of roles or without an audience answered an outsider differently from one that does not exist (now alike), and a template part that nobody can read had no test of its own (added).
- Each guard and each condition was taken out once on a copy, 34 in all: tests go red for every one.

## Files touched
- services/blueprint/marketing_guards/: the guards, the placeholder check, the refusals with `labels.json` (en, ar), README
- services/blueprint/tests/marketing_guards/: 629 tests on synthetic data
- docs/PLAN.md: BPL-090 done

## Decisions
- None; the readings above are in the PR for the reviewers.

## Tokens or cost
Unknown.

## Next step
- BPL-059 (partner) calls the guards; until then nothing on main does.
- #1011 (OPR-004) changes the signature of the shared rule on places: whichever merges second changes the one call in `guards.py` (`_seen`). The tests go red until then.
- contracts/blueprint-modules.md still says "UNVERIFIED until it does" for these duties; that is a contract change, left alone here.
- The blueprint job in `tests.yml` does not run for a change in `services/operate/search` or `services/operate/privacy` alone, which the shared rule uses.
- The Arabic texts need a native speaker.
