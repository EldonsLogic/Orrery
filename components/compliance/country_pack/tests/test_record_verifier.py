"""Signed pack record verifier and trust files (CMP-042; ADR-0071 tests CMP39-T*, named per test).

All keys are synthetic byte patterns; `FakeVerifier` stands in for ed25519 (HMAC-SHA512 keyed by the public
key) so that these tests can sign any record without a private key. It is a test double, never a signature
scheme; the real `Ed25519Verifier` is tested in `test_ed25519_verifier.py`.
"""

from __future__ import annotations

import base64
import copy
import dataclasses
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from components.compliance.country_pack.bundle import PackBundle, read_bundle
from components.compliance.country_pack.loader import validate_pack
from components.compliance.country_pack.record_verifier import (
    CODES, INDEX_DOMAIN, RECORD_DOMAIN, PackStoreRefusal, bundle_files, canonical_json, check_key, content_digest,
    is_digest, sha256_digest, verify_record)
from components.compliance.country_pack.trust_files import deployment_key_env, load_publish_trust, load_signers

PK_ACTIVE, PK_RETIRED, PK_REVOKED, PK_PROD = (bytes([n]) * 32 for n in (1, 2, 3, 4))
D1, D2, D3 = ("sha256:" + c * 64 for c in "123")
PACK = {"packId": "sa", "countryCode": "SA", "componentId": "country.sa", "version": "0.2.0"}
# Step 10 validates pack.json: the synthetic sample pack under PACK's identity, not marked testOnly.
SAMPLE_PACK = {**json.loads((Path(__file__).resolve().parent / "sample_packs" / "sa" / "0.1.0" / "pack.json")
                            .read_text(encoding="utf-8")), **PACK, "testOnly": False}
CERT = {"accountant": {"name": "Fictional Accountant One", "market": "SA", "signOffRef": "cert:sa:0.2.0:acct"},
        "founder": "eldon"}
BUNDLE = PackBundle(Path("synthetic"), {"pack.json": json.dumps(SAMPLE_PACK).encode(), "manifest.json": b'{"m": 1}\n',
                                        "evidence.json": json.dumps({"certification": CERT, "e": "\u0633"},
                                                                    ensure_ascii=False).encode() + b"\n"}, {})
FOUNDERS = {"eldonslogic": "eldon", "sayegh9": "partner"}
NOW = datetime(2026, 11, 20, 10, 0, 10, tzinfo=timezone.utc)
PREVIOUS = {"version": "0.1.0", "contentDigest": D1, "publishId": "01JD0000000000000000000001"}
FOUNDER_SIGNER = {"signerId": "staff:founder-a", "role": "founder", "founderLogin": "EldonsLogic",
                  "credentials": [{"credentialId": "synthetic-cred-founder", "publicKey": "AQID"}]}
ACCOUNTANT_SIGNER = {"signerId": "staff:acct-sa-01", "role": "market_accountant", "market": "SA",
                     "name": "Fictional Accountant One",
                     "credentials": [{"credentialId": "synthetic-cred-acct-1", "publicKey": "BAUG"}]}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _sign(public_key: bytes, message: bytes) -> bytes:
    return hmac.new(public_key, message, hashlib.sha512).digest()


class FakeVerifier:
    def verify(self, public_key: bytes, message: bytes, signature: bytes) -> bool:
        return hmac.compare_digest(_sign(public_key, message), signature)


def statement(record: dict) -> str:
    return sha256_digest(canonical_json({f: record[f] for f in ("packId", "version", "contentDigest", "diffDigest",
                                                                 "changeKind")}))


def _signoff(role: str, signer: str, digest: str = D2, **extra) -> dict:
    mfa = {"assertionRef": f"stepup:{signer}", "method": "totp", "authTime": "2026-11-20T09:13:30Z",
           "boundTo": {"signerId": signer, "statementDigest": digest}}
    return {"role": role, "signerId": signer, "signedAt": "2026-11-20T09:15:00Z", "statementDigest": digest,
            "mfa": mfa, **extra}


def _signoffs(digest: str) -> list:
    return [_signoff("market_accountant", "staff:acct-sa-01", digest, name="Fictional Accountant One", market="SA",
                     signOffRef="cert:sa:0.2.0:acct"),
            _signoff("founder", "staff:founder-a", digest, founderLogin="EldonsLogic")]


def _record(**over) -> dict:
    files = bundle_files(BUNDLE)[0]
    record = {"v": 1, "typ": "country_pack_version", "kid": "cpk-test-active", "keyEnv": "dev",
              "publishId": "01JD0000000000000000000002", "publishedAt": "2026-11-20T10:00:00Z",
              "publishedBy": "staff:founder-a", **PACK, "contentDigest": content_digest("SA", "sa", "0.2.0", files),
              "files": files, "predecessor": {"version": "0.1.0", "contentDigest": D1}, "supersedes": None,
              "changeKind": "scheduled", "followUp": {"required": False}, "diffDigest": D3,
              "evidenceRefs": [{"id": "evidence:sa:0.2.0:01", "sha256": D3}]}
    record["signOffs"] = _signoffs(statement(record))
    record.update(over)
    return record


def _token(record: dict, public: bytes = PK_ACTIVE, domain: bytes = RECORD_DOMAIN, payload: bytes | None = None,
           prefix: str = "cpr1") -> str:
    payload = canonical_json(record) if payload is None else payload
    return f"{prefix}.{_b64(payload)}.{_b64(_sign(public, domain + payload))}"


def _write(directory: str, name: str, body) -> Path:
    path = Path(directory) / name
    path.write_bytes(body if isinstance(body, bytes) else json.dumps(body).encode())
    return path


def _key(kid: str, public: bytes, status: str = "active", key_env: str = "dev") -> dict:
    return {"kid": kid, "keyEnv": key_env, "publicKey": _b64(public), "status": status}


class VerifierCase(unittest.TestCase):
    """Shared set-up: a dev trust file, the synthetic signer roster and `verify` with every input defaulted."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        _write(self.tmp.name, "trusted_publish_keys.dev.json", {"v": 1, "keys": [
            _key("cpk-test-active", PK_ACTIVE), _key("cpk-test-retired", PK_RETIRED, "retired"),
            _key("cpk-test-revoked", PK_REVOKED, "revoked")]})
        self.trust = load_publish_trust("dev", assertion_verifier=None, directory=Path(self.tmp.name))
        self.signers = self.roster([FOUNDER_SIGNER, ACCOUNTANT_SIGNER])

    def roster(self, signer_list: list):
        _write(self.tmp.name, "trusted_signers.json", {"v": 1, "signers": signer_list})
        return load_signers(directory=Path(self.tmp.name), founders=FOUNDERS)

    def verify(self, record=None, token=None, pin=None, entry=None, bundle=BUNDLE, trust=None, verifier=None,
               index=None, names=None, signers=None, founders=FOUNDERS, assertion=None, now=NOW,
               site_class="test"):
        record = _record() if record is None else record
        pin = {**{k: record[k] for k in ("countryCode", "packId", "version", "contentDigest", "publishId")},
               **(pin or {})}
        entry = {**{k: pin[k] for k in ("version", "contentDigest", "publishId")}, **(entry or {})}
        index = {"countryCode": pin["countryCode"], "published": [PREVIOUS, entry], "withdrawn": []} \
            if index is None else index  # the caller fetches the pin's country index (CMP-043)
        names = [*bundle.contents, *bundle.unreadable] if names is None else names
        return verify_record(_token(record) if token is None else token, trust=trust or self.trust,
                             signature_verifier=verifier or FakeVerifier(), pin=pin, index_entry=entry,
                             index=index, bundle=bundle, directory_names=names,
                             signers=self.signers if signers is None else signers,  # an empty roster is falsy
                             founders=founders, assertion_verifier=assertion, now=now, site_class=site_class)

    def refuses(self, code: str, **kwargs) -> PackStoreRefusal:
        with self.assertRaises(PackStoreRefusal) as ctx:
            self.verify(**kwargs)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    def _digest_of(self, contents: dict) -> tuple:
        files = bundle_files(PackBundle(Path("x"), contents, {}))[0]
        return files, content_digest("SA", "sa", "0.2.0", files)


class RecordVerifierTests(VerifierCase):
    @classmethod
    def setUpClass(cls) -> None:  # the pack schema and tz list are deployed code data, read once per process
        validate_pack(SAMPLE_PACK)

    def test_valid_record_passes_and_reads_no_file(self) -> None:  # baseline; verify reads no file (threat T10)
        with mock.patch("builtins.open", side_effect=AssertionError("file read")), \
                mock.patch("io.open", side_effect=AssertionError("file read")), \
                mock.patch.object(os, "open", side_effect=AssertionError("file read")):
            self.assertEqual(self.verify()["publishId"], "01JD0000000000000000000002")
        with self.assertRaises(PackStoreRefusal) as ctx:
            check_key(self.trust, {"kid": ["cpk-test-active"], "keyEnv": "dev"}, index=True)
        self.assertEqual(ctx.exception.code, "key_unknown")

    def test_refusal_codes_are_closed_and_flag_security(self) -> None:
        self.assertTrue(CODES["signature_invalid"] and CODES["trust_config_unavailable"])
        self.assertFalse(CODES["record_malformed"] or CODES["store_path_not_live"] or CODES["record_missing"])
        with self.assertRaises(ValueError):
            PackStoreRefusal("made_up_code", "x")

    def test_flipped_payload_or_signature_byte_refuses(self) -> None:  # CMP39-T02 (security flag; no event yet)
        payload = canonical_json(_record()).replace(D3[7:12].encode(), b"44444", 1)
        good = _token(_record()).split(".")
        sig = base64.urlsafe_b64decode(good[2] + "==")
        flipped = f"{good[0]}.{good[1]}.{_b64(bytes([sig[0] ^ 1]) + sig[1:])}"
        for token in (f"cpr1.{_b64(payload)}.{good[2]}", flipped):
            self.assertTrue(self.refuses("signature_invalid", token=token).security)

    def test_envelope_parse_is_strict(self) -> None:  # CMP39-T03
        good = canonical_json(_record())
        bad_payloads = [good.replace(b'"v":1', b'"v":1,"v":1'), good.replace(b'"v":1', b'"v":1.0'),
                        good.replace(b'"v":1', b'"v":1e0'), good.replace(b'"v":1', b'"v":-1'),
                        good.replace(b'"v":1', b'"v": 1'), canonical_json({**_record(), "x": 1}),
                        canonical_json({k: v for k, v in _record().items() if k != "diffDigest"}),
                        good.replace(b'"size":', b'"size":9007199254740992', 1), b"\xef\xbb\xbf" + good,
                        good[:-1] + b',"pad":"' + b"x" * 65536 + b'"}']
        tokens = [_token({}, payload=p) for p in bad_payloads]
        tokens += [_token(_record()) + "=", _token(_record()).replace(".", "..", 1), _token(_record())[:-2],
                   "cpr1." + _token(_record()).split(".", 1)[1].replace("-", "+"), _token(_record()).encode()]
        for token in tokens:
            self.assertFalse(self.refuses("record_malformed", token=token).security)
        # Canonical but with no `kid`: the key check now comes before the contract schema (Eldon, round 1).
        self.assertTrue(self.refuses("key_unknown", token=_token({}, payload=b'{"v":1}')).security)

    def test_unsigned_payload_never_reaches_the_schema(self) -> None:  # Eldon round 1; RULES 42 M1, M2
        calls = []
        schema = self.trust.record_schema

        class Spy:
            def iter_errors(self, instance):
                calls.append(instance)
                return schema.iter_errors(instance)

        spied = dataclasses.replace(self.trust, record_schema=Spy())
        self.verify(trust=spied)
        self.assertEqual(len(calls), 1)  # positive control: the spy is wired in
        calls.clear()
        one = _record(signOffs=_record()["signOffs"][:1])  # one sign-off: also a schema fault
        refs = [{"": n} for n in range(5000)]  # uniqueItems, no maxItems: costly for the schema to compare
        big, unknown = (canonical_json(_record(evidenceRefs=refs, **kid)) for kid in ({}, {"kid": "cpk-not-a-key"}))
        cases = [("key_wrong_environment", _token(_record(keyEnv="production"))),  # totp in production: schema fault
                 ("key_revoked", _token(dict(one, kid="cpk-test-revoked"), public=PK_REVOKED)),
                 ("signature_invalid", _token(one, public=PK_RETIRED)),
                 ("signature_invalid", f"cpr1.{_b64(big)}.{_b64(bytes(64))}"),
                 ("key_unknown", _token({}, payload=unknown))]
        for code, token in cases:
            self.assertTrue(self.refuses(code, token=token, trust=spied).security)
        self.assertEqual(calls, [])

    def test_verifier_error_or_non_true_result_refuses(self) -> None:  # RULES 42 M4: never fail open
        class Raising:
            def verify(self, public_key: bytes, message: bytes, signature: bytes) -> bool:
                raise RuntimeError("synthetic verifier failure")

        class Truthy:
            def verify(self, public_key: bytes, message: bytes, signature: bytes) -> bool:
                return 1  # type: ignore[return-value]

        for verifier in (Raising(), Truthy()):
            self.assertTrue(self.refuses("signature_invalid", verifier=verifier).security)

    def test_other_domain_or_record_type_does_not_verify(self) -> None:  # CMP39-T04
        for domain in (INDEX_DOMAIN, b"synthetic-other-grant-v1\n", b""):
            self.refuses("signature_invalid", token=_token(_record(), domain=domain))
        self.refuses("record_malformed", token=_token(_record(), domain=INDEX_DOMAIN, prefix="cpi1"))

    def test_changed_bundle_byte_refuses(self) -> None:  # CMP39-T05
        for name, data in BUNDLE.contents.items():
            changed = dict(BUNDLE.contents, **{name: data.replace(b"\n", b" \n") if data.endswith(b"\n")
                                               else data + b" "})
            self.refuses("content_digest_mismatch", bundle=PackBundle(Path("synthetic"), changed, {}))

    def test_file_set_is_closed(self) -> None:  # CMP39-T06, T26 partly: names in the bundle only (RULES 42 M3)
        contents = dict(BUNDLE.contents)
        bad = [dict(contents, **{"trusted_publish_keys.dev.json": b"{}"}), dict(contents, **{"lanes.json": b"{}"}),
               dict(contents, **{"product_choice_paths.json": b"{}"}),
               {k: v for k, v in contents.items() if k != "manifest.json"},
               dict(contents, **{"evidence.json": b"\xef\xbb\xbf{}"}), dict(contents, **{"strings.json": b""}),
               dict(contents, **{"manifest.json": b'{"a": 1, "a": 2}'})]
        for files in bad:
            self.assertTrue(self.refuses("file_set_invalid", bundle=PackBundle(Path("x"), files, {})).security)
        for name, data in contents.items():
            _write(self.tmp.name, name, data)
        os.symlink(Path(self.tmp.name) / "evidence.json", Path(self.tmp.name) / "strings.json")
        self.refuses("file_set_invalid", bundle=read_bundle(Path(self.tmp.name)))
        os.remove(Path(self.tmp.name) / "strings.json")
        os.mkdir(Path(self.tmp.name) / "strings.json")  # a directory where a file belongs
        self.refuses("file_set_invalid", bundle=read_bundle(Path(self.tmp.name)))

    def test_key_environment_and_unknown_keys(self) -> None:  # CMP39-T08
        self.refuses("key_wrong_environment", record=_record(keyEnv="staging"))
        with self.assertRaises(PackStoreRefusal) as ctx:  # the same rule for an index
            check_key(self.trust, {"kid": "cpk-test-active", "keyEnv": "staging"}, index=True)
        self.assertEqual(ctx.exception.code, "key_wrong_environment")
        _write(self.tmp.name, "trusted_publish_keys.production.json",
               {"v": 1, "keys": [_key("cpk-test-prod", PK_PROD, key_env="production")]})
        prod = load_publish_trust(None, assertion_verifier=object(), directory=Path(self.tmp.name))
        self.assertEqual(prod.key_env, "production")
        self.refuses("key_unknown", trust=prod, assertion=object())  # the dev kid is not in the production file

    def test_revoked_and_deny_listed_keys(self) -> None:  # CMP39-T09
        self.refuses("key_revoked", token=_token(_record(kid="cpk-test-revoked"), public=PK_REVOKED))
        deny = _write(self.tmp.name, "deny.json", {"v": 1, "revokedKids": ["cpk-test-active", "cpk-not-a-key"]})
        denied = load_publish_trust("dev", assertion_verifier=None, deny_list=deny, directory=Path(self.tmp.name))
        self.refuses("key_revoked", trust=denied)
        self.refuses("key_unknown", token=_token(_record(kid="cpk-not-a-key")), trust=denied)
        for trust, kid in ((self.trust, "cpk-test-revoked"), (denied, "cpk-test-active")):  # an index it signed
            with self.assertRaises(PackStoreRefusal) as ctx:
                check_key(trust, {"kid": kid, "keyEnv": "dev"}, index=True)
            self.assertEqual(ctx.exception.code, "key_revoked")

    def test_retired_key_verifies_listed_record_never_index(self) -> None:  # CMP39-T10
        record = _record(kid="cpk-test-retired")
        self.assertEqual(self.verify(record=record, token=_token(record, public=PK_RETIRED))["kid"], record["kid"])
        republish = _record(kid="cpk-test-retired", supersedes="01JD0000000000000000000001")
        self.refuses("key_retired", record=republish, token=_token(republish, public=PK_RETIRED))
        with self.assertRaises(PackStoreRefusal) as ctx:
            check_key(self.trust, {"kid": "cpk-test-retired", "keyEnv": "dev"}, index=True)
        self.assertEqual(ctx.exception.code, "key_retired")

    def test_pin_not_the_index_entry_refuses(self) -> None:  # CMP39-T12
        for field, value in (("contentDigest", D1), ("publishId", "01JD0000000000000000000009")):
            self.assertTrue(self.refuses("pin_digest_mismatch", entry={field: value}).security)
        self.refuses("content_digest_mismatch", pin={"contentDigest": D1}, entry={"contentDigest": D1})

    def test_record_identity(self) -> None:  # CMP39-T23 (identity half; predecessor half in the slice-2 file)
        for over in ({"countryCode": "AE"}, {"packId": "ae"}, {"version": "0.3.0"}):
            self.refuses("record_mismatch", pin=over)
        self.refuses("record_mismatch", record=_record(publishId="01JD0000000000000000000003"),
                     pin={"publishId": "01JD0000000000000000000002"})
        pack = dict(BUNDLE.contents, **{"pack.json": json.dumps({**PACK, "componentId": "country.ae"}).encode()})
        record = _record(**dict(zip(("files", "contentDigest"), self._digest_of(pack))))
        self.refuses("record_mismatch", record=record, bundle=PackBundle(Path("x"), pack, {}))

    def test_digest_format_and_canonical_vectors(self) -> None:  # CMP39-T42
        for bad in (D1.upper(), D1[7:], D1[:-1], "sha256:" + "g" * 64, D1 + "\n"):
            self.assertFalse(is_digest(bad))
            self.refuses("record_malformed", record=_record(diffDigest=bad))
        # An Arabic-Indic digit passes the contract's `\d` pattern, never the verifier's ASCII version rule.
        self.refuses("record_malformed", record=_record(version="0.1٢.0"))
        self.refuses("record_malformed", record=_record(predecessor={"version": "0.1٢.0", "contentDigest": D1}))
        vector = {"דּ": 2, "\U0001f600": [True, None, "é\x1f\n"], "a": 0}
        self.assertEqual(canonical_json(vector),
                         '{"a":0,"\U0001f600":[true,null,"é\\u001f\\n"],"דּ":2}'.encode())
        for bad in ({"x": 1.0}, {"x": -1}, {"x": 1 << 53}, {"x": "\ud800"}, {1: 2}):
            self.assertRaises(ValueError, canonical_json, bad)


class TrustFileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def load(self, keys, env="dev", verifier=None, **kwargs):
        _write(self.tmp.name, f"trusted_publish_keys.{env}.json", keys)
        return load_publish_trust(env, assertion_verifier=verifier, directory=self.dir, **kwargs)

    def assertCode(self, code: str, fn, *args, **kwargs) -> None:
        with self.assertRaises(PackStoreRefusal) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)

    def test_deployment_key_env_fails_closed(self) -> None:
        for value in (None, "", "Production", "prod", "DEV", 1):
            self.assertEqual(deployment_key_env(value), "production")
        self.assertEqual(deployment_key_env("staging"), "staging")

    def test_unusable_trust_data_refuses(self) -> None:  # CMP39-T43 (security flag; no event yet)
        good = _key("cpk-a", PK_ACTIVE)
        for keys in ({"v": 1, "keys": [good, good]}, {"v": 1, "keys": [dict(good, status="paused")]},
                     {"v": 1, "keys": [dict(good, publicKey=_b64(PK_ACTIVE[:31]))]}, {"v": True, "keys": []},
                     {"v": 1, "keys": [dict(good, extra=1)]}, {"v": 1, "keys": [good, _key("cpk-b", PK_ACTIVE)]},
                     b"\xef\xbb\xbf" + json.dumps({"v": 1, "keys": []}).encode()):
            self.assertCode("trust_config_unavailable", self.load, keys)
        self.assertCode("trust_config_unavailable", load_publish_trust, "staging", assertion_verifier=None,
                        directory=self.dir)  # no staging file
        self.assertCode("trust_config_unavailable", self.load, {"v": 1, "keys": []},
                        deny_list=self.dir / "missing.json")
        for entry in ("cpk-a ", 1):  # a mistyped deny-list entry must not be ignored (RULES 42 L2)
            deny = _write(self.tmp.name, "deny.json", {"v": 1, "revokedKids": [entry]})
            self.assertCode("trust_config_unavailable", self.load, {"v": 1, "keys": [good]}, deny_list=deny)
        self.assertCode("trust_config_unavailable", self.load, {"v": 1, "keys": []}, contracts=self.dir)
        self.assertCode("trust_config_unavailable", load_signers, directory=self.dir, founders=FOUNDERS)

    def test_unsound_publish_key_refuses(self) -> None:  # small-order or non-canonical (#854 review L1)
        p = 2**255 - 19
        for number in (0, 1, p - 1, 1 << 255, p, p + 1, p + 3, 2**255 - 1):  # p + 3 is non-canonical only
            for status in ("active", "retired", "revoked"):
                with self.subTest(number=hex(number), status=status):
                    entry = _key("cpk-a", number.to_bytes(32, "little"), status)
                    self.assertCode("trust_config_unavailable", self.load, {"v": 1, "keys": [entry]})
        # An all-zero placeholder is not an active production key.
        placeholder = _key("cpk-p", bytes(32), key_env="production")
        self.assertCode("trust_config_unavailable", self.load, {"v": 1, "keys": [placeholder]}, env="production",
                        verifier=object())

    def test_foreign_entry_and_production_without_key_or_verifier(self) -> None:  # CMP39-T47
        self.assertCode("trust_config_unavailable", self.load, {"v": 1, "keys": [_key("cpk-a", PK_ACTIVE)]},
                        env="production", verifier=object())
        prod = [_key("cpk-p", PK_PROD, key_env="production")]
        self.assertCode("store_path_not_live", self.load, {"v": 1, "keys": prod}, env="production")
        retired = [_key("cpk-p", PK_PROD, "retired", key_env="production")]
        self.assertCode("store_path_not_live", self.load, {"v": 1, "keys": retired}, env="production",
                        verifier=object())
        self.assertEqual(set(self.load({"v": 1, "keys": prod}, env="production", verifier=object()).keys), {"cpk-p"})
        # The shipped production file holds no key until CMP-045 (ADR-0071 1.7, 1.8).
        self.assertCode("store_path_not_live", load_publish_trust, "production", assertion_verifier=object())

    def test_signer_roster(self) -> None:  # CMP39-T38 (signer-file clause only)
        founder = {"signerId": "staff:founder-a", "role": "founder", "founderLogin": "EldonsLogic",
                   "credentials": [{"credentialId": _b64(b"synthetic-cred-1"), "publicKey": _b64(PK_PROD)}]}
        accountant = {"signerId": "staff:acct-sa-01", "role": "market_accountant", "market": "SA",
                      "name": "Fictional Accountant One", "credentials": []}
        _write(self.tmp.name, "trusted_signers.json", {"v": 1, "signers": [founder, accountant]})
        signers = load_signers(directory=self.dir, founders=FOUNDERS)
        self.assertEqual(signers["staff:founder-a"].founder_login, "EldonsLogic")
        self.assertEqual(signers["staff:acct-sa-01"].market, "SA")
        bad = [[founder, founder], [founder, dict(founder, signerId="staff:founder-b", founderLogin="eldonslogic",
                                                   credentials=[])],
               [dict(founder, founderLogin="someone-else")], [dict(accountant, market="FR")],
               [dict(accountant, role="auditor")], [dict(accountant, name=" ")], [dict(accountant, extra=1)],
               [founder, dict(accountant, credentials=copy.deepcopy(founder["credentials"]))]]
        for signer_list in bad:
            _write(self.tmp.name, "trusted_signers.json", {"v": 1, "signers": signer_list})
            self.assertCode("trust_config_unavailable", load_signers, directory=self.dir, founders=FOUNDERS)


if __name__ == "__main__":
    unittest.main()
