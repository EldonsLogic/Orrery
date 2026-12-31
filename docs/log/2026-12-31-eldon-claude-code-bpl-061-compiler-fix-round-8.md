# Session log: bpl-061-compiler-fix-round-8

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W62 for coordinator coord-1231-0426)
Plan IDs: BPL-061

## Summary
Fix round on #1206 after the partner side's first full read at 0c5751077 (Claude Sonnet 5.5: RULES 42 passed, no Blocker, no High, three Mediums, five Lows). All eight are fixed. The compiler and the artifacts do not change.

## Files touched
- contracts/engine-adapter.md: 5.6.6, 5.9, 9.4 item 8, ADP-C-082, ADP-C-085 (new), the 0.5.0 entry; error.schema.json and plan.schema.json: descriptions only.
- docs/decisions/ADR-0187 (Proposed) point 4, docs/open-questions.md Q-1036, docs/runbooks/adapter-recovery-required.md case A.
- services/blueprint/adapter/fake.py: entities on one engine record. Tests: test_adp_module_off.py is new.
- services/studio: session.py, app.js, i18n.js.

## Findings
- Medium 1, fixed. Measured first: with a correct mapping for each revision the compiler does make the artifact that switches `manufacturing` on and gives `owner` one more action on `bom`; it refuses only a base mapping that already names a grant on it. The contract now says in all three places that the site as the role step finds it decides, so the adapter's `plan` blocks the step with `module_off`, and the right goes into the next plan after the switch-on has ended `applied`. ADP-C-085 is the conformance case; it fails on a reference without the check. Chosen by the coordinator over a second refusal in the compiler: one place decides, and only the adapter sees the site.
- Medium 2, fixed. `details.conflicts[].entities` names each Blueprint entity of a shared engine record that one of the member's roles has. Taken by the coordinator on Eldon's general word, as the partner's side proposed.
- Medium 3, fixed. ADR-0187 point 4 says what is built: a count for each module, and the adapter's own record of which documents they are.
- Lows, fixed: the member rules hold at every contract version; what unfinished means for each module, and no number when an undo step failed; `scope_conflict` uses up neither key nor version, stage `validate`; a list of 100 may be cut; the words of `module_off` are filled with labels.
- The author's own wording, for the reviewer to look at: what counts as unfinished in `crm`, `marketing` and `projects` without billing (5.6.6).

## Tests
- Red first: 4 for Medium 2, 3 for Low 5; ADP-C-085 against the reference without the check.
- Suites: see the pull request.

## Security look (by the author, before the push)
- No text or code gives a right earlier than before; the case that could is now blocked by words and by a conformance case that an adapter listing 0.5.0 cannot pass without the check.
- The refusal names Blueprint ids only; a test looks for the engine record's name in the response and the audit log.
- The labels in Studio are placed as text, never as markup.
- Limit: the undo exception of 5.6.6 is not part of the lent check in `test_adp_module_off.py`; it is tested on the reference function (`test_cmp_module_samples.py`).

## Tokens or cost
Unknown.

## Next step
The engine adapter needs the check of ADP-C-085 before it lists artifact schema 0.5.0. Q-1036 needs Eldon and the partner.
