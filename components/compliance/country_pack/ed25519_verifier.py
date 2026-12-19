"""The real ed25519 `SignatureVerifier` (CMP-042; ADR-0071 1.5), over the `cryptography` library (OpenSSL).

Verification only: it holds no key, makes none and signs nothing. `verify` returns True only for a signature the
library accepts under a sound key, and False for everything else: a wrong type or length, an unsound key, a missing
or broken library, or any error the library raises. Not wired into the loader (CMP-043, CMP-044).

The key check is ours because the library has none: `cryptography` 51.0.1 loads a small-order key, and under the
identity point one fixed signature then verifies every message (shown in the tests).
"""

from __future__ import annotations

_P = 2**255 - 19
# The y coordinates of the eight points whose order divides the cofactor 8; the tests derive them from the curve.
_SMALL_ORDER_Y = frozenset({
    0, 1, _P - 1,
    0x05fc536d880238b13933c6d305acdfd5f098eff289f4c345b027b2c28f95e826,
    0x7a03ac9277fdc74ec6cc392cfa53202a0f67100d760b3cba4fd84d3d706a17c7,
})


def _sound_key(public_key: bytes) -> bool:
    """A canonical encoding (y below p) that is not a small-order point, whatever its sign bit. Whether y is on the
    curve at all is the library's check."""
    y = int.from_bytes(public_key, "little") & ((1 << 255) - 1)
    return y < _P and y not in _SMALL_ORDER_Y


class Ed25519Verifier:
    """`SignatureVerifier` for `verify_record`; fails closed and never raises for a bad input or a bad library."""

    def verify(self, public_key: bytes, message: bytes, signature: bytes) -> bool:
        if not (type(public_key) is type(message) is type(signature) is bytes) \
                or len(public_key) != 32 or len(signature) != 64 or not _sound_key(public_key):
            return False
        try:
            # Imported here so that the package loads without the library, which then refuses every signature.
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
            Ed25519PublicKey.from_public_bytes(public_key).verify(signature, message)
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException:  # a panic in the library's Rust code is not an `Exception`; it refuses too
            return False
        return True
