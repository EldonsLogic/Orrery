# Session log: bpl-061-compiler-fix-round-2

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W42 for coordinator coord-1231-0150)
Plan IDs: BPL-061

## Summary
Second fix round on #1206, after the re-read at f3a5f6e9b (Claude Sonnet 5.6: one Medium, three Lows, Info). A role's record range now follows the same rule as its actions and fields while a module is off. Files only: no adapter lists 0.5.0. #1198 and ADR-0187 are not touched.

## Files touched
- contracts/engine-adapter.md: 5.6.6 (rights while a module is off), one sentence in 9.4 item 8, ADP-C-081, the 0.5.0 changes entry.
- services/blueprint/compiler/mapping.py: the words of one `CMP-MAP-013` message.
- services/blueprint/tests/compiler/module_samples.py: `returned_conflicts` corrected; `role_change` and `role_refusal` are new, the rule of 5.6.6 as code for the test adapter to take over.
- services/blueprint/tests/compiler/test_cmp_module_samples.py and test_cmp_modules.py: tests.

## Findings
- Medium 1, fixed. What a role step takes away on the records of a module that is off ends at once: an action, a field that becomes hidden or read-only, records that leave the range (`scope`), a location value. What it adds is blocked until the module is back. The probe of the read (sales_rep from company to own_records, CRM and marketing off) is a test.
- Low 2, fixed. Only what comes back with a module is compared; every order of the twelve valid module sets with unchanged mappings reports nothing. An entity, or a field, removed while the module was off and added again with it is compared.
- Low 3, fixed. Each of the five rules has a test that turns red when the rule is broken.
- Low 4, fixed. ADP-C-081 and the 0.5.0 entry say what 5.6.6 says.
- Info: the message of `CMP-MAP-013` no longer says that both revisions have a setting when neither does. The two points on ADR-0187 wait for its next change, because it lives in #1198.

## Choices of the author, for the partner's read
- Two ranges of which neither surely lies inside the other (`own_records` and `branch`, or two kinds of place): the change counts as adding and is blocked. The old range can be ended at once by taking the role's permission on the entity away.
- A step that both takes and adds is blocked whole, as before.

## The gateway's own check
Read from source and tried with a generated tool set: with CRM off, the tools of `crm_activity` carry the new range (`own_records`), and `ToolAuthorizer` holds it. Two limits. Today no tool set is made for such a Blueprint, because 13 of its entities have no reviewed class (`TAPI-CLASS-001`; the probe set one). And nothing live uses the authorizer yet. So the adapter has to hold the range itself.

## Tests
- 35 tests red before the change. 29 rules broken once in scratch copies: 28 red at first, a test added for the last one, then red as well.
- Suites: see the pull request.

## Security look (by the author; a second model reads it afterwards)
- Every change of a role that is not surely narrower is blocked, and a new role counts as adding everything. The undo is let through only when it is the exact reverse of the step.
- An entry that comes back under another module than before is compared too, so moving a concept does not get around the check.
- The compiler refuses and lets through what it did before. Not provable here: that an adapter carries the duty out. Found nothing else to fix.

## Second part of this session: first slice of the third change
On the same branch, at the coordinator's word, to keep the number of open pull requests down.
- **Documents that stay after an undo** (ADR-0187, open point 4): the outcome of `apply` and `rollback` has the optional `keptDocuments`. It names at most 100 documents by module and platform id, and counts all of them. Text in 5.6, 5.6.6, section 11, ADP-C-081 and the 0.5.0 entry; sample `engine-adapter-apply-compensated-kept-documents.json`; the rule as code in module_samples.py.
- **`scope_conflict`** (ADR-0039 item 24): an error code of its own, not retryable, for a member whose roles give different ranges on one entity. Text in 5.9, the error table, ADP-C-082 and the 0.5.0 entry, with what changes for an adapter that sends it as a `reasonCode` today. The test adapter refuses such a member. The test of ADP-C-061 gave one member two such roles; it uses two roles with one range now.
- **Words in English and Arabic** for the four reasons why a module change cannot be undone exactly (services/studio/static/i18n.js).
- Tests first: 15 red before the change.
- Security look: the list carries no engine-generated id, because such an id can hold a name; the schema takes no id with spaces, dots, slashes or an at sign. The refusal names no member. Pausing a member or taking roles away is never refused.
- Open: an apply that changes a role can itself give a member two ranges. Nothing in this contract refuses that apply; the `sync_members` call after it does. ADR-0039 item 8 has the rest, and it is not built.

## Third part: the read of 932e6f69 (Claude Sonnet 5.6, approve, two Lows)
- Low 1, fixed: 5.6.6 and ADP-C-081 say "more closed" and "less closed", with each step of a field named. Hidden to read-only adds sight, so it waits for the module.
- Low 2, fixed: a role step that waits has a reason code of its own, `module_off`, and the plan step names the role, each entity and its module (`moduleOff`). The text asks the product to say both ways out; the words are in i18n.js, in English and Arabic. No screen uses them yet, because no adapter lists 0.5.0.
- Info: `returned_conflicts` compares an entry again that comes back under a module that was on all the time. The location move is not particular to modules, so the text does not name it.

## Fourth part: the read of 4b4cbd96 (Claude Sonnet 5.6, one Medium, one Low)
- Medium 1, fixed in 5.9: one conflicting member refuses the whole `sync_members` call, so a removal in the same call was held up, and an apply can bring that about. The call stays all or nothing. The caller sends what it takes away first and alone, with whoever still has a conflict on empty `roleIds`; only then what it gives. The refusal names every such member and the entities (`details.conflicts`). 5.9 says what happens when the first call fails, that an apply can create the conflict, and what the platform checks before it sends such a plan (not built).
- ADP-C-082 has the three orders of the read and apply, then sync. The test adapter's `action_probe` says now that an active member without a role cannot act.
- Low 1, fixed: no contract gives a document on a site an id of the platform, so `keptDocuments` is a number for each module now and has no ids. This replaces the list of the second part above.
- Info: the four reasons for "cannot be undone exactly" speak of what happens after the change, because they are read before it.

## Tokens or cost
Unknown.

## Next step
BPL-061, third change: the test adapter takes over 9.4 item 8 and 5.6.6. It must not list 0.5.0 before that.
