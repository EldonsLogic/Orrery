"""Loader-side trust files (CMP-042; ADR-0071 1.7 and 1.9): publish keys, the deny-list and the signer roster.

All of it comes from the deployed code, never from the pack store. Read once when the store path is built; a
missing, unreadable or malformed file refuses `trust_config_unavailable`. The file formats belong to the loader:
- `trusted_publish_keys.<keyEnv>.json`: `{"v": 1, "keys": [{kid, keyEnv, publicKey, status}]}`, `publicKey` the
  32-byte ed25519 public key in base64url without padding (canonical and not small-order, whatever its status),
  `status` `active`, `retired` or `revoked`;
- deny-list (deployment configuration, optional): `{"v": 1, "revokedKids": [kid, ...]}`; it can only revoke;
- `trusted_signers.json`: `{"v": 1, "signers": [...]}`, founders `{signerId, role: "founder", founderLogin,
  credentials}` and accountants `{signerId, role: "market_accountant", market, name, credentials}`, each
  credential `{credentialId, publicKey}` in base64url (CMP-045 checks assertions against them).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Mapping

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from .bundle import read_file_once
from .certification import _founders
from .ed25519_verifier import _sound_key
from .record_verifier import AssertionVerifier, PackStoreRefusal, b64url_decode
from .strict_json import loads_strict

HERE = Path(__file__).resolve().parent
CONTRACTS = HERE.parents[2] / "contracts"
KEY_ENVS = ("production", "staging", "dev")
MARKETS = ("SA", "AE", "EG", "QA")
_KID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_SUBJECT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@-]{0,127}")
_LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
_CREDENTIAL_ID = re.compile(r"[A-Za-z0-9_-]{16,1366}")


@dataclass(frozen=True)
class PublishKey:
    kid: str
    public_key: bytes
    status: str  # after the deny-list: a deny-listed key is `revoked`


@dataclass(frozen=True)
class PublishTrust:
    key_env: str
    keys: Mapping[str, PublishKey]
    record_schema: Draft202012Validator


@dataclass(frozen=True)
class Signer:
    signer_id: str
    role: str
    founder_login: str | None
    market: str | None
    name: str | None
    credentials: tuple[tuple[str, str], ...]


def deployment_key_env(configured: Any) -> str:
    """ADR-0071 item 0: an absent, unknown or mis-cased deployment key environment counts as `production`."""
    return configured if type(configured) is str and configured in KEY_ENVS else "production"


def _read(path: Path) -> Any:
    data = read_file_once(path)
    if data.startswith(b"\xef\xbb\xbf"):
        raise ValueError("byte order mark")
    return loads_strict(data.decode("utf-8"))


def _fields(obj: Any, *names: str) -> dict[str, Any]:
    if type(obj) is not dict or set(obj) != set(names):
        raise ValueError("unexpected or missing fields")
    return obj


def _versioned_list(obj: Any, name: str) -> list[Any]:
    obj = _fields(obj, "v", name)
    if type(obj["v"]) is not int or obj["v"] != 1 or type(obj[name]) is not list:
        raise ValueError("wrong version or list")
    return obj[name]


def _text(value: Any, pattern: re.Pattern[str]) -> str:
    if type(value) is not str or pattern.fullmatch(value) is None:
        raise ValueError("bad identifier")
    return value


def _record_schema(contracts: Path) -> Draft202012Validator:
    registry, schemas = Registry(), {}
    for name in ("country-pack-common", "country-pack-record"):
        schemas[name] = _read(contracts / f"{name}.schema.json")
        registry = registry.with_resource(schemas[name]["$id"], Resource.from_contents(schemas[name]))
    Draft202012Validator.check_schema(schemas["country-pack-record"])
    return Draft202012Validator(schemas["country-pack-record"], registry=registry)


def load_publish_trust(configured_key_env: Any, *, assertion_verifier: AssertionVerifier | None,
                       deny_list: Path | None = None, directory: Path = HERE,
                       contracts: Path = CONTRACTS) -> PublishTrust:
    """The publish keys of the deployment key environment only, the deny-list and the record contract schema.

    An entry of another key environment refuses the whole file (`trust_config_unavailable`, CMP39-T47). A
    production deployment with no active key or no `AssertionVerifier` refuses `store_path_not_live` (1.7, 1.8).
    """
    key_env = deployment_key_env(configured_key_env)
    try:
        revoked = set() if deny_list is None else set(_versioned_list(_read(deny_list), "revokedKids"))
        if not all(type(kid) is str and _KID.fullmatch(kid) for kid in revoked):
            raise ValueError("bad deny-list entry")  # a mistyped kid would silently revoke nothing
        keys: dict[str, PublishKey] = {}
        for entry in _versioned_list(_read(directory / f"trusted_publish_keys.{key_env}.json"), "keys"):
            entry = _fields(entry, "kid", "keyEnv", "publicKey", "status")
            kid, public_key = _text(entry["kid"], _KID), b64url_decode(entry["publicKey"])
            if entry["keyEnv"] != key_env or entry["status"] not in ("active", "retired", "revoked") \
                    or len(public_key) != 32 or not _sound_key(public_key) or kid in keys \
                    or any(public_key == key.public_key for key in keys.values()):
                raise ValueError("bad key entry")
            keys[kid] = PublishKey(kid, public_key, "revoked" if kid in revoked else entry["status"])
        schema = _record_schema(contracts)
    except Exception:  # fail closed on any unusable trust data (ADR-0071 1.7)
        raise PackStoreRefusal("trust_config_unavailable", "publish key trust data is unusable") from None
    if key_env == "production" and (
            assertion_verifier is None or not any(key.status == "active" for key in keys.values())):
        raise PackStoreRefusal("store_path_not_live", "no active production key or no assertion verifier")
    return PublishTrust(key_env, MappingProxyType(keys), schema)


def load_signers(*, directory: Path = HERE, founders: Mapping[str, str] | None = None) -> Mapping[str, Signer]:
    """`trusted_signers.json` by `signerId` (ADR-0071 1.7, Q-653). A `signerId`, founder login or credential id
    listed twice, or a founder login outside the founders map (`scripts/lanes.json`), refuses."""
    try:
        founders = _founders() if founders is None else founders
        signers: dict[str, Signer] = {}
        logins: set[str] = set()
        credential_ids: set[str] = set()
        for entry in _versioned_list(_read(directory / "trusted_signers.json"), "signers"):
            role = entry.get("role") if type(entry) is dict else None
            if role == "founder":
                entry = _fields(entry, "signerId", "role", "founderLogin", "credentials")
                login = _text(entry["founderLogin"], _LOGIN)
                if login.casefold() in logins or login.casefold() not in founders:
                    raise ValueError("founder login unknown or listed twice")
                logins.add(login.casefold())
                market = name = None
            else:
                entry = _fields(entry, "signerId", "role", "market", "name", "credentials")
                login, market, name = None, entry["market"], entry["name"]
                if role != "market_accountant" or market not in MARKETS or type(name) is not str \
                        or not name.strip() or len(name) > 200:
                    raise ValueError("bad accountant entry")
            signer_id = _text(entry["signerId"], _SUBJECT)
            credentials = []
            for credential in entry["credentials"] if type(entry["credentials"]) is list else [None]:
                credential = _fields(credential, "credentialId", "publicKey")
                credential_id = _text(credential["credentialId"], _CREDENTIAL_ID)
                if credential_id in credential_ids or not b64url_decode(credential["publicKey"]):
                    raise ValueError("credential listed twice or empty")
                credential_ids.add(credential_id)
                credentials.append((credential_id, credential["publicKey"]))
            if signer_id in signers:
                raise ValueError("signerId listed twice")
            signers[signer_id] = Signer(signer_id, role, login, market, name, tuple(credentials))
    except Exception:  # fail closed on any unusable trust data (ADR-0071 1.7)
        raise PackStoreRefusal("trust_config_unavailable", "the signer file is unusable") from None
    return MappingProxyType(signers)
