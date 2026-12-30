"""WEB-062: what the owner review calls "not covered". The library's reports count as covered, a sample never covers a tax need
(ADR-0174), and every gap that is really open keeps its line and has plain words in both languages."""
from __future__ import annotations

import json
import shutil

import pytest

from services.studio import apphost  # first: it puts the interview packages on the path
from services.studio import _paths as P
from services.studio import review
from interview.apply_answers import DROP, apply_answers

PAGE = {lang: json.loads((P.REPO / "web" / "app" / "messages" / f"{lang}.json").read_text(encoding="utf-8"))["ownerApproval"] for lang in ("en", "ar")}
WORDS = {lang: page["gap"]["item"] for lang, page in PAGE.items()}
PLACES = [("sa", True), ("sa", False), ("ae", True), ("ae", False), ("eg", True), ("eg", False), ("qa", False)]


NUMBER = "300000000000003"  # made up


def plan_of(country, vat, answers=(), number=None):
    bp = apphost.instantiate(apphost.TEMPLATE, {"name_en": "Al Noor Trading", "name_ar": "النور للتجارة", "country": country, "branches": 2,
                                                "vat_registered": vat, **({"vat_number": number} if number else {})}, now="2026-12-23T00:00:00Z")
    return apply_answers(bp, dict(answers)).blueprint


def status_of(bp):
    return {r["ref"]: r["status"] for r in review.coverage(bp)["requirements"]}


def open_items(country, vat, answers=(), number=None):
    return {ref for ref, status in status_of(plan_of(country, vat, answers, number)).items() if status != "covered"}


@pytest.mark.parametrize("country,vat,number", [(*place, None) for place in PLACES] + [("sa", True, NUMBER)])
@pytest.mark.parametrize("answers", [{}, {q: False for q in DROP}])
def test_every_open_item_has_plain_words(country, vat, number, answers):
    bp = plan_of(country, vat, answers, number)
    found = {ref for ref, status in status_of(bp).items() if status != "covered"}
    assert {"platform.approvals", "platform.roles"} <= found  # real gaps stay on the list
    assert (f"vat.{country}" in found) is vat
    modules, reports = {c["id"] for c in bp["components"]}, {r["id"]: r["labels"] for r in bp["reports"]}
    for ref in found:
        group, _, name = ref.partition(".")
        said = [reports[ref][lang] if ref in reports else PAGE[lang]["module"][group][name] if ref in modules else WORDS[lang][group][name] for lang in ("en", "ar")]
        assert all(said) and said[0] != said[1]


def test_a_sample_never_covers_the_e_invoicing_of_a_plan():
    """The test file `compliance.zatca_sa` describes no real component. A Saudi owner reads what one in the UAE reads."""
    saudi, uae = status_of(plan_of("sa", True, number=NUMBER)), status_of(plan_of("ae", True))
    assert saudi["einvoicing.zatca_phase2"] == uae["einvoicing.uae_e_invoicing"] == "uncovered"
    assert saudi["compliance.zatca_sa"] == saudi["core.sales_invoice"] == "covered"  # as modules of the plan, the samples stand as they did


@pytest.mark.parametrize("country,number", [("sa", None), ("sa", NUMBER), ("ae", None), ("eg", None), ("qa", None)])
def test_no_tax_need_counts_as_covered_in_any_country(country, number):
    """E-invoicing, VAT, the VAT report, payroll and wage protection: the library holds samples of them at most."""
    bp = plan_of(country, country != "qa", number=number)
    bp["compliance"]["payroll"] = {"socialInsurance": "gosi", "wpsEnabled": True}
    if country == "qa":
        bp["compliance"]["vat"]["registered"] = True  # as if there were a VAT
    tax = {r["ref"]: r["status"] for r in review.coverage(bp)["requirements"] if r["kind"] in ("compliance", "vat", "payroll", "wps") or r["ref"] == "vat_summary"}
    assert {f"vat.{country}", f"payroll.{country}", f"wps.{country}", "vat_summary"} <= set(tax)
    assert any(ref.startswith("einvoicing.") for ref in tax) is (country in ("ae", "eg") or number is not None)
    assert {ref for ref, status in tax.items() if status not in ("uncovered", "not_analysed")} == set()


@pytest.mark.parametrize("need", ["vat.sa", "payroll.sa", "wps.sa"])
def test_a_sample_that_says_it_covers_a_tax_need_does_not_count(need, tmp_path, monkeypatch):
    bp = plan_of("sa", True, number=NUMBER)
    bp["compliance"]["payroll"] = {"socialInsurance": "gosi", "wpsEnabled": True}
    folders = {"REGISTRY_DIR": shutil.copytree(P.REGISTRY_DIR, tmp_path / "samples"), "REPORTS_DIR": shutil.copytree(P.REPORTS_DIR, tmp_path / "own")}
    for name, folder in folders.items():
        monkeypatch.setattr(P, name, folder)
    part = json.loads((folders["REGISTRY_DIR"] / "core.customer.json").read_text(encoding="utf-8"))
    part.update(id="made.up", provides=[{"capability": need, "artifacts": [{"type": "function", "ref": need}]}])
    for folder, status in (("REGISTRY_DIR", "uncovered"), ("REPORTS_DIR", "covered")):  # the same file among our own parts does
        (folders[folder] / "made.up.json").write_text(json.dumps(part), encoding="utf-8")
        assert status_of(bp)[need] == status, folder


def test_the_vat_report_counts_once_the_parts_it_needs_are_no_samples(tmp_path, monkeypatch):
    """Its figures come from sales and purchase invoices, and the library holds only samples of those."""
    own = shutil.copytree(P.REPORTS_DIR, tmp_path / "own")
    monkeypatch.setattr(P, "REPORTS_DIR", own)
    shutil.copy(P.REGISTRY_DIR / "core.sales_invoice.json", own)
    assert status_of(plan_of("ae", True))["vat_summary"] == "uncovered"
    shutil.copy(P.REGISTRY_DIR / "purchasing.purchase_invoice.json", own)
    assert status_of(plan_of("ae", True))["vat_summary"] == "covered"


def test_the_owner_reads_the_same_sentence_in_saudi_arabia_as_in_the_uae():
    from agui.ports import Principal
    shown = {}
    for country, mode, place in (("sa", "zatca_phase2", ("in Saudi Arabia", "في السعودية")), ("ae", "uae_e_invoicing", ("in the UAE", "في الإمارات"))):
        view = review.owner_view(plan_of(country, True, number=NUMBER if country == "sa" else None), Principal(tenant_id="t", subject="u", role_ids=("owner",)))
        gaps = next(s for s in view["sections"] if s["id"] == "gaps")
        assert gaps["blocksProduction"] is True
        assert [g["status"] for g in gaps["items"] if g["ref"] == f"einvoicing.{mode}"] == ["uncovered"]
        shown[country] = [WORDS[lang]["einvoicing"][mode].replace(place[i], "") for i, lang in enumerate(("en", "ar"))]
    assert shown["sa"] == shown["ae"]


def test_a_report_counts_only_while_the_library_holds_it(tmp_path, monkeypatch):
    assert not any("sales_overview" in ref for ref in open_items("ae", False))
    shutil.copytree(P.REPORTS_DIR, tmp_path / "reports")
    (tmp_path / "reports" / "reports.sales_overview.json").unlink()
    broken = tmp_path / "reports" / "reports.vat_summary.json"
    broken.write_text(json.dumps({**json.loads(broken.read_text(encoding="utf-8")), "licence": None}), encoding="utf-8")
    monkeypatch.setattr(P, "REPORTS_DIR", tmp_path / "reports")
    assert {"reports.sales_overview", "sales_overview", "reports.vat_summary", "vat_summary"} <= open_items("ae", False)


@pytest.mark.parametrize("country,vat", PLACES)
def test_every_code_name_in_the_plan_has_plain_words(country, vat):
    """What "What we will build" lists: a module by a name of ours, everything else by the plan's own two names."""
    words = {lang: json.loads((P.REPO / "web" / "app" / "messages" / f"{lang}.json").read_text(encoding="utf-8"))["ownerApproval"]
             for lang in ("en", "ar")}
    from agui.ports import Principal
    for answers in ({}, {q: False for q in DROP}, {q: True for q in DROP}):
        bp = apphost.instantiate(apphost.TEMPLATE, {"name_en": "A", "name_ar": "ب", "country": country, "vat_registered": vat},
                                 now="2026-12-23T00:00:00Z")
        bp = apply_answers(bp, dict(answers)).blueprint
        view = review.owner_view(bp, Principal(tenant_id="t", subject="u", role_ids=("owner",)))
        items = next(s for s in view["sections"] if s["id"] == "summary")["items"]
        named = {(i["kind"], i["id"]) for i in items if i["labels"]["en"] and i["labels"]["ar"]}
        for lang in ("en", "ar"):
            value = words[lang]["value"]
            for i in items:
                if i["kind"] == "component":
                    group, name = i["id"].split(".")
                    assert words[lang]["module"][group][name]
                else:
                    assert (i["kind"], i["id"]) in named
                d = i.get("details") or {}
                if i["kind"] == "role":
                    assert all(("entity", p["entity"]) in named and all(value["actions"][a] for a in p["actions"])
                               for p in d["permissions"])
                    assert value["type"][d["scope"]["type"]] and all(("location", v) in named for v in d["scope"]["values"])
                if i["kind"] == "approval":
                    assert ("entity", d["entity"]) in named and value["action"][d["action"]]
                    assert all(value["field"][c["field"]] and value["op"][c["op"]] for c in d["conditions"])
                    assert all(value["mode"][s["mode"]] and ("role", s["approverRole"]) in named for s in d["steps"])
