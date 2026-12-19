"""Signed pack record verifier, slice 2 (CMP-042; ADR-0071 item 2 steps 7 to 9, CMP39-T* named per test).

Fixtures and the fake verifier come from `test_record_verifier`; every key and signer is synthetic.
"""

from __future__ import annotations

from collections import deque
import copy
import dataclasses
import json
from pathlib import Path
import unittest

from components.compliance.country_pack.bundle import PackBundle
from components.compliance.country_pack.record_verifier import semver_key
from components.compliance.country_pack.tests.test_record_verifier import (
    ACCOUNTANT_SIGNER, BUNDLE, CERT, D1, D3, FOUNDER_SIGNER, NOW, PK_PROD, PREVIOUS, VerifierCase, _key,
    _record, _signoffs, _token, _write, statement)
from components.compliance.country_pack.trust_files import load_publish_trust

ASSERTION = {"format": "webauthn.get.v1", "credentialId": "synthetic-cred-acct-1", "authenticatorData": "A" * 49,
             "clientDataJSON": "B" * 16, "signature": "C" * 16}


def _with(record: dict, index: int, **changes) -> dict:
    """The record with sign-off `index` (0 accountant, 1 founder) changed; dotted keys reach into `mfa`."""
    record = copy.deepcopy(record)
    for key, value in changes.items():
        target, *rest = key.split(".")
        holder = record["signOffs"][index] if not rest else record["signOffs"][index][target]
        name = rest[-1] if rest else target
        if value is None:
            holder.pop(name)
        else:
            holder[name] = value
    return record


def _evidence(**cert) -> PackBundle:
    evidence = json.dumps({"certification": {**CERT, **cert}}).encode()
    return PackBundle(Path("x"), dict(BUNDLE.contents, **{"evidence.json": evidence}), {})


class Accepting:
    def __init__(self, result=True):
        self.calls, self.result = [], result

    def verify(self, credentials, statement_digest, signer_signature):
        self.calls.append((credentials[0], statement_digest, signer_signature["credentialId"]))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class SignOffAndLineageTests(VerifierCase):
    def refuses_record(self, code: str, record: dict, **kwargs) -> None:
        if "bundle" in kwargs:  # rebind the record to the changed bundle so only step 9 can refuse
            files, digest = self._digest_of(dict(kwargs["bundle"].contents))
            record = dict(record, files=files, contentDigest=digest)
            record["signOffs"] = copy.deepcopy(record["signOffs"])
            for o in record["signOffs"]:
                o["statementDigest"] = o["mfa"]["boundTo"]["statementDigest"] = statement(record)
        self.assertTrue(self.refuses(code, record=record, **kwargs).security)

    def test_directory_names_are_closed(self) -> None:  # CMP39-T06, T26 in full (RULES 42 M3)
        names = list(BUNDLE.contents)
        for bad in (names + ["lanes.json"], names + ["trusted_publish_keys.dev.json"], names + ["strings.json"],
                    names + ["sub"], names[:-1], names + [names[0]], [*names[:-1], 7], "pack.json", 5, iter([None])):
            self.assertTrue(self.refuses("file_set_invalid", names=bad).security)
        self.verify(names=tuple(reversed(names)))

    def test_predecessor_and_supersedes(self) -> None:  # CMP39-T23 (predecessor half)
        for version in ("0.2.0", "0.3.0", "0.2.0+build"):
            pred = {"version": version, "contentDigest": D1}
            self.refuses("predecessor_invalid", record=_record(predecessor=pred))
        for listing in ("published", "withdrawn"):
            index = {"countryCode": "SA", "published": [], "withdrawn": [],
                     listing: [dict(PREVIOUS, contentDigest=D3)]}
            index["published"] = index["published"] + [{k: _record()[k] for k in ("version", "contentDigest",
                                                                                   "publishId")}]
            self.refuses("predecessor_invalid", index=index)
            plus = _record(predecessor={"version": "0.1.0+other", "contentDigest": D1})
            self.refuses("predecessor_invalid", record=plus, index=index)  # same precedence, same lookup
        self.verify(record=_record(predecessor=None))
        # #817 item 2: a non-null predecessor must be listed (published or withdrawn) with the same digest
        self.refuses("predecessor_invalid", record=_record(predecessor={"version": "0.0.9", "contentDigest": D3}))
        entry = {k: _record()[k] for k in ("version", "contentDigest", "publishId")}
        self.verify(index={"countryCode": "SA", "published": [entry], "withdrawn": [dict(PREVIOUS, reasonRef="r:1")]})
        other = {"version": "0.1.0+other", "contentDigest": D3, "reasonRef": "r:1"}  # same precedence, other digest
        self.refuses("predecessor_invalid", index={"countryCode": "SA", "published": [PREVIOUS, entry],
                                                   "withdrawn": [other]})
        self.assertTrue(self.refuses("record_mismatch",
                                     record=_record(supersedes="01JD0000000000000000000002")).security)
        self.verify(record=_record(supersedes="01JD0000000000000000000001"))
        entry = {k: _record()[k] for k in ("version", "contentDigest", "publishId")}
        for index in ({"published": [entry]}, {"published": [entry, {"version": "01.0.0", "contentDigest": D1}],
                                               "withdrawn": []}, {"published": "x", "withdrawn": []},
                      {"published": [entry, {"version": "0.1.0", "contentDigest": "D1"}], "withdrawn": []}):
            self.refuses("index_malformed", index=dict(index, countryCode="SA"))
        # RULES 42 #817 L4: a predecessor of the record's own version with its own (listed) digest
        own = _record(predecessor={"version": "0.2.0", "contentDigest": _record()["contentDigest"]})
        self.refuses("predecessor_invalid", record=own)

    def test_pin_listed_in_index(self) -> None:  # step 5 defence in depth (RULES 42 #817 L1; choice (j))
        entry = {k: _record()[k] for k in ("version", "contentDigest", "publishId")}
        base = {"countryCode": "SA", "published": [PREVIOUS, entry], "withdrawn": []}
        self.verify(index=base)
        for index in (dict(base, countryCode="AE"), {k: v for k, v in base.items() if k != "countryCode"},
                      dict(base, withdrawn=None), dict(base, published=[PREVIOUS, entry, "x"]),
                      dict(base, withdrawn=[{"version": "1.0.0-01", "contentDigest": D1, "reasonRef": "r:1"}])):
            self.refuses("index_malformed", index=index)
        for published in ([PREVIOUS], [PREVIOUS, dict(entry, contentDigest=D1)],
                          [PREVIOUS, dict(entry, publishId="01JD0000000000000000000009")]):
            self.assertTrue(self.refuses("pin_digest_mismatch", index=dict(base, published=published)).security)
        for version in ("0.2.0", "0.2.0+other"):  # by precedence, so build metadata cannot dodge the lookup
            withdrawn = [{"version": version, "contentDigest": entry["contentDigest"], "reasonRef": "r:1"}]
            self.refuses("version_withdrawn", index=dict(base, withdrawn=withdrawn))
        withdrawn_only = dict(base, published=[PREVIOUS], withdrawn=[dict(entry, reasonRef="r:1")])
        self.assertFalse(self.refuses("version_withdrawn", index=withdrawn_only).security)  # #817 r2 N1
        for wrong in ({"contentDigest": D1}, {"publishId": "01JD0000000000000000000009"}):  # #817 r3 N2, Eldon
            withdrawn = [dict(entry, reasonRef="r:1", **wrong)]  # the version is withdrawn, whatever its digest
            for published in ([PREVIOUS], [PREVIOUS, entry]):  # also when the pin itself is still published
                self.refuses("version_withdrawn", index=dict(base, published=published, withdrawn=withdrawn))
        other = [{"version": "0.0.5", "contentDigest": D1, "reasonRef": "r:1"}]  # pin in neither list
        self.assertTrue(self.refuses("pin_digest_mismatch", index=dict(base, published=[PREVIOUS],
                                                                        withdrawn=other)).security)

    def test_semver_prerelease_rules(self) -> None:  # RULES 42 L6
        for bad in ("1.0.0-01", "1.0.0-a..b", "1.0.0-a.", "1.0.0-00"):
            self.assertRaises(ValueError, semver_key, bad)
        order = ["1.0.0-0", "1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta.2", "1.0.0-beta.11",
                 "1.0.0", "1.0.1"]
        self.assertEqual(sorted(order, key=semver_key), order)

    def test_signoff_count_and_role(self) -> None:  # CMP39-T18
        offs = _record()["signOffs"]
        for bad in (offs[:1], offs + [offs[1]], [], "x"):
            self.refuses_record("signoff_count", _record(signOffs=bad))
        for bad in ([offs[1], dict(offs[1], signerId="staff:founder-b")], [offs[0], offs[0]], [offs[0], "x"],
                    [offs[0], dict(offs[1], role=["founder"])]):
            self.refuses_record("signoff_role", _record(signOffs=bad))
        self.refuses_record("signoff_role", _with(_record(), 0, extra="x"))
        self.refuses_record("signoff_role", _with(_record(), 1, signOffRef="cert:x"))
        for missing in ("name", "signOffRef", "signerId"):  # a missing field is a refusal, never a KeyError
            self.refuses_record("signoff_role", _with(_record(), 0, **{missing: None}))

    def test_same_person_and_publisher(self) -> None:  # CMP39-T19
        both = _with(_with(_record(), 0, signerId="staff:founder-a"), 0, **{"mfa.boundTo": {
            "signerId": "staff:founder-a", "statementDigest": statement(_record())}})
        self.refuses_record("signoff_same_person", both)
        self.refuses_record("signoff_signer_unknown", _record(publishedBy="staff:someone-else"))
        self.verify(record=_record(publishedBy="staff:acct-sa-01"))

    def test_founder_and_certification(self) -> None:  # CMP39-T20, T39
        self.refuses_record("signoff_signer_unknown", _record(), founders={"sayegh9": "partner"})
        self.refuses_record("signoff_signer_unknown", _with(_record(), 1, founderLogin="eldonslogic"))
        for cert in ({"founder": "partner"}, {"accountant": dict(CERT["accountant"], name="Someone Else")},
                     {"accountant": dict(CERT["accountant"], signOffRef="cert:other")},  # T39
                     {"accountant": dict(CERT["accountant"], extra=1)}, {"accountant": "x"},
                     {"accountant": dict(CERT["accountant"], market="AE")}):  # #817 L4
            self.refuses_record("signoff_certification_mismatch", _record(), bundle=_evidence(**cert))
        self.refuses_record("signoff_signer_unknown", _with(_record(), 0, market="AE"))
        blank = dict(CERT["accountant"], signOffRef=" ")
        self.refuses_record("signoff_certification_mismatch", _with(_record(), 0, signOffRef=" "),
                            bundle=_evidence(accountant=blank))

    def test_accountant_roster(self) -> None:  # CMP39-T38
        other_market = dict(ACCOUNTANT_SIGNER, market="AE")
        renamed = dict(ACCOUNTANT_SIGNER, name="Fictional Accountant Two")
        for roster in ([FOUNDER_SIGNER], [FOUNDER_SIGNER, other_market], [FOUNDER_SIGNER, renamed]):
            self.refuses_record("signoff_signer_unknown", _record(), signers=self.roster(roster))
        as_founder = _with(_record(), 0, signerId="staff:founder-a")
        self.refuses_record("signoff_signer_unknown", _with(as_founder, 1, signerId="staff:founder-z"))
        for name in ("Ｐａｒｔｎｅｒ", " ELDON ", "SAYEGH9", "ｅｌｄｏｎｓｌｏｇｉｃ",  # NFKC and casefold
                     "El\u200bdon", "\u2060partner\u00ad", "sayegh\ufeff9"):  # #817 item 3: Cf
            roster = self.roster([FOUNDER_SIGNER, dict(ACCOUNTANT_SIGNER, name=name)])
            record = _with(_record(), 0, name=name)
            accountant = dict(CERT["accountant"], name=name)
            self.refuses_record("signoff_signer_unknown", record, signers=roster,
                                bundle=_evidence(accountant=accountant))

    def test_statement_digest(self) -> None:  # CMP39-T21
        other = statement(_record(diffDigest=D1))
        record = _record(signOffs=_signoffs(other))
        self.refuses_record("signoff_statement_mismatch", record)
        self.refuses_record("signoff_statement_mismatch", _with(_record(), 1, statementDigest=other))

    def test_mfa_and_times(self) -> None:  # CMP39-T22, T40
        digest = statement(_record())
        cases = [_with(_record(), 0, mfa=None), _with(_record(), 1, **{"mfa.method": "sms"}),
                 _with(_record(), 0, signedAt="2026-11-20T10:00:01Z", **{"mfa.authTime": "2026-11-20T09:59:00Z"}),
                 _with(_record(), 0, **{"mfa.authTime": "2026-11-20T09:15:00.000001Z"}),  # after signedAt
                 _with(_record(), 0, **{"mfa.authTime": "2026-11-20T09:09:59.999999Z"}),  # 300 s and a bit
                 _with(_record(), 0, **{"mfa.assertionRef": " "}), _with(_record(), 1, **{"mfa.assertionRef": ""}),
                 _with(_record(), 1, **{"mfa.assertionRef": "stepup:staff:acct-sa-01"}),
                 _with(_record(), 0, **{"mfa.boundTo": {"signerId": "staff:founder-a", "statementDigest": digest}}),
                 _with(_record(), 1, **{"mfa.boundTo": {"signerId": "staff:founder-a", "statementDigest": D1}}),
                 _with(_record(), 1, **{"mfa.extra": 1}), _with(_record(), 0, signedAt="2026-02-30T09:15:00Z"),
                 _record(publishedAt="2026-11-20T10:00:41Z")]  # 31 s after now
        for record in cases:
            self.refuses_record("signoff_mfa", record)
        refusal = self.refuses("signoff_mfa", record=_with(_record(), 0, signedAt="2026-02-30T09:15:00Z"))
        self.assertIsNone(refusal.__context__)  # #817 L5: no ValueError chained into the refusal
        self.assertIsNone(refusal.__cause__)
        self.verify(record=_with(_record(), 0, **{"mfa.authTime": "2026-11-20T09:10:00Z"}))  # exactly 300 s
        self.verify(record=_with(_record(), 0, **{"mfa.authTime": "2026-11-20T09:15:00Z"}))  # #817 4: = signedAt
        self.verify(record=_with(_record(), 1, signedAt="2026-11-20T10:00:00Z",  # #817 14: = publishedAt
                                 **{"mfa.authTime": "2026-11-20T09:59:00Z"}))
        self.verify(record=_record(publishedAt="2026-11-20T10:00:40Z"), now=NOW)  # exactly 30 s ahead
        self.assertRaises(TypeError, self.verify, now=NOW.replace(tzinfo=None))

    def test_production_needs_each_signers_assertion(self) -> None:  # CMP39-T48 (loader half; CMP-045 verifies)
        _write(self.tmp.name, "trusted_publish_keys.production.json",
               {"v": 1, "keys": [_key("cpk-test-prod", PK_PROD, key_env="production")]})
        prod = load_publish_trust("production", assertion_verifier=object(), directory=Path(self.tmp.name))
        good = _record(kid="cpk-test-prod", keyEnv="production")
        for i, cred in ((0, "synthetic-cred-acct-1"), (1, "synthetic-cred-founder")):
            good = _with(good, i, signerSignature=dict(ASSERTION, credentialId=cred), **{"mfa.method": "webauthn"})

        def run(record, assertion, code=None):
            kwargs = dict(record=record, token=_token(record, public=PK_PROD), trust=prod, assertion=assertion)
            return self.verify(**kwargs) if code is None else self.refuses(code, **kwargs)

        spy = Accepting()
        run(good, spy)
        self.assertEqual([c[2] for c in spy.calls], ["synthetic-cred-acct-1", "synthetic-cred-founder"])
        self.assertEqual([c[0] for c in spy.calls], [c[2] for c in spy.calls])  # only the named credential
        self.assertEqual(spy.calls[0][1], statement(good))
        self.assertEqual(run(good, None, "store_path_not_live").code, "store_path_not_live")
        bad = [_with(good, 0, **{"mfa.method": "totp"}), _with(good, 1, signerSignature=None),
               _with(good, 0, signerSignature=dict(ASSERTION, format="webauthn.create.v1")),
               _with(good, 0, signerSignature=dict(ASSERTION, credentialId="synthetic-cred-unknown")),
               _with(good, 1, signerSignature=ASSERTION),  # the accountant's credential on the founder's entry
               _with(good, 0, signerSignature=dict(ASSERTION, signature="C" * 15))]
        for record in bad:
            self.assertTrue(run(record, Accepting(), "signoff_assertion_invalid").security)
        for result in (False, 1, RuntimeError("synthetic")):
            run(good, Accepting(result), "signoff_assertion_invalid")
        self.verify(record=_with(_record(), 0, signerSignature=ASSERTION))  # dev: attestation, shape only
        _write(self.tmp.name, "trusted_publish_keys.staging.json",
               {"v": 1, "keys": [_key("cpk-test-staging", PK_PROD, key_env="staging")]})
        staging = load_publish_trust("staging", assertion_verifier=None, directory=Path(self.tmp.name))
        record, spy = _record(kid="cpk-test-staging", keyEnv="staging"), Accepting()
        self.verify(record=record, token=_token(record, public=PK_PROD), trust=staging, assertion=spy)  # totp
        self.assertEqual(spy.calls, [])  # outside production no per-signer assertion is consulted
        self.refuses_record("signoff_assertion_invalid", _with(_record(), 0, signerSignature={"format": 1}))
        missing = {k: v for k, v in ASSERTION.items() if k != "clientDataJSON"}  # #817 L4: the closed key set
        for bad in (missing, dict(ASSERTION, extra="x"), dict(ASSERTION, authenticatorData="A" * 4097)):
            self.refuses_record("signoff_assertion_invalid", _with(_record(), 0, signerSignature=bad))

    def test_held_back_schema_fault_never_passes(self) -> None:  # the step 9 fallback (RULES 42 M2)
        schema = self.trust.record_schema

        class Fault:
            absolute_path = deque(["signOffs", 0])

        class Injecting:
            def iter_errors(self, instance):
                yield from schema.iter_errors(instance)
                yield Fault()

        self.refuses("signoff_role", trust=dataclasses.replace(self.trust, record_schema=Injecting()))
        Fault.absolute_path = deque(["diffDigest"])
        self.refuses("record_malformed", trust=dataclasses.replace(self.trust, record_schema=Injecting()))


if __name__ == "__main__":
    unittest.main()
