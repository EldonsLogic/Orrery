# ADR-0165: The remaining Saudi and UAE work leaves the Egypt and Qatar gate exits

Status: Accepted
Owner: eldon
Approved by: Eldon, 2026-12-25, verbatim "Yes, it may", to the question "May Saudi/UAE work stop holding up Egypt and Qatar, though the real-data ban is only a rule yet?", asked in chat by the coordinator; an acceptance of the decision, not a line-by-line read, recorded in https://github.com/EldonsLogic/Orrery/pull/1089#issuecomment-8066794796; for the work added after that answer (the archive in ERP-025, the Egyptian tax in ERP-041), 2026-12-25 15:04Z, verbatim "Yes, they wait", to the question "May Egypt and Qatar also wait for the invoice archive and for Egypt's tax on prepayments?", recorded in https://github.com/EldonsLogic/Orrery/pull/1089#issuecomment-8069414397; and the partner (sayegh9), 2026-12-25 13:37Z, verbatim "egypt and qatar: 12. A, 14. A, 13. A", answering cards in chat (card 12: yes to all 12 of the partner's rows, on a card saying the block on Saudi and UAE companies is planned and not built; card 14: the Egypt and Qatar archive goes into ERP-025; card 13: Q-978, plan on Egypt yes and Qatar no), recorded in https://github.com/EldonsLogic/Orrery/pull/1089#issuecomment-8067703551, the written yes for the partner's rows included (RULES 48).

## Context
[ADR-0076](ADR-0076-phase-1-module-scope.md) item 3 says the Saudi and UAE rows must be done before that market is sold and do not block G1, G2 or G3 for Egypt and Qatar, that GOV-088 carries this out, and that re-pointing the partner's rows needs the partner's written agreement (RULES 48). [ADR-0127](ADR-0127-excluded-markets-record-sa-ae.md) records that both markets are excluded from the sold scope until their release passes. Before this record the gate check held Saudi or UAE work in G1 to G4: rows added after the first split, two open Saudi and UAE rows with no tag, Saudi and UAE parts inside two Egypt and Qatar rows, and one dependency on a Saudi row.

## Decision
The rows below change. None of them changes owner, gate or status. The partner's rows (CMP-012, CMP-014, CMP-016, CMP-020, CMP-046, CMP-048, CMP-065 to CMP-068, ERP-041, DAT-007, ERP-025) change only with the partner's written yes.

| Row | Owner | Market, in the row's own words | Change | Release that still needs it | Why nothing Egypt or Qatar need leaves a gate |
|---|---|---|---|---|---|
| LEG-026 | eldon | "Live ZATCA portal test by a registered Saudi taxpayer" | tag SA | SA | It tests the Saudi tax authority's portal only. |
| DSC-029 | eldon | "UAE e-invoicing connector adapter", "a UAE market-release criterion" | tag AE | AE | It is the transport to the UAE accredited provider only. |
| CMP-046 | partner | "UAE tax invoice mode for the branded invoice" | tag AE | AE | Its layout, checks, rate file and account file apply to UAE companies only. |
| CMP-048 | partner | "for Egypt and Qatar", with UAE and Saudi holiday work | split: the UAE holiday dates move to CMP-014, the Saudi holiday rules to CMP-016; no tag | Egypt and Qatar gate (G3) | The Egypt and Qatar holiday rules stay in it. |
| CMP-012 | partner | "UAE VAT return report" | receives the UAE VAT on a prepayment; tag AE unchanged | AE | The booking of the advance for every market is in ERP-041. |
| CMP-014 | partner | "UAE corporate tax report", with UAE payroll | receives the UAE holiday dates; tag AE unchanged | AE | UAE calendar data only. |
| CMP-016 | partner | "GOSI contribution calculation", with Saudi payroll | receives the Saudi holiday rules; tag SA unchanged | SA | Saudi law only. |
| PLT-006 | eldon | names Saudi Arabia and the UAE as excluded markets | also refuses a Saudi or UAE company inside any tenant; no tag | every gate exit (G2) | It keeps holding G2. |
| DAT-007 | partner | names no market (tenant deletion) | receives "the invoice archive is kept for the statutory period of its market"; no tag | every gate exit (G3) | It holds G3. |
| ERP-025 | partner | names no market (print and PDF output) | receives the archive of issued invoices and credit notes for Egypt and Qatar; no tag | every gate exit (G2) | It keeps holding G2. |
| CMP-065 | partner | "KSA starting chart revision 2" | tag SA | SA | It adds accounts to the Saudi chart only; Egypt and Qatar have no chart built from it. |
| CMP-066 | partner | "KSA posting model gaps" | split: the shared booking, stock, opening-balance and approval controls move to ERP-041, the UAE prepayment tax point to CMP-012; the rest tagged SA | SA | What stays is the Saudi VAT, document and accounts on an advance and the Saudi VAT clearing; the booking of advances and every control other markets need is in ERP-041, and the Egyptian tax on an advance is planned in ERP-041 (Q-978). |
| ERP-041 | partner | names no market | receives those controls, the booking of advances included; no tag | every gate exit (G2) | It keeps holding G2, so the accounting controls are still required; returned goods keep Q-514 (a). |
| CMP-067 | partner | "KSA VAT return v2" | tag SA | SA | It is the Saudi VAT return only. |
| CMP-068 | partner | "E-invoice content, retention and wording", from the Saudi accountant review, ZATCA texts, SAR | tag SA | SA | Its fields and retention periods are Saudi rules; the retention policy for every market is DAT-001 (written, not built). |
| LEG-022 | eldon | "Outside parties for Egypt and Qatar", with consent answers for KSA, UAE, Egypt, Qatar | split: the KSA and UAE consent answers move to LEG-011; no tag | Egypt and Qatar gate (G1) | Consent follows the recipient, so until those answers exist DSC-026 and DSC-034 refuse marketing to people in Saudi Arabia or the UAE from any company. The Saudi and UAE answers no longer hold G1; the SA and AE releases need them. |
| LEG-011 | eldon | "UAE entity serving KSA clients", with the Saudi AI and data-hosting review | receives those answers; tag SA becomes SA, AE | SA and AE | It was already outside the Egypt and Qatar gates, and Egypt and Qatar consent stays in LEG-022. |
| DSC-026 | eldon | names no market (email sending) | receives the refusal of marketing to recipients in Saudi Arabia or the UAE; no tag | every gate exit (G2) | It keeps holding G2. |
| DSC-034 | eldon | names no market (messaging, real accounts) | receives the same refusal; no tag | every gate exit (G2) | It keeps holding G2. |
| CMP-020 | partner | names no market ("versioned compliance components") | Depends CMP-008 becomes CMP-001; no tag | every gate exit (G4) | It keeps holding G4; the Saudi regression suite stays required by CMP-008 at the SA release. |

LEG-011 tagged for both markets couples the two releases: the AE release also waits for its Saudi counsel review, and the SA release also waits for the UAE consent answer. No open row could take the UAE consent answer alone, and no row is added.

A pilot with a real company's data counts as release in that market, free or paid: no company in Saudi Arabia or the UAE enters real data before the release of that market is recorded ([checklist 1](../compliance/real-data-and-live-posting-checklists.md)). Under that checklist the market rows apply as soon as real names or figures enter discovery, so a first interview in which a company in Saudi Arabia or the UAE gives its real figures waits too. Today no code stops real data: only this rule and checklist 1 (SA-RD0, AE-RD0). PLT-006 builds the stop for a Saudi or UAE tenant, and for a Saudi or UAE company inside any tenant; it is not built yet and it does not see an interview. How an interview with real figures is stopped is Q-979.

Marketing consent follows the recipient. The refusal in DSC-026 and DSC-034 also binds any later row that connects a real sending account. Until it is built nothing real is sent: the email and messaging connectors run in a sandbox with synthetic data.

Rows that serve every market stay whole and untagged, as ADR-0076 item 3 leaves such rows, even where one answer or setting inside is Saudi or UAE: LEG-012 (model providers, all four markets), WEB-043 (public tools for all four markets), INF-018 (secret store for all regions) and CMP-017, LEG-019, PLT-006 and CMP-052 (Ramadan working hours that follow the announced dates).

Already settled and unchanged: CMP-025 (fiscal year for every market, zakat in CMP-013), PLT-010 (Egypt and Qatar routing), CMP-018 (tagged SA), CMP-015 (Egypt and Qatar, the other parts in CMP-016 and CMP-014), and the ZATCA evidence lines (G1-2 and G1-5 point at SA-release).

Market tag: LEG-026, CMP-016, CMP-065, CMP-066, CMP-067, CMP-068 -> SA
Market tag: DSC-029, CMP-012, CMP-014, CMP-046 -> AE
Market tag: LEG-011 -> SA, AE

CMP-066 and CMP-012 now depend on ERP-041. The check of a market release reads the status of the rows tagged for that market, not what they depend on, so this orders the work and does not make that check fail; the check of a gate reports a row that depends on a row of an excluded market. Q-978 is partly answered by the partner: plan on Egypt yes and Qatar no, with the Egyptian tax built in ERP-041. ERP-041 is not done before an accountant confirms how much is taxed, how the deposit comes off the final invoice and the exception for continuous services, so the Saudi and UAE advance work (CMP-066, CMP-012, and CMP-014 through CMP-012) also waits for those three points.

The duty to keep the invoice archive for the statutory period also binds Egypt and Qatar, through DAT-007, which covers tenant deletion; what happens after that period stays as both founders decided (ADR-0040 item 16, answer 4d). The "never auto-delete" of the Saudi accountant review stays in CMP-068 and waits for Q-810. ERP-025 will build the archive for those two markets; nothing of it is built yet: for Egypt and Qatar, every issued invoice and credit note is kept unalterable and retrievable for that market's period, with legal hold, and is then destroyed with a log entry (ADR-0040 item 16). The periods on record are 5 years for Egypt, from the end of the tax period or the closing of the books, whichever is later ([data-retention.md](../security/data-retention.md), ER-1 and ER-2, with its rule that the longest applicable rule wins), and 10 years for Qatar (QA-LP1 in the [real-data and live-posting checklists](../compliance/real-data-and-live-posting-checklists.md); data-retention.md, QR-1, has it as reported only); from when Qatar's 10 years count is not known yet, and counsel confirms that too. Counsel still has to confirm both (ADR-0040 item 16, answer 4d; EG-LP3 and LEG-022), and until then nothing is destroyed. The archive is checked by E5 of the [market pack release checklist](../compliance/market-pack-release-checklist.md) and, before live posting, by EG-LP3 and QA-LP1 in the [real-data and live-posting checklists](../compliance/real-data-and-live-posting-checklists.md); RD6 asks for periods, legal hold, export and deletion, not for an archive. E5 comes first: RD10 asks for the pack release before real figures are loaded into a tenant.

After this pull request merges, any text edit to CMP-046 (in progress), like any tagged row, needs a session log line "Market tag change" that cites ADR-0165.

## Alternatives rejected
- Tag CMP-066 whole: returns, price differences, opening balances and approval limits would leave the G2 exit for Egypt and Qatar.
- New rows for the split parts: the plan has a row cap and existing rows can hold them.
- Tag CMP-020: the watcher serves every market.

## Consequences
- With this record, no open row in G1 to G4 that serves only Saudi Arabia or the UAE holds an Egypt or Qatar gate exit, and no row without such a tag depends, directly or through others, on a row tagged SA or AE.
- SA-release and AE-release need every row tagged for them done ([GATES.md](../GATES.md)).
- While this record was Proposed, the market tag guard refused the tags and CI failed on the pull request that adds them.
- Plan ID: GOV-088.

## Supersedes
none
