"""WEB-062: an Emirates ID has as many digits as a VAT number and is personal. No reader takes one as a registration number, and no AI sees
one. The numbers are made up."""
import json

import pytest

from interview import Interviewer, load_catalog
from interview.catalog import ValueRejected, validate_values, without_personal
from interview.free_text import REGISTRATION, hide_registration, tell

IDS = ["784199012345671", "784-1990-1234567-1", "784 1990 1234567 1", "784.1990.1234567.1", "784/1990/1234567/1", "784_1990_1234567_1", "784 - 1990 - 1234567 - 1",
       "784–1990–1234567–1", "7841990 1234567 1", "٧٨٤١٩٩٠١٢٣٤٥٦٧١", "٧٨٤-١٩٩٠-١٢٣٤٥٦٧-١", "۷۸۴۱۹۹۰۱۲۳۴۵۶۷۱", "784\u200b1990\u200f1234567\u200b1"]
OTHERS = ["100000000000003", "300000000000003", "178419901234567", "7841990123456712", "78419901234567", "784,000", "784 units in 1990", "2784-1990-1234567-1"]


class Port:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def extract(self, request):
        self.calls.append(request)
        return self.reply


def left(text: str) -> str:
    return "".join(str(int(c)) for c in text if c.isdigit())


@pytest.mark.parametrize("number", IDS)
def test_an_emirates_id_is_taken_out_of_a_text_in_every_way_it_is_written(number):
    assert without_personal(f"my card {number}, for 12 people") == "my card …, for 12 people"
    assert without_personal(number) == "…" and left(hide_registration(f"call {number} now")) == ""


@pytest.mark.parametrize("text", OTHERS)
def test_another_number_stays(text):
    assert without_personal(text) is text


@pytest.mark.parametrize("qid", REGISTRATION)
@pytest.mark.parametrize("number", IDS)
def test_no_reader_takes_one_as_a_registration_number(qid, number):
    q = load_catalog().get(qid)
    with pytest.raises(ValueRejected) as refused:
        validate_values(q, {q.keys[0]: number})
    assert not left(str(refused.value))
    for port in (None, Port({"values": {q.keys[0]: number}, "confidence": 1.0})):  # alone as the answer, also when a model says so
        iv = Interviewer(load_catalog(), port)
        s = iv.start("s")
        s.current = qid
        assert iv.answer(s, number).accepted == [] and qid not in s.answers and "199012345671" not in left(json.dumps(vars(s), default=str))
    s, port = iv.start("s"), Port({"facts": [], "other_requests": []})
    s.current = qid
    r = tell(iv, s, number, port)
    assert r.understood == [] and port.calls == [] and qid not in s.answers and "199012345671" not in left(json.dumps(vars(s), default=str))


def test_a_message_to_the_ai_holds_none(catalog=load_catalog()):
    iv, port = Interviewer(catalog), Port({"facts": [], "other_requests": []})
    r = tell(iv, iv.start("s"), "We sell food, my ID is 784 1990 1234567 1", port)
    assert port.calls[0]["untrusted_text"] == "We sell food, my ID is [pd:number]" and r.hidden
