# Launch plan for the second market: Saudi Arabia (GTM-015)

Status: done for GTM-015: the market is chosen and the plan is written. Still open: the decisions in section 12 and the Saudi release (section 7).
Owner: eldon
Plan ID: GTM-015
Market chosen: Saudi Arabia. Decision: Eldon, 2026-12-30, by button, "Saudi Arabia (Recommended)" ([comment on #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8230134729)).
No founder has read this plan line by line.

This plan names the second market after Egypt or Qatar, whichever of those two goes live first. It says who we sell to, with what offer, through whom, and what must be proven before the first sale. Steps follow the gates.

**How to read the sources.** `[R7:9]` means source R7 in section 13, line 9, on `main` at commit `e1810fc3b`. `[O10]` is an official page; section 13 says when each was read. **ESTIMATE** is our own arithmetic. **UNVERIFIED** means no official or primary page backs it. **OUR TARGET** is a goal we set ourselves, with nothing measured yet. **PROPOSAL** is advice in this plan that no earlier record holds. This is not legal or tax advice, and no lawyer or accountant has reviewed it.

**Words used.** A *gate* (G0 to G5) is a checkpoint that closes on recorded proof; the plan has no calendar. The *sold scope* is the list of countries we may sell in. A *release* is the recorded proof that opens one more country. An *ADR* is the written record of a founders' decision; it stays Proposed until they accept it. "This owner" is the owner of this file; "partner" is the other founder.

## 1. In short
- **Today we may not sell in Saudi Arabia.** It stays out of the sold scope until its release, `SA-release`, is recorded as PASS [R2:20-23] [R4:19].
- **That covers pilots too.** No Saudi company's real names or figures enter the product before then, free or paid [R6:38].
- **Of the 15 plan rows tagged for the Saudi release, 14 are open** [R1].
- **It is a close call** (section 2). It rests on what is already built, and a lawyer requiring a Saudi company would turn it.
- **First customers:** trading and distribution firms with 10 to 200 staff that already send e-invoices and have outgrown the tool they do it with, introduced to us by people they trust.
- **The first step is this owner's:** a line-by-line read of ADR-0042, the design of the link to the tax authority. The e-invoicing work waits for it.
- **Four more things need a decision now** (section 12): which company may sell in the Kingdom, where Saudi records are kept, which of the accountant's changes we adopt, and which Saudi lawyer and accountant we engage.
- **The row behind this plan depends on no release row.** The Saudi release must be on record before gate G5 closes [R2:78].

## 2. Why Saudi Arabia second
**The two countries on the same measure.** State on `main` on 2026-12-30.

| What we compare | Saudi Arabia | UAE |
|---|---|---|
| Leads in our niche | None on record. One written answer from a digital agency [R23:12-16] | None on record. One written answer from a professional services firm [R23:12-16] |
| Firms with 10 to 200 staff, all sectors (ESTIMATE) | about 109,000 [R10:158] | about 103,000 [R10:159], by the same arithmetic. It may be too high: the UAE figures count licences, shell companies included [R10:36]. Our research cuts it by half for that, an assumption with no source [R10:52] |
| Tax invoice | First-phase e-invoice built (CMP-003). More contents to add (CMP-068) | Full invoice and its checks built; printing at the standard rate waits for sign-offs. Simplified invoice open (CMP-046) |
| Link to the tax authority | Designed, nothing built. We sign, number and send each invoice ourselves (CMP-004, CMP-007, CMP-008). This is the heavier build | Nothing built and no provider chosen. An accredited provider carries the invoices; we prepare the data and connect (CMP-011, DSC-029) |
| Chart of accounts | First version built and still marked draft (CMP-006), second version open (CMP-065) | None, and no plan row builds one [R36:172] |
| VAT rates and return | Draft codes built. Return designed, no code yet (CMP-010, CMP-066, CMP-067) | Draft rate file built. Return not started (CMP-012) |
| Outside accountant | Three reviews of the same 92 questions. The first is accepted and asked for changes [R14:567] [R14:576]; this owner has adopted 14 of 19, pending the partner's confirmation ([Q-810](https://github.com/EldonsLogic/Orrery/issues/786#issuecomment-8230428999)). The other two differ from it on some points, and both founders agree that the first governs where it differs from the second ([Q-901](https://github.com/EldonsLogic/Orrery/issues/786#issuecomment-8230405782)) | No review, so its findings are still to come |
| Zakat or corporate tax, and payroll | CMP-013, CMP-049, CMP-016 | All in one row, CMP-014 |
| Open release rows | 14 of 15: the partner holds 11, this owner 3 | 6 of 6: the partner holds 4, this owner 2 |
| People outside we depend on | Counsel, an accountant, the authority's test environment, a registered Saudi taxpayer, a host in the Kingdom, a bank | Counsel, an accountant, an accredited provider, a host, a bank |
| Who sells | We plan to sell from a UAE company [R15:10]. Whether it may sell to Saudi firms is unanswered [R25:68-72] | The same company would be local. Whether our software needs a status of its own is unanswered [R25:45-49] |
| Where records are kept | In the Kingdom, under its VAT rules. Counsel must say what that means for us [R14:603] | No general rule found for private firms, UNVERIFIED [R16:105] |
| E-invoicing duty | In force. The latest group called in connects by 1 February 2027 [O10]. Most firms of our size were called in earlier [R10:73] | Firms under AED 50 million a year start by 1 July 2027 [O1] |
| Prices we hold | Our test prices are in riyals [R8:9-17]. Partner projects: SAR 45,000 to 150,000 [R10:107] | No dirham price of ours. Partner projects: AED 25,000 to 500,000, sources conflict [R10:108-109] |
| Cheapest local rival on record | SAR 99 a month at one rival; its connection to the authority starts on the next plan, SAR 119 [R11:131-132], the second part UNVERIFIED | No dirham price on record |

**The row count decides little.** Five of the 14 Saudi rows (CMP-065 to CMP-068 and LEG-026) came out of the first accountant's review, and the UAE has had none. The UAE's missing chart has no row to count, and CMP-014 holds work that takes three rows for Saudi Arabia. Nobody has measured the effort in either country.

**Size does not decide either.** The two estimates are close, and both rest on an assumed share of small firms.

**What speaks for Saudi Arabia:**
1. More is built: first-phase e-invoices, a chart of accounts, draft VAT codes, a VAT return design and an accepted accountant's review.
2. Arabic is required on every tax invoice and in the records [R12:52], and Arabic-first is our clearest difference [R7:9]. Local rivals work in Arabic too [R11:12], and we have no measured result yet.
3. An open-source starting point under a free licence exists for the link to the authority [R7:10], and our test prices are already in riyals.

**What speaks against it:**
1. The link to the authority is the heavier build, and it waits for ADR-0042 (section 12, item 1).
2. We plan to sell from a UAE company. If counsel says a Saudi company is needed, we need one before the first sale.
3. Records stay in the Kingdom, and what that means for a service like ours needs counsel.
4. Strong local rivals already sell cheap Arabic tools connected to the authority [R11:12].
5. Most firms of our size already have a tool, so we would be selling a replacement. The fresh duty with a date for firms of our size is the UAE's.

**Reading.** ADR-0024 decides by leads and by compliance readiness [R3:12]. On leads the two are level. On what is built, Saudi Arabia is ahead, and our advice rests on that. It is a close call: the UAE has a simpler sale, a lighter link to its tax authority, a dated duty for firms of our size and a tax invoice with more of its fields and checks built, which still cannot be printed at the standard rate until the rate file is signed off. The advice turns to the UAE if counsel requires a Saudi company before the first sale. Strategy 02, which also advised Saudi Arabia first, partly on market size [R7:5-11], names that and two more reasons to change: leads in the UAE, or a link to the authority that costs more than expected [R7:21]. None is on record as having happened. The choice says nothing about when the UAE follows.

## 3. Who we sell to first, and what their problem is
**The first customer profile (PROPOSAL, built on the niche in [R7:23-24]):**

| Trait | Choice | Why |
|---|---|---|
| Business | Trading, wholesale or distribution; buys, stocks and sells on credit | Our first template and lead niche [R7:23-31] |
| Size | 10 to 200 staff, 1 to 5 branches, run by its owner | [R30:30], [R7:24] |
| E-invoicing | Already connected to the tax authority, or called in by the current wave | Each firm's date comes from its own notice from the authority [R12:48] |
| Tax status | Registered for VAT; one legal entity at first | One entity matches our standard setup [R8:10] |
| Ownership | Saudi or Gulf owners at first | Tax and zakat treatment follows ownership and needs confirming case by case [R19:179] |
| Left out at first | Government bodies, critical infrastructure, firms under the central bank, shops and restaurants, clinics, manufacturers as a segment | The first three need a separate review [R19:116]; the others are held back in [R7:35] |

**Their problem.** Every line is a hypothesis until Saudi owners in the niche confirm it (UNVERIFIED unless a source says otherwise):
1. The business runs on spreadsheets, WhatsApp and an invoicing tool, so stock, credit and cash are known late.
2. A proper system has meant a partner project. Published partner prices run from SAR 45,000 to SAR 150,000 for several modules. These are sellers' own pages [R10:107].
3. E-invoicing is a daily duty: standard invoices are cleared by the authority before the customer sees them, and simplified ones are reported within 24 hours of being generated, from the date the firm must connect [O11] [R12:47].
4. The invoicing tool stops at invoices and accounts, while stock, approvals and staff live elsewhere [R11:214].

**Who decides.** We expect the owner to decide and the outside accountant to shape the shortlist, or to block it [R10:92] UNVERIFIED.

## 4. The offer and the price logic
**What the first Saudi customer buys:**

| Part | Waits for |
|---|---|
| Accounting, sales, purchasing, stock | Launch of the first market (G3) |
| Saudi VAT codes, Arabic tax invoice and VAT return | CMP-010, CMP-065 to CMP-068, LEG-026 |
| E-invoicing connected to the tax authority | CMP-004, CMP-007, CMP-008 |
| Payroll with the Saudi wage file and social insurance, because the release asks for them [R2:34] | CMP-016 |
| Zakat worksheet and report; the company files it | CMP-013, CMP-049 |
| Guided setup, and a Seshna team review of the design before it is built and again before go-live | already decided [R29:11] |

**Price logic.** Every figure is a testing hypothesis from [R8].
1. **Compare us with the project we replace,** meaning implementation, partner retainer and upgrades. We are priced apart from accounting apps [R8:6].
2. **Fixed setup price,** paid in three stages: design approved, simulated month passed, go-live. Test points: SAR 20K standard, 40K plus, 60K and up for complex [R8:9-12].
3. **Monthly price per company.** Test points: SAR 2,000, 3,500 and 5,000 and up [R8:14-17]. E-invoicing sits inside the lowest one [R8:15]. The number of named users is unlimited. AI use has a limit: a set amount is included, a hard monthly cap applies, and more is sold in prepaid packs [R8:18].
4. **First customers pay about half the list setup price** in return for a case study and the anonymised-reuse clause. Setup is never free [R8:13].
5. **Payment by bank transfer or card, in riyals.** The yearly prepayment discount of about 10% stays a hypothesis [R8:20].

**Before any Saudi quote,** the founders settle the price list in GTM-008, after the price tests in GTM-007. Counsel must also say which company may invoice in riyals and how VAT applies to our own invoices [R25:68-84]. The customer contract is drafted, and no lawyer has reviewed it [R24:3].

## 5. The first ten customers and how we reach them
The three steps follow the client counts our own targets use: 1, 5 and 10 [R9:13]. Those targets count clients in every market.

| Step | Who | How they reach us | What we need from the step |
|---|---|---|---|
| Before release | Saudi owners and accountants in the niche, for interviews only | Founders' networks, accountants, trade associations [R22:23] | Proof of the problem, a price range in riyals, and who can say no. Consent first, no pitch, no real company names or figures [R22:25] [R14:711] |
| Customer 1 | One firm that fits section 3 on every line | A personal introduction from someone the owner trusts | A full month closed on Seshna with the firm's own accountant agreeing the numbers (PROPOSAL) |
| Customers 2 to 5 | The same profile | Customer 1 as a reference, and accountants who saw that month close | The second build reuses at least 30% of the first, OUR TARGET [R9:35] |
| Customers 6 to 10 | The same profile, plus inbound | Accountants who have already referred one firm; e-invoicing guides and the readiness checker on our site [R22:14] | Setup hours falling from one customer to the next [R9:16] |

**Rules for reaching people:**
- We go through introductions, accountants, referrals and useful pages. Paid ads at scale, cold outreach in volume and marketplaces stay rejected [R22:16].
- No marketing message goes to anyone in Saudi Arabia until counsel has answered what consent is needed (LEG-011) and the product applies it [R6:30-33] [R6:40].
- Our website opens to search engines only when WEB-044 is done, so inbound starts after that [R1].
- We never call ourselves certified by the tax authority [R15:15]. Its provider directory is a guide, and the authority says a listing is no approval [R12:49].
- Customer names stay outside this repo. A story is told only with the customer's written permission [R22:13].

## 6. Partners and what each must do
| Partner | What they do for the customer | What they must do before the first sale | State today |
|---|---|---|---|
| Saudi accountant who signs for us | Confirms our tax, zakat and payroll treatment is right | Sign the VAT treatments, chart of accounts, VAT return, zakat and payroll examples; check the Arabic account names [R20:53-55] | Three reviews of the same 92 questions on file, one accepted. None covers the code [R14:576] [R14:625] |
| Accountants who refer | Bring firms they already serve, and keep doing their books inside Seshna | Agree in interviews that Seshna helps their work. More than half opposing ends the niche [R7:38] | No Saudi accountant interviewed on record [R23] |
| A registered Saudi taxpayer | Tests the authority's portal with us | Run the LEG-026 checks on the VAT return and record the results | None |
| Saudi counsel | None directly | Answer whether a vendor certificate is needed, which company may sell, where records are kept, consent rules and data protection [R25:39-43] [R25:68-72] [R25:89-93] | Questions written; no answer on file |
| Hosting provider in the Kingdom | Keeps the customer's books in the Kingdom | Prove the invoice signing key works in that region; a billing route for our company [R17:37-38] | Proposed, not accepted |
| Bank and the state wage platform | Pays and records wages [R12:58] | Accept a test wage file with made-up data [R21:97] | None |

E-invoicing needs no outside provider in the current design [R21:94]. If CMP-004 keeps failing, a third-party connection is the fallback to study (PROPOSAL). Implementation partners may do discovery and training, with no custom code [R22:12]. Whether a referring accountant is paid, and how much, is undecided.

## 7. Release evidence that must be green before a sale
State on `main` on 2026-12-30. A dry run of the release check that day reported `SA-release NOT CLOSED`.

**A. The 15 rows tagged for Saudi Arabia**

| Row | What it proves | Status | Held by | What holds it up |
|---|---|---|---|---|
| CMP-004 | An invoice passes the authority's test environment | blocked | partner | ADR-0042 must be accepted first [R34:63]. The partner has signed it; this owner's line-by-line read is the step left [R33:5] |
| CMP-007 | Each customer is connected to the authority automatically | todo | partner | CMP-004 and PLT-003 (doing) |
| CMP-008 | The invoice tests run on every change | todo | partner | CMP-004 |
| CMP-010 | The Saudi VAT return | doing | partner | Q-810, then code and reviews [R14:567] |
| CMP-013 | Zakat report, and routing rules for Saudi Arabia | todo | partner | CMP-010, PLT-010 (todo), LEG-011 |
| CMP-016 | Social insurance, wage files, payroll | todo | partner | CMP-015 and CMP-048 (both blocked), behind ERP-038 (blocked) |
| CMP-018 | Review of the state cybersecurity controls | done | this owner | Nothing |
| CMP-049 | The zakat worksheet | blocked | partner | CMP-013 |
| CMP-065 | Second version of the chart of accounts | todo | partner | The founders adopt the changes (Q-817, Q-818) |
| CMP-066 | VAT on advances, and clearing of VAT accounts | todo | partner | Q-810 and ERP-041 (todo) |
| CMP-067 | Corrections in the VAT return | todo | partner | CMP-010, LEG-026, Q-810 |
| CMP-068 | Invoice contents and how long invoices are kept | todo | partner | Q-810 |
| LEG-007 | Whether a vendor certificate is needed | todo | this owner | Counsel |
| LEG-011 | Whether our UAE company may serve Saudi firms, and marketing consent | todo | this owner | Counsel; also carries the UAE consent question [R6:36] |
| LEG-026 | Live test of the authority's VAT portal | todo | this owner | A registered Saudi taxpayer |

**B. The five evidence items in [GATES.md](../GATES.md)** [R2:30-35]

| Evidence | What is asked | Status | Held by |
|---|---|---|---|
| SA-release-0 | Every row in table A is done | 1 of 15 | both |
| SA-release-1 | A second-phase invoice passes the authority's test environment (CMP-004) | open | partner |
| SA-release-2 | Counsel's written answer on vendor certification (LEG-007) | open | this owner |
| SA-release-3 | E-invoicing and payroll shipped (CMP-007, CMP-008, CMP-016) | open | partner |
| SA-release-4 | Both founders agree in writing, with an ADR, to add Saudi Arabia to the sold scope | open | both |

**C. Also required before a real Saudi customer, outside the release**

| Item | Status | Held by |
|---|---|---|
| G3 closed: security test, restore drills, billing, terms, support [R2:65-69] | open; current gate is G0 [R2:6] | both |
| The Saudi country pack (our file of the country's rules) released: accountant, lawyer and founder sign-offs [R20:128-133] [R28:15] | pack exists, marked "Not for tenants" [R18:pack] | partner |
| Real-data and live-posting checklists for the customer [R19:113-116] [R19:173-180] | drafted, unsigned (LEG-019, doing) | this owner |
| Data protection programme and counsel's view on data leaving the Kingdom (CMP-017, LEG-012) | todo | this owner |
| Customer contract reviewed by counsel (LEG-013) | doing | this owner |
| A company of ours that can sign and invoice in the Kingdom (LEG-010) | row closed; the work is followed outside the repo | this owner |
| Guard that refuses a Saudi company until release (PLT-006) | todo, so today only a written rule protects us [R6:38] | this owner |

## 8. Steps by gate
A step may start early. It counts only when its gate's exit run is recorded [R2:8].

| Gate | What this plan does | Who |
|---|---|---|
| G0, now | Record the choice of Saudi Arabia. Read ADR-0042 line by line, then settle the rest of section 12 | this owner, then both founders |
| G1 | Hold Saudi interviews in the niche with no real company names or figures. Pass the authority's test environment (CMP-004). Get counsel's answer on certification (LEG-007). Build the stop for interviews that would take real names or figures (Q-979) [R14:711] | this owner, partner |
| G2 | Counsel's answers on the selling company and data (LEG-011, LEG-012). The VAT return, chart and invoice rows finish; the portal test is run (LEG-026). Price tests run in riyals (GTM-007) | both founders |
| G3 | Egypt or Qatar goes live first. Zakat, payroll and the last Saudi rows in section 7 finish. The price list is set (GTM-008) | both founders |
| Saudi release | Run the `SA-release` check, record it, have it reviewed, and accept the ADR that opens Saudi Arabia for sale [R2:23]. Customer 1 may sign from here | both founders |
| G4 | Customer 1 live, then customers 2 to 5. This is the evidence for "second market assessed" [R2:74]. Setup hours and reuse are measured on each | this owner |
| G5 | Saudi Arabia is live and customers 6 to 10 come in. `SA-release` is on record as PASS before G5 closes [R2:78] | both founders |

Saudi work never takes a review slot or a tax and payroll session that an Egypt or Qatar item needs [R4:45].

## 9. The numbers we will watch
| Number | Pass mark held in the repo | Now |
|---|---|---|
| Open Saudi release rows | 0 | 14 |
| Owners who describe a pain they would pay to fix | At least 8 of 25 interviews, all markets [R7:38] | 0 counted [R23:10] |
| Owners who would pay SAR 2K a month or more | At least 5 of 25 [R7:38] | 0 |
| Accountants against | Half or fewer [R7:38] | none asked |
| Human hours per go-live | 200, 120, 60 at clients 1, 5, 10, OUR TARGET [R9:16] | not measured |
| Share of the design built from the library without human edits | 30%, 60%, 75% at clients 1, 5, 10, OUR TARGET [R9:15] | not measured |
| Lines of customer-specific code | 0 [R9:20] | not measured |
| Arabic test pass rate | 85%, 90%, 93% at clients 1, 5, 10, OUR TARGET [R9:21] | not reported here |
| Setup and custom work as a share of revenue | about 70%, 50%, then under 35% at clients 1, 5, 10, OUR TARGET [R9:22] | not measured |
| Simplified invoices reported within 24 hours | every one, because the authority's resolution asks it [O11] [R12:47] | not measured |

How many of the 25 interviews come from Saudi Arabia is undecided. ADR-0076 says no interviews are planned [R4:42], while GTM-002, GTM-007 and the interview plan ask for them [R22:18-26]; this plan follows the rows. Money figures stay in the founders' private records [R31:22].

## 10. Risks
| # | Risk | What we do about it |
|---|---|---|
| 1 | Our signing or connection fails the authority's test | Accept or change ADR-0042 first. Test the signing key in the hosting region with test keys only [R17:37] |
| 2 | Counsel says we need a Saudi company before the first sale | Ask this before more is built only for Saudi Arabia. Strategy 02 names it as a reason to change the order [R7:21] |
| 3 | A wrong or late invoice brings the customer a penalty | Fixed, tested code for tax and invoices, and the invoice tests on every change (CMP-008) |
| 4 | Payroll holds up the whole release: CMP-016 waits on two blocked rows, and official social insurance rates could not be read [R12:57] | Clear ERP-038 first and get the rates from a payroll accountant. Selling without payroll would need a change to the release evidence, agreed by both founders in writing [R2:24] |
| 5 | Records in the Kingdom limit where backups and support staff can be | Keep everything in the Kingdom until counsel answers Q-863 [R19:114] |
| 6 | Local rivals add AI features before we arrive [R11:203] | Sell stock, credit, approvals and accounts in one system, and prove it with customer 1's closed month |
| 7 | The accountant blocks the sale | Meet accountants before owners. Give them their own view of the books [R22:11] |
| 8 | Buyers compare us with cheap accounting apps | Test this in the first interviews. If most do, the niche or the pitch is wrong [R8:36] |
| 9 | Rules move: the last wave halved the limit [R10:73] | Read the authority's page again before every claim. The wave is a setting per customer [R12:48] |

## 11. What stops us
We do not start, or we stop, when any of these is true:
1. `SA-release` or G3 is not recorded as passed. There is no exception for a free pilot, a friend's company or a trial with real figures.
2. Neither Egypt nor Qatar is live. This market comes second.
3. After 25 interviews, fewer than 8 owners describe a pain they would pay to fix, fewer than 5 would pay the test price, or more than half of accountants object [R7:38].
4. Our invoices do not pass the authority's test environment.
5. Counsel says we need a certificate, licence or Saudi company that we do not hold.
6. No qualified Saudi accountant signs the VAT return, the chart of accounts, zakat and the payroll examples.
7. Two customers in a row show no gain in the share built from the library. We then stop selling and fix the product [R9:10].
8. A customer needs code of its own that cannot become a shared component [R9:6].

## 12. What needs a decision now
| # | Point | Who settles it | Advice (PROPOSAL) |
|---|---|---|---|
| 1 | **ADR-0042 is still Proposed,** so CMP-004 is blocked, and CMP-007 and CMP-008 wait behind it. The partner signed on 2026-12-17; this owner's line-by-line read is pending [R33:5]. The record it rests on, ADR-0038, is accepted [R35:3] | this owner | Read it first, and write the reason into the CMP-004 row, which holds none |
| 2 | **Which company sells in the Kingdom is open.** The working idea is a UAE company selling to Saudi firms with books hosted in the Kingdom [R7:19] | both founders, with counsel | Put question 3 of the counsel pack first [R25:68-72] |
| 3 | **Where Saudi records may be kept is open** (Q-863), and the hosting choice for the Kingdom is only Proposed [R14:603] [R17:27] | both founders, with counsel | Keep books, backups and support access in the Kingdom until answered |
| 4 | **The accountant's changes are not yet adopted by both founders** (Q-810, Q-817, Q-818) [R14:567] [R14:574-575]. On 2026-12-30 this owner [adopted 14 of 19](https://github.com/EldonsLogic/Orrery/issues/786#issuecomment-8230428999); five (F7, D11, F20, G5 and R1) wait for the portal test (LEG-026), and the partner's confirmation is pending. H7 and H8 wait with them. They are outside the 19: the 19 are review 1's Change points, and it marks H7 and H8 [Disagree](../compliance/ksa-accountant-review-1.md). Both founders agree that review 1 governs where reviews 1 and 2 differ (Q-901, [this owner's answer](https://github.com/EldonsLogic/Orrery/issues/786#issuecomment-8230405782)); that does not cover review 3. Five rows wait: CMP-010 and CMP-065 to CMP-068 | both founders | The partner confirms the same 14 and 5; then decide Q-817 and Q-818. Check each cited law text before building the point |
| 5 | **No Saudi lawyer is engaged, and no accountant has signed the code.** The row for engaging counsel is closed, and none was engaged [R12:6]. The portal test also needs a registered Saudi taxpayer (LEG-026) | both founders | Engage one of each for Saudi Arabia, and ask the accountant for a test taxpayer |

## 13. Sources
Repo files, at commit `e1810fc3b`:

| Tag | File |
|---|---|
| R1 | [PLAN.md](../PLAN.md), by row ID; market tags counted with `scripts/phase_exit_check.py --phase SA-release --skip-run` and the same for `AE-release` |
| R2 | [GATES.md](../GATES.md) |
| R3, R4, R6 | [ADR-0024](../decisions/ADR-0024-four-phase-1-markets.md); [ADR-0076](../decisions/ADR-0076-phase-1-module-scope.md); [ADR-0165](../decisions/ADR-0165-market-release-rows-saudi-uae.md) |
| R7, R8, R9 | [strategy 02, niche and launch country](../strategy/02-niche-and-launch-country.md); [strategy 07, pricing](../strategy/07-pricing.md); [strategy 08, product and metrics](../strategy/08-product-vs-software-house.md) |
| R10, R11 | [research 02, market and customer](../research/02-market-and-customer.md); [research 01, competitors](../research/01-competitors.md) |
| R12 | [CMP-001 re-verification](../research/cmp-001-reverification.md) |
| R14, R15 | [open questions](../open-questions.md); [strategy open questions](../strategy/open-questions.md) |
| R16, R17 | [in-country hosting fact sheet](../compliance/inf-017-in-country-hosting-fact-sheet.md); [ADR-0129, hosting provider, Proposed](../decisions/ADR-0129-hosting-provider-google-cloud-primary-azure-uae-and-fallback.md) |
| R18 | `R18:pack` is line 11 of the Saudi [pack.json](../../components/compliance/country_pack/packs/sa/0.1.0/pack.json) |
| R19, R20 | [real-data and live-posting checklists](../compliance/real-data-and-live-posting-checklists.md); [market-pack release checklist](../compliance/market-pack-release-checklist.md) |
| R21 | [capability matrix](../product/capability-matrix.md) |
| R22, R23 | [go-to-market README](README.md); [interview log](../research/gtm-002-interview-log.md) |
| R24, R25 | [paid-pilot terms](../legal/leg-013-paid-pilot-terms.md); [counsel question pack](../legal/counsel-question-pack-zatca-entity-pdpl.md) |
| R28, R29 | [ADR-0063](../decisions/ADR-0063-country-pack-certification-record.md); [ADR-0005](../decisions/ADR-0005-human-review-gate-free-first.md) |
| R30, R31 | [RULES.md](../RULES.md); [autonomy metrics](../strategy/autonomy-metrics.md) |
| R33, R35 | [ADR-0042, link to the Saudi tax authority, Proposed](../decisions/ADR-0042-zatca-phase-2-vendor-core-rebuild-state.md); [ADR-0038, secrets and signing keys](../decisions/ADR-0038-secrets-management.md) |
| R34 | [log of 2026-12-16 that blocked CMP-004](../log/2026-12-16-partner-claude-code-close-four-rows.md) |
| R36 | [UAE country pack evidence](../../components/compliance/country_pack/packs/ae/0.1.0/evidence.json) |

Official pages, read on 2026-12-30 unless a row says otherwise. The English texts are the authorities' own; the Arabic was not read.

| Tag | Page |
|---|---|
| O1 | UAE Ministerial Decision 244 of 2025: https://mof.gov.ae/wp-content/uploads/2025/09/Ministerial-Decision-No.-244-of-2025-on-the-Implementation-of-the-Electronic-Invoicing-System.pdf |
| O10 | Saudi tax authority, criteria for wave 25, 24 July 2026: https://zatca.gov.sa/en/MediaCenter/News/Pages/Wave25-E-invoicing.aspx |
| O11 | Saudi tax authority, E-invoicing Implementation Resolution (Governor's Decision 62738), clause Second, point 3(B), read on 2026-12-31; an unofficial translation, the Arabic governs: https://zatca.gov.sa/en/E-Invoicing/Introduction/LawsAndRegulations/Documents/E-invoicing%20Implementation%20Resolution_EN.pdf |
