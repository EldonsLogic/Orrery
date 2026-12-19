# Session log: dsc-026-email-connector

Date: 2026-12-17
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-026

## Summary
Third DSC-026 slice (Tier 3 proposed): the send path renders the message from the pinned template revision and runs the `EML-009` outbound filter (prompt-injection-defence 5.3 plus the ADR-0016 engine-marker check) before any claim and again per recipient before the provider call. Tests written first; connector tests 224 to 253 passing.

## Files touched
- connectors/email/email_connector/render.py: typed template parts (params fill body slots only), outbound filter (engine markers, secret patterns, other tenants' ids, encoded blobs, link hosts on the allowlist over https).
- connectors/email/email_connector/gate.py: stored source must hash to `templateHash` (`EML-017`); render and filter before the idempotency claim and per recipient (claim released on refusal); provider gets rendered subject and body, not params; unsubscribe token in hex.
- connectors/email/email_connector/memory_store.py: `link_allowlists` table.
- connectors/email/tests/test_render_filter.py (new), connectors/email/tests/test_send_gate.py (fixture templates carry a source and the tenant link allowlist).
- connectors/email/README.md: the new section and the shorter not-built list.

## Decisions
- None beyond the contract. Assumptions recorded in the README: template revisions are typed parts with a plain-text body; the blob threshold is 100 characters; refusals carry the code only.

## Tokens or cost
Unknown.

## Next step
DSC-026 later slices (README "Not yet built"): HTML body and attachment metadata in the filter, tracking consent (`EML-010`), rate limits and warm-up (`EML-007`), connect staging (`EML-015`), real verifiers and provider adapters. Security review by a different model before merge (Tier 3).

## Review fixes
- Sonnet security review of PR #811: M1 test for the per-recipient filter run; M2 control characters refused in the subject and every header-bound value; L1 engine names match inside words and with accents folded (ADR-0016), generic terms keep word boundaries; L2 bearer, ASIA, AIza and sk- key patterns; L3 whitespace-split blobs; L4 hyphen no longer hides another tenant id. Each new test seen failing under a temporary mutation; 322 connector tests pass. Model: opus-5.5.
- Eldon's line-by-line of PR #811 (Recommended options): engine markers keep `frappe` and `erpnext` anywhere and drop `hrms` and `webshop` (ADR-0016 names the engine only); the body refuses other C0, DEL, C1, U+2028, U+2029 and bidi embeddings and overrides U+202A to U+202E (tab, CR, LF, LRM, RLM, ALM and isolates pass); every field except the body refuses control characters (delta L6); bare hosts under `xn--` top-level domains and dotted IPv4 addresses count as links; tenant ids up to 63 characters and after an underscore; README allowlist sentence corrected; blob-split limits accepted as documented. Each new test seen failing under a temporary mutation; 347 connector tests pass. Model: opus-5.5.
- Sonnet delta review of PR #811 (60d01337) Lows: L1 hard cap of 64 Ki characters per field (`MAX_FIELD_CHARS`, contract sets none) checked before the host scan, so a 120 KB dotted run is refused in milliseconds instead of 53 s (new test seen failing under a mutation of the cap); L2 README lists version numbers and `my_t_shirt` ids as over-blocked. 348 connector tests pass. Model: sonnet-5.5.
- Sam's Fable round-2 review of PR #811 (35ca87a9): H1 URLs blanked out whole (path included) after the https and exact-host check, then a linear bare-host scan with no `/`, `.` or `-` exemption, Unicode labels and endings, U+3002/U+FF0E/U+FF61 as a dot, IPv4 and bracketed IPv6; every "still sent" and "also sent" value is a refused test and an allowlisted URL with a dotted file name passes; M1 a param right after a `link` or `unsubscribeLink` part (no whitespace between) is refused at render; M2 and L1 default-ignorable characters (Cf plus U+034F, Hangul fillers, variation selectors, tags) removed in the scan copy, and a link whose raw text differs from its scan copy is refused; M3 the quadratic URL regex replaced by a loop, SECRET runs bounded, timing tests on 64 Ki fields; L2 and L3 README over-blocking and unlogged hits; L4 PR description refreshed. Each new test seen failing on the old code or under a temporary mutation; 514 connector tests pass. Model: opus-5.5.
- DSC-026 link-text compare: render.py outbound_filter compares raw and checked link text with .lower() (was casefold, which let straße and ς pass for an allowlisted strasse or σ host); 3 new tests, the 2 refused ones seen failing first; connector 517 tests.
- Eldon's delta line-by-line of PR #811 (Recommended options): item 1 B a bare host needs a label after a dot of 2 or more characters (combining marks not counted) that starts with a letter, and combining marks belong to host runs, so `Acme L.L.C.`, `ذ.م.م`, `ص.ب 1234`, `e.g.`, `10 a.m.` and `U.S.A.` pass while every H1 value (IPv4 cases added), `evil.co` and `evil` + U+0301 + `.com` stay refused; item 9 B tests; item 11 B INVISIBLE list as escapes; items 2 A and 12 B README. New tests seen failing on the old code or under a mutation of the mark set; 542 connector tests pass. Model: opus-5.5.
