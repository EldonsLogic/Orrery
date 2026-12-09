import copy
import json
import sys
from pathlib import Path

import pytest

BP = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BP))
sys.path.insert(0, str(BP / "tests" / "component_request"))      # cr_support: the real BPL-016 pipeline and fakes
sys.path.append(str(BP.parent / "operate"))   # the PLT-026 fake model port; appended so blueprint packages (metrics) win

from cr_support import AGENT, CLERK, REVIEWER, T0, T1, T2, T3, ask, build, gap  # noqa: E402
from runtime.model_call_fake import FakeModelCallPort  # noqa: E402

from factory.codegen.brief import PROMPT_VERSION, RULES_BLOCK  # noqa: E402

PRINCIPAL = {"service": "blueprint-factory", "tenant_id": "t_platform", "actor_kind": "system", "actor_id": "factory",
             "role_ids": ["factory"], "correlation_id": "corr_1"}
CALLER = {k: PRINCIPAL[k] for k in ("tenant_id", "actor_kind", "actor_id", "role_ids")} | {"correlation_id": "corr_1"}

TEST_CORE = ("import json\nfrom pathlib import Path\n\n\ndef test_manifest_has_capability():\n"
             "    m = json.loads((Path(__file__).parents[1] / 'manifest.json').read_text(encoding='utf-8'))\n"
             "    assert m['provides'][0]['capability'] == 'sales.visit_checklist.manage'\n")
TEST_AR = ("import json\nfrom pathlib import Path\n\n\ndef test_arabic_title_present():\n"
           "    t = json.loads((Path(__file__).parents[1] / 'translations.json').read_text(encoding='utf-8'))\n"
           "    assert t['ar']['sales.visit_checklist.title']\n")
TRANS = json.dumps({"ar": {"sales.visit_checklist.title": "قائمة فحص الزيارة", "sales.visit_checklist.reason": "السبب"},
                    "en": {"sales.visit_checklist.title": "Visit checklist", "sales.visit_checklist.reason": "Reason"}},
                   ensure_ascii=False)


def reply_of(files):
    return json.dumps({"files": [{"path": p, "content": c} for p, c in files.items()]}, ensure_ascii=False)


GOOD = {"tests/test_core.py": TEST_CORE, "tests/test_arabic.py": TEST_AR, "translations.json": TRANS}


@pytest.fixture
def approved():
    """(requests, request_id): a real approved, sealed record from the BPL-016 pipeline."""
    s, _ = build()
    rid = ask(s, gap(), T0)["request"]["id"]
    s.draft(rid, T1, AGENT)
    s.submit_for_review(rid, T2, CLERK)
    s.approve(rid, REVIEWER, T3)
    assert s.get(rid)["status"] == "approved"
    return s, rid


@pytest.fixture
def port():
    def make(reply=None, **kw):
        reg = {"platform": {(PROMPT_VERSION, RULES_BLOCK): {"text": "Draft tests and translations only.", "data_class": "C0"}},
               "tenant_config": {}, "tools": {}, "applied_revision": {},
               "active_releases": {"blueprint-factory": (PROMPT_VERSION,)}}
        return FakeModelCallPort(principal=copy.deepcopy(PRINCIPAL), registry=reg,
                                 layers=("tenant",), **({"budgets": {"tenant": 1_000_000}} | kw),
                                 reply_text=reply_of(GOOD) if reply is None else reply)
    return make
