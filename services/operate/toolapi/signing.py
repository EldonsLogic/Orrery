"""Signed stored tool sets (OPR-021, Q-140; ADR-0116, Proposed).

A content hash is not protection: anyone who can write the store can recompute it. A stored set is therefore kept as
a record `{header, signature, set}` signed with a platform key held in the key service (ADR-0038 `Signer`; the key
never leaves it and never sits in the repo). The header binds the tenant, the key id, the Blueprint revision and a
digest of the whole canonical set, so `registry`, `manifests` and the revision (which `contentHash` does not cover)
cannot be swapped under a valid signature. The signed bytes start with a domain string, so a signature made by the
same key for another purpose never verifies here.

`load_signed_set` is the only way to read a stored set back. It refuses (returns no set) on a malformed record, an
untrusted key, another tenant's record, a signature that does not verify or a key service error, a digest or
revision mismatch, and finally on anything `check_tool_api` finds. The set format itself (0.2.0) is unchanged.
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
    """Sign a definition set for storage. Refuses (SetRefused) a set the checker refuses, or an empty tenant or key."""
    issues = check_tool_api(defs, registry, manifests, compiled) if isinstance(defs, dict) else [
        Issue("TAPI-SHAPE-001", "/", "definition set must be an object")]
    if not isinstance(tenant_id, str) or not tenant_id or not isinstance(key_id, str) or not key_id:
        issues = issues + [Issue("TAPI-SIG-001", "/header", "a signed set needs a tenant id and a key id")]
    if issues:
        raise SetRefused(issues)
    header = {"v": 1, "typ": RECORD_TYP, "kid": key_id, "tenantId": tenant_id,
              "blueprintRevision": defs.get("blueprintRevision"), "setDigest": set_digest(defs)}
    return {"header": header, "signature": _b64(signer.sign(key_id, _signed_bytes(header))), "set": defs}


def load_signed_set(record, verifier: Verifier, *, tenant_id: str, blueprint_revision: int, trusted_keys: frozenset,
                    registry=None, manifests=None, compiled=None) -> tuple[dict | None, list[Issue]]:
    """-> (definition set, []) or (None, issues). `blueprint_revision` is the tenant's live revision from the
    caller's own records, so an older, validly signed record put back in the store is refused. `trusted_keys` are
    the key ids this deployment accepts, from reviewed configuration, never from the record or a caller; empty
    trusts nothing."""
    def refuse(code, ptr, fact):
        return None, [Issue(code, ptr, fact)]

    header = record.get("header") if isinstance(record, dict) else None
    if not isinstance(record, dict) or set(record) != {"header", "signature", "set"} or not isinstance(header, dict) \
            or set(header) != _HEADER_KEYS or header.get("v") != 1 or header.get("typ") != RECORD_TYP \
            or not isinstance(header.get("kid"), str) or not isinstance(header.get("tenantId"), str) \
            or not isinstance(header.get("setDigest"), str) or not isinstance(record.get("set"), dict):
        return refuse("TAPI-SIG-001", "/", "stored tool set is not a well-formed signed record")
    sig = _unb64(record.get("signature"))
    if sig is None:
        return refuse("TAPI-SIG-001", "/signature", "signature is missing or not canonical base64url")
    if not isinstance(trusted_keys, frozenset) or header["kid"] not in trusted_keys:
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
    if type(blueprint_revision) is not int or header["blueprintRevision"] != blueprint_revision:
        return refuse("TAPI-SIG-006", "/header/blueprintRevision", "the record is not for the tenant's live revision")
    if header["setDigest"] != set_digest(defs) or header["blueprintRevision"] != defs.get("blueprintRevision"):
        return refuse("TAPI-SIG-005", "/set", "the stored set is not the one that was signed")
    issues = check_tool_api(defs, registry, manifests, compiled)
    return (None, issues) if issues else (defs, [])
