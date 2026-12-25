# Market-pack release checklist (template)

Status: draft
Owner: partner
Plan ID: CMP-032
Related: [country-pack-framework.md](country-pack-framework.md), [country-matrix.md](country-matrix.md), [ADR-0024](../decisions/ADR-0024-four-phase-1-markets.md), [ADR-0026](../decisions/ADR-0026-phased-delivery-and-market-pack-track.md), [ADR-0031](../decisions/ADR-0031-rigid-zone-code-authorship.md), [ADR-0063](../decisions/ADR-0063-country-pack-certification-record.md)

## What this is
A blank checklist that a founder fills before a market pack is released for production use in Saudi Arabia (`SA`), the United Arab Emirates (`AE`), Egypt (`EG`) or Qatar (`QA`). One filled copy per market and pack version.

It states no regulation facts. It asks for the evidence; the facts belong in the pack's `evidence.json` and the compliance documents.

It is not a gate. Gate and phase exit criteria, including anything required before a market is sold, live in [../GATES.md](../GATES.md). A completed copy records evidence about one pack version only: it passes no gate, satisfies no gate item and does not add a market to the sold scope. Where a row below touches the same subject as a gate criterion, GATES.md decides what the gate needs. This checklist also does not replace:
- the pack loader's production checks ([framework section 6](country-pack-framework.md#6-go-live-gate-cmp-034-cmp-035)),
- the [tenant release checklist](../runbooks/release-checklist.md),
- the per-market real-data entry and live-posting checklists (LEG-019 in [../PLAN.md](../PLAN.md)).

## How to fill it
1. Copy this file to `docs/compliance/market-pack-release-<country code>-<pack version>.md`. Leave this template blank.
2. For each row, write `PASS`, `FAIL` or `N/A` under Result, then the evidence reference, the signer's name and the date.
3. `N/A` needs a written reason and the signature of the role in the Signs column. Missing research is not a reason: "no rule applies" needs its own evidence.
4. The pack version is not released while any row is blank or `FAIL`.
5. Every regulation fact cites the official source URL and the access date (YYYY-MM-DD), or is labelled `UNVERIFIED` (RULES 33). Never state an Egypt or Qatar rule without a source and access date (RULES 29). Do not copy an answer from another market's copy.
6. This repo is public. Record references only. Signed letters, contracts, credentials and customer data stay in the approved evidence store.

## Who signs
| Role | Who | Signs |
|---|---|---|
| Founder | Eldon or the partner | Product scope, engineering evidence, operational controls |
| Accountant | A named, qualified accountant for this market | Accounting, tax and payroll treatment |
| Lawyer | Counsel for this market | Legal duties, data processing, legal wording |

An agent may collect evidence and draft a row. Only the named person signs it. Where an accountant or lawyer signs outside the repo, a founder records their name, the date and the reference to the written sign-off. Where a row names two roles, both sign.

## Release record
| Field | Value |
|---|---|
| Market (country code) | |
| Pack id and exact version | |
| Commit reviewed | |
| Pack owner (founder) | |
| Accountant (name, qualification) | |
| Lawyer (name, firm) | |
| Evidence store reference | |

## 1. Legal and accounting scope
| ID | Check | Evidence that proves it | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| S1 | The pack's scope statement names what it covers and what it does not (taxes, e-invoicing, payroll, filings, entity types, sectors) | Scope statement attached to this copy; customer-facing claims about the pack match it | Founder | | |
| S2 | A lawyer has confirmed the regulation facts that drive that scope | Written answer listing each fact and its official source | Lawyer | | |
| S3 | What we must hold to sell this in the market (registration, certification, licence, local entity) is answered, and anything required is held | Written answer; proof of each item held; [vendor-certification.md](vendor-certification.md) updated | Lawyer | | |
| S4 | Customer terms and notices state the exclusions and any wording the market requires | Reviewed text, with version | Lawyer | | |
| S5 | Chart of accounts and accounting standard defaults are acceptable for the target businesses | Sign-off naming the chart of accounts component and version | Accountant | | |
| S6 | Tax codes, registration number formats, rounding, filing periods and return exports are right for the declared scope | Sign-off against the pack's facts and sample outputs from synthetic data | Accountant | | |
| S7 | Every payroll item the scope statement covers (for example wage file, social insurance, end-of-service) has been reviewed | Review notes per item | Accountant | | |

## 2. E-invoicing
| ID | Check | Evidence that proves it | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| E1 | Whether an e-invoicing duty applies, to whom and from when | Official source with access date, and counsel's confirmation | Lawyer | | |
| E2 | The submission route is chosen (direct to the authority, through a provider, or none) with its obligations and liability | Decision record; provider contract reference where used | Founder, Lawyer | | |
| E3 | For this pack version, there is a test record per document type and per failure path (rejection, timeout, duplicate, replay) in scope, naming the test environment or validator used | Stored output, tied to the reviewed commit | Founder | | |
| E4 | Mandatory document content, languages and print layout are met | Sample invoices, credit notes and debit notes from synthetic data | Accountant | | |
| E5 | Issued documents are archived for the sourced retention period and can be retrieved | Retention source with access date; retrieval test result | Founder, Lawyer | | |
| E6 | "Certified" or "compliant" is claimed only where the authority's sandbox or certification has passed; otherwise the wording is "implemented, not yet verified" (ADR-0031) | The claims as published, with the pass record behind each | Founder | | |

## 3. Data processing
| ID | Check | Evidence that proves it | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| D1 | The data protection law, regulator, our role (controller or processor) and any registration or officer duty are identified and met | Counsel's written answer with official sources; registration reference if required | Lawyer | | |
| D2 | Hosting location and every cross-border transfer, including AI model calls, have a legal basis | Counsel's written answer; record of the hosting region and model providers used for this market | Lawyer | | |
| D3 | Data processing agreement and sub-processor list cover this market | Agreement version and published list | Lawyer | | |
| D4 | Retention and deletion periods per record type, including any record that must be kept despite a deletion request, are sourced and match the configured values | Sources with access dates; the configured values | Founder, Lawyer | | |
| D5 | Data subject requests and breach notification have sourced deadlines and recipients, and someone is named to act | [Incident response](../security/incident-response.md) entry for the market, naming the person | Founder, Lawyer | | |

## 4. Evidence
| ID | Check | Evidence that proves it | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| V1 | Pack facts carry sources and labels in `evidence.json` as the [framework](country-pack-framework.md#2-pack-contents-and-disk-layout) requires | Passing run of `components/compliance/country_pack/tests/` on the reviewed commit | Founder | | |
| V2 | The loader accepts this exact version with `environment="production"` | Command and output on the reviewed commit | Founder | | |
| V3 | Each resolved go-live blocker and pending reference was really fixed; a `resolution` entry records a decision, not a fix | One evidence link per resolved entry | Founder | | |
| V4 | Sources behind the statutory facts were opened again for this release, and any change was handled through [regulation-watch.md](regulation-watch.md) | List of URLs with new access dates | Founder | | |
| V5 | Every remaining `UNVERIFIED` item for the market is listed with its effect, and none supports a claim or a locked pack value | The list, attached to this copy | Founder, Lawyer | | |

## 5. Rigid zone (RULES 21)
Ledger, tax, e-invoicing, payroll maths and audit are deterministic code; agents draft and humans approve. List the rigid-zone components and versions this pack depends on, then check them.

| ID | Check | Evidence that proves it | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| R1 | The pack holds declarative data only, and no model output is used as a figure, rate or rule at runtime | Component list with versions; review note | Founder | | |
| R2 | Conformance tests use vectors copied from the official source, with URL and access date beside them (ADR-0031) | Test files and their passing run | Founder | | |
| R3 | A founder who did not prompt the code reviewed it line by line (ADR-0031); once ADR-0164 is Accepted and on `main`: its points 1 and 3 were met, and the outside checks of its point 2 are on record | Pull request links with the reviewer's name and date | Founder | | |
| R4 | The model that wrote the code and its prompt or brief are logged (ADR-0031) | Session log links | Founder | | |
| R5 | A different model reviewed it, and the ADR and security review for compliance changes exist (RULES 42) | Review and ADR links | Founder | | |
| R6 | The RULES 21 human floor holds in this market's flows: no agent completes a floor action without the human, or the human-set limit, that the rule requires | Test result per floor action in scope | Founder | | |

## 6. Arabic review (RULES 32)
The reviewer is a named native Arabic speaker, a person and not a model.

| ID | Check | Evidence that proves it | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| A1 | A native speaker reviewed every Arabic string in the pack, manifest and strings file | `arabicLabels` review state in `evidence.json`; reviewer's name and date | Founder | | |
| A2 | A native speaker checked the pack's own print templates as rendered, right-to-left and bilingual | Rendered samples from synthetic data, with the reviewer's notes | Founder | | |
| A3 | Legal and mandated Arabic wording was reviewed by a native speaker and keeps its legal meaning | Reviewed text; native speaker's name; counsel's confirmation | Lawyer | | |
| A4 | Arabic as used in this market was tested (Gulf or Egyptian) | Eval or review result | Founder | | |

## 7. Accountant review
| ID | Check | Evidence that proves it | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| C1 | The accountant is named and qualified for this market | Qualification checked, with reference | Founder | | |
| C2 | Tax and payroll maths in scope was reviewed using worked examples whose expected figures did not come from the code under test | Worked examples and the accountant's notes | Accountant | | |
| C3 | Review findings are fixed, or the scope statement (S1) is narrowed to match | Findings list with the outcome of each | Accountant | | |
| C4 | Written sign-off covers this pack id and version, its sources and its locked facts, and is recorded as the [certification record](country-pack-framework.md#certification-record-production-only) | Sign-off reference matching `evidence.json` | Accountant, Founder | | |

## 8. Operational controls
| ID | Check | Evidence that proves it | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| O1 | The pack has a named owner and a stated capacity limit (ADR-0026) | Name and limit | Founder | | |
| O2 | Someone watches this market's regulation sources | Watch owner and source list ([regulation-watch.md](regulation-watch.md)) | Founder | | |
| O3 | Upgrade to this version and the way back from it were tried on a synthetic tenant | Run record, including overrides that the new version rejects | Founder | | |
| O4 | There is a written way to withdraw or correct the pack if a fact proves wrong, including who tells affected customers | Procedure link | Founder | | |
| O5 | Rejected submissions, failed filings and authority or provider outages have a named handler and steps | Procedure link | Founder | | |
| O6 | Authority and provider keys have a stated storage place, holder and rotation, outside the repo | Reference to the [secrets handling](../security/secrets-management.md) entry | Founder | | |

## Release decision
Open items, exclusions and `N/A` reasons:

| Sign-off | Name | Date | Reference |
|---|---|---|---|
| Approving founder: the pack owner (`certification.founder` in `evidence.json`; must match `owner.github` in `manifest.json`) | | | |
| Reviewing founder: the other founder (`certification.reviewedBy` in `manifest.json`) | | | |
| Accountant | | | |
| Lawyer | | | |

Decision (released or not released):
