"""Schema tests for the country pack store contracts (CMP-038 slice 1, contracts/country-pack-store.md).

Valid examples must pass; every file in examples/invalid/ must fail. The record-local x-validator-rules that
JSON Schema cannot express (distinct signers and assertion refs, MFA binding, publishedBy, statement and
content digests, time order, the domain-separated signer challenge) are checked by `record_rule_errors`, a reference for CMP-038 and CMP-039; the
loader's own checks stay authoritative. Run: uv run --with jsonschema --with referencing --with pytest
python3 -m pytest contracts/tests -q
"""
import base64
import copy
import hashlib
import json
from datetime import datetime
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

C = Path(__file__).resolve().parent.parent
KINDS = ("record", "index", "pin", "change-record", "registry-row", "floor")


def _registry():
    reg = Registry()
    for f in C.glob("country-pack-*.schema.json"):
        data = json.loads(f.read_text(encoding="utf-8"))
        reg = reg.with_resource(data["$id"], Resource.from_contents(data))
    return reg


REG = _registry()


def validator(kind):
    schema = json.loads((C / f"country-pack-{kind}.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema, registry=REG)


def kind_of(path):
    """country-pack-<kind>-<name>.json; the longest kind wins (change-record before record)."""
    rest = path.name[len("country-pack-"):]
    return max((k for k in KINDS if rest.startswith(k + "-")), key=len)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def canonical(obj) -> bytes:
    # RFC 8785 for the ASCII-only, integer-only objects used here; the shared vectors (CMP39-T07, T42) bind.
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


SIGNOFF_DOMAIN = b"country-pack-signoff-v1\n"


def signoff_challenge(statement_digest):
    """Contract 0.3.0 assumption 4: base64url (no padding) of SHA-256(domain + LF + ASCII statementDigest)."""
    raw = hashlib.sha256(SIGNOFF_DOMAIN + statement_digest.encode("ascii")).digest()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _client_data(sig):
    return json.loads(base64.urlsafe_b64decode(sig["clientDataJSON"] + "=" * (-len(sig["clientDataJSON"]) % 4)))


def _t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def record_rule_errors(rec):
    errs = []
    so = rec["signOffs"]
    if len({s["signerId"] for s in so}) != len(so):
        errs.append("signoff_same_person")
    if len({s["mfa"]["assertionRef"] for s in so}) != len(so):
        errs.append("signoff_mfa: repeated assertionRef")
    if rec["publishedBy"] not in {s["signerId"] for s in so}:
        errs.append("publishedBy is not a signer")
    files = sorted(rec["files"], key=lambda f: f["path"])
    content = digest(canonical({"countryCode": rec["countryCode"], "packId": rec["packId"],
                                "version": rec["version"], "files": files}))
    if content != rec["contentDigest"]:
        errs.append("content_digest_mismatch")
    stmt = digest(canonical({k: rec[k] for k in ("packId", "version", "contentDigest", "diffDigest", "changeKind")}))
    for s in so:
        if s["statementDigest"] != stmt:
            errs.append("signoff_statement_mismatch")
        if s["mfa"]["boundTo"] != {"signerId": s["signerId"], "statementDigest": s["statementDigest"]}:
            errs.append("signoff_mfa: boundTo")
        gap = (_t(s["signedAt"]) - _t(s["mfa"]["authTime"])).total_seconds()
        if not 0 <= gap <= 300:
            errs.append("signoff_mfa: authTime window")
        if _t(s["signedAt"]) > _t(rec["publishedAt"]):
            errs.append("signedAt after publishedAt")
        if s["role"] == "market_accountant" and s["market"] != rec["countryCode"]:
            errs.append("signoff_certification_mismatch: market")
        sig = s.get("signerSignature")
        if sig and _client_data(sig).get("challenge") != signoff_challenge(s["statementDigest"]):
            errs.append("signer_signature: challenge")
    return errs


def examples(kind, invalid=False):
    base = C / "examples" / ("invalid" if invalid else "")
    return sorted(p for p in base.glob(f"country-pack-{kind}-*.json") if kind_of(p) == kind)


@pytest.mark.parametrize("kind", KINDS)
def test_schema_is_valid(kind):
    Draft202012Validator.check_schema(json.loads((C / f"country-pack-{kind}.schema.json").read_text(encoding="utf-8")))


@pytest.mark.parametrize("path", [p for k in KINDS for p in examples(k)], ids=lambda p: p.name)
def test_valid_examples_pass(path):
    kind = kind_of(path)
    errors = [e.message for e in validator(kind).iter_errors(load(path))]
    assert errors == []
    if kind == "record":
        assert record_rule_errors(load(path)) == []
    if kind == "change-record":  # same domain-separated challenge as a publish (assumption 4)
        for s in load(path)["signOffs"]:
            if "signerSignature" in s:
                assert _client_data(s["signerSignature"])["challenge"] == signoff_challenge(s["statementDigest"])


@pytest.mark.parametrize("path", [p for k in KINDS for p in examples(k, invalid=True)], ids=lambda p: p.name)
def test_invalid_examples_fail(path):
    assert not validator(kind_of(path)).is_valid(load(path))


def test_every_kind_has_valid_and_invalid_examples():
    for kind in KINDS:
        assert examples(kind) and examples(kind, invalid=True), kind


def test_raw_digest_challenge_refused():
    """A signerSignature over the raw statementDigest (pre-0.3.0) is refused; the domain-separated one passes."""
    rec = load(C / "examples" / "country-pack-record-sa-urgent-production.json")
    s = rec["signOffs"][0]
    raw = base64.urlsafe_b64encode(bytes.fromhex(s["statementDigest"][7:])).rstrip(b"=").decode("ascii")
    cd = {**_client_data(s["signerSignature"]), "challenge": raw}
    s["signerSignature"]["clientDataJSON"] = base64.urlsafe_b64encode(
        json.dumps(cd, separators=(",", ":")).encode()).rstrip(b"=").decode("ascii")
    assert "signer_signature: challenge" in record_rule_errors(rec)


def _dev_record():
    return load(C / "examples" / "country-pack-record-sa-scheduled-dev.json")


def test_same_signer_twice_is_schema_valid_but_refused_by_rule():
    rec = _dev_record()
    acc, fdr = rec["signOffs"]
    acc["signerId"] = fdr["signerId"]
    acc["mfa"]["boundTo"]["signerId"] = fdr["signerId"]
    assert validator("record").is_valid(rec)
    assert "signoff_same_person" in record_rule_errors(rec)


def test_repeated_assertion_ref_and_outsider_publisher_refused():
    rec = _dev_record()
    rec["signOffs"][0]["mfa"]["assertionRef"] = rec["signOffs"][1]["mfa"]["assertionRef"]
    rec["publishedBy"] = "staff:someone-else"
    errs = record_rule_errors(rec)
    assert "signoff_mfa: repeated assertionRef" in errs and "publishedBy is not a signer" in errs


def test_statement_for_other_content_refused():
    rec = _dev_record()
    rec["diffDigest"] = digest(b"another diff")
    assert validator("record").is_valid(rec)
    assert "signoff_statement_mismatch" in record_rule_errors(rec)


@pytest.mark.parametrize("bad", ["SHA256:" + "a" * 64, "sha256:" + "A" * 64, "a" * 64, "sha256:" + "a" * 63,
                                 "sha256:" + "a" * 65, "sha512:" + "a" * 64, "sha256:" + "g" * 64])
def test_digest_format(bad):
    rec = _dev_record()
    rec["contentDigest"] = bad
    assert not validator("record").is_valid(rec)


@pytest.mark.parametrize("where", ["record", "signoff", "mfa", "file", "evidence"])
def test_no_extra_properties(where):
    rec = _dev_record()
    target = {"record": rec, "signoff": rec["signOffs"][0], "mfa": rec["signOffs"][0]["mfa"],
              "file": rec["files"][0], "evidence": rec["evidenceRefs"][0]}[where]
    target["extra"] = 1
    assert not validator("record").is_valid(rec)


def test_both_roles_required_in_either_order():
    rec = _dev_record()
    rec["signOffs"].reverse()
    assert validator("record").is_valid(rec)
    two_acc = copy.deepcopy(rec)
    two_acc["signOffs"] = [copy.deepcopy(rec["signOffs"][1]) for _ in range(2)]
    assert not validator("record").is_valid(two_acc)


@pytest.mark.parametrize("version, valid", [("0.10.0", True), ("0.1\u0660.0", False), ("0.1\uff10.0", False),
                                            ("1\u0660.0.0", False), ("0.0.1\u0660", False)])
def test_a_version_has_the_digits_0_to_9_only(version, valid):
    rec = _dev_record()
    rec["version"] = version
    assert validator("record").is_valid(rec) is valid


def test_no_country_pack_schema_writes_digits_as_a_class():
    """`[0-9]` means the digits 0 to 9 in every validator."""
    for path in C.glob("country-pack-*.schema.json"):
        assert "\\\\d" not in path.read_text(encoding="utf-8"), path.name


def test_trailing_newline_refused_for_digest_and_id():
    # Python re.search lets `$` match before a final "\n"; the schemas use (?![\s\S]) so ECMA-262 agrees.
    rec = _dev_record()
    rec["contentDigest"] = rec["contentDigest"] + "\n"
    assert not validator("record").is_valid(rec)
    rec = _dev_record()
    rec["packId"] = rec["packId"] + "\n"
    assert not validator("record").is_valid(rec)


# CMP-047: pin-side fields owned by the control plane (registry row, floor). Reference rules for CMP-053/054.
def row_rule_errors(row, pin=None, old=None, floor=None):
    """Registry row rules (contract 0.5.0 assumption 14): current pin match, repo pin only off production,
    rowSeq +1, pinSeq never down or cleared on production, siteClass change by staff, a move to production needs a store pin,
    the pin was taken at or above the floor, a cohort change (or a first canary row) carries scheduleRef, tenant and
    country never change, and a production row never leaves production."""
    errs = []
    if (old is None and row["rowSeq"] == 1 and row["cohort"] == "canary") or (
            old is not None and row["cohort"] != old["cohort"]):
        if "scheduleRef" not in row:
            errs.append("cohort_change_needs_schedule")   # the CMP-038 schedule that moved the cohort (item 4)
    if old is not None:
        if (row["tenantId"], row["countryCode"]) != (old["tenantId"], old["countryCode"]):
            errs.append("row_identity_changed")
        if old["siteClass"] == "production" and row["siteClass"] != "production":
            errs.append("production_site_class_locked")   # a downgrade would allow an unsigned repo pin (item 2)
        if row["rowSeq"] != old["rowSeq"] + 1:
            errs.append("row_seq_not_plus_one")
        if "pinSeq" in old and "pinSeq" not in row and (old["siteClass"] == "production" or row["siteClass"] == "production"):
            errs.append("pin_seq_cleared")
        if "pinSeq" in old and "pinSeq" in row and row["pinSeq"] < old["pinSeq"]:
            errs.append("pin_seq_lowered")
        if row["siteClass"] != old["siteClass"] and row["changedBy"]["actorKind"] != "staff":
            errs.append("site_class_change_needs_staff")
    moved_to_production = old is not None and old["siteClass"] != "production" and row["siteClass"] == "production"
    if moved_to_production and "pinSeq" not in row:
        errs.append("production_needs_store_pin")   # a new production row may wait for its first pin (pin_missing)
    if "pinSeq" not in row:
        return errs
    if pin is None or pin["pinSeq"] != row["pinSeq"] or pin["countryCode"] != row["countryCode"] \
            or pin["tenantId"] != row["tenantId"]:
        errs.append("row_pin_mismatch")
        return errs
    if pin["source"] == "repo" and row["siteClass"] == "production":
        errs.append("unsigned_repo_pack")
    if row["siteClass"] == "production" and pin["source"] != "store":
        errs.append("production_needs_store_pin")
    if floor is not None and pin["source"] == "store" and pin["indexSeqAtPin"] < floor["minIndexSeq"]:
        errs.append("pin_below_floor")
    return errs


def floor_rule_errors(old, new, newest_index_seq, store_index_digest=None):
    """Floor rules: same country and key env, first row floorSeq 1, +1 per change, never lowers, same minIndexSeq
    needs the same indexDigest (no equivocation), never above the newest index the store holds."""
    errs = []
    if old is None:
        if new["floorSeq"] != 1:
            errs.append("floor_seq_not_one_on_first")
    else:
        if (old["countryCode"], old["keyEnv"]) != (new["countryCode"], new["keyEnv"]):
            errs.append("floor_identity_changed")
        if new["minIndexSeq"] < old["minIndexSeq"]:
            errs.append("floor_lowered")
        if new["minIndexSeq"] == old["minIndexSeq"] and new["indexDigest"] != old["indexDigest"]:
            errs.append("floor_equivocation")
        if new["floorSeq"] != old["floorSeq"] + 1:
            errs.append("floor_seq_not_plus_one")
    if new["minIndexSeq"] > newest_index_seq:
        errs.append("floor_above_newest_index")
    if store_index_digest is not None and new["indexDigest"] != store_index_digest:
        errs.append("floor_digest_mismatch")             # write time: the digest of the store's index at minIndexSeq
    return errs


PIN_SOURCE_KEYS = {"siteClass", "pin", "minIndexSeq", "indexDigest", "cohort"}


def pin_source_result_errors(result):
    """PinSource result shape (ADR-0071 1.10, 3.1 as amended by Q-755): exactly {siteClass, pin, minIndexSeq,
    indexDigest, cohort}. A store-pinned load with a missing or malformed floor value refuses registry_unavailable
    (fail closed; the loader never defaults minIndexSeq or indexDigest). Both are null together only for a repo pin or
    no pin, in a market that has no floor row yet."""
    errs = []
    if not isinstance(result, dict) or set(result) != PIN_SOURCE_KEYS:
        return ["registry_unavailable"]
    pin = result["pin"]
    if result["minIndexSeq"] is None and result["indexDigest"] is None and (
            pin is None or isinstance(pin, dict) and pin.get("source") == "repo"):
        return []
    if not isinstance(result["minIndexSeq"], int) or isinstance(result["minIndexSeq"], bool) or result["minIndexSeq"] < 1:
        errs.append("registry_unavailable")
    d = result["indexDigest"]
    if not (isinstance(d, str) and len(d) == 71 and d.startswith("sha256:")
            and all(c in "0123456789abcdef" for c in d[7:])):
        errs.append("registry_unavailable")
    return errs


def loader_floor_errors(result, verified_index_digests, high_water=0):
    """Loader-side check of the floor (reference for CMP-043/CMP-044). verified_index_digests maps indexSeq to the
    digest of the payload of each index the loader itself verified on the signed chain; high_water is its verified
    high-water indexSeq (0 on a seed). When minIndexSeq is at or above high_water (always on a seed) the loader walks
    predecessorDigest from the latest index down to minIndexSeq and must hold that index: if not, index_chain_broken.
    Below high_water its own compare-and-set chain is the anchor and the compare runs only if it holds the index.
    A different digest at minIndexSeq is index_equivocation. A missing PinSource value fails closed first."""
    errs = pin_source_result_errors(result)
    if errs or result["minIndexSeq"] is None:  # null: no signed pin, so no index to compare
        return errs
    seen = verified_index_digests.get(result["minIndexSeq"])
    if seen is None:
        if result["minIndexSeq"] >= high_water:
            errs.append("index_chain_broken")
    elif seen != result["indexDigest"]:
        errs.append("index_equivocation")
    return errs


def test_row_names_current_pin_only():
    row = load(C / "examples" / "country-pack-registry-row-sa-production-canary.json")
    pin = load(C / "examples" / "country-pack-pin-store-upgrade.json")
    assert row_rule_errors(row, pin) == []
    assert row_rule_errors({k: v for k, v in dict(row, siteClass="sandbox").items() if k != "pinSeq"}) == []
    assert "row_pin_mismatch" in row_rule_errors(row, dict(pin, pinSeq=3))
    assert "row_pin_mismatch" in row_rule_errors(row, dict(pin, tenantId="tenant-other"))
    assert "row_pin_mismatch" in row_rule_errors(row, None)


def test_repo_pin_on_production_row_refused_but_fine_in_sandbox():
    pin = load(C / "examples" / "country-pack-pin-repo-sandbox.json")
    row = dict(load(C / "examples" / "country-pack-registry-row-sa-sandbox-general.json"),
               tenantId=pin["tenantId"], countryCode=pin["countryCode"], pinSeq=pin["pinSeq"])
    assert row_rule_errors(row, pin) == []
    assert "unsigned_repo_pack" in row_rule_errors(dict(row, siteClass="production"), pin)


def test_floor_never_lowers_and_steps_by_one():
    old = load(C / "examples" / "country-pack-floor-sa-production.json")
    ok = dict(old, minIndexSeq=4, floorSeq=old["floorSeq"] + 1)
    assert floor_rule_errors(old, ok, 4) == []
    assert floor_rule_errors(None, dict(old, floorSeq=1), 3) == []
    assert "floor_lowered" in floor_rule_errors(ok, dict(old, floorSeq=ok["floorSeq"] + 1), 4)
    assert "floor_seq_not_plus_one" in floor_rule_errors(old, dict(ok, floorSeq=old["floorSeq"] + 2), 4)
    assert "floor_above_newest_index" in floor_rule_errors(old, ok, 3)


def test_caller_cohort_and_floor_are_not_pin_fields():
    # The pin refuses the registry-owned fields (assumption 13 and 14): they live on the row and the floor.
    pin = load(C / "examples" / "country-pack-pin-store-upgrade.json")
    for k, v in (("cohort", "canary"), ("minIndexSeq", 3), ("siteClass", "production")):
        assert not validator("pin").is_valid(dict(pin, **{k: v}))


def test_floor_first_row_and_identity_and_equivocation():
    old = load(C / "examples" / "country-pack-floor-sa-production.json")
    assert "floor_seq_not_one_on_first" in floor_rule_errors(None, old, 3)  # example has floorSeq 3
    nxt = dict(old, floorSeq=old["floorSeq"] + 1)
    assert floor_rule_errors(old, nxt, 3) == []  # same minIndexSeq, same digest
    assert "floor_equivocation" in floor_rule_errors(old, dict(nxt, indexDigest="sha256:" + "b" * 64), 3)
    assert "floor_identity_changed" in floor_rule_errors(old, dict(nxt, keyEnv="staging"), 3)
    assert "floor_identity_changed" in floor_rule_errors(old, dict(nxt, countryCode="AE"), 3)


def test_row_seq_pin_seq_site_class_and_production_rules():
    row = load(C / "examples" / "country-pack-registry-row-sa-production-canary.json")
    pin = load(C / "examples" / "country-pack-pin-store-upgrade.json")
    old = dict(row, rowSeq=row["rowSeq"] - 1) if row["rowSeq"] > 1 else None
    if old is not None:
        assert row_rule_errors(row, pin, old) == []
        assert "row_seq_not_plus_one" in row_rule_errors(dict(row, rowSeq=row["rowSeq"] + 1), pin, old)
    old = dict(row, rowSeq=row["rowSeq"] - 1 if row["rowSeq"] > 1 else 1)
    row2 = dict(row, rowSeq=old["rowSeq"] + 1)
    assert "pin_seq_lowered" in row_rule_errors(dict(row2, pinSeq=pin["pinSeq"] - 1), dict(pin, pinSeq=pin["pinSeq"] - 1), dict(old, pinSeq=pin["pinSeq"]))
    no_pin = {k: v for k, v in row2.items() if k != "pinSeq"}
    assert "pin_seq_cleared" in row_rule_errors(no_pin, None, dict(old, pinSeq=pin["pinSeq"]))
    assert row_rule_errors(no_pin, None, None) == []          # new production row before its first pin (item 5)
    assert "production_needs_store_pin" in row_rule_errors(no_pin, None, dict(old, siteClass="test", pinSeq=pin["pinSeq"]))
    staffless = dict(row2, siteClass="test", changedBy=dict(row["changedBy"], actorKind="service"))
    assert "site_class_change_needs_staff" in row_rule_errors(staffless, pin, dict(old, pinSeq=pin["pinSeq"]))
    repo = load(C / "examples" / "country-pack-pin-repo-sandbox.json")
    prod_repo_row = dict(row2, tenantId=repo["tenantId"], countryCode=repo["countryCode"], pinSeq=repo["pinSeq"])
    assert "production_needs_store_pin" in row_rule_errors(prod_repo_row, repo)


def test_pin_at_or_above_floor():
    row = load(C / "examples" / "country-pack-registry-row-sa-production-canary.json")
    pin = load(C / "examples" / "country-pack-pin-store-upgrade.json")
    floor = load(C / "examples" / "country-pack-floor-sa-production.json")
    assert "pin_below_floor" not in row_rule_errors(row, pin, None, dict(floor, minIndexSeq=pin["indexSeqAtPin"]))
    assert "pin_below_floor" in row_rule_errors(row, pin, None, dict(floor, minIndexSeq=pin["indexSeqAtPin"] + 1))


def test_tenant_actor_and_pin_side_fields_refused_by_schemas():
    row = load(C / "examples" / "country-pack-registry-row-sa-production-canary.json")
    floor = load(C / "examples" / "country-pack-floor-sa-production.json")
    pin = load(C / "examples" / "country-pack-pin-store-upgrade.json")
    for doc, kind in ((row, "registry-row"), (floor, "floor")):
        for actor in ("member", "tenant"):
            bad = copy.deepcopy(doc)
            bad["changedBy"]["actorKind"] = actor
            assert not validator(kind).is_valid(bad)
    for k in ("rowSeq", "floorSeq"):
        assert not validator("pin").is_valid(dict(pin, **{k: 1}))


def test_check_contracts_script_covers_new_example_globs():
    src = (C.parent / "scripts" / "check_contracts.py").read_text(encoding="utf-8")
    for kind in ("change-record", "registry-row", "floor"):
        assert f"examples/country-pack-{kind}-*.json" in src
        assert f"examples/invalid/country-pack-{kind}-*.json" in src


def _pin_source(floor):
    return {"siteClass": "production", "pin": {}, "cohort": "general",
            "minIndexSeq": floor["minIndexSeq"], "indexDigest": floor["indexDigest"]}


def test_pin_source_returns_floor_index_digest_and_loader_refuses_equivocation():
    floor = load(C / "examples" / "country-pack-floor-sa-production.json")
    res = _pin_source(floor)
    chain = {floor["minIndexSeq"]: floor["indexDigest"], floor["minIndexSeq"] + 1: "sha256:" + "c" * 64}
    assert loader_floor_errors(res, chain) == []
    # the store's index at the floor differs from the registry's digest
    assert loader_floor_errors(res, {floor["minIndexSeq"]: "sha256:" + "b" * 64}) == ["index_equivocation"]


def test_pin_source_missing_or_bad_floor_values_fail_closed():
    floor = load(C / "examples" / "country-pack-floor-sa-production.json")
    res = _pin_source(floor)
    for bad in ({k: v for k, v in res.items() if k != "indexDigest"},
                dict(res, indexDigest="sha256:xyz"), dict(res, indexDigest=None),
                dict(res, minIndexSeq=0), dict(res, minIndexSeq=True),
                dict(res, extra=1), None, {}):
        assert loader_floor_errors(bad, {}) == ["registry_unavailable"] or \
            loader_floor_errors(bad, {}) == ["registry_unavailable"] * 2


def test_pin_source_empty_floor_only_without_a_store_pin():
    """0.5.2, assumption 14: a draft also loads in a market that has no signed index yet, so no floor. Both values are
    null together, and never beside a store pin. With no pin the loader refuses `pin_missing`."""
    floor = load(C / "examples" / "country-pack-floor-sa-production.json")
    draft, signed = (load(C / "examples" / f"country-pack-pin-{n}.json") for n in ("repo-sandbox", "store-upgrade"))
    empty = dict(_pin_source(floor), siteClass="sandbox", minIndexSeq=None, indexDigest=None)
    for pin in (draft, None):
        assert loader_floor_errors(dict(empty, pin=pin), {}) == []
        assert loader_floor_errors(dict(empty, pin=pin, minIndexSeq=floor["minIndexSeq"]), {}) != []
        assert loader_floor_errors(dict(empty, pin=pin, indexDigest=floor["indexDigest"]), {}) != []
    for pin in (signed, {}, "repo"):
        assert loader_floor_errors(dict(empty, pin=pin), {}) != []
    doc = (C / "country-pack-store.md").read_text(encoding="utf-8")
    assert "without a store pin in a market without a floor row, `PinSource` returns both values as null" in doc


def test_floor_documents_say_pin_source_returns_index_digest():
    floor_schema = json.loads((C / "country-pack-floor.schema.json").read_text(encoding="utf-8"))
    rules = " ".join(floor_schema["x-validator-rules"])
    assert "PinSource returns minIndexSeq and indexDigest" in rules and "index_equivocation" in rules
    doc = (C / "country-pack-store.md").read_text(encoding="utf-8")
    assert "`{siteClass, pin, minIndexSeq, indexDigest, cohort}`" in doc
    assert "Open for review: whether `PinSource` should also return" not in doc


def test_new_production_row_without_pin_is_allowed_and_loader_refuses_pin_missing():
    # #490 line-by-line item 5: the no-pin example is a valid onboarding row; only a move to production needs a pin.
    row = load(C / "examples" / "country-pack-registry-row-sa-no-pin.json")
    assert validator("registry-row").is_valid(row)
    assert row_rule_errors(row) == []
    moved_from = dict(row, siteClass="sandbox", rowSeq=row["rowSeq"])
    moved = dict(row, rowSeq=row["rowSeq"] + 1, changedBy=dict(row["changedBy"], actorKind="staff"))
    assert "production_needs_store_pin" in row_rule_errors(moved, None, moved_from)



def test_loader_floor_compare_mandatory_at_or_above_high_water():
    # #490 line-by-line item 3 (Fable): at or above the high-water mark (and on a seed, high-water 0) the loader must
    # hold the floor index on its walked chain; a missing digest there is index_chain_broken. Below it, the loader's
    # own compare-and-set chain is the anchor.
    floor = load(C / "examples" / "country-pack-floor-sa-production.json")
    res, m = _pin_source(floor), floor["minIndexSeq"]
    higher = {m + 1: "sha256:" + "c" * 64}
    assert loader_floor_errors(res, higher, high_water=0) == ["index_chain_broken"]          # seed, latest > floor
    assert loader_floor_errors(res, higher, high_water=m) == ["index_chain_broken"]
    assert loader_floor_errors(res, higher, high_water=m + 1) == []                          # floor below high-water
    assert loader_floor_errors(res, {m: floor["indexDigest"]}, high_water=0) == []
    assert loader_floor_errors(res, {m: "sha256:" + "b" * 64}, high_water=m + 5) == ["index_equivocation"]


def test_floor_write_digest_must_match_store_index():
    old = load(C / "examples" / "country-pack-floor-sa-production.json")
    new = dict(old, minIndexSeq=4, floorSeq=old["floorSeq"] + 1)
    assert floor_rule_errors(old, new, 4, store_index_digest=new["indexDigest"]) == []
    assert "floor_digest_mismatch" in floor_rule_errors(old, new, 4, store_index_digest="sha256:" + "d" * 64)


def test_cohort_change_or_first_canary_row_needs_schedule_ref():
    # #490 line-by-line item 4 (Fable, option B): optional scheduleRef on the row.
    row = load(C / "examples" / "country-pack-registry-row-sa-production-canary.json")
    pin = load(C / "examples" / "country-pack-pin-store-upgrade.json")
    old = dict(row, rowSeq=row["rowSeq"] - 1, cohort="general")
    assert "cohort_change_needs_schedule" in row_rule_errors(row, pin, old)
    assert row_rule_errors(dict(row, scheduleRef="sched:01JD00000000000000000000SC"), pin, old) == []
    assert validator("registry-row").is_valid(dict(row, scheduleRef="sched:01JD00000000000000000000SC"))
    first = load(C / "examples" / "country-pack-registry-row-sa-no-pin.json")
    assert first["rowSeq"] == 1 and first["cohort"] == "canary" and "scheduleRef" in first
    assert "cohort_change_needs_schedule" in row_rule_errors({k: v for k, v in first.items() if k != "scheduleRef"})


def test_production_row_never_changes_site_class_or_identity():
    # #490 line-by-line item 2 (Fable): a downgrade from production would allow an unsigned repo pin.
    row = load(C / "examples" / "country-pack-registry-row-sa-production-canary.json")
    pin = load(C / "examples" / "country-pack-pin-store-upgrade.json")
    old = dict(row, rowSeq=row["rowSeq"] - 1)
    staff = dict(row["changedBy"], actorKind="staff")
    assert "production_site_class_locked" in row_rule_errors(dict(row, siteClass="test", changedBy=staff), pin, old)
    assert "row_identity_changed" in row_rule_errors(dict(row, tenantId="tenant-other"), None, old)
    assert "row_identity_changed" in row_rule_errors(dict(row, countryCode="AE"), None, old)
    rules = " ".join(load(C / "country-pack-registry-row.schema.json")["x-validator-rules"])
    assert "never changes siteClass" in rules and "tenantId and countryCode" in rules


def test_repo_pin_rule_is_separate_from_store_pin_approvals():
    """Partner review of 490 (Medium 1): a repo pin (sandbox and test only) uses `repo_draft`, no accountant
    boundary, no schedule ref, no republish; a store pin never uses `repo_draft`. Both sides have fixtures."""
    v = validator("pin")
    for name in ("country-pack-pin-repo-sandbox.json", "country-pack-pin-repo-test-upgrade.json"):
        assert v.is_valid(load(C / "examples" / name)), name

    def reasons(errs):
        """(path, keyword, message) of every error, including the branches of a oneOf."""
        out = []
        for e in errs:
            out.append((list(e.absolute_path), e.validator, e.message))
            out.extend(reasons(e.context or []))
        return out

    expected = {
        "country-pack-pin-repo-accountant-approval.json": (["approval", "kind"], "const", "repo_draft"),
        "country-pack-pin-repo-republish.json": (["changeKind"], "enum", "republish"),
        "country-pack-pin-repo-rollback.json": (["changeKind"], "enum", "rollback"),
        "country-pack-pin-repo-schedule-ref.json": (["approval"], "additionalProperties", "scheduleRef"),
        "country-pack-pin-store-repo-draft.json": (["approval", "kind"], "const", "accountant_boundary"),
    }
    for name, (path, keyword, text) in expected.items():
        found = reasons(v.iter_errors(load(C / "examples" / "invalid" / name)))
        assert any(p == path and k == keyword and text in m for p, k, m in found), (name, found)
    pin = load(C / "examples" / "country-pack-pin-repo-test-upgrade.json")
    row = dict(load(C / "examples" / "country-pack-registry-row-sa-sandbox-general.json"),
               tenantId=pin["tenantId"], countryCode=pin["countryCode"], pinSeq=pin["pinSeq"], siteClass="test")
    assert row_rule_errors(row, pin) == []
    assert "unsigned_repo_pack" in row_rule_errors(dict(row, siteClass="production"), pin)
