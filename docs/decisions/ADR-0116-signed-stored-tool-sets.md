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
4. `sign_set` refuses a set that `check_tool_api` refuses, and a missing tenant or key id.
5. `load_signed_set` is the only way to read a stored set back. It returns no set, with a `TAPI-SIG-*` issue, when the record is malformed (001), the key id is not in the deployment's trusted set (002, empty trusts nothing; the trusted ids come from reviewed configuration, never from the record or a caller), the record names another tenant (003), the header revision is not the tenant's live revision that the caller passes from its own records, so an older validly signed record put back in the store is refused (006), the signature does not verify or the key service fails or answers anything but `True` (004), or the digest or revision does not match the set inside the record (005). A set that passes is checked again with `check_tool_api` against the registry, manifests and compiled artifact it was built with.

## Alternatives rejected
- Keep the content hash and rely on store permissions: Q-140 rejected it; anyone with write access recomputes the hash.
- Sign only `contentHash`: leaves `registry`, `manifests` and the revision swappable.
- Put the signature inside the set: changes the set format and the content hash; a detached record keeps the 0.2.0 format.
- HMAC with a shared secret in the Tool API process: the key would sit in the process; the key service must hold it.

## Consequences
- Built in `services/operate/toolapi/signing.py` with tests (`services/operate/tests/toolapi/test_signed_set.py`). No store exists yet, so no production load path calls it today; the store that keeps tool sets must load only through `load_signed_set`.
- Still needed, outside this PR: the key service adapter and a key inventory entry (SEC-026 and the ADR-0038 inventory owner); the deployment's trusted key list; key rotation and revocation (follow ADR-0071 item 1.7); and a contract note in `contracts/tool-api.md` (Checker) replacing "protected by where it is kept", which needs its own contract change.

## Supersedes
none
