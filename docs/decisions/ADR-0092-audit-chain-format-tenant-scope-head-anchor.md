# ADR-0092: Audit chain format `seshna.audit.v1`, tenant scope and head anchor

Status: Proposed
Owner: eldon
Approved by: pending (needs the security review under RULES 42 and Eldon's line-by-line review; Tier 3 per Q-754)

## Context
SEC-030 (PR #507) adds the audit-store port in `services/control-plane/auditstore/` (`ports.py`, `fake.py`, `conformance.py`). It fixes a hash formula, a canonical JSON form, a tenant scope and a head anchor in code, and marks the format provisional "until the founders settle it in an ADR before SEC-008". Sam's review of #507 (item 6) found that these choices sit only in code and a log, which RULES 42 does not allow for tenancy. SEC-008 (append-only, hash-chained, exported off-box; threat T56) will build the real store on this port, and every event it writes must stay verifiable for the tenant's life plus the audit period ([data-retention.md](../security/data-retention.md) section 9). Once SEC-008 holds real data the bytes cannot change, so the format is decided now.

Audit is in the rigid zone (RULES 21): hashing and verification are deterministic code, never model output. The SEC-030 tier is settled as Tier 3 (Q-754), so ADR-0035 Tier 3 review and ADR-0031 line-by-line review apply to this ADR and to SEC-008. ADR-0069 leaves the location of the audit store of record open; this ADR does not decide it.

## Decision

### 1. Hash formula (`seshna.audit.v1`)
1.1 `event_hash = SHA-256( L(domain) || L(tenant_id) || L(seq) || L(prev_hash) || L(payload_json) )`, where `L(x)` is the byte length of `x` as 8 bytes big-endian followed by `x`. Output: 64 lowercase hex characters.
1.2 Field encodings: domain is the ASCII bytes `seshna.audit.v1`; `tenant_id` and `payload_json` are UTF-8; `seq` is ASCII decimal with no sign or leading zeros; `prev_hash` is 64 lowercase hex in ASCII.
1.3 Each tenant's chain starts at `seq` 0 with `prev_hash` = 64 zeros (`GENESIS_HASH`); `seq` rises by exactly 1.
1.4 Length prefixes, not separators, so no two field lists hash the same bytes. The domain string separates this hash from any other SHA-256 use and carries the version.
1.5 `conformance.KNOWN_ANSWERS` pins the bytes (unsorted keys, Arabic text and digits, nested objects, empty payload, upper-case tenant). Any change to fields, encodings or canonical JSON is a new domain (`seshna.audit.v2`) under a new ADR, never an edit of v1. SEC-008 stores the format domain with every row, and the verifier picks the formula from that stored domain, never by trying formulas in turn. How a verifier handles a chain that changes version is decided in that ADR.

### 2. Canonical JSON
2.1 `payload_json` is exactly Python `json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)`: keys sorted by code point, no whitespace, non-ASCII kept as UTF-8. Floats are not accepted (2.2), so no float text appears.
2.2 Accepted input: a mapping at the top, holding plain JSON only (string keys, `None`, bool, str, int, list or tuple written as a JSON array, nested objects as plain `dict`), at most 32 levels below the root object, integers at most 512 bits, at most 64 KiB encoded, no lone surrogates. Floats, finite or not, are refused: amounts are decimal strings or integer minor units. Anything else is `AuditInputError` (AUD-001) and nothing is written. #507 changes `_check_json` to refuse floats and its pinned `1.5` vector becomes the string `"1.5"` (Q-767).
2.3 Verify re-canonicalises each stored payload and refuses any row whose text is not already canonical.
2.4 **Not RFC 8785 (JCS)**, because: (a) the port is standard library only and Python has no JCS encoder; a hand-written one is new rigid-zone code with its own risk; (b) JCS writes numbers as ECMAScript doubles, so integers above 2^53 lose precision, while v1 keeps them exact; (c) JCS number text differs from Python `repr` (for example `1e16`: Python `1e+16`, JCS `10000000000000000`) and JCS sorts keys by UTF-16 code units, which differs from code-point order for characters above U+FFFF. Because 2.2 refuses floats (Q-767), an off-box verifier in another language needs no Python float `repr`; it must still sort keys by code point.

### 3. Tenant scope
3.1 One chain per tenant. The tenant id is inside every hash, so an event moved to another tenant breaks both chains and an event copied to another tenant breaks the target chain (the `ports.py` docstring says "copied or moved ... breaks both"; that wording is fixed in the SEC-008 work). `read` and `verify` act on one tenant only. One tenant's broken chain never blocks another tenant.
3.2 Tenant ids are exact strings matching `[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}`: no case folding, trimming or normalisation (`T-A` and `t-a` are different tenants). The caller passes the tenant from verified identity, never from request content (Tool API section 4, step 1). SEC-008 takes the canonical tenant id from identity, never re-spelled by the caller, so one tenant cannot split into two chains. UNVERIFIED: that every tenant id issued by identity (ADR-0007, ADR-0040) fits this pattern; SEC-008 checks it.
3.3 Staff and break-glass actions are written to the affected tenant's chain and to a reserved platform chain, so tenants see staff actions (ADR-0040 security review item 23). Events with no tenant (platform security stream) go to the reserved platform chain only. SEC-008 picks the platform chain id, outside the tenant id pattern in 3.2 (Q-768).

### 4. Head anchor
4.1 The store keeps each tenant's `(count, head_hash)` apart from the event rows and updates it in the same atomic step as the append. `verify`, `read` and `append` all check the chain from seq 0 against it, so removal of the newest events (which the chain alone cannot show) fails. An empty tenant has anchor `(0, GENESIS_HASH)`.
4.2 Limit: the anchor only stops a writer who cannot also rewrite the anchor. In one database the rows and the anchor are usually the same role's data, so in v1 the anchor guards against faults and partial row edits only. The store's service role, a database administrator or break-glass can rewrite rows and anchor together and pass verification.
4.3 Therefore SEC-008 adds a `head(tenant_id) -> (count, head_hash)` seam to the port and exports a signed head off-box: signed with a key the store's service role cannot use and written outside the store's trust domain. The signed statement covers at least the domain and version, `tenant_id`, `count`, `head_hash`, a monotonic export number, the export time, the signing `key_id` and the signature algorithm. The export location is append-only (write-once) for every role, the store's own roles included. `verify` checks the store against the newest export found outside the store (never one the store supplies): the store's count must not be below it and the chain at that count must reach its `head_hash`. `verify` fails on a gap in export numbers, and fails for a tenant that is past its first export window with no export.
4.4 Events appended after the last export can still be truncated or rewritten by a writer with owner or admin rights over the store (or the service role, if 6.2's permission test fails), so the export cadence sets how much can be lost. Key holder, cadence and location: Q-769.

### 5. Write semantics and limits
5.1 Append is atomic and fails closed: a write that does not complete raises `AuditWriteError` (AUD-002) and leaves no row and no anchor change; any gap, reorder, rewrite, foreign event or anchor mismatch raises `AuditIntegrityError` (AUD-003). Callers refuse the audited change on any `AuditStoreError`.
5.2 Ambiguous commit (a timeout after the database committed) is not covered by v1: a retry appends a second event. SEC-008 adds an idempotency key so a retry returns the first event. The key sits inside the hashed fields (part of the `seshna.audit.v2` format, 5.4), with a per-tenant unique index, so an insider cannot change it without breaking the chain (Q-770).
5.3 Cost: `read` is unpaged and `append` verifies the whole chain, O(n) per tenant. Acceptable for the fake and tests only. SEC-008 must offer paged reads and verification from the last verified signed head, without weakening 5.1.
5.4 The v1 event has no server-set time or actor; both come from the caller's payload, so v1 is for tests only. SEC-008 stores no real data until a v2 ADR (`seshna.audit.v2`) adds a store-set time and the verified actor as hashed fields, set by the store from verified identity, never from the caller (Q-771).

### 6. What SEC-008 must satisfy
6.1 Pass `AuditStoreConformance` with its own tamperer that edits stored rows below the port, including both write-fault points (`before_row`, `after_row`) and the known-answer vectors.
6.2 Store no update, delete or truncate path for the service role on the event rows. The anchor changes only through one append routine (a stored procedure or equivalent) that the service role may call but cannot bypass with a direct update. Both are proven by a storage permission test (Sam's #507 item 9; ADR-0040 security review item 23).
6.3 Implement 4.3 and 4.4 (signed head off-box), 5.2 (idempotency) and 5.3 (paged read, checkpointed verify) and the v2 format (3.3, 5.2, 5.4) under its own ADR and security review, which answers Q-769.
6.4 Keep retention per data-retention.md section 9; no per-event deletion inside a tenant's life.
6.5 Reconcile with the separate tenant-less `AuditStore.write` in `packpublish/ports.py` (CMP-054, Sam's #507 item 12).

## Alternatives rejected
- RFC 8785 (JCS): see 2.4.
- Deterministic CBOR: no standard-library encoder, and audit payloads are already JSON.
- Separator-joined fields instead of length prefixes: delimiter ambiguity unless every field is escaped.
- One global chain for all tenants: couples tenants (one break blocks all), leaks other tenants' volume through `seq`, and blocks per-tenant export and offboarding.
- Merkle tree or transparency log now: gives O(log n) proofs, but more code in the rigid zone than G2 needs; SEC-008 may propose it as v2.
- Count-only anchor: misses a rewritten last event with a recomputed hash (Sam's #507 item 2).
- Anchor alone as evidence: fails against the service role (4.2).

## Consequences
- SEC-008 builds on a fixed, pinned byte format; an off-box verifier in any language can check chains from the formula and vectors.
- No floats in payloads (Q-767): amounts stay exact and a non-Python verifier needs no float formatting.
- v1 is tests-only; real data waits for the v2 format (5.4). v1 does not protect against a writer who holds the service role until SEC-008's signed head exists; until then the anchor is integrity against faults and partial access, not evidence.
- Any later field (time, actor, idempotency key) costs a v2 domain and a migration rule.
- Follow-ups: SEC-008 ADR and security review; CMP-054 depends on SEC-030 for port wiring.

## Supersedes
none
