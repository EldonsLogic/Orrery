# Session log: web-009-merge-main

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-009

## Summary
Merged main (ec1b839a) into #1066. The document templates page clashed with the wording of the online demo; the new invoice check card stays as reviewed and takes over the demo's promise that nothing is kept.

## Files touched
- web/app/src/components/settings/documents/DocumentTemplatesScreen.tsx, web/app/messages/{en,ar}.json: in the online demo the card says that the invoices and answers are made up and that nothing is checked or saved, every answer says so again, and the save status says that nothing was saved. The normal page is as reviewed
- web/app/src/components/settings/documents/verdict.test.tsx: the demo and the normal page, in both languages
- services/operate/doctemplates/print_gate.py (a comment) and its tests: a nine-digit Egyptian number (ADR-0170) is refused on a Saudi invoice, and Egypt stays closed. The check takes the form of a number from the seller's country pack, so nothing else changes
- services/operate/doctemplates/store.py and its tests, ADR-0162 item 7: main's relay (#1023, PLT-038) asks an outbox for `unsent`, `refuse` and `relaying`. The outbox of the settings has them now; without them no audit event would leave it. No line clashed, the relay test of this PR turned red
- Second part of the day, after an independent read of 05041e9d: services/operate/doctemplates/store.py and test_saved_templates.py. A run of the relay takes at most 100 waiting events of a company, the least refused first, so a backlog is not sent whole each time and refused events starve no other
- docs/decisions/ADR-0162 (question 1 answered, Q-996 and Q-997 with a tax adviser, item 7), docs/open-questions.md (Q-996, Q-997: both stay open)

## Decisions
- None taken here. Recorded from the founders' comments of 2026-12-26: a temporary table until the Blueprint store exists; Q-996 and Q-997 go to a tax adviser ([Eldon](https://github.com/EldonsLogic/Orrery/issues/950#issuecomment-8106280903), [partner](https://github.com/EldonsLogic/Orrery/pull/1066#issuecomment-8106139936)).

## Tokens or cost
Unknown.

## Next step
WEB-009: merge of #1066 on the founders' word, after a short second read of the outbox change. Left as it is, a Low: DocumentTemplatesScreen.tsx picks its port by `NEXT_PUBLIC_LIVE_DATA` and its words by `NEXT_PUBLIC_DEMO_ONLINE`, so a build with both flags would say "nothing was saved" over the real port. The file's new column `refusals` is not added to a file made before; none is in use. Before Egypt is opened in the check, its country pack needs the nine-digit form (ADR-0170 item 7, partner's lane).
