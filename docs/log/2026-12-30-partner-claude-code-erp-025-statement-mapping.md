# Session log: erp-025-statement-mapping

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5.5, effort high as configured (advisor, two calls)
Plan IDs: ERP-025

## Summary
ERP-025 slice 7c, part 2, with statements still refused. The work is split in two results, because the code passed about 400 lines. This log goes with the first: the open points of the merged #1177 and #1183 (the worker's notes, the failed lock step named in the log, the hosting runbook, and no engine word in any PDF on the wire). The second result (the route's statement: record ids, the one account, the hidden-field check, the cheap count, and the cap measured for both founders) follows in its own pull request with its own log. The route's method still answers `document_kind_unsupported` for a statement, and the route stays off.

## Files touched
- apps/engine/change_engine/change_engine/print_formats/render_worker.py: the notes say what a flaw could read (every company's files and keys on a shared server), with the alarm and POSIX timer wording. When a lock step fails, the child names it with a word from a closed list, and the parent passes the word on.
- apps/engine/change_engine/change_engine/print_formats/document_reader.py: the lock word is carried in `DocumentReadRefused` for the log, and only a listed word.
- apps/engine/change_engine/change_engine/api/act_as_hook.py: the log's outcome names the lock step as `document_pdf_unavailable:<word>`; the answer stays `other`.
- apps/engine/change_engine/change_engine/tests/: test_erp_025_render_worker.py, test_erp_025_document_reader.py and test_erp_025_act_as_document.py (the lock word at each layer); test_erp_025_act_as_document_real_bench.py (no engine word in any PDF on the wire).
- docs/runbooks/customer-document-pdf-hosting.md (new): the hosting conditions, in one place.
- docs/decisions/ADR-0145: one clause added to the switch-on list that points to that runbook. Nothing is decided there.

## Decisions
- None. The hosting conditions moved from #1183's text into the runbook unchanged.

## Tests
- Offline, on this result alone: the ERP-025 worker, reader, hook and method files gave 172 OK (2 real renders skip without WeasyPrint). One change per new guard, on copies, each turned a test red.
- Real engine, on a fresh site of its own: the CE-SEC-005 phase gave 192 OK with the wire PDFs' engine-word check. That run had both results in the tree; this result alone was not run on the real engine.

## Tokens or cost
Unknown.

## Next step
A review by a different model (Tier 3, RULES 42 security review). Then the second result, the route's statement, in its own pull request.
- Review round 1 (the first read of this pull request): the clause added to ADR-0145 is taken out again, because an accepted record is not edited in place, so the ADR equals main; the runbook now says its conditions add to ADR-0145's switch-on list; condition 7 names the statement timings and points to the open cap card of both founders; the lock word is called a hint in the worker's notes and the runbook.
