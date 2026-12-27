import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "factory"))     # the drafting tests: real records, fake port

import test_drafting as T  # noqa: E402
from test_drafting import env as component_env  # noqa: E402, F401  (a fixture)

TITLE = "field.visit_checklist.title"
TEST_CORE = ("import json\nfrom pathlib import Path\n\n\ndef test_manifest_has_capability():\n"
             "    m = json.loads((Path(__file__).parents[1] / 'manifest.json').read_text(encoding='utf-8'))\n"
             "    assert m['provides'][0]['capability'] == 'field.visit_checklist'\n")
TEST_AR = ("import json\nfrom pathlib import Path\n\n\ndef test_arabic_title_present():\n"
           "    t = json.loads((Path(__file__).parents[1] / 'translations.json').read_text(encoding='utf-8'))\n"
           f"    assert t['ar']['{TITLE}']\n")
TRANS = json.dumps({"ar": {TITLE: "قائمة فحص الزيارة"}, "en": {TITLE: "Visit checklist"}}, ensure_ascii=False)
GOOD = {"tests/test_core.py": TEST_CORE, "tests/test_arabic.py": TEST_AR, "translations.json": TRANS}


def reply_of(files):
    return json.dumps({"files": [{"path": p, "content": c} for p, c in files.items()]}, ensure_ascii=False)


@pytest.fixture
def env(component_env):  # noqa: F811
    """`env` of the drafting tests, but every `draft` call drafts the tests and translations (`draft_tests`)."""
    def _env(reply=None, **kw):
        out = component_env(reply=reply_of(GOOD) if reply is None else reply, **kw)
        out[0].draft = out[0].draft_tests
        return out
    return _env


def go(drafter, edit=None):
    """Draft the tests of an approved record; `edit` changes that record first, as a writer who holds the seal key."""
    rid = T.approve(drafter.source)
    if edit:
        T.forge(drafter.source, edit)
    return drafter.draft_tests(rid, T.NOW)
