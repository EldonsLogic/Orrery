"""QA-018: tenant acceptance runner. Hand-computed expectations must match; every seeded fault must be caught."""
import pytest

from evals.harness import tenant_acceptance as ta

TENANTS = ta.load_tenants()


def test_tenant_ids_unique_and_cover_two_exponents():
    ids = [t["id"] for t in TENANTS]
    assert len(ids) == len(set(ids)) >= 4
    assert {2, 3} <= {t["exponent"] for t in TENANTS}


def test_expected_values_are_integers_and_hand_balanced():
    for t in TENANTS:
        rows = t["expected"]["postings"]
        assert all(isinstance(v, int) and not isinstance(v, bool) for r in rows for v in r[2:]), t["id"]
        assert sum(r[2] for r in rows) == sum(r[3] for r in rows), t["id"]
        assert sum(t["expected"]["trial_balance"].values()) == 0, t["id"]


@pytest.mark.parametrize("tenant", TENANTS, ids=[t["id"] for t in TENANTS])
def test_clean_tenant_passes(tenant):
    assert ta.run_tenant(tenant, ta.ReferencePort(tenant["exponent"])) == []


@pytest.mark.parametrize("fault", ta.FAULTS)
def test_every_seeded_fault_is_caught(fault):
    assert any(ta.run_all(fault=fault).values()), fault


def test_golden_path_matches_the_spec_trial_balance():
    t = next(t for t in TENANTS if t["id"] == "golden_sar")
    port = ta.ReferencePort(2)
    ta.run_tenant(t, port)
    tb = ta.trial_balance(port.snapshot()["postings"])
    assert tb["Inventory"] == 90000 and tb["Accounts receivable"] == 15000
    assert tb["Cost of goods sold"] == 10000 and tb["Sales"] == -15000 and tb["Opening equity"] == -100000


def test_duplicate_delivery_posts_once():
    t = next(t for t in TENANTS if t["id"] == "golden_sar")
    port = ta.ReferencePort(2)
    ta.run_tenant(t, port)
    assert [r[0] for r in port.snapshot()["postings"]].count("DN-1") == 2  # two legs, one posting


def test_negative_rounding_is_half_away_from_zero():
    from decimal import Decimal
    assert ta.round_minor(Decimal("-10.5")) == -11 and ta.round_minor(Decimal("10.5")) == 11
    assert ta.round_minor(Decimal("2.5"), "half_even") == 2


def test_floats_are_refused():
    with pytest.raises(ValueError):
        ta.dec(1.5)


def test_wrong_expectation_fails_the_tenant():
    t = dict(TENANTS[0], expected=dict(TENANTS[0]["expected"], stock={"ITEM-001@W1": "91"}))
    assert ta.run_tenant(t, ta.ReferencePort(2))


def test_score_is_clean():
    s = ta.score()
    assert s["clean_failures"] == {} and s["undetected_faults"] == []
