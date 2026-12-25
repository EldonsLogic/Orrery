# Website legal pages: questions for counsel, and how a page goes live

Status: draft
Owner: eldon
Plan ID: WEB-042 (legal texts: LEG-015; launch gate: WEB-044)

Not legal advice. The six pages (terms, privacy, cookies, data processing summary, sub-processors, acceptable use) are drafts in [web/marketing/content/resources/legal/](../../web/marketing/content/resources/legal/), in English and Arabic. None is on the site.

## Questions for counsel
1. Contracting company and controller, governing law, courts, and which language prevails.
2. Liability limits and warranties. The terms say "You are responsible for what you approve"; fixed-setup clause S.8 adds that this does not remove our responsibility for faults in our service ([draft](leg-013-fixed-setup-terms.md)). Both halves belong together.
3. Legal basis per market, and the rights wording (the draft offers access, correction and deletion by email).
4. Controller and processor wording per market; whether a data protection contact is needed.
5. Countries of processing and the transfer basis, including hosting location.
6. Breach notice period, provider change notice and objection, export window and deletion times.
7. Audit rights.
8. When access may be limited or ended under acceptable use. Rules marked "new rule, for counsel" in the file have no source in the repo.
9. AI model providers: named as sub-processors, with what data reaches them and their terms.
10. Anonymised setup patterns ([clause](leg-013-anonymised-reuse-clause.md)) against "we act on your instructions".
11. Deletion at the end of the service: records the law requires, and backup copies until they expire ([clause I.3](leg-013-ip-clause.md)).
12. Records the law requires: personal details restricted rather than erased.
13. Use of the Seshna name and logo by others while the trademark search is open ([logo guide](../brand/02-logo.md)).
14. Cookies of the signed-in product.

## What changes at launch (WEB-044), before counsel reviews the drafts
- Privacy: today the demo form sends nothing. With a submission endpoint, name the form provider, the consent record and how long requests are kept.
- Privacy and cookies: today there is no analytics and no cookie banner. With both in place, name the tool, the banner and each item stored.
- Hosting: the privacy and sub-processor drafts name Vercel as the website host, and the trust and facts pages say hosting is undecided. ADR-0129 (Proposed) names providers. The drafts and pages are rewritten with the hosting decision.

## How a page goes live
1. Fill or settle every gap section of the page file (a page with an open gap stays off).
2. A lawyer checks the file in both languages.
3. In `web/marketing/content/legal-state.json` set `"status": "checked by a lawyer"`, `"published": true` and `"checked": {"by": "...", "date": "YYYY-MM-DD", "sha256": "..."}`. The digest comes from `node scripts/legal-gate.mjs <slug>` in `web/marketing`.
4. Update the test that records today's state (`src/__tests__/company-legal.test.ts`).

Any later edit of the file changes its digest and takes the page off until it is checked again.

## Left, and who does it
- Eldon: the four facts for the About page (founder names, roles and backgrounds; how Seshna started; legal name, address and registration number; team size and locations). Partner programme and press details when they exist.
- Counsel: the six drafts, both languages (WEB-044 review; texts under LEG-015).
- Native Arabic reader: the new Arabic (WEB-044).
- Founder: switch each page on.
