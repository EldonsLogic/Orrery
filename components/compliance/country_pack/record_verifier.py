"""Signed pack record verifier (CMP-042; ADR-0071 1.2 to 1.5, 1.7, 1.8 and item 2 steps 5 to 10).

Functions over data already in memory: the `cpr1.` token, the bundle of exact bytes (CMP-041 `PackBundle`),
the trust loaded beforehand (`trust_files.py`) and the expected pin and index entry. Nothing here reads the store
or a pack file. Deployed code data is read (ADR-0071 1.9): in every site class the pack schema and the tz list,
once per process (cached in the loader); in a production site class, on every call, the existing go-live gate's
`scripts/lanes.json` (founders map), `contracts/component.manifest.schema.json`,
`components/compliance/country_pack/product_choice_paths.json` and, when the manifest's `requires` is not empty,
the registered components' `manifest.json` files, as the directory loader reads them. In a production site class
that gate also reads the wall clock (UTC in `certification.py`, the host's local date in `evidence.py`) and does
not use the `now` given to `verify_record`; steps 5 to 9 use only `now`. Every refusal is a `PackStoreRefusal`
with a stable code from the ADR-0071 item 2 table; its message is fixed text, never payload content or a staff id
(item 5); step 10's existing reasons travel in `.errors` only. Not built yet: a real ed25519 `SignatureVerifier`
(no crypto library in the repo), the real `AssertionVerifier` and its WebAuthn and challenge checks (CMP-045),
step 1's site class against key environment check (CMP-044) and wiring into the loader (CMP-043, CMP-044).
"""

from __future__ import annotations

import base64
import copy
from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
import json
import re
from typing import TYPE_CHECKING, Any, Iterable, Mapping, Protocol
import unicodedata

from .bundle import BUNDLE_FILES, MAX_FILE_BYTES, PackBundle
from .loader import ENVIRONMENTS, CountryPackError, PackValidationError, _check_go_live, validate_pack_or_raise
from .strict_json import loads_strict

if TYPE_CHECKING:
    from .trust_files import PublishKey, PublishTrust, Signer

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
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z")
_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,255}")
_ASSERTION_FIELDS = {"credentialId": 16, "authenticatorData": 49, "clientDataJSON": 16, "signature": 16}
_ASSERTION_MAX = {"credentialId": 1366, "authenticatorData": 4096, "clientDataJSON": 4096, "signature": 2048}
_SIGNOFF_FIELDS = {"market_accountant": {"role", "signerId", "signedAt", "statementDigest", "name", "market",
                                         "signOffRef"},
                   "founder": {"role", "signerId", "signedAt", "statementDigest", "founderLogin"}}  # mfa: step 9
_STATEMENT = ("packId", "version", "contentDigest", "diffDigest", "changeKind")
MAX_AUTH_AGE, MAX_CLOCK_SKEW = timedelta(seconds=300), timedelta(seconds=30)
_REQUIRED_FILES = frozenset({"pack.json", "manifest.json", "evidence.json"})
_IDENTITY = ("packId", "countryCode", "componentId", "version")


class PackStoreRefusal(CountryPackError):
    """A store-path refusal with a stable `code` (ADR-0071 item 2); `security` marks the S codes."""

    def __init__(self, code: str, reason: str, errors: list[str] | None = None):
        if code not in CODES:
            raise ValueError(f"unknown refusal code {code!r}")
        super().__init__(f"{code}: {reason}", errors)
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
    if pre is not None and any(not p or (p.isdigit() and p != "0" and p.startswith("0")) for p in pre.split(".")):
        raise ValueError("empty pre-release identifier or numeric one with a leading zero")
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
    Only the names in the bundle are seen here; other entries in the store's version directory are refused by
    `check_directory_names`, which `verify_record` runs first."""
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


def check_directory_names(names: Iterable[str], bundle: PackBundle) -> None:
    """Every name the store holds in the version directory must be a bundle file read into `bundle`, so an extra
    file, directory or other entry refuses `file_set_invalid` (ADR-0071 1.1; RULES 42 M3)."""
    try:
        held = tuple(names) if type(names) is not str else None
    except Exception:
        held = None
    if held is None or not all(type(name) is str for name in held) or len(set(held)) != len(held) \
            or set(held) != set(bundle.contents) | set(bundle.unreadable):
        raise PackStoreRefusal("file_set_invalid", "the version directory is not the closed file set")


def check_pin_listed(pin: Mapping[str, Any], index_entry: Mapping[str, Any], index: Mapping[str, Any]) -> None:
    """Step 5 as defence in depth over the caller's verified index: usable version lists and the pin's country
    (`index_malformed`), the pinned version (by SemVer precedence or exact string, whatever its digest or `publishId`)
    not in `withdrawn` (`version_withdrawn`, checked first) and the pinned entry in `published`
    (`pin_digest_mismatch`). The floor and the index content rules are CMP-043's."""
    fields = ("version", "contentDigest", "publishId")
    try:
        if index["countryCode"] != pin.get("countryCode"):
            raise ValueError("another country's index")
        published, withdrawn = index["published"], index["withdrawn"]
        if type(published) is not list or type(withdrawn) is not list \
                or not all(type(entry) is dict for entry in published + withdrawn):
            raise ValueError("bad lists")
        withdrawn_keys = [semver_key(entry["version"]) for entry in withdrawn]
    except Exception:  # the caller verified the index (CMP-043); still fail closed on anything unusable
        raise PackStoreRefusal("index_malformed", "the index is unusable for this pin") from None
    try:  # an unusable pinned version is the record's fault, refused `record_malformed` at step 6
        pinned = semver_key(index_entry.get("version"))
    except ValueError:
        pinned = None
    # withdrawn first (RULES 42 #817 r2 N1): a withdrawal is by version, so any withdrawn entry of the pinned
    # version refuses, even under another digest or publishId and even if `published` also lists the pin (#817 r3 N2)
    if any(key == pinned or entry["version"] == index_entry.get("version")
           for key, entry in zip(withdrawn_keys, withdrawn)):
        raise PackStoreRefusal("version_withdrawn", "the pinned version is withdrawn")
    if not any(all(entry.get(f) == index_entry.get(f) for f in fields) for entry in published):
        raise PackStoreRefusal("pin_digest_mismatch", "the pinned entry is not published in the index")


def check_lineage(record: Mapping[str, Any], index: Mapping[str, Any]) -> None:
    """Step 7: a non-null `predecessor` lower and listed in `published` or `withdrawn` with the same digest (#817
    item 2; not necessarily the highest lower version), never listed under another digest; `supersedes` null or
    another `publishId`. Versions compare by SemVer precedence."""
    try:
        listed = [(semver_key(entry["version"]), entry["contentDigest"])
                  for name in ("published", "withdrawn") for entry in index[name]]
        if not all(is_digest(digest) for _, digest in listed):
            raise ValueError("bad digest")
    except Exception:  # the caller verified the index (CMP-043); still fail closed on anything unusable
        raise PackStoreRefusal("index_malformed", "the index version lists are unusable") from None
    predecessor = record["predecessor"]
    if predecessor is not None:
        key = semver_key(predecessor["version"])
        if not key < semver_key(record["version"]) or (key, predecessor["contentDigest"]) not in listed \
                or any(k == key and digest != predecessor["contentDigest"] for k, digest in listed):
            raise PackStoreRefusal("predecessor_invalid", "the predecessor is not a lower listed release")
    if record["supersedes"] == record["publishId"]:
        raise PackStoreRefusal("record_mismatch", "the record supersedes itself")


def _fold(text: str) -> str:
    """Comparison form for the founder-name rule: every Unicode Cf (format) character dropped before NFKC, so a
    zero-width or soft-hyphen character cannot hide a founder's name (#817 item 3), then casefolded and stripped."""
    kept = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return unicodedata.normalize("NFKC", kept).casefold().strip()


def _utc(value: Any) -> datetime:
    if type(value) is not str or _UTC.fullmatch(value) is None:
        raise ValueError("not an RFC 3339 UTC time")
    return datetime.fromisoformat(value)  # a date that does not exist raises ValueError


def _assertion_shape(value: Any) -> bool:
    return type(value) is dict and set(value) == {"format", *_ASSERTION_FIELDS} \
        and value["format"] == "webauthn.get.v1" \
        and all(type(value[f]) is str and _B64URL.fullmatch(value[f]) and lo <= len(value[f]) <= _ASSERTION_MAX[f]
                for f, lo in _ASSERTION_FIELDS.items())


def check_signoffs(record: Mapping[str, Any], *, key_env: str, signers: Mapping[str, Signer],
                   founders: Mapping[str, str], evidence: Any, assertion_verifier: AssertionVerifier | None,
                   now: datetime, schema_faults: bool) -> None:
    """Step 9, in the ADR-0071 table order. Each sign-off is checked by hand, so a malformed entry gets its
    `signoff_*` code (CMP39-T48), never a crash; `schema_faults` (contract errors held back from step 6, all under
    `signOffs`) refuses at the end even if no hand check caught them, so no schema fault ever passes."""
    def refuse(code: str, reason: str) -> None:
        raise PackStoreRefusal(code, reason)

    offs = record["signOffs"]
    if type(offs) is not list or len(offs) != 2:
        refuse("signoff_count", "a record needs exactly two sign-offs")
    roles = [o.get("role") if type(o) is dict else None for o in offs]
    if not all(type(r) is str for r in roles) or sorted(roles) != ["founder", "market_accountant"] \
            or any(set(o) - {"mfa", "signerSignature"} != _SIGNOFF_FIELDS[o["role"]] for o in offs):
        refuse("signoff_role", "the sign-offs are not one market accountant and one founder")
    acct, founder = sorted(offs, key=lambda o: o["role"] != "market_accountant")
    if acct["signerId"] == founder["signerId"]:
        refuse("signoff_same_person", "both sign-offs name the same person")
    roster = [signers.get(o["signerId"]) if type(o["signerId"]) is str else None for o in (acct, founder)]
    if record["publishedBy"] not in (acct["signerId"], founder["signerId"]) \
            or any(s is None or s.role != o["role"] for s, o in zip(roster, (acct, founder))):
        refuse("signoff_signer_unknown", "a signer or the publisher is not on the signer roster")
    acct_signer, founder_signer = roster
    country, login = record["countryCode"], (founder_signer.founder_login or "").casefold()
    folded = _fold(acct_signer.name or "")
    founder_words = {_fold(word) for pair in founders.items() for word in pair}
    if founder["founderLogin"] != founder_signer.founder_login or login not in founders \
            or acct_signer.market != country or acct["market"] != country or acct["name"] != acct_signer.name \
            or folded in founder_words:
        refuse("signoff_signer_unknown", "a sign-off does not match the signer roster")
    cert = evidence.get("certification") if type(evidence) is dict else None
    cert_acct = cert.get("accountant") if type(cert) is dict else None
    if type(cert_acct) is not dict or set(cert_acct) != {"name", "market", "signOffRef"} \
            or any(cert_acct[f] != acct[f] for f in cert_acct) or cert.get("founder") != founders[login] \
            or type(acct["signOffRef"]) is not str or _REF.fullmatch(acct["signOffRef"]) is None:
        refuse("signoff_certification_mismatch", "the sign-offs do not match evidence.json certification")
    statement = sha256_digest(canonical_json({f: record[f] for f in _STATEMENT}))
    if any(o["statementDigest"] != statement for o in offs):
        refuse("signoff_statement_mismatch", "a sign-off is not over this content and diff")
    mfa_ok = True
    try:
        published_at, refs = _utc(record["publishedAt"]), []
        for o in offs:
            mfa = o.get("mfa")
            if type(mfa) is not dict or set(mfa) != {"assertionRef", "method", "authTime", "boundTo"} \
                    or mfa["method"] not in ("totp", "webauthn") or type(mfa["assertionRef"]) is not str \
                    or _REF.fullmatch(mfa["assertionRef"]) is None \
                    or mfa["boundTo"] != {"signerId": o["signerId"], "statementDigest": o["statementDigest"]}:
                raise ValueError("bad mfa")
            signed_at = _utc(o["signedAt"])
            if not timedelta(0) <= signed_at - _utc(mfa["authTime"]) <= MAX_AUTH_AGE or signed_at > published_at:
                raise ValueError("bad time")
            refs.append(mfa["assertionRef"])
        if refs[0] == refs[1] or published_at > now + MAX_CLOCK_SKEW:
            raise ValueError("repeated assertion or future publish")
    except ValueError:
        mfa_ok = False
    if not mfa_ok:  # refused outside the except block, so no ValueError is chained into the refusal
        refuse("signoff_mfa", "a sign-off step-up is missing, unbound or out of time")
    for o, signer in ((acct, acct_signer), (founder, founder_signer)):
        signature = o.get("signerSignature")
        if signature is None and key_env != "production":
            continue  # 1.8: outside production the sign-offs are the publisher's attestation
        valid = False
        matched = [c for c in signer.credentials if c[0] == signature["credentialId"]] \
            if _assertion_shape(signature) else []  # only the credential the assertion names (credentialId, key)
        if matched and (key_env != "production" or (o["mfa"]["method"] == "webauthn" and assertion_verifier)):
            try:
                valid = key_env != "production" or assertion_verifier.verify(
                    matched[0], o["statementDigest"], signature)
            except Exception:  # a verifier that fails for any reason never passes a sign-off
                valid = False
        if valid is not True:
            refuse("signoff_assertion_invalid", "a signer's own assertion does not verify")
    if schema_faults:
        refuse("signoff_role", "a sign-off is not the contract shape of its role")


def check_go_live(pack: dict[str, Any], bundle: PackBundle, site_class: str) -> None:
    """Step 10 after step 8 matched `pack.json`'s identity to the record: the directory loader's checks in its
    order (`validate_pack`, `testOnly`, the go-live gate, then the deep copy that refuses a pack nested too deeply
    to copy; a `RecursionError` anywhere gives the loader's "nested too deeply" sentence), with its messages in
    `.errors` of `go_live_refused` (CMP39-T25). A `testOnly` pack refuses in every site class, as the directory
    loader refuses it without `allow_test_packs`, which step 1 refuses on the store path."""
    label = f"{pack['countryCode']}@{pack['version']}"
    try:
        validate_pack_or_raise(pack)
        if pack.get("testOnly") is True:
            raise PackValidationError(
                f"Country pack {label} is marked testOnly=true and cannot be used in production")
        _check_go_live(pack, bundle, label, site_class)
        copy.deepcopy(pack)  # the loader's last check: schema-valid free-form objects can nest too deeply to copy
        return
    except CountryPackError as exc:
        reasons = list(exc.errors)
    except RecursionError:  # the loader's message for a pack too deeply nested to validate
        reasons = [f"Country pack {label} is nested too deeply"]
    except Exception as exc:  # anything else the gate raises (e.g. a bundle outside a store layout) fails closed
        reasons = [f"the go-live gate could not run ({type(exc).__name__})"]  # class name only, never its text
    # raised outside the except blocks, so no pack text rides along as the exception's context
    raise PackStoreRefusal("go_live_refused", "the pack fails validation or the go-live gate", errors=reasons)


def verify_record(token: Any, *, trust: PublishTrust, signature_verifier: SignatureVerifier,
                  pin: Mapping[str, Any], index_entry: Mapping[str, Any], index: Mapping[str, Any],
                  bundle: PackBundle, directory_names: Iterable[str], signers: Mapping[str, Signer],
                  founders: Mapping[str, str], assertion_verifier: AssertionVerifier | None,
                  now: datetime, site_class: str) -> dict[str, Any]:
    """ADR-0071 item 2 steps 5 to 10 for one record (step 5 without the floor); returns the verified record
    payload.

    `pin` and `index_entry` use the contract's field names. Precondition: the caller (CMP-043) took `index_entry`
    and `index` (its `published` and `withdrawn` lists) from an index it verified under an active key;
    `directory_names` are every name the store holds for the version; `signers` and `founders` come from
    `load_signers` and the founders map; `now` is an aware UTC time. Within step 6 the key and the signature are
    checked on the parsed body before the contract schema, so unsigned store bytes never reach the schema, whose
    cost can grow with the payload (ADR-0071 treats the store as hostile); `check_key` reads only `kid`, `keyEnv`
    and `supersedes` and copes with any type. Schema errors under `signOffs` are held back for step 9's codes.
    `site_class` (`sandbox`, `test` or `production`, ADR-0071 item 0) is the tenant's site class from `PinSource`
    (step 1, CMP-044), never a key environment; step 10 runs the go-live gate for it, so it has no default.
    """
    if type(now) is not datetime or now.utcoffset() is None:
        raise TypeError("now must be an aware datetime")
    if type(site_class) is not str or site_class not in ENVIRONMENTS:  # exact type: no str subclass, no code
        raise TypeError("site_class must be sandbox, test or production")
    if trust.key_env == "production" and assertion_verifier is None:
        raise PackStoreRefusal("store_path_not_live", "no assertion verifier in production")
    if any(index_entry.get(f) != pin.get(f) for f in ("version", "contentDigest", "publishId")):
        raise PackStoreRefusal("pin_digest_mismatch", "the pin is not the index entry")
    check_pin_listed(pin, index_entry, index)
    envelope = parse_envelope(token)
    record = envelope.body
    check_signature(signature_verifier, check_key(trust, record, index=False), RECORD_DOMAIN, envelope)
    schema_faults = False
    try:
        for error in trust.record_schema.iter_errors(record):
            if not error.absolute_path or error.absolute_path[0] != "signOffs":
                raise ValueError("does not match the contract schema")
            schema_faults = True
        semver_key(record["version"])
        if record["predecessor"] is not None:
            semver_key(record["predecessor"]["version"])
    except Exception:  # fail closed; schema text can carry payload content, so no detail leaves this function
        raise PackStoreRefusal("record_malformed", "the record does not match the contract") from None
    if any(record[f] != pin.get(f) for f in ("countryCode", "packId", "version")) \
            or record["publishId"] != index_entry.get("publishId"):
        raise PackStoreRefusal("record_mismatch", "the record is not the pinned index entry")
    check_lineage(record, index)
    check_directory_names(directory_names, bundle)
    files, parsed = bundle_files(bundle)
    recomputed = content_digest(record["countryCode"], record["packId"], record["version"], files)
    if sorted(record["files"], key=lambda f: f["path"]) != files \
            or recomputed != record["contentDigest"] or recomputed != pin.get("contentDigest"):
        raise PackStoreRefusal("content_digest_mismatch", "the bundle is not the signed content")
    pack = parsed["pack.json"]
    if type(pack) is not dict or any(pack.get(f) != record[f] for f in _IDENTITY):
        raise PackStoreRefusal("record_mismatch", "pack.json does not name the signed pack")
    check_signoffs(record, key_env=trust.key_env, signers=signers, founders=founders,
                   evidence=parsed["evidence.json"], assertion_verifier=assertion_verifier, now=now,
                   schema_faults=schema_faults)
    check_go_live(pack, bundle, site_class)
    return record
