"""CMP-047: what the pack loader reads of the pin side (`PinSource`, contract country-pack-store.md assumption 14). It is
read live, from the registry's own records, and raises when one of them cannot be trusted. All data is fictional."""
import copy
import sys
from pathlib import Path

import pytest

from packupgrade.pinsource import PinSource
from pu_support import D2, D3
from test_first_pins import New, schema_errors
from test_live_checks import nothing_written, world
from test_pinregistry import FOUNDER, SVC


@pytest.fixture
def r():
    return New()


def read(r, tenant="tenant-c1", country="SA"):
    return PinSource(r.reg).read(tenant, country)


def shape_errors(result):
    """The contract's own check of the shape (contracts/tests)."""
    pytest.importorskip("jsonschema")
    pytest.importorskip("referencing")
    sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "contracts" / "tests"))
    from test_country_pack_contracts import pin_source_result_errors
    return pin_source_result_errors(result)


def test_the_loader_gets_the_five_values_of_the_registry(r):
    r.up("req:up-1")
    out, floor = read(r), r.store.get_floor("SA", "production")
    assert out == {"siteClass": "production", "pin": r.pin(), "cohort": "canary", "minIndexSeq": 3,
                   "indexDigest": floor["indexDigest"]}
    assert out["pin"]["contentDigest"] == D3 and shape_errors(out) == []


def test_it_writes_nothing(r):
    before = world(r)
    read(r)
    nothing_written(r, before)


def test_a_company_without_a_pin_has_none(r):
    assert read(r, "tenant-n")["pin"] is None


def test_a_removed_draft_is_no_pin_although_the_store_still_holds_it(r):
    r.pin_repo()
    assert (read(r, "tenant-s")["pin"]["source"], read(r, "tenant-s")["siteClass"]) == ("repo", "sandbox")
    r.first.remove_draft("req:off-1", tenant_id="tenant-s", country="SA", version="0.1.0", reason_ref="reason:off",
                         actor=FOUNDER)
    assert r.store.get_pin("tenant-s", "SA") is not None and read(r, "tenant-s")["pin"] is None


@pytest.mark.parametrize("floor", [None, {"minIndexSeq": 0}, {"indexDigest": "sha256:short"}, {"countryCode": "AE"},
                                   {"keyEnv": "dev"}, {"floorSeq": None}])
def test_a_signed_pin_without_a_valid_floor_gives_nothing(r, floor):
    """The loader never gets a number it could take for a floor."""
    key = ("SA", "production")
    r.store.floors[key] = None if floor is None else {**r.store.floors[key], **floor}
    with pytest.raises(Exception, match="registry_unavailable"):
        read(r)


def test_a_draft_loads_also_in_a_market_without_any_signed_index(r):
    """No index, so no floor. The loader needs one only for a signed pin."""
    r.pin_repo()
    r.store.floors.clear()
    out = read(r, "tenant-s")
    assert (out["pin"]["version"], out["minIndexSeq"], out["indexDigest"]) == ("0.1.0", None, None)
    assert shape_errors(out) == [] and shape_errors({**out, "pin": None}) == []
    assert shape_errors({**out, "pin": r.pin()}) != []  # never beside a signed pin


@pytest.mark.parametrize("floor", [{"minIndexSeq": 0}, {"indexDigest": None}, {"countryCode": "AE"}])
def test_a_floor_that_is_there_but_wrong_gives_a_draft_nothing_either(r, floor):
    """Empty means that the market has no floor yet, never that its floor is damaged."""
    r.pin_repo()
    r.store.floors[("SA", "production")].update(floor)
    with pytest.raises(Exception, match="registry_unavailable"):
        read(r, "tenant-s")


@pytest.mark.parametrize("record, change", [
    ("rows", {"siteClass": "live"}), ("rows", {"cohort": None}), ("rows", {"tenantId": "tenant-g1"}),
    ("rows", {"pinSeq": 7}), ("pins", {"pinSeq": 7}), ("pins", {"tenantId": "tenant-g1"}), ("pins", {"countryCode": "AE"}),
    ("pins", {"source": "other"})])
def test_a_row_and_a_pin_that_do_not_belong_together_give_nothing(r, record, change):
    getattr(r.store, record)[("tenant-c1", "SA")].update(change)
    with pytest.raises(Exception, match="registry_unavailable"):
        read(r)


def upgraded(r):
    r.up("req:up-1")
    return "tenant-c1"


def rolled_back(r):
    r.back("req:back-1", tenant=upgraded(r))
    return "tenant-c1"


def drafted(r):
    r.pin_repo()
    return "tenant-s"


GONE = object()
DAMAGED = [(k, v) for k in ("v", "typ", "tenantId", "source", "countryCode", "packId", "version", "contentDigest",
                            "publishId", "indexSeqAtPin", "pinSeq", "changeKind", "changedBy", "approval", "changedAt",
                            "auditId")
           for v in (GONE, None, "", "x y", 0, True, {})]
DAMAGED += [((k, f), v) for k, fields in (
    ("approval", ("kind", "ref", "scheduleRef", "approvedBy", "stepUpRef", "reasonRef")),
    ("changedBy", ("actorKind", "subject", "tokenId")))
            for f in fields for v in (GONE, "", "x y", None)]
DAMAGED += [("more", 1), (("approval", "more"), 1), (("changedBy", "more"), 1), ("changeKind", "removed"),
            ("changeKind", "rollback"), ("changeKind", "initial"), (("approval", "kind"), "repo_draft"),
            (("approval", "kind"), "founder_rollback"), ("contentDigest", D2)]


@pytest.mark.parametrize("change", [upgraded, rolled_back, drafted], ids=lambda f: f.__name__)
def test_the_loader_never_gets_a_pin_that_the_contract_refuses(r, change):
    """Every field of the pin, left out or damaged: what `country-pack-pin.schema.json` refuses, the read refuses."""
    tenant = change(r)
    pins, whole, refused = r.store.pins, r.store.pins[(tenant, "SA")], 0
    assert read(r, tenant)["pin"] == whole and schema_errors(r, tenant) == []
    for where, value in DAMAGED:
        pin = copy.deepcopy(whole)
        owner, key = (pin[where[0]], where[1]) if isinstance(where, tuple) else (pin, where)
        owner.pop(key, None) if value is GONE else owner.update({key: value})
        pins[(tenant, "SA")] = pin
        if schema_errors(r, tenant):
            refused += 1
            with pytest.raises(Exception, match="registry_unavailable"):
                read(r, tenant)
    assert refused > 100


def test_a_draft_never_reaches_a_production_company(r):
    r.pin_repo()
    r.store.rows[("tenant-s", "SA")]["siteClass"] = "production"
    with pytest.raises(Exception, match="unsigned_repo_pack"):
        read(r, "tenant-s")


@pytest.mark.parametrize("name", ["get_row", "get_pin", "get_floor"])
def test_a_store_that_does_not_answer_gives_nothing(r, name):
    setattr(r.store, name, lambda *a: 1 / 0)
    with pytest.raises(Exception, match="registry_unavailable"):
        read(r)


def test_a_company_without_a_row_gives_nothing(r):
    for tenant, country in (("tenant-x", "SA"), ("tenant-c1", "AE")):
        with pytest.raises(Exception, match="row_missing"):
            read(r, tenant, country)


def test_a_pin_that_moves_between_the_two_reads_is_not_mixed_with_the_old_row(r):
    real = r.store.get_row

    def get_row(tenant, country):
        row = real(tenant, country)
        r.store.get_row = real
        r.up("req:up-1", actor=SVC)  # lands after the row was read
        return row

    r.store.get_row = get_row
    with pytest.raises(Exception, match="registry_unavailable"):
        read(r)
    assert read(r)["pin"]["version"] == "0.3.0" and D2 != D3
