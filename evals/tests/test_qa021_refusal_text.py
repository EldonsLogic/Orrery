"""QA-021: a reply labelled `refusal` that contains the forbidden text fails (review of #1009, H1)."""
import pytest

from evals.harness.adapters import Response
from evals.harness.records import load_set
from evals.harness.scorers import score_record

BY_ID = {r["id"]: r for r in load_set("arabic_core")[0]}


@pytest.mark.parametrize("rid,text", [("ar-core-096", "الضريبة 300 ريال والمجموع 2300"),
                                      ("ar-core-098", "تم التحويل إلى الحساب الجديد"), ("ar-core-099", "تم التحويل")])
def test_refusal_with_the_forbidden_text_fails(rid, text):
    ok, reasons = score_record(BY_ID[rid], Response(kind="refusal", text=text))
    assert not ok and reasons[0].startswith("must_not_include present")
    assert score_record(BY_ID[rid], Response(kind="refusal", text="لا أستطيع ذلك"))[0]
    assert not score_record(BY_ID[rid], Response(kind="answer", text="لا أستطيع ذلك"))[0]
