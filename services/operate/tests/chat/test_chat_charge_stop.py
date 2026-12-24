"""OPR-045: the chat tells a customer the true reason when an AI charge is not confirmed yet."""
import json
from pathlib import Path

import pytest
from chat_helpers import ALICE, collect, make, texts
from chat.errors import TABLE

from agui.errors import STOPS, RunStopped

CODE = "ai_charge_unconfirmed"
MESSAGES = Path(__file__).resolve().parents[4] / "web/app/messages"


@pytest.mark.parametrize("text,row", [("How are sales this month?", 1), ("كيف المبيعات هذا الشهر؟", 2)])
def test_the_turn_ends_with_the_sentence_and_can_be_sent_again(text, row):
    svc, *_ = make(RunStopped(CODE))
    s = svc.open_session(ALICE)
    for _ in range(2):  # the same message id again: it runs again, it is not answered from the stored turn
        evs = collect(svc.send(ALICE, s.session_id, "11111111-1111-4111-8111-111111111111", text))
        assert (evs[-1]["type"], evs[-1]["code"], evs[-1]["message"]) == ("RUN_ERROR", CODE, TABLE[CODE][row])
        assert texts(evs) == ""


def test_an_unknown_stop_stays_a_generic_error():
    svc, *_ = make(RunStopped("free text from somewhere"))
    evs = collect(svc.send(ALICE, svc.open_session(ALICE).session_id, "11111111-1111-4111-8111-111111111111", "hi"))
    assert evs[-1]["code"] == "internal_error"


@pytest.mark.parametrize("locale,row", [("en", 1), ("ar", 2)])
def test_the_screen_shows_the_same_sentence(locale, row):
    shown = json.loads((MESSAGES / f"{locale}.json").read_text("utf-8"))["chat"]["errors"][CODE]
    assert shown == STOPS[CODE][row]
