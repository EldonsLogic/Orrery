# Session log: erp-025-act-as-hook

Date: 2026-12-28
Author: partner
Tool and model: claude-code / claude-opus-5.5, effort high as configured (advisor, two calls)
Plan IDs: ERP-025

Cross-lane: approved by eldon (founder question 3 of ADR-0145: Eldon's side, 2026-12-24 20:13Z, comment on PR #924 https://github.com/EldonsLogic/Orrery/pull/924#issuecomment-8045077854, "Your side writes the contract file, with Eldon's approval at the end", on Eldon's general word, on recommendation and not as read; the partner, 2026-12-27, comment on PR #950 https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8130412228. It lets our side write the file; it does not approve its content, which waits on Eldon's approval at the end)

## Summary
ERP-025 slice 7b, part 1 of 2: the engine side of the customer document route (ADR-0145 1.2 to 1.7, 2.5). The signed act-as proof is checked by a new `before_request` hook for the one method path only; the site's current and previous `S09` key are loaded from the site configuration, the previous one for one hour after a rotation (Q-1027); each proof is spent once in a new table of the site's own database; every refusal after a valid internal token raises a rate-limited operations alert. The new method `render_document_pdf_as_member` answers only the 200 refusal form and, as the contract says until 7c's lease store exists, answers `other` to every request. The shared test vector and the shared file of ID texts are written. A real-engine class runs on the pinned image over raw HTTP: the method's own response passes through with no wrapper, one `Content-Length`, no `Transfer-Encoding`, a close after the last byte; one proof sent eight times at once is accepted once; only the nonce is committed; refusals are the bare 404 and alerted. The route stays off: no gateway handler exists (7e), and the gateway switch is off.

## Files touched
- apps/engine/change_engine/change_engine/api/act_as.py: new; proof decoding and verification, key loading (no engine import, no minting).
- apps/engine/change_engine/change_engine/api/act_as_hook.py: new; the hook, the nonce spend, the alert limiter and its per-minute job, the daily nonce delete, the code table, the method.
- apps/engine/change_engine/change_engine/patches/erp_025_create_act_as_nonce_table.py: new; the spent-proof table.
- apps/engine/change_engine/change_engine/{hooks.py, patches.txt}: hook, install step, patch, daily and per-minute jobs registered.
- apps/engine/change_engine/change_engine/api/{route_guard.py, endpoints.py}: the method in `ADAPTER_METHODS` and whitelisted.
- apps/engine/change_engine/change_engine/adapter/frappe_backend.py: `enabled_shadow_user`, the shared helper; `resolve_frappe_user` calls it.
- apps/engine/change_engine/change_engine/tests/test_erp_025_act_as_hook.py, test_erp_025_act_as_real_bench.py, erp_025_act_as_vector.json, erp_025_document_ids.json: new.
- infra/dev/docker/run_real_bench_ci.py: one line, the real-engine class in the CE-SEC-005 phase.
- apps/engine/change_engine/change_engine/tests/test_sec_004_live_helpers.py: the pinned `before_request` list gains the hook.
- .github/workflows/tests.yml: one step for the new test file.
- contracts/document-routes.md: 0.2.0; the two settled answers, the fix-check's N1 to N4 and the three Lows of Eldon's side's read that concern the file.
- docs/log/2026-12-28-partner-claude-code-erp-025-act-as-hook.md: this log.

## Decisions
- Settled answers written into the contract file in the wording given: Q-1027, the previous key id counts for one hour after a rotation; all 14 items carry their length, the version item included.
- Choices this slice makes where the records left them open: keys in the site configuration entry `act_as_keys`; the engine's tenant id from the site configuration's `tenant_id`; the alert limiter's store is the site's cache store; the alert is an error-level line on its own log channel (no delivery to a person is built); the hook also refuses an `Authorization` or `Cookie` header, because the engine authenticates after the hook runs.
- Part 2 of 7b (written down, not built): the method's success path with a test lease store and the PDF form, and the real-engine tests that need it (another user's receipt, a System Manager shadow user and another company's document).
- Proposed for the contract file, not made (outside this slice's agreed changes): section 4 says every failure after a valid internal token raises the alert, but the engine's request screen (`wsgi.py`) and the route guard refuse some requests before the hook (a body that is not JSON, a dispatch key, another method, a site header) and raise none. Proposed wording: "...also raises the operations alert of ADR-0145 2.5, except a refusal by the engine's request screen or the route guard before the hook runs (a body that is not JSON, a dispatch key, another method, a site header), which is logged there".
- Open for the coordinator: the contracts index row still says 0.1.0; version 0.2.0 needs a decision record that links the diff (contracts README rule 2), or a ruling that ADR-0145 covers it.

- After the first push (coordinator, Claude Opus 5.6): two wiring faults turned GitHub red and are fixed in `.github/workflows/tests.yml`. The job "ERP-026 adapter state on MariaDB 11.4" had no `werkzeug`, which the adapter package now loads through the endpoints module (same pinned version as the engine step); and `test_erp_025_act_as_real_bench.py` was missing from the list of tests that run in the real-bench workflow. Checked in a bare environment: three import errors without the package, 68 tests OK with it (37 of them need the database and skipped there).

## Tokens or cost
Unknown.

## Next step
A different model reviews; then part 2 of 7b (the success path and its real-engine tests), then 7c.

## Fix round 1 of the first review (2026-12-29, claude-code / claude-opus-5.5, effort high as configured; advisor, two calls)
Cross-lane: not approved yet, asked in #1157 (the index row of `contracts/README.md`, Eldon's folder; the approval above covers writing `contracts/document-routes.md`, not this file)
- M1: `endpoints.py` no longer imports the hook module at load; a thin method imports it when called, so importing the adapter needs no werkzeug again. The studio step's 3 real-adapter tests run again (studio suite in that step's packages: 5338 passed, 0 skipped). A new test loads the adapter in a fresh process where werkzeug cannot be imported; red on the old head. The MariaDB job's werkzeug install is dropped (its 68 tests pass without it, 37 skip without a database, as before).
- M2: ADR-0181 (Proposed) lists every changed line of contract 0.2.0 and what it rests on; the contracts index row reads 0.2.0. The decision index needs its row (not edited here).
- L1, L2: tests for the `0 <` life guard, the nonce spent before the user check, and the hand-back list in the code table; mutants A17, H14 and H33 are red now.
- L3: the method reached without an accepted proof raises the alert (`request`); the contract and the module text name the refusals that raise none.
- L4: the module text says the alert is a log line nothing reads yet; a replay (`nonce`) is told apart from a store fault (`nonce_store`).
- L7: an `act_as_keys` entry in the file every site shares refuses every proof.
- L6: `resolve_frappe_user` builds the shadow user name before opening the site session again, with an adapter-level test of a missing and a disabled user. L8: the vector path in the docstring. L5: not changed: about 160 cache calls per site per minute is small, a cheaper scan needs a per-site index of held minutes, and only the held-back count is lost after a scheduler stall of over 4 minutes (the first alert of each minute is always sent).

## Fix round 2, the four Lows of the fix-check (2026-12-29, claude-code / claude-opus-5.5, effort high as configured; advisor, two calls)
- N1: ADR-0181 rows 68 and 101 now rest on Eldon's side only, on recommendation (PR #950 comment 8163283819, row "#1147, open item 2"); the partner's "A for all" (comment 8159527594) lists the length prefix under what is still needed from Eldon, so it is not cited for it. Row 100 (one hour) names both comments directly (partner point 5, Eldon's row Q-1027). The other rows were checked against the records they name (ADR-0145 1.2, 1.3, 1.5, 2.1, 2.5 and founder question 3, ADR-0038 item 19, ADR-0040 item 20, ADR-0131 row 19, contracts/README.md rules 1 and 2, 0.1.0 lines 73, 75 and open item 5); no other wrong cell. Row 86 (tenant id) now says what each of its two records gives, and the Context's meaning of BACKED now covers the 0.1.0 text and answers on recommendation.
- N2: row 58 rests on ADR-0145 2.1 (Accepted) and 0.1.0 lines 10 and 52, no longer on ADR-0069 (Proposed). Contract line 100: the broken sentence is split; the two dropped 0.1.0 statements are back, restated for the hour (the window must cover the gateway rollout plus one proof's life and the clock allowance; the hour adds to the 90 days a copied key works), with their own ADR row. No contract line was added or removed, so the table's line numbers hold.
- N3: an offline test calls the whitelisted wrapper in `endpoints`; red when the wrapper returns None (scratch copy).
- N4: the real-bench test asserts the replay label (`nonce`, not `nonce_store`) and a new test puts a key in the shared file for one request (`key_config`, nonce not spent, then 200 once removed). Not run here: it needs the real bench, so CI only. No new bench step.
