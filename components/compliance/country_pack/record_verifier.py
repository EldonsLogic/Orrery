"""Signed pack record verifier, slice 1 (CMP-042; ADR-0071 1.2, 1.3, 1.5, 1.7 and item 2 steps 5 to 8).

Pure functions over data already in memory: the `cpr1.` token, the bundle of exact bytes (CMP-041 `PackBundle`),
the trust loaded beforehand (`trust_files.py`) and the expected pin and index entry. Nothing here reads a file,
the store or a clock. Every refusal is a `PackStoreRefusal` with a stable code from the ADR-0071 item 2 table;
its message is fixed text, never payload content or a staff id (item 5). Not built yet: sign-off and MFA checks
(step 9), a real ed25519 `SignatureVerifier` (no crypto library in the repo), and wiring into the loader
(CMP-043, CMP-044).
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import json
import re
from typing import TYPE_CHECKING, Any, Mapping, Protocol

from .bundle import BUNDLE_FILES, MAX_FILE_BYTES, PackBundle
from .loader import CountryPackError
from .strict_json import loads_strict

if TYPE_CHECKING:
    from .trust_files import PublishKey, PublishTrust

# Every code of ADR-0071 item 2 and items 3.2 and 6; True marks an S code (also a platform security event).
CODES: Mapping[str, bool] = {
    **dict.fromkeys(("environment_mismatch", "pin_missing", "registry_unavailable", "version_not_pinned",
                     "unpinned_refused", "unsigned_repo_pack", "store_path_not_live", "verified_state_unavailable",
                     "verified_state_unseeded", "store_unavailable", "index_malformed", "cache_stale",
                     "version_withdrawn", "version_below_floor", "record_missing", "record_malformed",
                     "predecessor_invalid", "go_live_refused", "audit_unavailable", "pin_point_missing",
                     "rollback_approval_invalid", "follow_up_open"), False),
    **dict.fromkeys(("site_class_environment_mismatch", "trust_config_unavailable", "index_chain_broken",
                     "key_unknown", "key_retired", "key_revoked", "key_wrong_environment", "signature_invalid",
                     "change_record_invalid", "index_rollback", "index_equivocation", "floor_regression",
                     "withdrawal_reversed", "pin_digest_mismatch", "record_mismatch", "file_set_invalid",
                     "content_digest_mismatch", "signoff_count", "signoff_same_person", "signoff_role",
                     "signoff_signer_unknown", "signoff_certification_mismatch", "signoff_statement_mismatch",
                     "signoff_mfa", "signoff_assertion_invalid", "seed_refused"), True),
}

RECORD_PREFIX, RECORD_DOMAIN = "cpr1", b"country-pack-record-v1\n"
INDEX_PREFIX, INDEX_DOMAIN = "cpi1", b"country-pack-index-v1\n"
MAX_PAYLOAD_BYTES = 64 * 1024
MAX_SAFE_INT = (1 << 53) - 1
_MAX_TOKEN_CHARS = 4 + 2 + -(-MAX_PAYLOAD_BYTES * 4 // 3) + 86  # prefix, two dots, payload, 64-byte signature
_MAX_DEPTH = 32
_B64URL = re.compile(r"[A-Za-z0-9_-]*")
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
# ASCII only: Python's `\d`, which the contract's semver pattern uses, also matches Arabic-Indic digits.
_SEMVER = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?")
_REQUIRED_FILES = frozenset({"pack.json", "manifest.json", "evidence.json"})
_IDENTITY = ("packId", "countryCode", "componentId", "version")


class PackStoreRefusal(CountryPackError):
    """A store-path refusal with a stable `code` (ADR-0071 item 2); `security` marks the S codes."""

    def __init__(self, code: str, reason: str):
        if code not in CODES:
            raise ValueError(f"unknown refusal code {code!r}")
        super().__init__(f"{code}: {reason}")
        self.code = code
        self.security = CODES[code]


class SignatureVerifier(Protocol):
    """ed25519 verification of `signature` over `message` (ADR-0071 1.5); only a result that is True passes."""

    def verify(self, public_key: bytes, message: bytes, signature: bytes) -> bool: ...


class AssertionVerifier(Protocol):
    """A signer's own WebAuthn assertion over a sign-off statement (ADR-0071 1.8), built by CMP-045."""

    def verify(self, credentials: Any, statement_digest: str, signer_signature: Mapping[str, Any]) -> bool: ...


def _jcs(value: Any, depth: int) -> str:
    if depth > _MAX_DEPTH:
        raise ValueError("nesting too deep")
    if value is None or type(value) is bool:
        return json.dumps(value)
    if type(value) is int and 0 <= value <= MAX_SAFE_INT:
        return str(value)
    if type(value) is str:
        return json.dumps(value, ensure_ascii=False)
    if type(value) is list:
        return "[" + ",".join(_jcs(item, depth + 1) for item in value) + "]"
    if type(value) is dict and all(type(key) is str for key in value):
        keys = sorted(value, key=lambda key: key.encode("utf-16-be"))  # UTF-16 code unit order
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + _jcs(value[k], depth + 1) for k in keys) + "}"
    raise ValueError("outside the canonical JSON subset")


def canonical_json(value: Any) -> bytes:
    """RFC 8785 bytes, restricted as ADR-0071 1.2 says: no fractions, integers 0 to 2^53-1, no lone surrogates."""
    return _jcs(value, 0).encode("utf-8")  # a lone surrogate fails the strict encode (UnicodeError is a ValueError)


def sha256_digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def is_digest(value: Any) -> bool:
    """`sha256:` plus 64 lowercase hex characters (ADR-0071 item 0)."""
    return type(value) is str and _DIGEST.fullmatch(value) is not None


def semver_key(version: Any) -> tuple:
    """SemVer 2.0 precedence key over ASCII digits; ValueError for anything else."""
    match = _SEMVER.fullmatch(version) if type(version) is str else None
    if match is None:
        raise ValueError("not a version")
    pre = match.group(4)
    ids = () if pre is None else tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split("."))
    return int(match.group(1)), int(match.group(2)), int(match.group(3)), pre is None, ids


def b64url_decode(text: str) -> bytes:
    if not _B64URL.fullmatch(text) or len(text) % 4 == 1:
        raise ValueError("not base64url without padding")
    raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    if base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii") != text:
        raise ValueError("non-canonical base64url")
    return raw


@dataclass(frozen=True)
class Envelope:
    payload: bytes  # the exact signed bytes, already their own canonical form
    signature: bytes
    body: dict


def parse_envelope(token: Any, prefix: str = RECORD_PREFIX, malformed: str = "record_malformed") -> Envelope:
    """Strict ADR-0071 1.5 envelope: duplicate keys, fractions, exponents, out-of-range integers, padding, an
    oversize payload or any byte that is not the payload's own canonical form refuse `malformed`."""
    try:
        if type(token) is not str or len(token) > _MAX_TOKEN_CHARS or not token.isascii():
            raise ValueError("not an ASCII token")
        parts = token.split(".")
        if len(parts) != 3 or parts[0] != prefix:
            raise ValueError("wrong prefix or part count")
        payload, signature = b64url_decode(parts[1]), b64url_decode(parts[2])
        if not 0 < len(payload) <= MAX_PAYLOAD_BYTES or len(signature) != 64:
            raise ValueError("wrong length")
        body = loads_strict(payload.decode("utf-8"))
        if type(body) is not dict or canonical_json(body) != payload:
            raise ValueError("not canonical")
    except ValueError:
        raise PackStoreRefusal(malformed, "the envelope is not a strict canonical token") from None
    return Envelope(payload, signature, body)


def check_key(trust: PublishTrust, payload: Mapping[str, Any], *, index: bool) -> PublishKey:
    """ADR-0071 1.7 key rules, in this order: unknown, wrong environment, revoked, retired. A retired key never
    verifies an index or a republish (`supersedes`); for any other record the caller must compare the record
    with an index entry verified under an active key (step 7), which is what lets a retired key's record pass."""
    kid = payload.get("kid")
    key = trust.keys.get(kid) if type(kid) is str else None
    if key is None:
        raise PackStoreRefusal("key_unknown", "the signing key is not in the trust file")
    if payload.get("keyEnv") != trust.key_env:
        raise PackStoreRefusal("key_wrong_environment", "the key environment is not the deployment's")
    if key.status == "revoked":
        raise PackStoreRefusal("key_revoked", "the signing key is revoked")
    if key.status == "retired" and (index or payload.get("supersedes") is not None):
        raise PackStoreRefusal("key_retired", "a retired key verifies no index and no republish")
    return key


def check_signature(verifier: SignatureVerifier, key: PublishKey, domain: bytes, envelope: Envelope) -> None:
    """The signature must cover the domain string plus the exact payload bytes (ADR-0071 1.5)."""
    try:
        valid = verifier.verify(key.public_key, domain + envelope.payload, envelope.signature)
    except Exception:  # a verifier that fails for any reason never passes a record
        valid = False
    if valid is not True:
        raise PackStoreRefusal("signature_invalid", "the signature does not verify")


def bundle_files(bundle: PackBundle) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The `files` list recomputed from the bundle's exact bytes, sorted by path (ADR-0071 1.1, 1.2), and each
    file strictly parsed; the closed file set, sizes, UTF-8 without a byte order mark refuse `file_set_invalid`.
    Only the names in the bundle are seen: other entries in the store's version directory are not yet refused
    (`read_bundle` reads the known names only; slice 2 or the CMP-043 store port must pass every name held)."""
    names = set(bundle.contents)
    if bundle.unreadable or not _REQUIRED_FILES <= names or not names <= set(BUNDLE_FILES):
        raise PackStoreRefusal("file_set_invalid", "the bundle is not the closed file set")
    files, parsed = [], {}
    for name in sorted(names):
        data = bundle.contents[name]
        try:
            if type(data) is not bytes or not 0 < len(data) <= MAX_FILE_BYTES or data.startswith(b"\xef\xbb\xbf"):
                raise ValueError("bad size or byte order mark")
            parsed[name] = loads_strict(data.decode("utf-8"))
        except ValueError:
            raise PackStoreRefusal("file_set_invalid", "a bundle file is not strict UTF-8 JSON") from None
        files.append({"path": name, "sha256": sha256_digest(data), "size": len(data)})
    return files, parsed


def content_digest(country_code: str, pack_id: str, version: str, files: list[dict[str, Any]]) -> str:
    """ADR-0071 1.2: the digest of the canonical JSON of {countryCode, packId, version, files}."""
    body = {"countryCode": country_code, "packId": pack_id, "version": version, "files": files}
    return sha256_digest(canonical_json(body))


def verify_record(token: Any, *, trust: PublishTrust, signature_verifier: SignatureVerifier,
                  pin: Mapping[str, Any], index_entry: Mapping[str, Any], bundle: PackBundle) -> dict[str, Any]:
    """ADR-0071 item 2 steps 5 to 8 for one record; returns the verified record payload.

    `pin` and `index_entry` use the contract's field names. Precondition: the caller (CMP-043) took `index_entry`
    from an index it verified under an active key. Not checked yet: the step 7 `predecessor` and `supersedes`
    rules and step 9. Within step 6 the key and the signature are checked on the parsed body before the contract
    schema, so unsigned store bytes never reach the schema, whose cost can grow with the payload (ADR-0071 treats
    the store as hostile); `check_key` reads only `kid`, `keyEnv` and `supersedes` and copes with any type.
    """
    if any(index_entry.get(f) != pin.get(f) for f in ("version", "contentDigest", "publishId")):
        raise PackStoreRefusal("pin_digest_mismatch", "the pin is not the index entry")
    envelope = parse_envelope(token)
    record = envelope.body
    check_signature(signature_verifier, check_key(trust, record, index=False), RECORD_DOMAIN, envelope)
    try:
        if next(trust.record_schema.iter_errors(record), None) is not None:
            raise ValueError("does not match the contract schema")
        semver_key(record["version"])
        if record["predecessor"] is not None:
            semver_key(record["predecessor"]["version"])
    except Exception:  # fail closed; schema text can carry payload content, so no detail leaves this function
        raise PackStoreRefusal("record_malformed", "the record does not match the contract") from None
    if any(record[f] != pin.get(f) for f in ("countryCode", "packId", "version")) \
            or record["publishId"] != index_entry.get("publishId"):
        raise PackStoreRefusal("record_mismatch", "the record is not the pinned index entry")
    files, parsed = bundle_files(bundle)
    recomputed = content_digest(record["countryCode"], record["packId"], record["version"], files)
    if sorted(record["files"], key=lambda f: f["path"]) != files \
            or recomputed != record["contentDigest"] or recomputed != pin.get("contentDigest"):
        raise PackStoreRefusal("content_digest_mismatch", "the bundle is not the signed content")
    pack = parsed["pack.json"]
    if type(pack) is not dict or any(pack.get(f) != record[f] for f in _IDENTITY):
        raise PackStoreRefusal("record_mismatch", "pack.json does not name the signed pack")
    return record
