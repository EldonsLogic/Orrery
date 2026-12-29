"""A VAT number on its way through the real migration (BPL-047, ADR-0144 Proposed). The label 0.1.0 has the rules of
ADR-0170: a number in the wrong form is refused by the name of its field, a good one arrives as it was, a missing one
stays missing. Made-up numbers only."""
import copy
import json
from pathlib import Path

import pytest

from migrate import CURRENT_SCHEMA_VERSION, OperatorGrant, migrate
from validator import versions

C = Path(__file__).resolve().parents[4] / "contracts"
NINE, FIFTEEN = "999001999", "399999000199993"
FORM = {"SA": FIFTEEN, "AE": FIFTEEN, "EG": NINE, "QA": None}  # None: the country has no VAT number
GOOD = [(c, n) for c, n in FORM.items() if n]
BAD = [(c, n) for c in FORM for n in (NINE, FIFTEEN) if n != FORM[c]] + [
    (c, bad) for c, n in GOOD for bad in (n[:-1], n + "1", n[:4] + "-" + n[4:], "EG" + n, n + "\n", "")]


def _doc(country, number=None, version="0.1.0"):
    """A small plan that is valid in its country, so only the number can be refused."""
    text = (C / "examples" / "blueprint-current-version-minimal.json").read_text(encoding="utf-8")
    doc = json.loads(text.replace('"sa.', f'"{country.lower()}.').replace('"SA"', f'"{country}"'))
    doc["compliance"]["countryPack"]["id"] = country.lower()
    doc["meta"]["schemaVersion"] = version
    if number is not None:
        doc["company"]["vatNumber"] = number
    return doc


def _refused_for_the_number(r, number):
    assert not r.ok and r.blueprint is None and r.steps == []
    assert {(i.code, i.path) for i in r.errors} == {("MIG-VALID-001", "/company/vatNumber")}
    assert not number.strip() or number.strip() not in " ".join(i.message for i in r.errors)
    return " ".join(i.message for i in r.errors)


@pytest.mark.parametrize("country", FORM)
def test_a_missing_number_is_not_made_up(country):
    r = migrate(_doc(country))
    assert r.ok and "vatNumber" not in r.blueprint["company"]
    assert [c["path"] for s in r.steps for c in s.changes] == ["/meta/schemaVersion"]


@pytest.mark.parametrize("country, number", GOOD)
def test_a_good_number_arrives_as_it_was(country, number):
    doc = _doc(country, number)
    r = migrate(doc)
    assert r.ok and r.to_version == CURRENT_SCHEMA_VERSION and r.blueprint["company"] == doc["company"]
    assert r.blueprint["company"]["vatNumber"] == number


@pytest.mark.parametrize("country, number", BAD)
def test_a_bad_number_stops_the_migration_before_the_first_step(country, number):
    doc = _doc(country, number)
    before = copy.deepcopy(doc)
    assert "before the first step, as 0.1.0" in _refused_for_the_number(migrate(doc), number)
    assert doc == before


@pytest.mark.parametrize("country, number", BAD)
def test_a_new_label_does_not_carry_a_bad_number_in(country, number):
    _refused_for_the_number(migrate(_doc(country, number, CURRENT_SCHEMA_VERSION)), number)


def test_a_bad_number_in_an_approved_plan_does_not_use_up_the_grant():
    doc, asked = _doc("EG", FIFTEEN), []
    doc["meta"]["buildState"] = "owner_approved"
    grant = OperatorGrant("op_1", True, "aud_1", doc["meta"]["id"], doc["meta"]["revision"], CURRENT_SCHEMA_VERSION)
    r = migrate(doc, allow_non_draft=grant, grant_verifier=lambda g: asked.append(g) or True)
    _refused_for_the_number(r, FIFTEEN)
    assert asked == []


@pytest.mark.parametrize("country", ["AE", "EG", "QA"])
def test_a_saudi_e_invoicing_mode_outside_saudi_arabia_is_refused(country):
    doc = _doc(country, FORM[country])
    doc["compliance"]["eInvoicing"] = {"mode": "zatca_phase2", "environment": "sandbox"}
    r = migrate(doc)
    assert not r.ok and r.blueprint is None
    assert ["BP-EINV-003" in i.message for i in r.errors if i.path == "/compliance/eInvoicing/mode"] == [True]


def test_every_version_has_the_same_rules_for_the_number():
    """Two rules under two labels would let a number through that the other refuses."""
    company = [s["$defs"]["company"] for s in versions.load_versions().values()]
    assert len(company) >= 2 and all(c == company[0] for c in company)
