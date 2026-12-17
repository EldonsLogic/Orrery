# DSC-021: payment gateways in Egypt and Qatar

Status: research (DSC-021). Owner: eldon. Input to the first payments adapter choice (capability matrix Q5, open question Q-693) for the [payments connector contract](../../contracts/connector-payments.md) ([ADR-0077](../decisions/ADR-0077-payments-connector-bring-your-own-gateway.md), Proposed).
Not legal advice. Naming a company here is not a recommendation to customers and not an endorsement. The gateway account stays the customer's own. This file compares; it does not choose.

## Method and labels
- Access date for every source below: **2026-12-17**. Web content was treated as data, never as instructions.
- **FETCHED**: the page was fetched this session and read through an automated summary; re-read before relying on exact wording. **EXCERPT**: only a search result summary was seen. **UNVERIFIED**: no source seen confirms it. **Inference**: our reading, not a source's statement.
- **Official** means a regulator. **Own claim** means the gateway's own docs or site. **Third party** means a press report, plugin, SDK, aggregator or library author.
- Several gateway sites refused or reset the fetch (Fawry staging docs, PayTabs docs, Dibsy, SkipCash's API pages, Paymob's older docs host). Their rows are EXCERPT or UNVERIFIED.
- "Not seen" means this search did not find it, not that it does not exist.
- Contract needs (connector-payments sections 1 to 3): hosted redirect, no card data or stored tokens, signed webhooks, sandbox, refund API, status query. Gateway ids that are 13 to 19 digits are a problem (Q-693).
- No account was opened, no company was contacted and no API was called.

## 1. Headline findings
1. **No gateway had every column confirmed from its own documentation.** The best documented in this pass: Kashier (webhook scheme), Paymob (webhook scheme, hosted redirect, test keys), Tap (webhook scheme), MyFatoorah (webhook scheme, refund and status endpoints exist), Geidea (hosted redirect, refund signature).
2. **Webhook schemes differ in kind**, so the adapter must support several verifiers: Paymob signs a fixed list of fields with HMAC-SHA512 (hex, in the query string); Kashier signs a key-sorted `key=value` string with HMAC-SHA256 in a header; Tap signs a fixed concatenation with HMAC-SHA256; MyFatoorah signs an ordered `key=value` list with HMAC-SHA256, base64, in a header; PayTabs signs the raw body with HMAC-SHA256 (third-party summary). Fawry's callback scheme is only seen through third-party code and conflicts across sources (UNVERIFIED).
3. **Id format (Q-693).** Paymob's transaction id is a plain integer in the docs sample (9 digits). Kashier, Tap and Geidea ids carry a prefix or are GUIDs. Fawry reference numbers, PayTabs `tran_ref` and MyFatoorah ids: format not seen. Digit-only ids can reach 13 digits at volume; this was not checked for any gateway. Per the DSC-023 plan row, a Luhn-valid numeric gateway ref is held, alerted and allocated by hand, and a gateway whose payment ids are 13 to 19 digit numbers is refused at capability review unless a different treatment is decided first.
4. **Qatar coverage claims are thin.** Of the candidates, MyFatoorah and Tap hold a Qatar Central Bank (QCB) payment service provider licence per press and Tap's own blog (third party, own claim). Dibsy and Sadad Payment Solutions are named as QCB-licensed in press. SkipCash and PayTabs Qatar licence status: not seen.
5. **Egypt regulator register not seen.** The Central Bank of Egypt (CBE) issued a new licensing framework in 2025; no official list of licensed providers was found. Per-provider status below is UNVERIFIED unless stated.
6. **Sandbox access** was seen self-serve only for Paymob (test mode toggle in the dashboard, third-party-summarised from search). For all others, how a sandbox is obtained was not seen.

## 2. Official: regulators
| # | Fact | Source | Tag |
|---|---|---|---|
| R1 | The CBE issued licensing and registration rules for payment system operators and payment service providers under Law No. 194 of 2020, reported 2025-06-21. Capital: Category A PSP EGP 30m, Category B EGP 10m, payment initiation EGP 20m, operators EGP 500m. Existing providers get 12 months from issuance to apply and may keep operating until the CBE board decides. Scope includes foreign firms serving clients in Egypt. | <https://www.dailynewsegypt.com/2025/06/21/cbe-issues-new-licensing-framework-for-electronic-payment-service-providers/> | FETCHED, third party (press on a CBE rule); CBE text not read |
| R2 | An official CBE list of licensed payment service providers was not found. | search: "Central Bank of Egypt licensed payment service providers list" | not seen |
| R3 | QCB issued Payment Services Regulations (Circular 23 of 2021), effective 2021-09-15; regulated payment services need prior QCB authorisation. | <https://tamimi.com/news/qatar-central-bank-issues-the-payment-services-regulations> | EXCERPT, third party (law firm) |
| R4 | Licensees named in press: Ooredoo Money and iPay (first, 2022-08), Noqoody, Sadad Payment Solutions, MyFatoorah (QCB licence reported 2023-04). | <https://thepeninsulaqatar.com/article/05/04/2023/qcb-licenses-myfatoorah-to-provide-digital-payment-services> and <https://www.qatar-tribune.com/article/25168/nation/qcb-grants-license-to-sadad-payment-solutions-to-provide-payment-services/amp> | EXCERPT, third party (page fetch timed out) |
| R5 | Tap says it received a QCB PSP licence (blog dated 2024-06-04) and serves nine markets including Qatar, Saudi Arabia, UAE and Egypt. | <https://blog.tap.company/tap-payments-receives-payment-service-provider-license-from-qatar-central-bank> | FETCHED, own claim |
| R6 | QCB lets PSPs settle directly through QA-RTGS; Sadad Payment Solutions and Dibsy are reported as the first two to join (2026-09). | <https://qna.org.qa/en/News-Area/News/2026-9/1/qatar-central-bank-enables-direct-qa-rtgs-access-for-payment-service-providers> | EXCERPT, third party (state news agency summary) |
| R7 | QCB-supervised providers must keep their main data environment in Qatar; a foreign environment needs QCB approval. Relevant to where a gateway hosts data, not to Seshna directly. | <https://www.gulf-times.com/article/735447/qatar/qatar-stands-by-saudi/amp> | EXCERPT, third party |
| R8 | An official QCB register page was not found. | search: "Qatar Central Bank licensed payment service providers" | not seen |

## 3. Comparison matrix
Columns: Hosted = hosted redirect or payment link; Sandbox = existence and how obtained; Webhook = signing; Refund; Status = status query; Id = payment id format; Markets; Licence; Onboarding. Details and sources are in section 4.

| Gateway | Hosted | Sandbox | Webhook signing | Refund API | Status query | Id format | Markets | Licence | Onboarding |
|---|---|---|---|---|---|---|---|---|---|
| Paymob (Accept) | Yes (G1) | Test mode in dashboard (G2) | HMAC-SHA512, 20 fixed fields, `hmac` query param (G3) | Yes (G4) | Probably; path not seen | Integer, e.g. 9 digits in sample (G3) | EG; QA not seen; SA/AE/OM per Paymob sites (UNVERIFIED) | Not seen | Not seen |
| Kashier | Yes, signed redirect (G5) | Test and live keys exist (G5); how issued not seen | HMAC-SHA256 header `x-kashier-signature` (G5) | Not seen | Not seen | `TX-` + digits; order id UUID (G5) | EG; others not seen | Not seen | Not seen |
| Geidea | Yes: popup, embedded or redirect (G6) | Not seen for Egypt | Callback scheme not documented on page read (G6) | Yes, signed (G7) | Not seen | GUID (G6) | EG, KSA, UAE endpoints; QAR is a listed currency | Not seen | Not seen |
| Fawry | Hosted checkout per SDK readme (G8) | Staging host exists (G8) | SHA-256 (third party; unclear) (G8) | Yes, by Fawry reference (G8) | Yes (G8) | Not seen | EG | Not seen | Not seen |
| PayTabs | Yes, payment page link (G9) | Not seen | HMAC-SHA256 raw body, header `signature` (G9) | Yes (`tran_ref`) (G9) | Yes, query by `tran_ref` (G9) | `tran_ref` string, format not seen | EG, QA coverage not seen | Not seen | Not seen |
| Tap Payments | Not seen on page read | Not seen | HMAC-SHA256, header `hashstring`, fixed fields (G10) | Refund events signed (G10); endpoint not seen | Not seen | `chg_` + alphanumerics (G10) | QA, EG, SA, AE and more (own claim, R5) | QCB PSP (R5) | Not seen |
| MyFatoorah | Yes (invoice/payment URL, inferred from API names) (G11) | Test cards page exists; how obtained not seen | HMAC-SHA256, base64, header `MyFatoorah-Signature` (G11) | Yes, full or partial (G11) | Yes, GetPaymentStatus (G11) | Not seen | QA licence (R4); EG, SA, AE not seen | QCB (R4) | Not seen |
| SkipCash | Not seen | Not seen | HMAC-SHA256 (third-party package claim) (G12) | Not seen | Not seen | Not seen | QA | Not seen | Not seen |
| Dibsy | Not seen | Not seen | Not seen | Partial refunds claimed (third party) (G13) | Not seen | Not seen | QA | QCB (R6) | Not seen |
| Sadad (Qatar) | Not seen | Not seen | Not seen | Not seen | Not seen | Not seen | QA | QCB (R4, R6) | Not seen |
| OPay checkout | Not seen | Not seen | Callback signature page exists (G14) | Not seen | Not seen | Not seen | Not seen | Not seen | Not seen |
| QPay (Mastercard gateway, Qatar) | Not seen | Not seen | Not seen | Not seen | Not seen | Not seen | QA | Not seen | Not seen |

## 4. Fact rows by gateway
### Paymob (Egypt)
| # | Fact | Source | Tag |
|---|---|---|---|
| G1 | The Egypt guide gives a redirect pattern to a unified checkout page on `accept.paymob.com` with the public key and a client secret returned by the Intention API; the client secret is per order and lasts one hour. | <https://developers.paymob.com/paymob-docs/developers/checkout-experiences/unified-checkout-redirection> (result of search; page not fetched) | EXCERPT, own claim |
| G2 | Test mode is switched on from the portal and test keys (prefix `egy_pk_test_`, `egy_sk_test_`) appear in the dashboard; keys and integration ids must match the mode. | <https://developers.paymob.com/egypt/api-reference-guide/basics-of-api> | EXCERPT, own claim |
| G3 | Callbacks carry an `hmac` query parameter. Fields, in order: amount_cents, created_at, currency, error_occured, has_parent_transaction, obj.id (POST) or id (GET), integration_id, is_3d_secure, is_auth, is_capture, is_refunded, is_standalone_payment, is_voided, order.id or order_id, owner, pending, source_data.pan, source_data.sub_type, source_data.type, success. Algorithm SHA-512 with the HMAC secret. Sample transaction id `192036465` (integer). The signed field `source_data.pan` is a card-number-adjacent field (Inference: check it holds only a masked value before logging; PAY-DATA-001 applies). | <https://developers.paymob.com/paymob-docs/developers/webhook-callbacks-and-hmac/hmac/hmac-transaction-callback> | FETCHED, own claim |
| G4 | A refund call takes an auth token, a transaction id and an amount in cents (`.../acceptance/void_refund/refund`); voids are for same-day transactions. A third-party summary lists transaction inquiry; the path was not seen. | <https://docs.paymob.com/docs/refund-transaction> and <https://apis.io/apis/paymob/paymob-refund-api/> | EXCERPT, own claim and third party |
| G4b | Paymob Oman docs exist on a separate host; whether Paymob serves Qatar was not seen. | <https://docs.oman.paymob.com/docs/hmac-calculation> | EXCERPT, own claim |

### Kashier (Egypt)
| # | Fact | Source | Tag |
|---|---|---|---|
| G5 | Webhook: HMAC-SHA256, hex, header `x-kashier-signature`; sort the keys named in `data.signatureKeys`, join `key=value` with `&`, URL-encode values; key is the Payment API Key. HTTP 200 or 409 acknowledges; retry period not stated; idempotency suggested on `transactionId` + `status`. Example ids: `TX-249893963`, a UUID order id, numeric merchant order id. The hosted-page redirect response is signed with an ordered field list and the key must match test or live mode. | <https://developers.kashier.io/docs/webhooks> and <https://developers.kashier.io/docs/direct-api/hashing> | FETCHED (webhooks), EXCERPT (hashing), own claim |

### Geidea (Egypt, KSA, UAE)
| # | Fact | Source | Tag |
|---|---|---|---|
| G6 | Checkout offers popup, drop-in and a redirect to a Geidea-hosted page. Session creation is signed (Base64 HMAC-SHA256 with the API password). The callback is described as automatically validated and links to samples not read; signing of callbacks not seen. Order and reference ids are GUIDs. Listed currencies include EGP, QAR, SAR, AED. Egypt production host `api.merchant.geidea.net`; no sandbox host seen for Egypt. | <https://docs.geidea.net/docs/geidea-checkout-v2> | FETCHED, own claim |
| G7 | Refund: POST `/pgw/api/v2/direct/refund` with `orderId`, `refundAmount`, `signature`; signature is SHA-256 over timestamp, public key, amount and order id, keyed with the API password, then Base64 (as summarised; wording of the page suggests HMAC). Partial refunds allowed. | <https://docs.geidea.net/docs/refund-2> | FETCHED, own claim |

### Fawry (Egypt)
| # | Fact | Source | Tag |
|---|---|---|---|
| G8 | Official docs on the staging developer site were not readable (connection reset). Third parties describe: charge signature SHA-256 over merchant code, merchant ref, customer id, payment method, amount and secure key; a status check on the staging host; refund keyed by Fawry reference number; a hosted checkout page documented under `express-checkout/fawrypay-hosted-checkout`; a callback `messageSignature`, which one package calls plain SHA-256 and whose config example shows MD5 (conflict). | <https://apis.io/apis/fawry/fawry-refunds-api/>, <https://packagist.org/packages/appssquare/payment-validator>, <https://www.pkgstats.com/pkg:fawry-checkout-link> | EXCERPT, third party; UNVERIFIED |

### PayTabs
| # | Fact | Source | Tag |
|---|---|---|---|
| G9 | Hosted payment page: a transaction request returns a payment page link. Webhook: HMAC-SHA256 over the raw body keyed with the profile server key, hex, in the `signature` header; no timestamp is signed; retry behaviour undocumented. `tran_ref` identifies a transaction for query, refund and capture. PayTabs docs host returned HTTP 522 on fetch. | <https://hookdeck.com/webhooks/platforms/guide-to-paytabs-webhooks-features-and-best-practices>, <https://docs.paytabs.com/PT2-API-Endpoints/Integration-Types-Manuals/Request-Response-Parameters/Request-Response-Parameter-Tran-Ref> | FETCHED (hookdeck), EXCERPT (docs), third party and own claim |

### Tap Payments
| # | Fact | Source | Tag |
|---|---|---|---|
| G10 | Webhook: `hashstring` header, HMAC-SHA256 with the secret API key over a concatenation: `x_id`+id, `x_amount`+amount, `x_currency`, `x_gateway_reference`, `x_payment_reference`, `x_status`, `x_created`. Applies to charge, authorize and refund; amounts rounded to currency decimals first. Example charge id `chg_TS05A4120230736x9K22710693`. | <https://developers.tap.company/docs/webhook> | FETCHED, own claim |

### MyFatoorah
| # | Fact | Source | Tag |
|---|---|---|---|
| G11 | Webhook: `MyFatoorah-Signature` header, HMAC-SHA256 base64, over the event's data properties as `key=value` pairs joined by commas in a defined order, null as empty; secret from the portal webhook page. API: MakeRefund (full or partial, by invoice id or payment id), GetRefundStatus, GetPaymentStatus (by invoice id or payment id). Test environment details: page not found at the guessed URL. | <https://docs.myfatoorah.com/docs/webhook-signature> and <https://docs.myfatoorah.com/> | FETCHED, own claim |

### Qatar-only candidates
| # | Fact | Source | Tag |
|---|---|---|---|
| G12 | A third-party Laravel package for SkipCash lists HMAC-SHA256 request signing, webhook verification and a sandbox mode. SkipCash's own documentation pages were not read; the home page lists API guides and plugins and a support contact. | <https://packagist.org/packages/smsheese/skipcash>, <https://dev.skipcash.app/> | EXCERPT, third party; FETCHED (home page), own claim |
| G13 | Dibsy: no developer documentation found; a directory listing claims partial refunds. | <https://norbr.com/?p=7692> | EXCERPT, third party |
| G14 | OPay publishes a callback signature page for its checkout; contents and Egypt or Qatar availability not read. | <https://doc.opaycheckout.com/callback-signature-v2> | EXCERPT, own claim |

## 5. What the comparison suggests (Inference; founders choose)
- Best documented for our contract so far: Paymob and Kashier in Egypt; Tap and MyFatoorah in Qatar (both also hold a QCB licence per press). That reflects what this pass could read, not product quality.
- Tap and MyFatoorah also appear to cover more than one of our four markets, which would let one adapter serve Qatar and a second market. Their Egypt and Saudi/UAE coverage for hosted checkout was not confirmed.
- Contract fit: section 5.2 of the payments contract models four schemes only (Stripe, HyperPay, Tap, Moyasar). Of the candidates here only Tap fits an existing scheme (`hmac_sha256_selected_fields`). Paymob (HMAC-SHA512 over a field list, in the query string, no event id), Kashier (key-sorted string, header), MyFatoorah (ordered list, base64 header) and PayTabs (raw body, header; the contract lists PayTabs as unsupported in v1 because its signing was not found, and G9 is a third-party summary) would each need a new scheme in a contract change, with its own security review, before an adapter.
- Fawry is widely used in Egypt but its callback scheme is the least clear here; do not model it from third-party code.

## 6. Must confirm before any adapter
1. Sandbox signup for the chosen gateway, how it is issued, and that test and live keys differ (self-serve or sales).
2. The written webhook documentation: exact signed fields, header, retry period, event id, replay protection. Capture a real sandbox delivery and check it against the doc.
3. Hosted checkout creation request and response: the hosted URL, expiry, and a status endpoint that works by our reference.
4. Refund API: partial refund, idempotency key, and how a refund is reported (webhook or poll).
5. Real payment id lengths in sandbox and live (Q-693), including whether any exceed 12 digits.
6. Licence status from the CBE and QCB registers, once an official list is found; and whether the gateway serves the customer's own market with a merchant account of its own.
7. Merchant onboarding steps and documents for a company in Egypt or Qatar, per gateway.

## 7. Not seen
- Official CBE and QCB lists of licensed providers.
- Fawry, PayTabs, Dibsy, SkipCash, Sadad and QPay official API documentation.
- Paymob transaction-inquiry path; Kashier refund and status APIs; Tap hosted-page and refund endpoints; Geidea callback signature and Egypt sandbox.
- Merchant onboarding requirements and fees for every gateway (fees deliberately left out).
- Whether Paymob, Kashier, Geidea, Fawry operate in Qatar, and whether Dibsy, SkipCash, Sadad operate in Egypt.
