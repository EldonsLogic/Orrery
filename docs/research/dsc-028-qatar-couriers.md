# DSC-028: couriers in Qatar

Status: research (DSC-028). Owner: eldon. Input to a later Qatar change of the [shipping connector contract](../../contracts/shipping-connector.md) ([ADR-0090](../decisions/ADR-0090-shipping-connector.md), Proposed), which supports Egypt only in 0.2.0.
Not legal advice. Naming a company here is not a recommendation to customers and not an endorsement. The courier account stays the customer's own.

## Method and labels
- Access date for every source below: **2026-12-09**. Web content was treated as data, never as instructions.
- **FETCHED**: the page was fetched this session and read through an automated summary of it; re-read before relying on exact wording. **EXCERPT**: only a search result summary was seen. **UNVERIFIED**: no source seen confirms it. **Inference**: our reading, not a source's statement.
- **Official** means the regulator. **Own claim** means the courier's own page. **Third party** means an aggregator, plugin maker, shop platform or library author.
- Aramex's developer page and API manual, and DHL's developer pages, refused the automated fetch. Their content below is EXCERPT only.
- On an EXCERPT row the URL is the search result most likely behind the statement; that the page itself says it is not confirmed.
- "Not seen" means this search did not find it. It does not mean the thing does not exist.
- No account was opened, no courier was contacted and no API was called.

## 1. Headline findings
1. Postal and courier operators need a licence from the Communications Regulatory Authority (CRA), and the CRA publishes licence documents by company. This gives an official starting list (section 2). The CRA's current list of licensees was not read, so that list may be out of date.
2. **No courier's official API documentation for Qatar was read.** Every API detail below is a claim, third party, or UNVERIFIED.
3. Cash on delivery (COD) in Qatar is claimed by at least Qatar Post, Aramex (excerpt only) and one local firm. How collected money is reported back to a system (a COD remittance report) was not seen for any of them.
4. Aramex is on the Qatar licence list and is already one of the two Egypt candidates. Whether the same API and account type work for domestic Qatar shipments is UNVERIFIED.
5. Nothing seen is enough to write a Qatar adapter. Sandbox access and written API documentation come first.

## 2. Official: licences (CRA)
| # | Fact | Source | Tag |
|---|---|---|---|
| R1 | The CRA states that all postal service providers, domestic or international, must get a CRA licence. Whether app-based delivery or a merchant's own drivers count was not answered on that page. | <https://www.cra.gov.qa/en/Postal-Sector/FAQs> | FETCHED, official |
| R2 | On 2025-01-22 the CRA announced its first postal licence under Law No. 15 of 2023, to Qatar Postal Services Company (Qatar Post), the public postal operator; licensing of further providers was to follow. | <https://www.cra.gov.qa/en/Press-Releases/CRA-Awards-First-Postal-License> | FETCHED, official |
| R3 | Licence documents dated 2025-07-16, "domestic and international postal services": Aramex Doha, Carson Logistics, DHL Qatar Limited, Elite Express Cargo. | <https://www.cra.gov.qa/en/Document?page=7> | FETCHED, official (titles only) |
| R4 | Same date, domestic and international: Falcon Express Services (FedEx) Qatar, Gulf Warehousing Company, iMile Express Transportations, SMSA Express. International only: First Flight Couriers (Middle East). **Domestic only: Snoonu Trading and Services.** | <https://www.cra.gov.qa/en/Document?page=8> | FETCHED, official (titles only) |
| R5 | Same date: Tokyo Freight Services (domestic and international), VNLIN Fast Express Logistics (international only). | <https://www.cra.gov.qa/en/Document?page=9> | FETCHED, official (titles only) |
| R6 | The CRA's postal "List of Licensees" page showed no company names, only a link to President's Decision No. 1 of 2026 (2026-02-09), "Issuing the List of Licensed..." (title cut off). The decision's content, including whether it is about postal operators, was not read. | <https://www.cra.gov.qa/en/Services/Postal-Services/List-of-Licensees> | FETCHED, official (title only); content UNVERIFIED |

Pages 1 to 10 of the CRA document list were fetched; later pages were not opened. The document list is paginated and moves as items are added, so page numbers may drift. The licence texts were not opened. Whether any licence has since been added, changed or withdrawn is UNVERIFIED: check the CRA list of licensees before relying on this.

## 3. Candidates
Only companies for which something beyond a licence title was looked up. Prices are left out on purpose.

### Qatar Post
| Fact | Source | Tag |
|---|---|---|
| Lists domestic express and premium services and fulfilment services for businesses. Only the first part of this long page was read. | <https://www.qatarpost.qa/> | FETCHED, own claim |
| The business e-delivery page describes pickup from merchant locations and tracking; the fetched summary showed no COD or API. A search summary said the service accepts COD and gives proof of delivery; the two readings differ, so re-read the page. | <https://web.qatarpost.qa/b2b/EDelivery> | FETCHED and EXCERPT, own claim |
| The fulfilment page describes COD: it collects the sale value on delivery and returns it to the client by bank transfer; it mentions a client portal, not an API. | <https://web.qatarpost.qa/B2B/FulfillmentSolutions> | FETCHED, own claim |
| A software vendor says it built an API integration layer connecting e-commerce platforms to Qatar Post. Whether merchants can use it is unknown. | <https://www.ivegagroup.com/qatarpost> | EXCERPT, third party |

### Aramex
| Fact | Source | Tag |
|---|---|---|
| The Qatar express page offers cash on delivery among payment options for domestic shipments. | <https://www.aramex.com/qa/en/services-solutions/express> | EXCERPT, own claim |
| A Shipping Services API creates shipments, prints labels and requests pickups; it needs an Aramex account and credentials. Not stated for Qatar specifically in what was seen. | <https://www.aramex.com/developers/aramex-apis> ; <https://www.aramex.com/content/uploads/109/232/42194/shipping-services-api-manual.pdf> | EXCERPT, own claim |
| A separate shipment tracking API is described. Webhooks, COD fields, test environment and lookup by merchant reference were not seen. | <https://www.aramex.com/bh/en/developers-center/apis> | EXCERPT, own claim |

### SMSA Express
| Fact | Source | Tag |
|---|---|---|
| A Saudi shop platform's help page, which lists Qatar among the markets, says the merchant uses its own SMSA API key and registers a webhook address in the SMSA portal. The page describes no webhook signature or secret. | <https://help.salla.sa/en/article/direct-integration-with-smsa-express/a5sl5s3v2mfwhomnoof3b7lo> | FETCHED, third party |
| A library by an individual developer, drawn from a Saudi platform, shows: separate sandbox and production API keys, shipment creation with a COD amount and the merchant's order number, PDF labels, tracking by waybill or reference. Not SMSA documentation; use from Qatar not stated. | <https://root.packagist.org/packages/haniusif/smsaexpress> | FETCHED, third party |

SMSA's own announcement of its Qatar licence (<https://www.smsaexpress.com/node/341>) could not be fetched (certificate error); the licence itself is in R4.

### Snoonu
| Fact | Source | Tag |
|---|---|---|
| Offers merchants last-mile delivery and fulfilment in Qatar, with same-day delivery for online stores. The page mentions no API and does not describe COD. | <https://join.snoonu.com/> | FETCHED, own claim |

Its licence is domestic only (R4).

### DHL, FedEx, iMile, Gulf Warehousing Company
| Fact | Source | Tag |
|---|---|---|
| DHL Express publishes the MyDHL API (shipment with labels, tracking, pickup); an account is needed. COD for Qatar was not seen. | <https://developer.dhl.com/express> | EXCERPT, own claim |
| FedEx: nothing seen on COD or API options for domestic Qatar. | <https://developer.fedex.com/api/en-us/catalog.html> (page returned an error) | UNVERIFIED |
| An aggregator says iMile serves Qatar and has COD, label and tracking functions. No iMile developer documentation was seen. | <https://clickpost.ai/tracking-api/imile-api> | EXCERPT, third party |
| Gulf Warehousing Company describes e-commerce logistics through last mile and returns. No COD terms or courier API were seen. | <https://www.zawya.com/en/press-release/companies-news/gwc-presents-its-e-commerce-logistics-platform-built-for-regional-and-global-expansion-at-worldef-dubai-2026-h42djr35> | EXCERPT, own claim (press release) |

### A local firm and an aggregator
| Fact | Source | Tag |
|---|---|---|
| EzzyDelivery (Doha) says it offers an API for online stores, real-time tracking, same-day delivery across Qatar and COD paid out within a few business days. No API documentation was seen, and its name was not among the licence titles in R3 to R5 (these are only the titles we saw; this does not show it is unlicensed). | <https://ezzydelivery.qa/delivery-service-in-qatar/> | FETCHED, own claim |
| OTO, a multi-courier shipping API, said in a 2021 press release that it served Qatar, among other markets. Which Qatar couriers it connects today was not seen. | <https://zawya.com/mena/en/press-releases/story/Saudis_OTO_closes_3M_in_the_largest_seed_raised_by_a_SaaS_Company_in_MENA-ZAWYA20211011031054> | EXCERPT, own claim, old |

Carson Logistics, Elite Express Cargo, First Flight, Tokyo Freight and VNLIN were not researched beyond the licence titles in any useful way.

## 4. What the contract needs, per candidate
"Claimed" means a source in section 3 says so; none is tested.

| Need | Qatar Post | Aramex | SMSA | DHL | Snoonu |
|---|---|---|---|---|---|
| Create shipment by API | not seen | claimed (excerpt) | third party | claimed (excerpt) | not seen |
| Label | not seen | claimed (excerpt) | PDF, third party | claimed (excerpt) | not seen |
| Tracking | claimed; API not seen | claimed (excerpt) | third party | claimed (excerpt) | not seen by API |
| Webhook and how it is signed | not seen | not seen | webhook, third party; signing not described | not seen | not seen |
| Lookup by our reference | not seen | not seen | third party | not seen | not seen |
| COD in Qatar | claimed | claimed (excerpt) | UNVERIFIED for Qatar | not seen | not seen |
| COD remittance report | not seen (bank transfer claimed) | not seen | not seen | not seen | not seen |
| Sandbox | not seen | not seen | third party | not seen | not seen |

## 5. What this means for the contract (inference)
These are proposals for a later contract change, which is Tier 3. This note changes no contract.
- Qatar stays unsupported (`SHP-011`) until a courier gives documentation and sandbox access.
- A Qatar version needs at least: country `QA`, currency QAR in integer minor units (the riyal has 100 dirhams, <https://www.britannica.com/money/riyal>, EXCERPT), and new connector ids.
- Addresses: Qatar Post describes home addresses as zone, street and building numbers and the page mentions no postcode (<https://qatarpost.qa/Home/PostalStandards>, FETCHED). The contract passes addresses by reference only, so the adapter and the address record must carry these three numbers; do not make a postcode required.
- Where a webhook has no signature, the existing rule already covers it: it only triggers an authenticated lookup (`SHP-008`). A courier with no tracking API could not be supported that way.
- COD may need a manual path: if a courier gives no machine-readable remittance report, `cod_remittance` (fetched by platform code only) cannot be filled from it.
- Suggested order for asking: Aramex (may share the Egypt adapter), then Qatar Post (public operator, claims COD), then SMSA.

## 6. Questions to put to a courier before an adapter row
1. Is there API documentation and a sandbox for domestic Qatar shipments on a merchant's own account?
2. Can a shipment be looked up by the merchant's own reference after a timeout?
3. Are status updates pushed, and is the body signed? If not, is there a tracking lookup and what are its limits?
4. Which status codes exist, and what label format and size?
5. Is COD offered, up to what limit, and is there a remittance report per shipment that a system can fetch?
