"""The shared canonical JSON vectors (CMP-042; ADR-0071 1.2; CMP39-T42, with CMP39-T07). The expected bytes were worked
out from RFC 8785 outside this repo, never with `canonical_json`. No signature, so no `cryptography` is needed."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any, Callable
import unittest

from components.compliance.country_pack.record_verifier import (
    PackStoreRefusal, canonical_json, parse_envelope, sha256_digest)
from components.compliance.country_pack.strict_json import loads_strict

VECTORS = json.loads((Path(__file__).resolve().parent / "vectors" / "signed_record_vectors.json")
                     .read_text(encoding="utf-8"))["jcs"]["vectors"]
SORT, ARABIC, ESCAPES = (vector["name"] for vector in VECTORS)


def _failing(canoniser: Callable[[Any], bytes]) -> set[str]:
    """The vectors whose published bytes or digest `canoniser` does not give."""
    made = {v["name"]: canoniser(loads_strict(v["input"])) for v in VECTORS}
    return {v["name"] for v in VECTORS
            if made[v["name"]].hex() != v["canonicalHex"] or sha256_digest(made[v["name"]]) != v["sha256"]}


def _escaping(value: Any) -> bytes:
    """Wrong on purpose: the right key order, but non-ASCII text written as `\\u` escapes."""
    return json.dumps(json.loads(canonical_json(value)), separators=(",", ":")).encode()


def _code_point_order(value: Any) -> bytes:
    """Wrong on purpose: raw UTF-8 text, but keys in code point order, as Python's `sort_keys` gives."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


class JcsVectorTests(unittest.TestCase):
    def test_canonical_json_gives_the_published_bytes_and_digests(self) -> None:
        self.assertEqual(_failing(canonical_json), set())

    def test_wrong_canonisers_fail_the_vectors(self) -> None:
        self.assertEqual(_failing(_escaping), {SORT, ARABIC, ESCAPES})
        self.assertEqual(_failing(_code_point_order), {SORT})

    def test_envelope_accepts_only_the_published_bytes(self) -> None:
        def parse(payload: bytes) -> bytes:
            encoded = (base64.urlsafe_b64encode(part).rstrip(b"=").decode() for part in (payload, bytes(64)))
            return parse_envelope(".".join(("cpr1", *encoded))).payload

        for vector in VECTORS:
            value, expected = loads_strict(vector["input"]), bytes.fromhex(vector["canonicalHex"])
            self.assertEqual(parse(expected), expected)
            for wrong in {vector["input"].encode(), _escaping(value), _code_point_order(value)} - {expected}:
                with self.subTest(vector=vector["name"], wrong=wrong), self.assertRaises(PackStoreRefusal) as ctx:
                    parse(wrong)
                self.assertEqual(ctx.exception.code, "record_malformed")


if __name__ == "__main__":
    unittest.main()
