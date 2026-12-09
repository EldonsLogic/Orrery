"""Opaque, per-tenant resume cursor for the updates stream (OPR-027, ADR-0097 item 4).

The client must not learn the feed's sequence: it counts everything that happened in the tenant, shown or not.
So the position and issue time are encrypted, and the whole token is bound to tenant, subject, surfaces and roles.

Stdlib only: HMAC-SHA256 as the PRF. Separate encryption and MAC keys, both derived per tenant; a fresh 16-byte
nonce per token; encrypt-then-MAC with a constant-time compare. Every token has the same length."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets

PREFIX = "c1."
_NONCE, _SEQ, _ISSUED, _TAG = 16, 13, 5, 16  # 13 bytes hold any sequence up to 30 digits
_PLAIN = _SEQ + _ISSUED
_RAW = _NONCE + _PLAIN + _TAG
_ENCODED = (_RAW * 4 + 2) // 3  # base64 without padding
PATTERN = re.compile(r"^c1\.[A-Za-z0-9_\-]{%d}\Z" % _ENCODED)  # \Z: `$` would also accept a trailing newline
if _PLAIN > 32:  # the keystream is one SHA-256 block; `_xor` would silently cut a longer plaintext
    raise RuntimeError("cursor plaintext exceeds one keystream block")


def _prf(key: bytes, message: bytes) -> bytes:
    return hmac.new(key, message, hashlib.sha256).digest()


def _keys(key: bytes, tenant_id: str) -> tuple[bytes, bytes]:
    tenant = tenant_id.encode("utf-8")
    return _prf(key, b"agui.cursor.v1.enc\0" + tenant), _prf(key, b"agui.cursor.v1.mac\0" + tenant)


def _tag(mac_key: bytes, tenant_id: str, binding, sealed: bytes) -> bytes:
    # JSON, not a joined string, so no field can run into the next; `sealed` has a fixed length.
    context = json.dumps([tenant_id, binding], separators=(",", ":")).encode()
    return _prf(mac_key, context + sealed)[:_TAG]


def _xor(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def seal(key: bytes, tenant_id: str, binding, seq: int, issued: int) -> str:
    """`binding` is any JSON value the token must be tied to (subject, surfaces, roles)."""
    enc, mac = _keys(key, tenant_id)
    nonce = secrets.token_bytes(_NONCE)
    plain = seq.to_bytes(_SEQ, "big") + issued.to_bytes(_ISSUED, "big")
    sealed = nonce + _xor(plain, _prf(enc, nonce))
    return PREFIX + base64.urlsafe_b64encode(sealed + _tag(mac, tenant_id, binding, sealed)).decode().rstrip("=")


def unseal(key: bytes, tenant_id: str, binding, token) -> tuple[int, int] | None:
    """Return (seq, issued), or None for anything not sealed by this key for exactly this tenant and binding."""
    if not isinstance(token, str) or not PATTERN.match(token):
        return None
    text = token[len(PREFIX):]
    raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    if len(raw) != _RAW or base64.urlsafe_b64encode(raw).decode().rstrip("=") != text:  # one spelling per token
        return None
    enc, mac = _keys(key, tenant_id)
    sealed, tag = raw[:-_TAG], raw[-_TAG:]
    if not hmac.compare_digest(tag, _tag(mac, tenant_id, binding, sealed)):
        return None
    plain = _xor(sealed[_NONCE:], _prf(enc, sealed[:_NONCE]))
    return int.from_bytes(plain[:_SEQ], "big"), int.from_bytes(plain[_SEQ:], "big")
