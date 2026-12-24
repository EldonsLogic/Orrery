"""Signed stored tool sets (OPR-021, Q-140; ADR-0116, Proposed).

A content hash is not protection: anyone who can write the store can recompute it. A stored set is therefore kept as
a record `{header, signature, set}` signed with a platform key held in the key service (ADR-0038 `Signer`; the key
never leaves it and never sits in the repo). The header binds the tenant, the key id, the Blueprint revision and a
digest of the whole canonical set, so `registry`, `manifests` and the revision (which `contentHash` does not cover)
cannot be swapped under a valid signature. The signed bytes start with a domain string, so a signature made by the
same key for another purpose never verifies here.

`load_signed_set` is the only way to read a stored set back. It refuses (returns no set) on a malformed record, an
untrusted key, another tenant's record, a signature that does not verify or a key service error, a record that is
not the tenant's live revision or live set digest (an older signed record put back), a digest or revision mismatch
inside the record, text that cannot be encoded, and finally on anything `check_tool_api` finds (TAPI-SIG-001 to 007).
The record keeps the set as it is; its format is `result.SET_VERSION`, and `check_tool_api` refuses any other.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import re
from typing import Protocol

from .check import check_tool_api
from .result import Issue, canonical

DOMAIN = b"tool-api-set-v1\n"
RECORD_TYP = "tool_api_set"
_HEADER_KEYS = {"v", "typ", "kid", "tenantId", "blueprintRevision", "setDigest"}
_B64URL = re.compile(r"^[A-Za-z0-9_-]+$")


class Signer(Protocol):
    """The key service's signing port (ADR-0038 item 1): sign a canonical payload with a named key."""

    def sign(self, key_id: str, payload: bytes) -> bytes: ...


class Verifier(Protocol):
    """The key service's verification port. Must return True only for a valid signature by `key_id`."""

    def verify(self, key_id: str, payload: bytes, signature: bytes) -> bool: ...


class SetRefused(Exception):
    def __init__(self, issues: list[Issue]):
        super().__init__("; ".join(str(i) for i in issues))
        self.issues = issues


def set_digest(defs: dict) -> str:
    return "sha256:" + hashlib.sha256(canonical(defs).encode("utf-8")).hexdigest()


def _signed_bytes(header: dict) -> bytes:
    return DOMAIN + canonical(header).encode("utf-8")


def _b64(sig: bytes) -> str:
    return base64.urlsafe_b64encode(sig).rstrip(b"=").decode("ascii")


def _unb64(text) -> bytes | None:
    if not isinstance(text, str) or not _B64URL.match(text) or len(text) % 4 == 1:
        return None
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError):
        return None
    return raw if _b64(raw) == text else None  # only the canonical unpadded encoding


def sign_set(defs: dict, signer: Signer, key_id: str, tenant_id: str, registry=None, manifests=None,
             compiled=None) -> dict:
    """Sign a definition set for storage. Refuses (SetRefused) a set the checker refuses, a revision that is not a
    positive integer, text that cannot be encoded, or an empty tenant or key."""
    if not isinstance(defs, dict):
        raise SetRefused([Issue("TAPI-SHAPE-001", "/", "definition set must be an object")])
    issues = []
    if not _revision_ok(defs.get("blueprintRevision")):
        issues.append(Issue("TAPI-SIG-001", "/blueprintRevision", "a signed set needs a positive integer revision"))
    if not isinstance(tenant_id, str) or not tenant_id or not isinstance(key_id, str) or not key_id:
        issues.append(Issue("TAPI-SIG-001", "/header", "a signed set needs a tenant id and a key id"))
    try:
        issues = check_tool_api(defs, registry, manifests, compiled) + issues
        header = {"v": 1, "typ": RECORD_TYP, "kid": key_id, "tenantId": tenant_id,
                  "blueprintRevision": defs.get("blueprintRevision"), "setDigest": set_digest(defs)}
        payload = _signed_bytes(header)
    except (UnicodeError, ValueError, TypeError, RecursionError):
        issues.append(Issue("TAPI-SIG-001", "/", "the set or header cannot be serialised as canonical UTF-8 JSON"))
    except Exception:  # noqa: BLE001 - a set the checker cannot even read is refused, never signed
        issues.append(Issue("TAPI-SIG-001", "/", "the set cannot be checked"))
    if issues:
        raise SetRefused(issues)
    return {"header": header, "signature": _b64(signer.sign(key_id, payload)), "set": defs}


def _revision_ok(rev) -> bool:
    return type(rev) is int and rev >= 1


def load_signed_set(record, verifier: Verifier, *, tenant_id: str, blueprint_revision: int, expected_digest: str,
                    trusted_keys: frozenset, registry=None, manifests=None,
                    compiled=None) -> tuple[dict | None, list[Issue]]:
    """-> (definition set, []) or (None, issues); it never raises on a bad record.

    `tenant_id` is the authenticated tenant from the session, never a request field. `blueprint_revision` is the
    tenant's live revision and `expected_digest` the `setDigest` of the tenant's live set. Both come from a record the
    tool-set store's writers cannot change (the publish record or the audit trail), or from one that is itself signed;
    never from the store that holds the sets, the record or a request. Together they refuse an older, validly signed
    record put back in the store, of an older revision or of the same revision (a revision can have more than one signed set, because
    inputs such as the metric registry are not in the set). `trusted_keys` are the key ids this deployment accepts,
    from reviewed configuration, never from the record or a caller; empty trusts nothing."""
    def refuse(code, ptr, fact):
        return None, [Issue(code, ptr, fact)]

    header = record.get("header") if isinstance(record, dict) else None
    if not isinstance(record, dict) or set(record) != {"header", "signature", "set"} or not isinstance(header, dict) \
            or set(header) != _HEADER_KEYS or type(header.get("v")) is not int or header.get("v") != 1 \
            or header.get("typ") != RECORD_TYP or not _revision_ok(header.get("blueprintRevision")) \
            or not isinstance(header.get("kid"), str) or not isinstance(header.get("tenantId"), str) \
            or not isinstance(header.get("setDigest"), str) or not isinstance(record.get("set"), dict):
        return refuse("TAPI-SIG-001", "/", "stored tool set is not a well-formed signed record")
    sig = _unb64(record.get("signature"))
    if sig is None:
        return refuse("TAPI-SIG-001", "/signature", "signature is missing or not canonical base64url")
    if not isinstance(trusted_keys, frozenset) or not header["kid"] or header["kid"] not in trusted_keys:
        return refuse("TAPI-SIG-002", "/header/kid", "the record is signed by a key this deployment does not trust")
    if not isinstance(tenant_id, str) or not tenant_id or header["tenantId"] != tenant_id:
        return refuse("TAPI-SIG-003", "/header/tenantId", "the record belongs to another tenant")
    try:
        ok = verifier.verify(header["kid"], _signed_bytes(header), sig) is True
    except Exception:  # noqa: BLE001 - any key service failure refuses the load
        ok = False
    if not ok:
        return refuse("TAPI-SIG-004", "/signature", "signature does not verify, or the key service could not check it")
    defs = record["set"]
    if not _revision_ok(blueprint_revision) or header["blueprintRevision"] != blueprint_revision:
        return refuse("TAPI-SIG-006", "/header/blueprintRevision", "the record is not for the tenant's live revision")
    if not isinstance(expected_digest, str) or not expected_digest or header["setDigest"] != expected_digest:
        return refuse("TAPI-SIG-007", "/header/setDigest", "the record is not the tenant's live tool set")
    try:
        digest = set_digest(defs)
        if digest != header["setDigest"] or type(defs.get("blueprintRevision")) is not int \
                or defs.get("blueprintRevision") != header["blueprintRevision"]:
            return refuse("TAPI-SIG-005", "/set", "the stored set is not the one that was signed")
        issues = check_tool_api(defs, registry, manifests, compiled)
    except (UnicodeError, ValueError, TypeError, RecursionError):
        return refuse("TAPI-SIG-005", "/set", "the stored set cannot be serialised as canonical UTF-8 JSON")
    except Exception:  # noqa: BLE001 - a set the checker cannot even read is refused, as the verifier call is
        return refuse("TAPI-SIG-005", "/set", "the stored set cannot be checked")
    return (None, issues) if issues else (defs, [])
