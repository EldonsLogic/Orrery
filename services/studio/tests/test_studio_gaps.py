"""WEB-062: what the owner review calls "not covered". The library's reports count as covered, and every gap that is
really open keeps its line and has a plain sentence in both languages."""
from __future__ import annotations

import json
import shutil

import pytest

from services.studio import apphost  # first: it puts the interview packages on the path
from services.studio import _paths as P
from services.studio import review
from interview.apply_answers import DROP, apply_answers

WORDS = {lang: json.loads((P.REPO / "web" / "app" / "messages" / f"{lang}.json").read_text(encoding="utf-8"))
         ["ownerApproval"]["gap"]["item"] for lang in ("en", "ar")}
PLACES = [("sa", True), ("sa", False), ("ae", True), ("ae", False), ("eg", True), ("eg", False), ("qa", False)]


def open_items(country, vat, answers=()):
    bp = apphost.instantiate(apphost.TEMPLATE, {"name_en": "Al Noor Trading", "name_ar": "النور للتجارة", "country": country,
                                                "branches": 2, "vat_registered": vat}, now="2026-12-23T00:00:00Z")
    bp = apply_answers(bp, dict(answers)).blueprint
    gap = review.analyse(bp, review.library(), "sandbox")
    return {r["ref"] for r in gap["requirements"] if r["status"] != "covered"}


@pytest.mark.parametrize("country,vat", PLACES)
@pytest.mark.parametrize("answers", [{}, {q: False for q in DROP}])
def test_every_open_item_has_plain_words(country, vat, answers):
    found = open_items(country, vat, answers)
    assert {"platform.approvals", "platform.roles"} <= found  # real gaps stay on the list
    assert (f"vat.{country}" in found) is vat
    for ref in found:
        group, name = ref.split(".")
        assert WORDS["en"][group][name] and WORDS["ar"][group][name] != WORDS["en"][group][name]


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
