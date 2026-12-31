# Session log: bpl-061-compiler-fix-round-9

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W62 for coordinator coord-1231-0426)
Plan IDs: BPL-061

## Summary
Small round on #1206 after the read at 2faf9157a (Claude Sonnet 5.6: RULES 42 passed, one Medium, two Lows). The Medium and Low 2 are fixed. Low 1 and the Infos wait for the third slice of BPL-061.

## Files touched
- contracts/engine-adapter.md 5.6.6 and ADP-C-081; apply.schema.json (description); ADR-0187 point 4 (one pointer).
- services/blueprint/tests/compiler: module_samples.py and test_cmp_module_samples.py.
- services/studio/static/i18n.js and its test: the words of `module_off`.

## Findings
- Medium, fixed. What blocks a switch-off follows Eldon's side of ADR-0187 point 4: open work orders and unbilled hours. An open work order is submitted and neither completed, stopped, closed nor cancelled, started or not; a draft is not open. With billing on, a timesheet blocks while it holds a billable hour that is not billed yet; other hours and open tasks never block. `keptDocuments` counts what blocks, each timesheet once, and besides that open tasks, open opportunities and approved sends that have not gone out.
- The reference in `module_samples.py` blocked on every document of any module; it follows the rule now. The test adapter does not decide this: its tests say what is finished.
- Low 2, fixed: the words say that the switch-on is a change of its own that is applied first, in English and Arabic. A native reader has not checked the Arabic.
- The author's own reading, for the reviewer: a draft timesheet with unbilled billable hours blocks too, the closed side.

## Tests
Red first: 19. Suites: see the pull request.

## Security look (by the author, before the push)
No code that runs on a site changed. The rule blocks more than before for work orders and less for tasks.

## Tokens or cost
Unknown.

## Next step
The partner's answer on ADR-0187 point 4.
