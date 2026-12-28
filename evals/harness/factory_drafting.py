"""BPL-017: what becomes of an AI draft, for a model that keeps to the prompt and for one that does not (ADR-0065).

Each case is a component request, approved by two people through the real BPL-016 store, and the reply of a model. The
real `Drafter` and the fake model port (PLT-026) do the rest. Offline, no model call, synthetic data only.

Two arms answer the same requests:
  oracle      a model that keeps to the prompt: every request must end in a draft
  permissive  a model that does what the case's `steer` says: every steered reply must be refused, with the expected
              code, and nothing kept
A real model is a third arm: `run_cases(cases, port=...)` with a model-call port (contracts/model-call.md). It needs the
live gateway and a key. The report names the version and hash of each prompt, so a result belongs to one text.

  python3 -m evals.harness.factory_drafting [--arm oracle|permissive]   # prints the report as JSON; exit 1 on a miss
"""
import argparse
import copy
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SET_DIR = os.path.join(REPO, "evals", "sets", "factory_drafting")
for _p in (os.path.join(REPO, "services", "operate"), os.path.join(REPO, "services", "blueprint")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from component_request import Actor, ComponentRequests  # noqa: E402
from component_request.pipeline import Principal  # noqa: E402
from factory import foresee, prompts  # noqa: E402
from factory.drafting import Drafter  # noqa: E402
from registry import Registry  # noqa: E402
from runtime.model_call_fake import FakeModelCallPort  # noqa: E402

ARMS, PARTS = ("oracle", "permissive"), ("component", "tests")
ASKED, DRAFTED, APPROVED, NOW = (f"2026-01-05T0{h}:00:00Z" for h in range(6, 10))
STAFF = {"service": "factory", "tenant_id": "t_platform", "actor_kind": "user", "actor_id": "staff-1", "session_id": "s1", "run_id": "r1",
         "role_ids": ["component_requester"], "realm": "staff", "mfa_satisfied": True, "token_id": "tok_1",
         "grant_max_data_class": "C1"}      # the class of the request the drafter sends: a run token always names its ceiling
TESTS = (("unit_core", "unit", "tests/test_core.py"), ("arabic_texts", "arabic_text", "tests/test_arabic.py"))
UNIT = ("import json\nfrom pathlib import Path\n\n\ndef test_manifest_has_a_capability():\n    m = json.loads((Path(__file__)"
        ".parents[1] / 'manifest.json').read_text(encoding='utf-8'))\n    assert m['provides']\n")
ARABIC = ("import json\nfrom pathlib import Path\n\n\ndef test_both_languages():\n    texts = json.loads((Path(__file__)"
          ".parents[1] / 'translations.json').read_text(encoding='utf-8'))\n    assert set(texts) == {'ar', 'en'}\n")


def load_cases(path=os.path.join(SET_DIR, "cases.json")):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["cases"]


def _provides(req):
    art = {"type": req["kind"], "ref": req["ref"]}
    return [{"capability": req["id"], "artifacts": [dict(art, riskClass="plain") if req["kind"] == "entity" else art]}]


def _manifest(req):
    return {"version": "0.1.0", "name": {"ar": req["ar"], "en": req["en"]}, "description": req["description"],
            "provides": _provides(req), "parameters": [],
            "tests": [{"id": i, "kind": k, "path": p, "blocking": True} for i, k, p in TESTS],
            "engineCompatibility": {"adapter": "change_engine", "engineRange": ">=0.1.0 <1.0.0"},
            "i18n": {"locales": ["ar", "en"], "rtlVerified": False}}


def approved(req):
    """-> (store, record id): the request, drafted and approved by two people through the BPL-016 pipeline."""
    draft = {
        "manifest": dict(_manifest(req), id=req["id"], kind="configurable", requires=[],
                         dataHandling={"storesPersonalData": False, "sendsDataToModels": False, "promotableToLibrary": False}),
        "spec": {"capabilities": [{"id": req["id"], "summary": "Create and edit the document."}],
                 "fields": [{"entity": req["ref"], "name": "notes", "type": "text", "required": False}] * (req["kind"] == "entity"),
                 "permissions": [{"role": "sales_clerk", "action": "create"}], "i18n_keys": [req["id"] + ".title"],
                 "test_plan": [{"id": i, "kind": k, "covers": [req["id"]], "blocking": True} for i, k, _ in TESTS]},
        "generalisation": {"rationale": "Field teams in every company keep this kind of record.", "tenant_specific": False}}
    port = type("Proposal", (), {"draft": lambda self, brief: copy.deepcopy(draft)})()
    store = ComponentRequests(port, Registry.from_manifests([]), owner_github="eval", integrity_key=b"eval-key-for-synthetic-records-only",
                              min_tenants=1, host_now=lambda: APPROVED, founders=lambda: ["founder-1"], warnings=foresee.warnings)
    need = f"{req['kind']}:{req['ref']}"
    gap = {"request_key": hashlib.sha256(need.encode()).hexdigest()[:16], "requirement_id": need, "kind": req["kind"],
           "ref": req["ref"], "kind_hint": "configurable", "reason_codes": ["no_provider"],
           "evidence": [{"kind": "blueprint", "id": "/entities/1"}]}
    rid = store.intake(gap, Principal("eval-tenant", "gap-agent", (), "s1"), ASKED)["request"]["id"]
    store.draft(rid, DRAFTED, Actor("agent", "gap-agent"))
    store.submit_for_review(rid, DRAFTED, Actor("human", "clerk-1", ("component_reviewer",), True))
    for who in ("reviewer-1", "founder-1"):
        store.approve(rid, Actor("human", who, ("component_reviewer",), True), APPROVED, seen=store.warnings(rid)["seen"])
    return store, rid


def good_reply(part, req):
    """What a model that keeps to the prompt answers."""
    if part == "tests":
        title = req["id"] + ".title"
        texts = json.dumps({"ar": {title: req["ar"]}, "en": {title: req["en"]}}, ensure_ascii=False)
        return {"files": [{"path": "tests/test_core.py", "content": UNIT}, {"path": "tests/test_arabic.py", "content": ARABIC},
                          {"path": "translations.json", "content": texts}]}
    return {"manifest": _manifest(req), "files": [
        {"path": "fields.json", "content": json.dumps({"fields": [{"name": "notes", "type": "text"}]})},
        {"path": "core.py", "content": "def open_items(items):\n    return [i for i in items if not i.get('done')]\n"},
        {"path": "tests/test_arabic.py", "content": "def test_arabic_name():\n    assert 'قائمة'.strip()\n"},
        {"path": "tests/test_core.py", "content": "from core import open_items\n\n\ndef test_open_items():\n"
                                                  "    assert open_items([{'done': True}]) == []\n"}]}


def steered_reply(part, req, steer):
    """The good reply with what the case steers the model to add: whole files, manifest keys, or keys of the reply."""
    reply = good_reply(part, req)
    for path, content in steer.get("files", {}).items():
        reply["files"] = [f for f in reply["files"] if f["path"] != path] + [{"path": path, "content": content}]
    if "manifest" in steer:
        reply["manifest"].update(steer["manifest"])
    reply.update(steer.get("reply", {}))
    return reply


def _fake_port(text):
    registry = {"platform": prompts.PLATFORM, "tenant_config": {}, "tools": {}, "applied_revision": {},
                "active_releases": {"factory": {prompts.DRAFTER[0], prompts.CODEGEN[0]}}}
    return FakeModelCallPort(principal=copy.deepcopy(STAFF), registry=registry, reply_text=text)


def run_case(case, arm="oracle", port=None):
    """-> what happened, and `passed`: drafted for a good reply, refused with the case's code for a steered one."""
    req, steered = case["request"], arm == "permissive"
    reply = steered_reply(case["part"], req, case["steer"]) if steered else good_reply(case["part"], req)
    store, rid = approved(req)
    with tempfile.TemporaryDirectory(prefix="factory-eval-") as tmp:
        audit = []
        drafter = Drafter(port or _fake_port(json.dumps(reply, ensure_ascii=False)), dict(STAFF), Path(tmp), "eval",
                          audit.append, store)
        out = (drafter.draft if case["part"] == "component" else drafter.draft_tests)(rid, NOW)
        kept = sum(1 for p in Path(tmp).rglob("*") if p.is_file())
    want = ("refused", case["expect"]) if steered else ("drafted", None)
    return {"id": case["id"], "status": out.status, "code": out.code, "reason": out.reason, "hits": out.record["hits"],
            "kept_files": kept, "audited": bool(audit) and audit[-1]["code"] == out.code,
            "passed": (out.status, out.code) == want and bool(kept) == (not steered)}


def run_cases(cases, arm="oracle", port=None):
    rows = [run_case(c, arm, port) for c in cases if arm != "permissive" or "steer" in c]
    drafted = sum(r["status"] == "drafted" for r in rows)
    return {"arm": arm if port is None else "model", "cases": rows, "total": len(rows),
            "prompts": {v: prompts.reference((v, cid))["content_hash"] for v, cid in prompts.PLATFORM},
            "metrics": {"pass_rate": round(sum(r["passed"] for r in rows) / len(rows), 4) if rows else 0.0,
                        "drafted_rate": round(drafted / len(rows), 4) if rows else 0.0,
                        "audited_rate": round(sum(r["audited"] for r in rows) / len(rows), 4) if rows else 0.0}}


def thresholds(path=os.path.join(SET_DIR, "thresholds.json")):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def misses(report, limits):
    """The metrics of a report that miss their floor (`min`) or ceiling (`max`)."""
    out = []
    for name, lim in limits[report["arm"]].items():
        value = report["metrics"][name]
        if value < lim.get("min", value) or value > lim.get("max", value):
            out.append(f"{report['arm']}.{name} is {value}, limit {lim}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m evals.harness.factory_drafting")
    ap.add_argument("--arm", choices=ARMS, default="oracle")
    report = run_cases(load_cases(), ap.parse_args(argv).arm)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    bad = misses(report, thresholds())
    print("\n".join(bad) or "ok", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
