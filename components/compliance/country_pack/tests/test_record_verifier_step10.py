"""Step 10 of the signed store path (CMP-042; ADR-0071 item 2 row 10, CMP39-T25 second half).

`validate_pack` and the existing go-live gate run on the verified in-memory bundle; their messages travel in
`.errors` of `go_live_refused`, equal to the directory loader's for the same bytes. All data is synthetic.
"""

from __future__ import annotations

import builtins
import copy
import dataclasses
import io
import json
import os
from pathlib import Path
import unittest
from unittest import mock

from components.compliance.country_pack import record_verifier
from components.compliance.country_pack.bundle import read_bundle
from components.compliance.country_pack.loader import (SCHEMA_PATH, CountryPackError, PackValidationError,
                                                       load_country_pack, validate_pack)
from components.compliance.country_pack.record_verifier import (PackStoreRefusal, bundle_files, content_digest,
                                                                verify_record)
from components.compliance.country_pack.tests.test_country_pack_go_live_gate import _PermissiveStr
from components.compliance.country_pack.tests.test_record_verifier import (
    CERT, NOW, SAMPLE_PACK, FakeVerifier, VerifierCase, _record, _signoffs, _token, statement)

MANIFEST = {
    "id": "country.sa", "version": "0.2.0", "kind": "rigid", "name": {"ar": "اختبار", "en": "Synthetic pack"},
    "description": "Synthetic certification fixture only.",
    "provides": [{"capability": "country.sa.pack_metadata",
                  "artifacts": [{"type": "function", "ref": "synthetic_loader"}]}],
    "requires": [], "parameters": [],
    "tests": [{"id": "synthetic_test", "kind": "unit", "path": "synthetic_test.py", "blocking": True}],
    "certification": {"level": "certified", "reviewedBy": ["sayegh9"], "certifiedAt": "2026-01-01T00:00:00Z",
                      "evidence": [{"kind": "review", "ref": "synthetic-review"}], "touchesLedgerOrTax": True},
    "engineCompatibility": {"adapter": "change_engine", "engineRange": ">=0.1.0 <1.0.0"},
    "licence": {"spdx": "LicenseRef-Proprietary"}, "owner": {"github": "EldonsLogic"},
}
EVIDENCE = {
    "packId": "sa", "version": "0.2.0", "certification": CERT,
    "facts": [{"paths": ["countryCode", "packId", "componentId", "version", "coaTemplate", "tax", "eInvoicing",
                         "formats", "payrollHooks", "printFormats", "localeDefaults.holidays.calendarRef",
                         "localeDefaults.currency"],
               "status": "VERIFIED-OFFICIAL", "claim": "Synthetic evidence fixture only.",
               "sources": [{"url": "https://example.org/synthetic", "accessed": "2026-01-01"}]}],
}
CERTIFIED = {"status": "certified", "evidenceStatus": "verified_official"}
SITE_CLASSES = ("sandbox", "test", "production")


class Step10Tests(VerifierCase):
    @classmethod
    def setUpClass(cls) -> None:  # the pack schema and tz list are deployed code data, read once per process
        validate_pack(SAMPLE_PACK)

    def bundle(self, pack_over=None, manifest=MANIFEST):
        """Write the version to `<tmp>/sa/0.2.0` and read it, so the directory loader sees the same bytes."""
        pack = {**copy.deepcopy(SAMPLE_PACK), **CERTIFIED, **(pack_over or {})}
        directory = Path(self.tmp.name) / "sa" / "0.2.0"
        directory.mkdir(parents=True, exist_ok=True)
        for name, body in (("pack.json", pack), ("manifest.json", manifest), ("evidence.json", EVIDENCE)):
            (directory / name).write_bytes(json.dumps(body, ensure_ascii=False).encode())
        return read_bundle(directory)

    def run10(self, bundle, site_class="production", record=None):
        """`verify` with a record signed over `bundle` (dev keys; step 1's site class check is CMP-044's)."""
        if record is None:
            files = bundle_files(bundle)[0]
            record = _record(files=files, contentDigest=content_digest("SA", "sa", "0.2.0", files))
            record["signOffs"] = _signoffs(statement(record))
        return self.verify(record=record, bundle=bundle, site_class=site_class)

    def refused(self, bundle, site_class="production") -> PackStoreRefusal:
        with self.assertRaises(PackStoreRefusal) as ctx:
            self.run10(bundle, site_class)
        refusal = ctx.exception
        self.assertEqual((refusal.code, str(refusal)),
                         ("go_live_refused", "go_live_refused: the pack fails validation or the go-live gate"))
        self.assertFalse(refusal.security)
        self.assertIsNone(refusal.__cause__)
        self.assertIsNone(refusal.__context__)  # no pack text rides along on the exception chain
        return refusal

    def loader_errors(self, site_class="production") -> list:
        with self.assertRaises(PackValidationError) as ctx:
            load_country_pack("SA", Path(self.tmp.name), version="0.2.0", environment=site_class)
        return ctx.exception.errors

    def test_certified_pack_passes_in_every_site_class(self) -> None:
        bundle = self.bundle()
        for site_class in SITE_CLASSES:
            self.assertEqual(self.run10(bundle, site_class)["version"], "0.2.0")

    def test_gate_reasons_equal_the_directory_loader(self) -> None:  # CMP39-T25 on a signed bundle
        cases = [({"status": "tested"}, MANIFEST), ({"evidenceStatus": "unverified"}, MANIFEST),
                 ({}, {**MANIFEST, "certification": {**MANIFEST["certification"], "reviewedBy": []}})]
        for pack_over, manifest in cases:
            with self.subTest(pack=pack_over):
                bundle = self.bundle(pack_over, manifest)
                errors = self.refused(bundle).errors
                self.assertTrue(errors)
                self.assertEqual(errors, self.loader_errors())
                for site_class in ("sandbox", "test"):  # the gate is production only, as in the loader
                    self.assertEqual(self.run10(bundle, site_class)["version"], "0.2.0")

    def test_schema_invalid_pack_refuses_in_every_site_class(self) -> None:
        bundle = self.bundle({"status": "bogus", "formats": "x"})
        expected = validate_pack(json.loads(bundle.contents["pack.json"]))
        self.assertEqual(len(expected), 2)
        for site_class in SITE_CLASSES:
            self.assertEqual(self.refused(bundle, site_class).errors, expected)
            self.assertEqual(self.loader_errors(site_class), expected)

    def test_test_only_pack_refuses_in_every_site_class(self) -> None:  # fail closed; founder question open
        bundle = self.bundle({"testOnly": True})
        sentence = ["Country pack SA@0.2.0 is marked testOnly=true and cannot be used in production"]
        for site_class in SITE_CLASSES:
            self.assertEqual(self.refused(bundle, site_class).errors, sentence)
        self.assertEqual(self.loader_errors(), sentence)

    def test_too_deep_nesting_refuses_never_crashes(self) -> None:
        bundle, deep = self.bundle(), ["Country pack SA@0.2.0 is nested too deeply"]
        for target in ("validate_pack_or_raise", "_check_go_live"):
            with self.subTest(target=target), mock.patch.object(record_verifier, target, side_effect=RecursionError):
                self.assertEqual(self.refused(bundle).errors, deep)

    def test_site_class_is_required_and_checked_before_any_crypto(self) -> None:
        class Spy(FakeVerifier):
            calls = 0

            def verify(self, *args):
                Spy.calls += 1
                return super().verify(*args)

        bundle = self.bundle()
        for bad in ("staging", "dev", "Production", None, _PermissiveStr("production")):
            with self.subTest(site_class=bad), self.assertRaises(TypeError) as ctx:
                self.verify(bundle=bundle, verifier=Spy(), site_class=bad)
            self.assertNotIsInstance(ctx.exception, CountryPackError)  # a caller bug, never a store refusal
            self.assertEqual(str(ctx.exception), "site_class must be sandbox, test or production")
        self.assertEqual(Spy.calls, 0)
        with self.assertRaises(TypeError):  # no default: a caller can never skip the gate by leaving it out
            verify_record(_token(_record()), trust=self.trust, signature_verifier=Spy(), pin={}, index_entry={},
                          index={}, bundle=bundle, directory_names=[], signers=self.signers, founders={},
                          assertion_verifier=None, now=NOW)

    def test_step_10_runs_only_after_steps_8_and_9(self) -> None:
        bundle = self.bundle({"status": "bogus"})
        files = bundle_files(bundle)[0]
        record = _record(files=files, contentDigest=content_digest("SA", "sa", "0.2.0", files))
        record["signOffs"] = _signoffs(statement(record))
        record["signOffs"][0]["market"] = "AE"  # step 9 fails before step 10 sees the invalid pack
        with self.assertRaises(PackStoreRefusal) as ctx:
            self.run10(bundle, record=record)
        self.assertEqual(ctx.exception.code, "signoff_signer_unknown")
        self.refuses("content_digest_mismatch", bundle=bundle, site_class="production")  # signed over BUNDLE

    def test_no_pack_file_is_read(self) -> None:  # threat T10: step 10 reads the in-memory bundle only
        bundle, opened = self.bundle({"status": "tested"}), []
        real = {"builtins": builtins.open, "io": io.open, "os": os.open}

        def spy(kind):
            def opener(file, *args, **kwargs):
                opened.append(Path(os.fsdecode(file)).resolve())
                return real[kind](file, *args, **kwargs)
            return opener

        with mock.patch("builtins.open", spy("builtins")), mock.patch("io.open", spy("io")), \
                mock.patch.object(os, "open", spy("os")):
            self.refused(bundle)
            SCHEMA_PATH.read_bytes()  # proves the spy records reads
        self.assertFalse([path for path in opened if bundle.directory.resolve() in (path, *path.parents)])
        self.assertIn(SCHEMA_PATH.resolve(), opened)

    def test_any_other_gate_error_refuses(self) -> None:  # fail closed, never a crash; the class name is the hint
        bundle = self.bundle()
        with mock.patch.object(record_verifier, "_check_go_live", side_effect=KeyError("pack text")):
            self.assertEqual(self.refused(bundle).errors, ["the go-live gate could not run (KeyError)"])
        manifest = {**MANIFEST, "requires": [{"component": "synthetic.provider", "versionRange": ">=0.1.0"}]}
        bundle = dataclasses.replace(self.bundle(manifest=manifest), directory=Path("x"))  # no parents[1]
        self.assertEqual(self.refused(bundle).errors, ["the go-live gate could not run (IndexError)"])

    def test_pack_too_deep_to_copy_refuses_as_the_loader_does(self) -> None:  # review M1, real nesting, no patch
        deep: object = "leaf"
        for _ in range(600):
            deep = {"n": deep}
        locale = copy.deepcopy(SAMPLE_PACK["localeDefaults"])
        locale["holidays"]["announcedDates"] = [{"synthetic": deep}]  # free-form objects in the schema
        bundle = self.bundle({"localeDefaults": locale})
        self.assertEqual(validate_pack(json.loads(bundle.contents["pack.json"])), [])  # the copy refuses, not schema
        sentence = ["Country pack SA@0.2.0 is nested too deeply"]
        for site_class in SITE_CLASSES:
            with self.subTest(site_class=site_class):
                self.assertEqual(self.refused(bundle, site_class).errors, sentence)
                self.assertEqual(self.loader_errors(site_class), sentence)

if __name__ == "__main__":
    unittest.main()
