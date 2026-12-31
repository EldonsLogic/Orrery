"""ERP-025 slice 7b: the signed act-as proof of the customer document route (ADR-0145 1.2 to 1.5).

Standard library only, no engine import: it verifies a proof and loads the site's `S09` keys, nothing else. The
engine hook (`act_as_hook.py`) calls it; the gateway (7e) mints with the same encoding and the shared vector
(`tests/erp_025_act_as_vector.json`) holds both to it byte for byte. No minting code lives here: tests mint.
Every refusal raises `Refused` with a reason from `REASONS`, a closed list that is safe to log (it names a check,
never a value of the proof).
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
from typing import Any, Callable, Mapping, NamedTuple, Union

VERSION = "seshna.engine_act_as.v1"
HEADER = "X-Act-As"
HEADER_PREFIX = "v1."
METHOD = "render_document_pdf_as_member"
PRINCIPAL = "human"
KINDS = ("payment_receipt", "customer_statement")  # document_reader.KINDS; a test holds the two equal
MAX_HEADER = 1024
MAX_BODY = 4096
MAX_LIFE = 30  # 0 < expires-at - issued-at <= 30
CLOCK_ALLOWANCE = 5  # issued-at - 5 <= now <= expires-at + 5
PREVIOUS_KEY_SECONDS = 3600  # Q-1027: the previous key id counts for one hour after a rotation
CONF_KEY = "act_as_keys"
STAMP_BYTES = 32
# SHA-256 of the public test key of the shared vector: refused by value wherever a real `S09` is loaded (ADR-0145 1.3).
PUBLIC_TEST_KEY_SHA256 = "630dcd2966c4336691125448bbb25b4ff412a49c732db2c8abc1b8581bd710dd"

# Items 0 to 13 of the contract table (contracts/document-routes.md section 4), each matched as the whole text.
_FORMATS = (
    re.compile(re.escape(VERSION)),
    re.compile(r"[a-z0-9_-]{1,32}"),
    re.compile(re.escape(PRINCIPAL)),
    re.compile(r"[A-Za-z0-9_.-]{1,128}"),
    re.compile(r"[A-Za-z0-9_]{1,64}"),
    re.compile(r"m_[A-Za-z0-9]{8,64}"),
    re.compile(r"[A-Za-z0-9_.]{1,140}"),  # a method name; the method binding check follows the stamp
    re.compile(r"[a-z_]{1,64}"),
    re.compile(r"[0-9a-f]{64}"),
    re.compile(r"aud_[0-7][0-9A-HJKMNP-TV-Z]{25}"),
    re.compile(r"[A-Za-z0-9_-]{1,64}"),
    re.compile(r"0|[1-9][0-9]{0,11}"),
    re.compile(r"0|[1-9][0-9]{0,11}"),
    re.compile(r"[0-9a-f]{32}"),
)
_KEY_ID = _FORMATS[1]
_KEY_HEX = re.compile(r"[0-9a-f]{64}")
_B64URL = re.compile(r"[A-Za-z0-9_-]+")

# The closed list of refusal reasons (the alert's reason code, ADR-0145 2.5).
REASONS = (
    "request",  # internal-token-valid request not in the route's form (user, method, type, query, size, headers)
    "header",  # not exactly one X-Act-As, too long, or not `v1.` plus canonical base64url
    "items",  # not exactly 14 length-prefixed items before the 32-byte stamp
    "version",  # item 0 is not the version
    "format",  # an item outside its format
    "key_unknown",  # the key id is not a key of this site
    "key_config",  # no usable key: missing, damaged, public test key, two keys with one id, clock before rotation,
    # or an entry in the configuration file every site shares (act_as_hook)
    "principal",  # principal kind is not `human`
    "stamp",  # HMAC differs
    "site", "tenant", "method", "digest", "kind", "time",
    "nonce",  # spent: the insert hit the primary key (a replay)
    "nonce_store",  # the insert could not be made or told apart: database fault, missing table, read-only, maintenance
    "shadow_user",  # missing, disabled, or Administrator or Guest by name
    "switched_user",  # the method saw another user than the one the hook set (engine auth after the hook)
    "error",  # any other fault
)


class Refused(Exception):
    def __init__(self, reason: str) -> None:
        if reason not in REASONS:
            reason = "error"
        super().__init__(reason)
        self.reason = reason


class Proof(NamedTuple):
    key_id: str
    site: str
    tenant: str
    member_ref: str
    kind: str
    audit_id: str
    session_id: str
    issued_at: int
    expires_at: int
    nonce: str


def encode_items(items: list[str] | tuple[str, ...]) -> bytes:
    """Each item as its UTF-8 bytes after a 4-byte big-endian length, the version included (open item 2, settled)."""
    out = bytearray()
    for item in items:
        data = item.encode("utf-8")
        out += len(data).to_bytes(4, "big") + data
    return bytes(out)


def _unb64(text: str) -> bytes:
    if not _B64URL.fullmatch(text):
        raise Refused("header")
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError):
        raise Refused("header") from None
    if base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii") != text:
        raise Refused("header")  # non-canonical: trailing bits set, or a length no encoding produces
    return raw


def _items(payload: bytes) -> list[str]:
    items, pos = [], 0
    for _ in range(14):
        if pos + 4 > len(payload):
            raise Refused("items")
        size = int.from_bytes(payload[pos:pos + 4], "big")
        pos += 4
        if pos + size > len(payload):
            raise Refused("items")
        try:
            items.append(payload[pos:pos + size].decode("utf-8"))
        except UnicodeDecodeError:
            raise Refused("format") from None
        pos += size
    if pos != len(payload):
        raise Refused("items")
    return items


def body_object(body: bytes) -> dict[str, Any]:
    """The body as one JSON object: UTF-8, no repeated key; anything else raises `Refused("kind")`."""
    def pairs(entries: list[tuple[str, Any]]) -> dict[str, Any]:
        result = dict(entries)
        if len(result) != len(entries):
            raise Refused("kind")
        return result
    try:
        data = json.loads(body.decode("utf-8"), object_pairs_hook=pairs)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise Refused("kind") from None
    if not isinstance(data, dict):
        raise Refused("kind")
    return data


def _body_kind(body: bytes) -> str:
    kind = body_object(body).get("kind")
    if not isinstance(kind, str):
        raise Refused("kind")
    return kind


def verify(header_values: list[str], *, site: str, tenant: str, body: bytes,
           keys: Union[Mapping[str, bytes], Callable[[], Mapping[str, bytes]]], now: int) -> Proof:
    """ADR-0145 1.5 after the request checks, in its order; raises `Refused` at the first failure.

    `keys` may be a loader, called only at the key step, so a malformed proof is refused as such before the keys.
    """
    if len(header_values) != 1 or not isinstance(header_values[0], str):
        raise Refused("header")
    value = header_values[0]
    if len(value) > MAX_HEADER or not value.startswith(HEADER_PREFIX):
        raise Refused("header")
    raw = _unb64(value[len(HEADER_PREFIX):])
    if len(raw) <= STAMP_BYTES:
        raise Refused("items")
    payload, stamp = raw[:-STAMP_BYTES], raw[-STAMP_BYTES:]
    items = _items(payload)
    if items[0] != VERSION:
        raise Refused("version")
    for index, (item, pattern) in enumerate(zip(items, _FORMATS)):
        if index not in (0, 2) and not pattern.fullmatch(item):
            raise Refused("format")
    key = (keys() if callable(keys) else keys).get(items[1])
    if key is None:
        raise Refused("key_unknown")
    if items[2] != PRINCIPAL:
        raise Refused("principal")
    if not hmac.compare_digest(hmac.new(key, payload, hashlib.sha256).digest(), stamp):
        raise Refused("stamp")
    if items[3] != site:
        raise Refused("site")
    if items[4] != tenant:
        raise Refused("tenant")
    if items[6] != METHOD:
        raise Refused("method")
    if not hmac.compare_digest(hashlib.sha256(body).hexdigest(), items[8]):
        raise Refused("digest")
    if _body_kind(body) != items[7] or items[7] not in KINDS:
        raise Refused("kind")
    issued, expires = int(items[11]), int(items[12])
    if not (0 < expires - issued <= MAX_LIFE) or not (issued - CLOCK_ALLOWANCE <= now <= expires + CLOCK_ALLOWANCE):
        raise Refused("time")
    return Proof(items[1], items[3], items[4], items[5], items[7], items[9], items[10], issued, expires, items[13])


def _key(entry: Any) -> tuple[str, bytes]:
    if not isinstance(entry, dict) or set(entry) != {"id", "key"}:
        raise Refused("key_config")
    key_id, key_hex = entry["id"], entry["key"]
    if not isinstance(key_id, str) or not _KEY_ID.fullmatch(key_id):
        raise Refused("key_config")
    if not isinstance(key_hex, str) or not _KEY_HEX.fullmatch(key_hex):
        raise Refused("key_config")
    key = bytes.fromhex(key_hex)
    if hashlib.sha256(key).hexdigest() == PUBLIC_TEST_KEY_SHA256:
        raise Refused("key_config")
    return key_id, key


def load_keys(conf: Mapping[str, Any], now: int) -> dict[str, bytes]:
    """The site's `S09` keys accepted at `now`, from the site configuration entry `act_as_keys`.

    Shape: `{"current": {"id", "key"}}`, or after a rotation `{"current": ..., "previous": ..., "rotated_at": <Unix
    seconds>}`; a key is 64 lowercase hex (32 bytes). The previous key counts only while `rotated_at <= now <=
    rotated_at + 3600` (Q-1027); the hour is fixed here, never read from the configuration. Fails closed, refusing
    every proof: no entry, any other key or shape, a damaged key, the public test key, two keys with one id or one
    value, and a clock before `rotated_at`.
    """
    entry = conf.get(CONF_KEY) if hasattr(conf, "get") else None
    if not isinstance(entry, dict) or set(entry) not in ({"current"}, {"current", "previous", "rotated_at"}):
        raise Refused("key_config")
    current_id, current = _key(entry["current"])
    if "previous" not in entry:
        return {current_id: current}
    previous_id, previous = _key(entry["previous"])
    rotated_at = entry["rotated_at"]
    if type(rotated_at) is not int or rotated_at < 0 or previous_id == current_id or previous == current:
        raise Refused("key_config")
    if now < rotated_at:
        raise Refused("key_config")  # the clock went back past the rotation: doubt, so no key at all
    if now <= rotated_at + PREVIOUS_KEY_SECONDS:
        return {current_id: current, previous_id: previous}
    return {current_id: current}


__all__ = ["CONF_KEY", "HEADER", "KINDS", "MAX_BODY", "METHOD", "PREVIOUS_KEY_SECONDS", "Proof", "REASONS", "Refused",
           "VERSION", "body_object", "encode_items", "load_keys", "verify"]
