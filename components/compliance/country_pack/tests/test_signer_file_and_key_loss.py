"""The shipped signer file (CMP-042; ADR-0071 1.7, 1.9) and loads after the publish key is lost (CMP39-T11)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import unittest
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from components.compliance.country_pack import trust_files
from components.compliance.country_pack.bundle import read_bundle
from components.compliance.country_pack.ed25519_verifier import Ed25519Verifier
from components.compliance.country_pack.record_verifier import (
    INDEX_DOMAIN, PackStoreRefusal, check_key, check_signature, parse_envelope)
from components.compliance.country_pack.tests.test_record_verifier import (
    PK_PROD, VerifierCase, _key, _record, _token, _write)
from components.compliance.country_pack.trust_files import load_publish_trust, load_signers

VECTORS = json.loads((Path(__file__).resolve().parent / "vectors" / "signed_record_vectors.json")
                     .read_text(encoding="utf-8"))
RECORD, INDEX, KEY = VECTORS["record"], VECTORS["index"], VECTORS["key"]


class ShippedSignerFileTests(VerifierCase):
    """The file ships with no signer: only founders may name real people, by a reviewed PR (ADR-0071 1.7). That PR
    changes `test_parses_and_names_nobody` on purpose."""

    def test_parses_and_names_nobody(self) -> None:
        self.assertEqual(dict(load_signers()), {})  # the real file and the real founders map
        raw = (trust_files.HERE / "trusted_signers.json").read_bytes()
        self.assertEqual(json.loads(raw), {"v": 1, "signers": []})

    def test_every_signed_off_record_refuses(self) -> None:
        shipped = load_signers()
        self.verify()  # control: the same record passes with the synthetic roster
        self.assertTrue(self.refuses("signoff_signer_unknown", signers=shipped).security)
        for login in ("EldonsLogic", "sayegh9"):  # a founder login from the founders map does not help either
            record = _record(publishedBy=login)
            record["signOffs"][1].update(signerId=login, founderLogin=login)
            self.refuses("signoff_signer_unknown", record=record, signers=shipped)

    def test_every_production_record_refuses_even_with_accepted_assertions(self) -> None:
        _write(self.tmp.name, "trusted_publish_keys.production.json",
               {"v": 1, "keys": [_key("cpk-test-prod", PK_PROD, key_env="production")]})
        accepting = mock.Mock(verify=mock.Mock(return_value=True))
        prod = load_publish_trust("production", assertion_verifier=accepting, directory=Path(self.tmp.name))
        record = _record(kid="cpk-test-prod", keyEnv="production")
        for off, credential in zip(record["signOffs"], ("synthetic-cred-acct-1", "synthetic-cred-founder")):
            off["mfa"]["method"] = "webauthn"
            off["signerSignature"] = {"format": "webauthn.get.v1", "credentialId": credential,
                                      "authenticatorData": "A" * 49, "clientDataJSON": "B" * 16, "signature": "C" * 16}
        case = {"record": record, "token": _token(record, public=PK_PROD), "trust": prod, "assertion": accepting}
        self.verify(**case)  # control
        self.assertEqual(accepting.verify.call_count, 2)
        self.refuses("signoff_signer_unknown", signers=load_signers(), **case)
        self.assertEqual(accepting.verify.call_count, 2)


class KeyLossTests(VerifierCase):
    """CMP39-T11 (threat T07) for the verifier: the private half of the vectors' key was discarded when they were
    made, so these are published versions whose key is lost. The five usual calls that make or read a private key
    raise here; other library paths are not patched. The whole store load is CMP-043's."""

    def setUp(self) -> None:
        super().setUp()
        self.dir = Path(self.tmp.name)
        self.pack = self.dir / "sa" / "0.2.0"
        self.pack.mkdir(parents=True)
        for name, text in RECORD["bundle"].items():
            _write(str(self.pack), name, text.encode())
        self.publish_keys([KEY])
        gone = mock.Mock(side_effect=AssertionError("a load asked for a private key"))
        for owner, name in ((ed25519.Ed25519PrivateKey, "generate"), (ed25519.Ed25519PrivateKey, "from_private_bytes"),
                            (serialization, "load_pem_private_key"), (serialization, "load_der_private_key"),
                            (serialization, "load_ssh_private_key")):
            patcher = mock.patch.object(owner, name, gone)
            patcher.start()
            self.addCleanup(patcher.stop)

    def publish_keys(self, keys: list) -> None:
        _write(self.tmp.name, "trusted_publish_keys.dev.json", {"v": 1, "keys": keys})

    def load(self) -> dict:
        """One load from files only, as a new process does it: trust file, signed index, bundle, signed record."""
        trust = load_publish_trust("dev", assertion_verifier=None, directory=self.dir)
        index = parse_envelope(INDEX["token"], "cpi1", "index_malformed")
        check_signature(Ed25519Verifier(), check_key(trust, index.body, index=True), INDEX_DOMAIN, index)
        return self.verify(record=json.loads(RECORD["payload"]), token=RECORD["token"], trust=trust,
                           verifier=Ed25519Verifier(), index=index.body, bundle=read_bundle(self.pack),
                           names=os.listdir(self.pack))

    def test_published_version_still_loads_with_the_private_key_gone(self) -> None:
        with self.assertRaises(AssertionError):  # control: no private key can be made or read here
            ed25519.Ed25519PrivateKey.generate()
        self.assertEqual(set(KEY), {"kid", "keyEnv", "publicKey", "status"})  # only the public half is trusted data
        for _ in range(2):
            self.assertEqual(self.load(), json.loads(RECORD["payload"]))

    def test_load_rests_on_the_public_key_in_the_trust_file(self) -> None:
        # So a lost key's entry stays: dropping it, or revoking it as for a stolen key, stops every load.
        for keys, code in (([], "key_unknown"), ([dict(KEY, status="revoked")], "key_revoked")):
            self.publish_keys(keys)
            with self.assertRaises(PackStoreRefusal) as ctx:
                self.load()
            self.assertEqual(ctx.exception.code, code)


if __name__ == "__main__":
    unittest.main()
