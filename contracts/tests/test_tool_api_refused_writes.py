"""OPR-004 (ADR-0153, W3): the contract gives one fact one class and one retry advice. Run: python3 -m pytest contracts/tests -q"""
import json
import re
from pathlib import Path

import pytest

C = Path(__file__).resolve().parent.parent
DOC = (C / "tool-api.md").read_text(encoding="utf-8")
README = (C / "README.md").read_text(encoding="utf-8")
ENTRIES = {e["id"]: e for e in json.loads((C / "tool-api-error-catalog.json").read_text(encoding="utf-8"))["entries"]}
S7 = DOC[DOC.index("## 7. Error model"):DOC.index("## 8. Audit fields")]
ROWS = {m[1]: (m[2], m[3]) for m in re.finditer(r"^\| `(\w+)` \| (.*) \| (.*) \|$", S7, re.M)}  # code -> meaning, retryable
CLASS_OF = {i: m[2] for m in re.finditer(r"^\| ((?:`\w+`(?:, )?)+) \| `(\w+)` \|$", S7, re.M) for i in re.findall(r"`(\w+)`", m[1])}


def test_version_and_readme():
    assert re.search(r"^Version: 0\.11\.0$", DOC, re.M)
    assert "| 3 | Tool API | [tool-api.md](tool-api.md) | 0.11.0 |" in README


def test_the_table_of_domain_codes_says_what_the_catalog_says():
    assert len(CLASS_OF) == 14
    assert CLASS_OF == {i: ENTRIES[i]["class"] for i in CLASS_OF}


@pytest.mark.parametrize("state", ["record_already_submitted", "record_already_cancelled", "document_not_submittable"])
def test_a_state_that_does_not_allow_the_action_is_one_class_and_not_retried(state):
    assert (CLASS_OF[state], ENTRIES[state]["class"], ENTRIES[state]["retryable"]) == ("guard_failed", "guard_failed", False)


def test_the_two_classes_name_their_own_fact_and_advice():
    meaning, retry = ROWS["conflict"]
    assert all(x in meaning for x in ("`expected_version`", "a field names", "applied plan")) and "state" not in retry
    assert retry.startswith("yes") and "new `idempotency_key`" in retry
    meaning, retry = ROWS["guard_failed"]
    assert "at the version the caller read" in meaning and "state" in meaning and retry == "no"


def test_a_refusal_is_final_for_its_key():
    s6 = DOC[DOC.index("## 6. Idempotency"):DOC.index("## 7. Error model")]
    assert "A stored refusal is final for its key" in s6


def test_the_one_value_of_the_reason_for_a_file_is_said():
    meaning, retry = ROWS["invalid_arguments"]
    assert "`details.reason` is then `file` (said since 0.11.0)" in meaning and retry == "yes, after fixing"
