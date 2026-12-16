"""BPL-047 (Q-53, Q-77): `change_engine` is the one adapter id. The fake reports it and every sample artifact and
example Blueprint names it, so the engine's own name never appears in an artifact (ADR-0016)."""
import ast
import copy
import hashlib
import json
from pathlib import Path

import pytest

from adapter import fake
from adapter.contract import CONTRACTS
from adapter import testkit as t
from compiler.artifact import content_hash
from compiler._deps import bpdiff, blueprint_hash, canonical

CANONICAL = "change_engine"
SAMPLES = sorted((CONTRACTS / "examples").glob("compiled-artifact-*.json"))


def test_fake_reports_the_canonical_id():
    assert fake.ADAPTER_ID == CANONICAL and t.ENGINE_TARGET["adapter"] == CANONICAL


def test_there_are_sample_artifacts():
    assert SAMPLES


@pytest.mark.parametrize("path", SAMPLES, ids=lambda p: p.name)
def test_sample_artifacts_use_the_canonical_id_and_stay_sealed(path):
    a = json.loads(path.read_text(encoding="utf-8"))
    for art in [a] + ([a["inverse"]] if a["inverse"] else []):  # an initial build has no inverse
        assert art["engineTarget"]["adapter"] == CANONICAL
        assert art["integrity"]["contentHash"] == content_hash(art)
        assert art["artifactId"] == "art_" + art["integrity"]["contentHash"][7:39]


def test_example_blueprint_uses_the_canonical_id():
    bp = json.loads((CONTRACTS / "examples" / "blueprint-trading-minimal.json").read_text(encoding="utf-8"))
    assert bp["meta"]["engineTarget"]["adapter"] == CANONICAL


def test_capabilities_reports_it(h):
    assert h.call("capabilities", t.ctx("platform"), {})["result"]["adapterId"] == CANONICAL


# Hard-coded on purpose: reading them from the samples' own steps would let a consistent edit-and-reseal of a sample pass.
PAYMENT_TERMS_FIELD = json.loads("{\"id\": \"payment_terms_days\", \"type\": \"integer\", \"min\": 0, \"max\": 365, \"labels\": {\"ar\": \"مدة السداد بالأيام\", \"en\": \"Payment terms (days)\"}}")
SALES_ORDER_FLOW_WITH_ON_HOLD = json.loads("{\"id\": \"sales_order_flow\", \"entity\": \"sales_order\", \"labels\": {\"ar\": \"مسار أمر البيع\", \"en\": \"Sales order flow\"}, \"states\": [{\"id\": \"draft\", \"kind\": \"initial\", \"labels\": {\"ar\": \"مسودة\", \"en\": \"Draft\"}}, {\"id\": \"pending_approval\", \"kind\": \"normal\", \"locksEditing\": true, \"labels\": {\"ar\": \"بانتظار الاعتماد\", \"en\": \"Pending approval\"}}, {\"id\": \"approved\", \"kind\": \"normal\", \"locksEditing\": true, \"labels\": {\"ar\": \"معتمد\", \"en\": \"Approved\"}}, {\"id\": \"on_hold\", \"kind\": \"normal\", \"labels\": {\"ar\": \"معلّق\", \"en\": \"On hold\"}}, {\"id\": \"delivered\", \"kind\": \"final\", \"locksEditing\": true, \"labels\": {\"ar\": \"تم التسليم\", \"en\": \"Delivered\"}}, {\"id\": \"cancelled\", \"kind\": \"final\", \"locksEditing\": true, \"labels\": {\"ar\": \"ملغى\", \"en\": \"Cancelled\"}}], \"transitions\": [{\"id\": \"submit_small\", \"from\": \"draft\", \"to\": \"approved\", \"actionLabels\": {\"ar\": \"اعتماد\", \"en\": \"Confirm\"}, \"allowedRoles\": [\"sales_rep\", \"owner\"], \"guards\": [{\"field\": \"total_amount\", \"op\": \"lt\", \"value\": 50000}]}, {\"id\": \"submit_large\", \"from\": \"draft\", \"to\": \"pending_approval\", \"actionLabels\": {\"ar\": \"إرسال للاعتماد\", \"en\": \"Send for approval\"}, \"allowedRoles\": [\"sales_rep\", \"owner\"], \"guards\": [{\"field\": \"total_amount\", \"op\": \"gte\", \"value\": 50000}], \"notify\": [\"owner\"]}, {\"id\": \"approve_large\", \"from\": \"pending_approval\", \"to\": \"approved\", \"actionLabels\": {\"ar\": \"اعتماد\", \"en\": \"Approve\"}, \"allowedRoles\": [\"owner\"], \"approval\": \"large_order_approval\"}, {\"id\": \"deliver\", \"from\": \"approved\", \"to\": \"delivered\", \"actionLabels\": {\"ar\": \"تأكيد التسليم\", \"en\": \"Confirm delivery\"}, \"allowedRoles\": [\"warehouse_keeper\", \"owner\"]}, {\"id\": \"cancel_draft\", \"from\": \"draft\", \"to\": \"cancelled\", \"actionLabels\": {\"ar\": \"إلغاء\", \"en\": \"Cancel\"}, \"allowedRoles\": [\"sales_rep\", \"owner\"]}, {\"id\": \"hold\", \"from\": \"approved\", \"to\": \"on_hold\", \"actionLabels\": {\"ar\": \"تعليق\", \"en\": \"Hold\"}, \"allowedRoles\": [\"owner\"]}, {\"id\": \"release\", \"from\": \"on_hold\", \"to\": \"approved\", \"actionLabels\": {\"ar\": \"إلغاء التعليق\", \"en\": \"Release\"}, \"allowedRoles\": [\"owner\"]}], \"provenance\": {\"source\": \"template\", \"ref\": \"trading_distribution@0.1.0\", \"humanEdited\": true, \"editedBy\": \"owner\"}}")


def _chain():
    """Revisions 1 to 3 of the example Blueprint, rebuilt from the steps the samples carry (PR #476 review finding 2)."""
    r1 = t.blueprint()
    def rev(bp, n):
        b = copy.deepcopy(bp)
        b["meta"]["revision"] = n
        return b
    field = copy.deepcopy(PAYMENT_TERMS_FIELD)
    r2 = rev(r1, 2)
    customer = next(e for e in r2["entities"] if e["id"] == "customer")
    customer["fields"].append(field)
    r3 = rev(r2, 3)
    next(e for e in r3["entities"] if e["id"] == "customer")["fields"] = [f for f in customer["fields"] if f["id"] != field["id"]]
    flow = copy.deepcopy(SALES_ORDER_FLOW_WITH_ON_HOLD)
    r2w = rev(r1, 2)
    r2w["workflows"] = [flow if w["id"] == flow["id"] else w for w in r2w["workflows"]]
    return {"add-field": (r1, r2), "add-workflow-state": (r1, r2w), "remove-field": (r2, r3)}


def _h(d):
    return "sha256:" + hashlib.sha256(canonical(d)).hexdigest()


@pytest.mark.parametrize("name", ["add-field", "add-workflow-state", "remove-field"])
def test_sample_blueprint_and_diff_hashes_match_the_blueprint_chain(name):
    base, target = _chain()[name]
    a = t.sample(name)
    d = bpdiff.diff(base, target)
    ref = a["blueprint"]
    assert (ref["base"], ref["target"]) == ({"hash": blueprint_hash(base), "revision": base["meta"]["revision"]},
                                            {"hash": blueprint_hash(target), "revision": target["meta"]["revision"]})
    assert ref["diffHash"] == _h(d)
    inv = a["inverse"]["blueprint"]
    assert (inv["base"], inv["target"]) == (ref["target"], ref["base"])
    assert inv["diffHash"] == _h(bpdiff.invert(d))
    for art, src in ((a, d), (a["inverse"], bpdiff.invert(d))):  # every diff op is a step source or skipped, exactly once
        covered = sorted([p for s in art["steps"] for p in s["sourceOps"]] + [s["pointer"] for s in art["skippedOps"]])
        assert covered == sorted(op["pointer"] for op in src["ops"])


def _legacy_ids(source):
    """The literal contents of `LEGACY_ADAPTER_IDS` in engine.py source. Fails closed: a missing assignment or a
    value that is not a literal frozenset/set of strings raises, so a reformat cannot blind the ADR-0086 guard."""
    found = None
    for node in ast.walk(ast.parse(source)):
        target = node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else getattr(node, "target", None)
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(target, ast.Name) and target.id == "LEGACY_ADAPTER_IDS":
            if found is not None:
                raise AssertionError("LEGACY_ADAPTER_IDS assigned more than once")
            value = node.value
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in ("frozenset", "set"):
                value = value.args[0] if value.args else ast.Set(elts=[])
            items = ast.literal_eval(value) if value is not None else None
            if not isinstance(items, (set, frozenset, list, tuple)) or not all(isinstance(x, str) for x in items):
                raise AssertionError("LEGACY_ADAPTER_IDS is not a literal set of strings")
            found = frozenset(items)
    if found is None:
        raise AssertionError("LEGACY_ADAPTER_IDS not found in engine.py")
    return found


@pytest.mark.parametrize("src, ids", [
    ('LEGACY_ADAPTER_IDS = frozenset({"frappe"})', {"frappe"}),
    ("LEGACY_ADAPTER_IDS = frozenset({'frappe', 'x'})", {"frappe", "x"}),
    ('LEGACY_ADAPTER_IDS = frozenset(["frappe",])', {"frappe"}),
    ('LEGACY_ADAPTER_IDS: frozenset[str] = frozenset({"frappe"})', {"frappe"}),
    ('LEGACY_ADAPTER_IDS  =  {"frappe"}', {"frappe"}),
    ("LEGACY_ADAPTER_IDS = frozenset()", set()),
])
def test_legacy_alias_detector_reads_any_literal_form(src, ids):
    assert _legacy_ids(src) == ids


@pytest.mark.parametrize("src", ["X = 1", "LEGACY_ADAPTER_IDS = load_ids()", "LEGACY_ADAPTER_IDS = frozenset({NAME})"])
def test_legacy_alias_detector_fails_closed(src):
    with pytest.raises((AssertionError, ValueError)):
        _legacy_ids(src)


def test_legacy_alias_goes_when_adr_0086_is_accepted():
    """ADR-0086 point 3: the engine adapter's legacy `frappe` alias is dropped when ADR-0086 is Accepted."""
    root = CONTRACTS.parent
    adr = next((root / "docs" / "decisions").glob("ADR-0086-*.md")).read_text(encoding="utf-8")
    status = next(line for line in adr.splitlines() if line.startswith("Status:"))
    engine = (root / "apps/engine/change_engine/change_engine/adapter/engine.py").read_text(encoding="utf-8")
    alias_listed = "frappe" in _legacy_ids(engine)
    assert not ("accepted" in status.lower() and alias_listed), "ADR-0086 is Accepted: remove the frappe alias from engine.py"
