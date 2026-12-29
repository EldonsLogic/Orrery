# Session log: web-009-review-round-2

Date: 2026-12-26
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-009

## Summary
Closed the partner side's review of #1066 (2026-12-26T18:31Z, Claude Sonnet 5.5: one Medium, four Lows) and gave the document footer a rule of its own, as the review of #1014 asks. Each finding was checked first; all are right. M1 failed a test with the engine's own reader before the fix.

## Files touched
- services/operate/doctemplates/print_gate.py, core.py; tests: the kind of invoice counts only with `invoice_type_source` "stated"; a kind the reader worked out is refused as `type_unknown` (M1). services/studio/tests/test_product_samples.py runs the engine's reader against the check
- services/operate/tests/doctemplates/test_print_gate.py: junk behind the number (L2); nothing else in our lane imports the engine's print formats, whatever a renderer is called (L4)
- contracts/document-templates.md: what the invoice read passes (section 4), who escapes the footer (L3) and the footer's rule (section 2); contracts/document-templates-conformance.json: footer lines that both sides run
- services/operate/doctemplates/settings.py, web/app/src/settings/documents/footer.ts, DocumentTemplatesScreen.tsx; tests: everything Unicode draws as nothing is refused, except the emoji sign behind a symbol and the joiner between two Arabic vowel marks; the preview shows an allowed footer as typed
- docs/decisions/ADR-0162 (Proposed): item 5, the ZATCA guideline to show the accountant beside the decision of #678 (L1, no change of the rule), one rejected alternative
- docs/open-questions.md: Q-996, Q-997; docs/PLAN.md (WEB-009); services/operate/README.md
- Merged the head of #1095 (d801e05d); INDEX and open-questions keep every row

## Checks
`services/operate/tests` 5,013 passed, 1 skipped; its memory tests 174; `contracts/tests` with the product samples 1,380; web: settings, screen and accessibility 628, types and lint clean. 24 breakages of the new guards, one at a time (15 on the server, 9 in the page), all red. The footer rule of the server and of the page give the same answer for every Unicode character in five places. Tried with #1014 (76c3f804) in a scratch copy: 285 web tests passed; whoever merges second keeps both rows in contracts/README.md, INDEX.md and open-questions.md.

## Decisions
None taken for a founder. Whether a simplified Saudi invoice needs a look at the buyer (Q-996) and the line of SAR 1,000 (Q-997) are open for both founders and a tax adviser. The two ZATCA texts are named as read by the partner side; they were not read again here.

Correction, 2026-12-26: the round-1 log of 2026-12-25 and ADR-0162 gave question 1 (a table until the Blueprint store exists) as answered on Eldon's side by a general word of 2026-12-24. The question came up on 2026-12-25, so that word does not answer it. It is open for both founders, with "yes" as the recommended option; ADR-0162 says so now.

## Tokens or cost
Unknown.

## Next step
WEB-009: the partner's side checks this round. Both founders answer the questions of ADR-0162. The engine's reader has to say where the type comes from, and the invoice needs a type field that a person or the issuing system fills in (partner's lane); until then the check refuses every invoice read from the engine.
