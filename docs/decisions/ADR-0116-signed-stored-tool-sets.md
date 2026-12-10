# ADR-0116: Stored tool sets are signed records, verified on every load

Status: Proposed
Owner: eldon
Approved by: pending. What exists: Eldon's answer to Q-140 (2026-11-26, delegated, safest option): sign the stored tool set with a platform key held in the key service, verify on every load, refuse on failure. Still needed: a security review by a different model, the partner's review of the PR that holds this ADR, and Eldon's line-by-line acceptance (Tier 3).

Plan ID: OPR-021 (Tier 3).

## Context
A generated tool set decides which roles may call which tools, at what risk class and with which approval. The checker (`check_tool_api`) recomputes risk, effects and agent flags, but it cannot tell a changed description, label or role list from a genuine one, and `contentHash` covers only `tools`: anyone who can write the store can change a set and recompute the hash. `contracts/tool-api.md` (Checker) says "a stored set is protected by where it is kept". Q-140 decided that is not enough. ADR-0038 item 1 gives the key service's `Signer` interface (sign a canonical payload with a named key; the key is never returned). ADR-0071 item 1.5 shows the same pattern for country packs: a domain string in the signed bytes and trusted key ids from reviewed configuration.

## Decision
1. A stored tool set is a record `{header, signature, set}`. `set` is the unchanged definition set (format 0.2.0). `header` is `{v: 1, typ: "tool_api_set", kid, tenantId, blueprintRevision, setDigest}`, where `setDigest` is the SHA-256 of the canonical JSON of the whole set, so `registry`, `manifests`, `blueprintRevision` and `toolApiVersion` are bound too, not only `tools`.
2. The signature covers the bytes `tool-api-set-v1\n` followed by the canonical JSON of the header. The domain string stops a signature the same key made for anything else from verifying here. The signature is stored as unpadded base64url; any other encoding is refused.
3. Signing and verifying go through the key service (ADR-0038 `Signer`, plus a verify port). No key is in the repo, in configuration files or in the Tool API process. Tests use a key made during the run. The algorithm is the key service's (ed25519 expected, as in ADR-0071); the code does not depend on it.
4. `sign_set` refuses a set that `check_tool_api` refuses, a revision that is not a positive integer (`true` and `1.0` are not 1), text that cannot be encoded as UTF-8, and a missing tenant or key id.
5. `load_signed_set` is the only way to read a stored set back. It never raises on a bad record. It returns no set, with a `TAPI-SIG-*` issue, when the record is malformed, including a header `v` or revision that is not a positive integer (001), the key id is not in the deployment's trusted set (002, empty trusts nothing; the trusted ids come from reviewed configuration, never from the record or a caller), the record names another tenant (003; `tenant_id` is the authenticated tenant from the session, never a request field), the header revision is not the tenant's live revision (006), the header `setDigest` is not the digest of the tenant's live set (007), the signature does not verify or the key service fails or answers anything but `True` (004), or the digest or revision does not match the set inside the record, or the set cannot be serialised (005). The live revision and the live set digest come from a record the tool-set store's writers cannot change (the publish record or the audit trail), or from a record that is itself signed; never from the store that holds the sets, from the record or from a request. A digest kept beside the sets would not help: whoever can put back an older signed record can put back its digest too. Together they refuse an older validly signed record put back in the store, of an older revision or of the same one (one revision can have more than one signed set, because inputs such as the metric registry are not recorded in the set). With the digest pinned the header needs no issue time or sequence number. A set that passes is checked again with `check_tool_api` against the registry, manifests and compiled artifact it was built with. That recheck covers only what the checker recomputes (contracts/tool-api.md, Checker): `field_access`, `limits`, `output_schema`, extra tool keys, `toolApiVersion` and the approval block of the platform tools that need approval rest on the signature alone.

## Alternatives rejected
- Keep the content hash and rely on store permissions: Q-140 rejected it; anyone with write access recomputes the hash.
- Sign only `contentHash`: leaves `registry`, `manifests` and the revision swappable.
- Put the signature inside the set: changes the set format and the content hash; a detached record keeps the 0.2.0 format.
- HMAC with a shared secret in the Tool API process: the key would sit in the process; the key service must hold it.

## Consequences
- Built in `services/operate/toolapi/signing.py` with tests (`services/operate/tests/toolapi/test_signed_set.py`). No store exists yet, so no production load path calls it today; the store that keeps tool sets must load only through `load_signed_set`, and must read the live revision and set digest per tenant from the publish record or the audit trail (written when a set is published, by a writer other than the tool-set store's), or from a signed record, to pass as `blueprint_revision` and `expected_digest`.
- Still needed, outside this PR: the key service adapter and a key inventory entry (SEC-026 and the ADR-0038 inventory owner); the deployment's trusted key list; key rotation and revocation (follow ADR-0071 item 1.7); and a contract note in `contracts/tool-api.md` (Checker) replacing "protected by where it is kept", which needs its own contract change.

## Supersedes
none
