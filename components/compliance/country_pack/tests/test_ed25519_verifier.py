"""The real ed25519 verifier and the shared vectors (CMP-042; ADR-0071 1.2, 1.5; CMP39-T07, with T02 and T04 again
under a real signature). `cryptography` is needed: without it these tests fail, they never skip."""

from __future__ import annotations

import dataclasses
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest import mock

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from components.compliance.country_pack.bundle import PackBundle
from components.compliance.country_pack.ed25519_verifier import _SMALL_ORDER_Y, Ed25519Verifier
from components.compliance.country_pack.record_verifier import (
    INDEX_DOMAIN, RECORD_DOMAIN, PackStoreRefusal, b64url_decode, canonical_json, check_key, check_signature,
    parse_envelope)
from components.compliance.country_pack.tests.test_record_verifier import PK_ACTIVE, VerifierCase, _b64, _key, _write
from components.compliance.country_pack.trust_files import load_publish_trust

ROOT = Path(__file__).resolve().parents[4]
VECTORS = json.loads((Path(__file__).resolve().parent / "vectors" / "signed_record_vectors.json")
                     .read_text(encoding="utf-8"))
RFC = [tuple(bytes.fromhex(v[f]) for f in ("publicKey", "message", "signature"))
       for v in VECTORS["rfc8032"]["vectors"]]
RECORD, INDEX, KEY = VECTORS["record"], VECTORS["index"], VECTORS["key"]
PAYLOAD = RECORD["payload"].encode()
BUNDLE = PackBundle(Path("vectors"), {name: text.encode() for name, text in RECORD["bundle"].items()}, {})
LIBRARY = "cryptography.hazmat.primitives.asymmetric.ed25519"
P, ORDER = 2**255 - 19, 2**252 + 27742317777372353535851937790883648493
IDENTITY_FORGERY = (1).to_bytes(32, "little") + bytes(32)  # R is the identity point and S is 0: no key needed
verify = Ed25519Verifier().verify


def _flip(data: bytes, at: int) -> bytes:
    return data[:at] + bytes([data[at] ^ 1]) + data[at + 1:]


def _library_accepts(public_key: bytes, message: bytes, signature: bytes) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, message)
    except InvalidSignature:
        return False
    return True


def _derived_small_order_y() -> set[int]:
    """The y of every point [k][ORDER]Q, from the RFC 8032 section 5.1 curve equation and addition law."""
    d, root = -121665 * pow(121666, -1, P) % P, pow(2, (P - 1) // 4, P)

    def add(a, b):
        k = d * a[0] * b[0] * a[1] * b[1] % P
        return ((a[0] * b[1] + b[0] * a[1]) * pow(1 + k, -1, P) % P,
                (a[1] * b[1] + a[0] * b[0]) * pow(1 - k, -1, P) % P)

    found: set[int] = set()
    for y in range(2, 40):
        square = (y * y - 1) * pow(d * y * y + 1, -1, P) % P
        x = pow(square, (P + 3) // 8, P)
        x = x if x * x % P == square else x * root % P
        if x * x % P != square:
            continue  # no point has this y
        torsion, base = (0, 1), (x, y)
        for bit in bin(ORDER)[2:]:
            torsion = add(torsion, torsion)
            torsion = add(torsion, base) if bit == "1" else torsion
        point = (0, 1)
        for _ in range(8):
            point = add(point, torsion)
            found.add(point[1])
        if point != (0, 1):
            raise AssertionError("not killed by the cofactor")
    return found


class Ed25519VerifierTests(unittest.TestCase):
    def test_library_is_installed(self) -> None:
        self.assertIsNotNone(importlib.util.find_spec("cryptography"), "pip install the pinned cryptography")

    def test_rfc_8032_vectors_verify_and_any_changed_byte_refuses(self) -> None:
        self.assertEqual({key[31] >> 7 for key, _, _ in RFC}, {0, 1})  # both values of the key's sign bit
        for public_key, message, signature in RFC:
            self.assertIs(verify(public_key, message, signature), True)
            for at in range(64):
                self.assertIs(verify(public_key, message, _flip(signature, at)), False)
            for at in range(32):
                self.assertIs(verify(_flip(public_key, at), message, signature), False)
            self.assertIs(verify(public_key, message + b"\0", signature), False)
        self.assertIs(verify(RFC[0][0], RFC[1][1], RFC[1][2]), False)  # a sound key, another key's signature

    def test_wrong_length_or_type_refuses(self) -> None:
        public_key, message, signature = RFC[1]
        for bad in (public_key[:-1], public_key + b"\0", b"", bytearray(public_key), public_key.hex(), None, 1):
            self.assertIs(verify(bad, message, signature), False)
        for bad in (signature[:-1], signature + b"\0", b"", bytearray(signature), signature.hex(), None):
            self.assertIs(verify(public_key, message, bad), False)
        for bad in (message.decode(), bytearray(message), memoryview(message), None):
            self.assertIs(verify(public_key, bad, signature), False)

    def test_signature_scalar_out_of_range_refuses(self) -> None:  # the library's own check, RFC 8032 5.1.7
        for public_key, message, signature in RFC:
            raised = int.from_bytes(signature[32:], "little") + ORDER
            self.assertIs(verify(public_key, message, signature[:32] + raised.to_bytes(32, "little")), False)

    def test_small_order_key_refuses_where_the_library_accepts(self) -> None:
        self.assertEqual(_SMALL_ORDER_Y, _derived_small_order_y())
        encodings = [(y + lift) | sign << 255 for y in _SMALL_ORDER_Y for lift in (0, P) if y + lift < 1 << 255
                     for sign in (0, 1)]
        self.assertEqual(len(encodings), 14)  # 5 values, 2 of them also as y + p, each with both sign bits
        for encoding in encodings:
            public_key = encoding.to_bytes(32, "little")
            with self.subTest(public_key=public_key.hex()):
                accepted = [m for m in (b"%d" % n for n in range(256))
                            if _library_accepts(public_key, m, IDENTITY_FORGERY)]
                self.assertTrue(accepted)  # control: without our key check this is a forgery
                self.assertFalse(any(verify(public_key, m, IDENTITY_FORGERY) for m in accepted))

    def test_malformed_key_refuses(self) -> None:
        for y in (2, P, P + 1, P + 3, 2**255 - 1):  # 2 is on no curve point; the rest are not below p
            self.assertIs(verify(y.to_bytes(32, "little"), b"", IDENTITY_FORGERY), False)

    def test_unsound_input_never_reaches_the_library(self) -> None:
        seen = []
        key = mock.Mock(from_public_bytes=lambda data: seen.append(data) or mock.Mock())
        with mock.patch.dict(sys.modules, {LIBRARY: types.SimpleNamespace(Ed25519PublicKey=key)}):
            self.assertIs(verify(RFC[0][0], b"", bytes(64)), True)  # control: the stand-in accepts everything
            for public_key, signature in (((P + 3).to_bytes(32, "little"), bytes(64)), (RFC[0][0][:-1], bytes(64)),
                                          (RFC[0][0] + b"\0", bytes(64)), (RFC[0][0], bytes(63)),
                                          (RFC[0][0], bytes(65))):
                self.assertIs(verify(public_key, b"", signature), False)
        self.assertEqual(seen, [RFC[0][0]])

    def test_library_failure_refuses(self) -> None:
        class Panic(BaseException):
            """As pyo3's `PanicException`, which is not an `Exception`."""

        good = RFC[0]
        for error in (RuntimeError("x"), Panic("x")):
            key = mock.Mock(from_public_bytes=mock.Mock(side_effect=error))
            with mock.patch.dict(sys.modules, {LIBRARY: types.SimpleNamespace(Ed25519PublicKey=key)}):
                self.assertIs(verify(*good), False)
        for broken in (None, types.SimpleNamespace()):  # not importable; importable without the class
            with mock.patch.dict(sys.modules, {LIBRARY: broken}):
                self.assertIs(verify(*good), False)
        for stop in (KeyboardInterrupt, SystemExit):  # a stop request is not a verdict
            key = mock.Mock(from_public_bytes=mock.Mock(side_effect=stop))
            with mock.patch.dict(sys.modules, {LIBRARY: types.SimpleNamespace(Ed25519PublicKey=key)}), \
                    self.assertRaises(stop):
                verify(*good)

    def test_package_loads_without_the_library_and_the_verifier_refuses(self) -> None:
        code = ("import sys; sys.modules['cryptography'] = None\n"
                "import components.compliance.country_pack\n"
                "from components.compliance.country_pack.ed25519_verifier import Ed25519Verifier\n"
                "print(Ed25519Verifier().verify(*map(bytes.fromhex, sys.argv[1:])))")
        done = subprocess.run([sys.executable, "-B", "-c", code, *(part.hex() for part in RFC[1])], cwd=ROOT,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "False"), done.stderr)


class SharedVectorTests(VerifierCase):
    """CMP39-T07: the published digest and signatures, through the real verifier and `verify_record`."""

    def setUp(self) -> None:
        super().setUp()
        self.trust = self.trust_with(b64url_decode(KEY["publicKey"]))

    def trust_with(self, public_key: bytes):
        _write(self.tmp.name, "trusted_publish_keys.dev.json",
               {"v": 1, "keys": [{**KEY, "publicKey": _b64(public_key)}]})
        return load_publish_trust("dev", assertion_verifier=None, directory=Path(self.tmp.name))

    def check(self, token=RECORD["token"], **kwargs):
        return self.verify(record=json.loads(PAYLOAD), token=token, bundle=BUNDLE, verifier=Ed25519Verifier(),
                           index=json.loads(INDEX["payload"]), **kwargs)

    def refuses_signature(self, **kwargs) -> None:
        with self.assertRaises(PackStoreRefusal) as ctx:
            self.check(**kwargs)
        self.assertEqual((ctx.exception.code, ctx.exception.security), ("signature_invalid", True))

    def test_vectors_match_their_parts(self) -> None:
        for vector, domain, prefix in ((RECORD, RECORD_DOMAIN, "cpr1"), (INDEX, INDEX_DOMAIN, "cpi1")):
            payload = vector["payload"].encode()
            self.assertEqual(vector["domain"].encode(), domain)
            self.assertEqual(canonical_json(json.loads(payload)), payload)
            self.assertEqual(vector["token"].rsplit(".", 1)[0], f"{prefix}.{_b64(payload)}")
        schemas = [json.loads((ROOT / "contracts" / f"country-pack-{name}.schema.json").read_text(encoding="utf-8"))
                   for name in ("common", "index")]  # the record's contract is checked by `verify_record`
        registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas)
        Draft202012Validator(schemas[1], registry=registry).validate(json.loads(INDEX["payload"]))
        # ADR-0071 1.2 worked out here by hand, not with the verifier's own digest code
        files = [{"path": n, "sha256": "sha256:" + hashlib.sha256(d).hexdigest(), "size": len(d)}
                 for n, d in sorted(BUNDLE.contents.items())]
        body = {"countryCode": "SA", "files": files, "packId": "sa", "version": "0.2.0"}
        digest = hashlib.sha256(json.dumps(body, separators=(",", ":")).encode()).hexdigest()
        self.assertEqual(json.loads(PAYLOAD)["contentDigest"], "sha256:" + digest)
        self.assertTrue(any(not d.isascii() for d in BUNDLE.contents.values()))

    def test_record_vector_verifies(self) -> None:
        self.assertEqual(self.check(), json.loads(PAYLOAD))

    def test_index_vector_verifies(self) -> None:
        envelope = parse_envelope(INDEX["token"], "cpi1", "index_malformed")
        key = check_key(self.trust, envelope.body, index=True)
        check_signature(Ed25519Verifier(), key, INDEX_DOMAIN, envelope)
        with self.assertRaises(PackStoreRefusal) as ctx:
            check_signature(Ed25519Verifier(), key, RECORD_DOMAIN, envelope)
        self.assertEqual(ctx.exception.code, "signature_invalid")

    def test_changed_payload_or_signature_byte_refuses(self) -> None:
        prefix, payload, signature = RECORD["token"].split(".")
        changed = PAYLOAD.replace(b'"publishedAt":"2026-11-20T10:00:00Z"', b'"publishedAt":"2026-11-20T10:00:01Z"')
        self.assertEqual(sum(a != b for a, b in zip(PAYLOAD, changed, strict=True)), 1)
        self.refuses_signature(token=f"{prefix}.{_b64(changed)}.{signature}")
        raw = b64url_decode(signature)
        for at in (0, 31, 32, 63):
            self.refuses_signature(token=f"{prefix}.{payload}.{_b64(_flip(raw, at))}")

    def test_changed_domain_byte_or_index_domain_refuses(self) -> None:
        public_key, signature = b64url_decode(KEY["publicKey"]), b64url_decode(RECORD["token"].split(".")[2])
        self.assertIs(verify(public_key, RECORD_DOMAIN + PAYLOAD, signature), True)
        for at in range(len(RECORD_DOMAIN)):
            self.assertIs(verify(public_key, _flip(RECORD_DOMAIN, at) + PAYLOAD, signature), False)
        wrong = RECORD["wrongDomainToken"]
        self.assertIs(verify(public_key, INDEX_DOMAIN + PAYLOAD, b64url_decode(wrong.split(".")[2])), True)
        self.refuses_signature(token=wrong)

    def test_changed_or_small_order_key_refuses(self) -> None:
        public_key = b64url_decode(KEY["publicKey"])
        for at in (0, 15, 31):
            self.refuses_signature(trust=self.trust_with(_flip(public_key, at)))
        prefix, payload, _ = RECORD["token"].split(".")
        identity = (1).to_bytes(32, "little")
        self.assertTrue(_library_accepts(identity, RECORD_DOMAIN + PAYLOAD, IDENTITY_FORGERY))  # control
        with self.assertRaises(PackStoreRefusal) as ctx:
            self.trust_with(identity)
        self.assertEqual(ctx.exception.code, "trust_config_unavailable")
        # Past the loader, the verifier refuses it on its own.
        key = dataclasses.replace(self.trust.keys[KEY["kid"]], public_key=identity)
        self.refuses_signature(token=f"{prefix}.{payload}.{_b64(IDENTITY_FORGERY)}",
                               trust=dataclasses.replace(self.trust, keys={KEY["kid"]: key}))

    def test_missing_library_refuses_a_good_record(self) -> None:
        with mock.patch.dict(sys.modules, {LIBRARY: None}):
            self.refuses_signature()

    def test_vector_key_is_in_no_trust_file_and_no_private_key_is_shared(self) -> None:
        package = ROOT / "components" / "compliance" / "country_pack"
        for path in package.glob("trusted_publish_keys.*.json"):
            self.assertNotIn(KEY["publicKey"], path.read_text(encoding="utf-8"))
        self.assertEqual(set(KEY), set(_key("k", PK_ACTIVE)))
        self.assertEqual({f for v in VECTORS["rfc8032"]["vectors"] for f in v},
                         {"name", "publicKey", "message", "signature"})


if __name__ == "__main__":
    unittest.main()
