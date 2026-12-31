# Session log: bpl-061-compiler-fix-round-5

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W46 for coordinator coord-1231-0239)
Plan IDs: BPL-061

## Summary
Fix round on #1206 after the read at 8dd9358f0 (Claude Sonnet 5.6: one Medium, two Lows, six Info). The adapter keeps which documents stay after an undo, a member listed twice is refused, and a first sync that is refused for good has a way out. Contract text, the test adapter and tests; no adapter lists 0.5.0. #1198 and ADR-0187 are not touched.

## Files touched
- contracts/engine-adapter.md: 5.6, 5.6.5 (first cause), 5.6.6, 5.9, the error table, 8.1, 9.4 item 8 (one clause), ADP-C-081 and ADP-C-082, new ADP-C-083 and ADP-C-084, 15.1, the 0.5.0 entry.
- contracts/engine-adapter/apply.schema.json and sync-members.schema.json: descriptions only.
- services/blueprint/adapter/fake.py: the record of the documents, the refusal of a member listed twice.
- services/blueprint/tests/adapter: test_fake_kept_documents.py is new; conftest.py; test_adp_members_events.py.
- services/studio/static/i18n.js: one reason, in English and Arabic.

## Findings
- Medium 1, fixed. The outcome still has a number for each module. Before it is reported, the adapter writes which documents they are into its own record, under the `auditId` of the run and with its `operationId`. If it cannot write the record, the undo has run to its end, but the run ends `recovery_required` without a number and the site stays blocked. 5.6.6 says when a person sees the documents again, and what the quarantine of a new entity hides. The reason for having no ids is corrected: some record types have a platform id, these do not yet.
- Low 1, fixed. A `memberRef` listed twice is `invalid_request` for the whole call, in both modes, before anything is written.
- Low 2, fixed in 5.9. A first call that is refused for good is not repeated: the same members go again at once without any role, which no role can refuse; then each member gets the roles they keep in a call of their own, and the one who is refused there stays without rights until their roles are corrected. Attempts are limited to five (section 7). If the access cannot be removed, the tenant is fenced (ADR-0060 item 11). Found on the way: an unknown role is refused for a removed member too, so a removal is sent with empty `roleIds`.
- Info: ADP-C-082 no longer lets a disabled member act again; a call that is sent again is built from the assignments of that moment; an apply can create the conflict by widening too; an owner can lose their rights as well; the words for a changed stage cover deals that are already in it.

## Found in this round: the conformance suite against the engine adapter
CI runs this suite against the engine adapter as well when `services/blueprint` changes. Ten cases of ADP-C-082 failed there at 8dd9358f0, because that adapter does not have the new error code yet, and it cannot send it before this contract is merged. `member_rules()` (15.1, optional) solves it: a harness that states it is tested on ADP-C-082 and ADP-C-084 itself; for any other one the two items run on the test adapter and the run says so. An adapter that lists a 0.5 contract version has to state it, and a test checks that.

## Tests
- 22 red before the change. 15 rules broken once in scratch copies, each one noticed.
- Suites: see the pull request.
- #1207 at e87dce3d, run against this suite: it passes as it is. With `member_rules()` 26 cases fail, all in ADP-C-082 and ADP-C-084: the new code, `details.conflicts`, a member listed twice, and `action_probe` for a member without a role.

## Security look (by the author, before the push; a second model reads it afterwards)
- The ids of the documents are in the record only; a test looks for them in the response, the events, the audit lines, the export and the site status. A production build has no door to the record.
- No path of 5.9 gives a right: the call without roles only takes away, and what comes back is what the store has at that moment. Every path ends in a call that passed or in the fence.
- Two references that differ in upper and lower case only are two members; the engine adapter derives a different user for each.
- Limit: until the engine adapter states `member_rules()`, nothing checks it on a member listed twice, and there the last entry still wins. No caller of `sync_members` exists yet.

## Tokens or cost
Unknown.

## Next step
BPL-061, third change: the test adapter takes over 9.4 item 8 and 5.6.6. The run book for `recovery_required` needs the case of documents that could not be recorded before an adapter lists 0.5.0.
