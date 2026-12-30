# Session log: erp-025-document-success-path

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5.5, effort high as configured (advisor, two calls)
Plan IDs: ERP-025

## Summary
ERP-025 slice 7b, part 2 of 2: the success path of the engine method `render_document_pdf_as_member` (ADR-0145 1.7 and 3.1, contracts/document-routes.md section 4). After an accepted proof the method parses the body again, takes a render slot from a lease store, reads the receipt as the shadow user and answers the PDF form (`application/pdf`, one `Content-Length`, `X-Document-Entries: 0`, `X-Document-Pages`). A PDF over 8 MiB is `document_pdf_too_long`. A statement is `document_kind_unsupported` until 7c's account mapping. No lease store exists in production code, so the engine still answers `other` to every request; only test code puts a test store in, through a test-only entry module. The real-engine tests the contract names for 7b now run: both 200 forms on the wire, another member's receipt, and a System Manager shadow user with another company's receipt. The route stays off: no gateway handler exists (7e), and the gateway switch is off.

## Files touched
- apps/engine/change_engine/change_engine/api/act_as_hook.py: the lease store interface (`LEASE_STORE`, None), the method's body parse, slot, reader call and PDF form, and the log of the original code.
- apps/engine/change_engine/change_engine/api/act_as.py: `body_object`, the strict JSON parse the hook already used, shared with the method.
- apps/engine/change_engine/change_engine/print_formats/document_reader.py: `render_document_pdf_pages`, the PDF and its page count from the laid-out document; `render_document_pdf` is unchanged for its callers.
- apps/engine/change_engine/change_engine/tests/test_erp_025_act_as_document.py, test_erp_025_act_as_document_real_bench.py, erp_025_lease_test_wsgi.py: new.
- .github/workflows/tests.yml: the new offline file in the ERP-025 7b step.
- infra/dev/docker/run_real_bench_ci.py: one line, the new real-engine class in the CE-SEC-005 phase.
- docs/log/2026-12-30-partner-claude-code-erp-025-document-success-path.md: this log.

## Decisions
- No contract or decision record is changed. The code follows contract 0.2.0 section 4: no store gives `other` to every request; the body is parsed again (`document_request_invalid` for another key set or a value that is not unchanged text); a statement is `document_kind_unsupported`; over the cap is `document_render_limit`; a store fault is `other`.
- The lease store interface: `acquire(site)` gives a lease or None over the cap, `release(lease)` gives it back, once. 7c names the real store; it must not merge before the spawned render worker, because until then the render runs inside the web worker (against ADR-0145 3.2), which is safe now only because production has no store.
- The receipt body is exactly `kind` and `name`, stricter than the reader, which also takes `company`: the contract's receipt body has no `company`.
- The method logs the original code (a listed code of either row, else `other`) and answers the mapped code, as the contract says; the success outcome is `pdf`.

## Tests
- Offline: `test_erp_025_act_as_document.py` 17 OK; with `test_erp_025_act_as_hook.py` and `test_erp_025_document_reader.py`, 131 OK.
- Each new check goes red without it: 23 changes to copies of the code, one at a time, each turned a new test red.
- Real engine, the pinned image, a fresh site, the runner's phases in CI order: CE-SEC-005 phase 149 tests OK (10 skipped, ERP-030's offline classes), the new class 6 OK; ERP-046, ERP-014, ERP-015 and BPL-027 phases OK. The CE-SEC-005 phase took 422 s on our machine, so its 300 s limit was raised for this run only, outside the repo; the last CI run took 116 s.
- On the real engine, these went red when the code was broken on purpose: a wrong page count, no release of the slot, a `company` key accepted on a receipt, and the reader's permission check switched off (another member's receipt and another company's receipt were then given out).
- The slice-6 reader class fails when run again on the same site: with the immutable ledger a cancel books its reversal on the day of the cancel, so each run leaves its entries on the November date (a balance of 3 x 599.95 after three runs). On a fresh site it passes.

## Tokens or cost
Unknown.

## Next step
A different model reviews; then 7c (ERP-025): the cheap count and PDF cap, the spawned render worker with its limits, the lease store shared by the host's workers, and the refusal for a field hidden in a ledger row.
