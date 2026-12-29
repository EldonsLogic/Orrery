# ADR-0181: Customer document route contract 0.2.0, line by line: what rests on a record and what is new

Status: Proposed
Owner: partner
Approved by: nobody yet. The contract file is Eldon's folder; both sides agreed that the partner's side writes it, with Eldon's approval at the end (ADR-0145 founder question 3, on recommendation and not as read). This record asks for that approval for version 0.2.0. Tier 3 (contract, security): a review by a model other than the author's, the RULES 42 security review, and Eldon's side's approval of each NEW line below.

Plan ID: ERP-025 (slice 7b part 1, PR #1157).

## Context
[`contracts/document-routes.md`](../../contracts/document-routes.md) goes from 0.1.0 to 0.2.0 in PR #1157. Its decision is [ADR-0145](ADR-0145-customer-document-pdf-route-as-the-signed-in-user.md) (Accepted). `contracts/README.md` rule 2 asks for a decision record that links the diff of any contract change except a wording fix; ADR-0145 covers only that our side writes the file and Eldon approves it at the end. The first review of #1157 found no such record (finding M2). This record lists every changed line of 0.2.0 (line numbers are those of 0.2.0) and says what each rests on: an accepted record, the 0.1.0 text already on main, or an answer recorded for a founder, on recommendation where the row says so (BACKED), a task a record gave to slice 7b (DELEGATED), or nothing yet (NEW). It adds no rule beyond the diff. While the major version is 0, a minor version may break (README rule 1); nothing in 0.2.0 is used outside the engine yet (the route is off, the gateway handler 7e is not built).

## Decision
The contract is 0.2.0, Status draft, as written. Each line:

| Line | Change | Rests on |
|---|---|---|
| 3 | Version 0.1.0 to 0.2.0 | this record |
| 7 | Versioning rule: every change of a (P) value, 7c narrowing `ID` or adding a statement code, and the grant adding role-store ids, comes as a new version with a decision record; only a wording fix goes without | NEW (N-V) |
| 14 | `companyId` filters the readable accounts to that company when 7c chooses the receivable account | NEW (N4) |
| 16 | The source of the tenant's time zone for "today" is open (section 5 item 7) | NEW (N-TZ, with line 106) |
| 58 | 7e's core changes name the route's `read` effect on a POST and `503 audit_unavailable` on a failed audit write | BACKED: ADR-0145 2.1 (Accepted, the route is effect `read`) and 0.1.0 line 10 (read effect) and line 52 (`503 audit_unavailable` when the outcome record cannot be committed). Only listed among 7e's changes |
| 68 | All 14 items carry their length, the version item included | BACKED, on recommendation only: Eldon's side, "approved on recommendation, on Eldon's general word of 2026-12-28" (PR #950 comment 8163283819, row "#1147, open item 2"); that comment says Eldon did not answer the single questions himself. The partner's "A for all" (comment 8159527594) does not answer this: it lists the length prefix under what is still needed from Eldon. Not a line-by-line read |
| 73 | Key id format `^[a-z0-9_-]{1,32}$`, no longer (P) | DELEGATED: 0.1.0 "7b fixes it with the key loading" |
| 75 | Site name: 7b compares it with the site the engine resolved; a site name over 128 characters refuses every proof | DELEGATED: 0.1.0 "7b confirms" |
| 86 | The engine's tenant id is `tenant_id` in the site configuration (`_site_tenant`) | DELEGATED: 0.1.0 open item 5 (7b names where the engine reads its tenant id); ADR-0145 1.5 asks for the tenant check |
| 86 | Which refusals raise no alert: a wrong or missing internal token, a fault before the hook has decided the token, and every refusal before the hook runs (request screen, unknown Host, maintenance 503, site rate limit 429, route guard, override screen); the method reached without an accepted proof raises one | NEW (N-A) |
| 93 | A 200 head that breaks a rule is final, `500 other`, whatever follows, a stall included | NEW (N2) |
| 100 | Previous key id counts for one hour after a rotation | BACKED: Q-1027, the partner's "A for all" (PR #950 comment 8159527594, point 5) and Eldon's side on recommendation, on Eldon's general word of 2026-12-28 (comment 8163283819, row Q-1027); the open-questions row still reads PART PENDING (Eldon) |
| 100 | Kept from 0.1.0, restated for the hour: the window must cover the gateway rollout of the new key id plus one proof's life and the clock allowance, so a longer rollout refuses proofs until it ends (fails closed); the hour adds to the 90 days a copied key works when no leak is suspected | BACKED: 0.1.0 line 100 |
| 100 | Keys in the site configuration | DELEGATED, with a limit: ADR-0145 1.3 (Accepted) verifies with "the copy ADR-0040 item 20 installs in the site" (ADR-0040, Proposed) and widens ADR-0038 residual risk 1, the pool's `site_config.json`, to `S09`. Limit: ADR-0038 item 19 (Accepted) allows clear secrets on persistent disk on a synthetic bench only, never for a pilot or production tenant, and the site configuration is clear on disk; ADR-0131 row 19 (Proposed) leaves that work to PLT-003 |
| 100 | The entry's name and shape: `act_as_keys`, `current`; after a rotation also `previous` and `rotated_at` (Unix seconds); the hour in code, not configuration | NEW (N-K) |
| 100 | An `act_as_keys` entry in the configuration file every site of a bench shares refuses every proof | NEW (N-S) |
| 101 | Version item prefixed: SETTLED; the shared vector's path | BACKED, on recommendation only: Eldon's side, the same comment and row as line 68 (not the partner's "A for all"); the vector is DELEGATED to 7b (ADR-0145 1.2 and the 7b row of section 6) |
| 104 | 7b names the tenant id's place and the alert limiter's store (the site's cache store, one counter per site, reason and minute) | DELEGATED: ADR-0145 2.5 ("7b names where this alert limiter keeps its state"), 0.1.0 open item 5 |
| 106 | Open item 7: the gateway's time zone source; until 7e names it, the gateway refuses a statement request | NEW (N-TZ) |
| 109 | 7b test: the engine closes the connection right after the last byte | NEW (N1) |
| 111 | 7e test: a missing or unreadable tenant-to-site entry gives `500 other` before a proof is minted | NEW (N3): a test of a rule 0.1.0 already has (section 4 request) |

**The NEW lines in plain words, the other way, and the recommendation.**
- **N-V (line 7).** Before: a measured (P) value or a narrowed `ID` changed by a patch with no record. Now every such change needs a new version and a record. Other way: keep the 0.1.0 rule. Recommended: keep the new rule; it is what README rule 2 already asks, and 0.1.0 granted an exemption the README does not give.
- **N4 (line 14).** `companyId` narrows which accounts count before 7c picks one. Other way: leave it to 7c as 0.1.0 did. Recommended: keep it; otherwise a caller's named company could be ignored in the choice and caught only by the later equality check.
- **N-TZ (lines 16, 106).** Where the gateway reads the tenant's time zone is not decided; until 7e names it, statements are refused. Other way: fix one source now (for example a tenant setting). Recommended: keep it open; the gateway reads no tenant time zone today (it uses UTC only), and refusing fails closed.
- **N-A (line 86).** No alert for refusals that happen before the hook runs, or before the token is decided; the method reached without an accepted proof alerts (reason `request`). This may narrow ADR-0145 2.5 ("an operations alert for every refused proof, a missing one included once the internal token was valid"): a request with a valid token that the request screen refuses before the hook raises none, because the hook never sees it. Other way: alert from each earlier check too. Recommended: keep it; those checks run before the token is known or for every path, and the route guard logs its own refusals. If Eldon reads 2.5 as covering them, it is a later slice outside 7b. The request screen does not log: where the engine is served through it (`change_engine.wsgi`, as in the headless stack), it runs before the route guard and refuses with a bare 404, writing no log and no alert. So the engine keeps no record of what it refuses there: a wrong or missing token, a blocked path or method, a dispatch key in the query, a site name header, a body that breaks the screen's rules. All but the first can happen with a valid token. The headless stack's server is not set to write an access log; whether the gateway logs the 404 is UNVERIFIED (7e is not built). PLT-015 (observability, todo) is general and does not name these refusals: no row yet.
- **N2 (line 93).** Once the gateway has read a 200 head that breaks a rule, the answer is `500 other` even if the 30 s limit passes afterwards. Other way: the time limit wins (`503 document_render_limit`). Recommended: keep it; a broken head is the engine's fault, and a retry hint would be wrong.
- **N-K (line 100).** The name and shape of the site configuration entry that holds `S09`. Other way: another name or one key per entry. Recommended: keep it; it holds exactly the current and previous key and the rotation time, and every other shape refuses. Where the key lives follows ADR-0145 1.3, but that place is clear on disk, which ADR-0038 item 19 forbids for a pilot or production tenant: before a real `S09` is installed, PLT-003's engine configuration work (ADR-0131 row 19) must cover `S09` as it covers `S05` and `S21`, or the key moves. Synthetic benches only until then; the route is off.
- **N-S (line 100).** A key in the shared file refuses every proof on every site, even beside the site's own entry. Other way: let the site's own entry win and ignore the shared one. Recommended: keep it; a key in the shared file would verify on every site, against ADR-0145 1.3, and refusing makes the misplacement visible at once.
- **N1 (line 109).** 7b's real-engine test also checks the engine closes the connection after the last byte. Other way: test only `Content-Length`. Recommended: keep it; the gateway's rule reads one byte past the length and needs the close.
- **N3 (line 111).** 7e tests the 0.1.0 rule that a missing tenant-to-site entry is `500 other`. Other way: no named test. Recommended: keep it.

**The founders' answers on the nine NEW lines.** The partner, 2026-12-29, "A for all" to a list of cards (issue 950, comment 8198821413). A was: the nine NEW lines accepted as built; the signing key in clear text is for made-up data only, never for a real customer. What each line decides stays as written above. Eldon has not answered the nine lines, and the contract still needs Eldon's approval.

## Alternatives rejected
- Treating ADR-0145 as covering the whole 0.2.0 diff: it covers who writes the file, not its content.
- Splitting the NEW lines out of 0.2.0 until approved: the file stays draft, nothing uses it outside the engine, and Eldon's side can strike any NEW line by a later version.

## Consequences
- The contracts index row reads 0.2.0. The file stays draft until Eldon's side approves it.
- Eldon's side approves or strikes each NEW line; a struck line comes out by a new version with its own record.
- If Eldon reads ADR-0145 2.5 as covering refusals before the hook (N-A), the alert for those needs a slice of its own.
- ADR-0038 item 19 already keeps a real `S09` out of a site configuration that is clear on disk for a pilot or production tenant (PLT-003's work, ADR-0131 row 19); this record adds no rule there.

## Supersedes
none.
