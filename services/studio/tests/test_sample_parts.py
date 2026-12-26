"""WEB-062: which parts of a plan the approval page marks as only a sample. The place of a part's manifest decides."""
from __future__ import annotations

import shutil

import pytest

from services.studio import apphost, sample_parts as rule
from test_apphost import draft, finish
from test_apphost_decide import enrolled, serve, view

P = apphost.P


@pytest.fixture(params=["with decisions", "for reading only"])
def host(request):
    srv = serve(enrolled()[0] if request.param == "with decisions" else None)
    yield srv
    srv.shutdown()
    srv.server_close()


def registered(srv):
    """The owner gave a VAT number: the plan of a Saudi company has e-invoicing with it. The host without an AI reads none from the chat."""
    answers = next(iter(srv.deps.runtime._sessions.values()))[0].answers
    for qid, values in (("q_vat_registered", {"vat_registered": True}), ("q_vat_number", {"vat_number": "300012345600003"})):
        answers[qid] = {"values": values, "source": "owner", "status": "confirmed"}


@pytest.mark.parametrize("country", ["Saudi Arabia", "Egypt"])
def test_the_approval_page_is_told_every_part_that_is_only_a_sample_and_no_other(host, country):
    finish(host, country)
    if country == "Saudi Arabia":
        registered(host)
    page = view(host)
    parts = [i["id"] for s in page["sections"] if s["id"] == "summary" for i in s["items"] if i["kind"] == "component"]
    assert parts == [c["id"] for c in draft(host)[1]["blueprint"]["components"]]
    assert page["samples"] == [p for p in parts if (P.REGISTRY_DIR / f"{p}.json").exists()]
    assert [p for p in parts if p not in page["samples"]] == [p for p in parts if (P.REPORTS_DIR / f"{p}.json").exists()]
    assert "core.customer" in page["samples"] and "reports.sales_overview" in set(parts) - set(page["samples"])   # both kinds are there
    assert ("compliance.zatca_sa" in page["samples"]) is (country == "Saudi Arabia")


def test_a_part_is_a_sample_until_its_manifest_stands_in_our_library(monkeypatch, tmp_path):
    plan = {"components": [{"id": i} for i in ("compliance.zatca_sa", "core.customer", "reports.vat_summary", "core.unheard_of")]}
    assert rule.sample_parts(plan) == ["compliance.zatca_sa", "core.customer", "core.unheard_of"]
    shutil.copytree(rule.LIBRARY, tmp_path / "library")
    (tmp_path / "library" / "compliance").mkdir()
    shutil.copy(P.REGISTRY_DIR / "compliance.zatca_sa.json", tmp_path / "library" / "compliance")   # its name still says "(fixture)"
    monkeypatch.setattr(rule, "LIBRARY", tmp_path / "library")
    assert rule.sample_parts(plan) == ["core.customer", "core.unheard_of"]


def test_only_the_demos_own_answer_says_it(host, monkeypatch):
    """The review that the product serves has no such list, so its page marks nothing."""
    finish(host)
    blueprint = draft(host)[1]["blueprint"]
    seen, real = [], apphost.for_screen
    monkeypatch.setattr(apphost, "for_screen", lambda v, b: seen.append(v) or real(v, b))
    page = view(host)
    assert "samples" not in seen[0] and page["samples"] == rule.sample_parts(blueprint)
