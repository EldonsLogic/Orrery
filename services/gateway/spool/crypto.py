"""PLT-028 slice 1: section 1 keys, chain, open-row MAC and canonical record bytes.

Keys come from a `KeyProvider` (the secret store of ADR-0038 in production; a test fake in slice 1).
No key, label secret or inventory id lives in this module (Q-632 is open).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import struct
from typing import Any, Mapping, Protocol

from .constants import (
    BODY_MAX_BYTES,
    K_CHAIN_LABEL,
    KEY_ID_MAX_BYTES,
    K_MAC_LABEL,
    LATE_ROW_MAC_TAG,
    OPEN_ROW_MAC_TAG,
)


class KeyUnavailable(Exception):
    """A key version the secret store cannot load (4.5, 4.8 `key_missing`)."""


class KeyProvider(Protocol):
    def current_key_id(self) -> str: ...

    def load(self, key_id: str) -> bytes:
        """Return key version `key_id`, or raise KeyUnavailable."""
        ...


class KeyRing:
    """Derives and caches `K_chain` and `K_mac` per key version (section 1)."""

    def __init__(self, provider: KeyProvider) -> None:
        self._provider = provider
        self._derived: dict[str, tuple[bytes, bytes]] = {}

    def current_key_id(self) -> str:
        key_id = self._provider.current_key_id()
        if not key_id_ok(key_id):
            raise KeyUnavailable(f"current key id is empty, not text or longer than {KEY_ID_MAX_BYTES} encoded bytes")
        return key_id

    def derived(self, key_id: str) -> tuple[bytes, bytes]:
        if key_id not in self._derived:
            self._derived[key_id] = self.fresh(key_id)
        return self._derived[key_id]

    def fresh(self, key_id: str) -> tuple[bytes, bytes]:
        """Load `key_id` from the provider now, never from the cache, and derive it; nothing is cached (#814 item 4)."""
        try:
            key = self._provider.load(key_id)
        except KeyUnavailable:
            raise
        except Exception as exc:  # any provider failure is an unloadable key, fail closed
            raise KeyUnavailable(key_id) from exc
        if not isinstance(key, (bytes, bytearray)) or len(key) < 32:
            raise KeyUnavailable(key_id)
        key = bytes(key)
        return (
            hmac.new(key, K_CHAIN_LABEL, hashlib.sha256).digest(),
            hmac.new(key, K_MAC_LABEL, hashlib.sha256).digest(),
        )

    def install(self, key_id: str, pair: tuple[bytes, bytes]) -> None:
        """Cache a pair from `fresh`; TX7 calls this only after proving no row of the file is under `key_id`."""
        self._derived[key_id] = pair

    def discard(self, key_id: str) -> None:
        """Drop a pair TX7 installed when its transaction did not commit (#814 Info I2)."""
        self._derived.pop(key_id, None)

    def loads(self, key_id: str) -> bool:
        try:
            self.derived(key_id)
        except KeyUnavailable:
            return False
        return True


def key_id_ok(key_id: object) -> bool:
    """A non-empty string within the encoded length TX1 reserves for it (L1); TX7 checks a new key id the same way."""
    if not isinstance(key_id, str) or not key_id:
        return False
    try:
        return len(canonical_body([key_id])) - 4 <= KEY_ID_MAX_BYTES
    except ValueError:
        return False


def _bytes(x: str | bytes) -> bytes:
    return x.encode("utf-8") if isinstance(x, str) else bytes(x)


def lp(x: str | bytes) -> bytes:
    """`lp(x) = be32(len(x)) || x` (section 1)."""
    data = _bytes(x)
    return struct.pack(">I", len(data)) + data


def be64(n: int) -> bytes:
    return struct.pack(">Q", n)


def chain_next(k_chain: bytes, prev_chain: bytes, body: bytes) -> bytes:
    """`chain(seq) = HMAC-SHA256(K_chain, chain(seq-1) || body)`."""
    return hmac.new(k_chain, prev_chain + body, hashlib.sha256).digest()


def open_row_mac(
    k_mac: bytes,
    *,
    instance_id: str,
    stream: str,
    audit_id: str,
    tenant_id: str,
    seq: int,
    key_id: str,
    reserved_units: int,
    chain: bytes,
    intent_body: bytes,
) -> bytes:
    msg = b"".join(
        (
            lp(OPEN_ROW_MAC_TAG), lp(instance_id), lp(stream), lp(audit_id), lp(tenant_id),
            be64(seq), lp(key_id), be64(reserved_units), chain, lp(intent_body),
        )
    )
    return hmac.new(k_mac, msg, hashlib.sha256).digest()


def late_row_mac(k_mac: bytes, *, instance_id: str, audit_id: str, phase: str, tenant_id: str, key_id: str,
                 body: bytes) -> bytes:
    """Section 1, the late-row MAC: `HMAC-SHA256(K_mac[key_id], lp("late") || lp(instance_id) || lp(audit_id) ||
    lp(phase) || lp(tenant_id) || lp(key_id) || lp(body))`."""
    msg = b"".join((lp(LATE_ROW_MAC_TAG), lp(instance_id), lp(audit_id), lp(phase), lp(tenant_id), lp(key_id), lp(body)))
    return hmac.new(k_mac, msg, hashlib.sha256).digest()


def canonical_body(record: Mapping[str, Any]) -> bytes:
    """Sorted keys, separators `,` and `:`, UTF-8, no NaN (section 1). Size is checked by the caller."""
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode(
        "utf-8"
    )


def parse_body(body: bytes) -> dict[str, Any] | None:
    """Parse a stored body; None unless it is a JSON object whose canonical form is exactly these bytes."""
    if not isinstance(body, bytes) or len(body) > BODY_MAX_BYTES:
        return None
    try:
        parsed = json.loads(body.decode("utf-8"), parse_constant=_refuse_constant)
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(parsed, dict):
        return None
    try:
        if canonical_body(parsed) != body:
            return None
    except ValueError:
        return None
    return parsed


def _refuse_constant(name: str) -> Any:
    raise ValueError(f"non-finite number {name}")
