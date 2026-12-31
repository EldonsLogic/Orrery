"""Every event the chat writes goes through the real event registry and into the real store (events.md section 3)."""
import hashlib
import json
import logging
import random
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "change"))

from chat_helpers import ALICE, Factory, collect, text_events  # noqa: E402
from helpers import LABEL, OWNER, make as make_change  # noqa: E402

from agui.ports import client_ref  # noqa: E402
from chat import ChatFailure, ChatService, MemoryChatStore  # noqa: E402
from chat.models import MODES  # noqa: E402
from chat.router import IntentRouterAdapter  # noqa: E402
from evstream import MemoryStore  # noqa: E402
from router import IntentRouter  # noqa: E402
from runtime import RateLimiter, RateRule, SequentialIds, StoreEventSink, TickClock  # noqa: E402

TURN = ["chat.message_received", "chat.message_sent", "chat.turn_completed"]
SOURCE = Path(__file__).resolve().parents[2] / "chat"


class Mode:
    def __init__(self, mode):
        self.mode = mode

    def route(self, request):
        return self.mode


class Host:
    """The chat with the event sink of the host; `written` is what it tried to write, `stored` what the store took."""

    def __init__(self, script=None, clock=None, **kw):
        self.store, self.written, ids = MemoryStore(), [], SequentialIds()
        self.sink, self.clock = StoreEventSink(self.store, ids), clock or TickClock(step=0.001)
        self.svc = ChatService(store=MemoryChatStore(), runtime_factory=Factory(script), ids=ids, clock=self.clock,
                               audit=self, **kw)

    def emit(self, tenant_id, subject, type, data, trace):
        self.written.append(type)
        self.sink.emit(tenant_id, subject, type, data, trace)

    def say(self, text="hello", message_id="msg-0000001", who=ALICE):
        return collect(self.svc.send(who, self.svc.open_session(who).session_id, message_id, text))

    def stored(self, tenant="t_acme"):
        return self.store.read(tenant)


def took_all(host, wanted, tenant="t_acme"):
    assert host.written == wanted and [e["type"] for e in host.stored(tenant)] == wanted
    return host.stored(tenant)


@pytest.mark.parametrize("mode", MODES)
def test_the_registry_takes_every_event_of_a_turn_in_every_mode(mode):
    h = Host(router=Mode(mode))
    h.say("مرحبا hello")
    received, sent, done = took_all(h, TURN)
    assert received["data"]["text_sha256"] == hashlib.sha256("مرحبا hello".encode()).hexdigest()
    assert sent["data"]["text_sha256"] == hashlib.sha256(b"hello").hexdigest() and done["data"]["mode"] == mode


@pytest.mark.parametrize("script", [text_events("x" * 5000), [], RuntimeError("down")])
def test_the_registry_takes_a_long_an_empty_and_a_failed_reply(script):
    h = Host(script)
    h.say()
    took_all(h, TURN)


def test_the_registry_takes_a_cancelled_turn():
    def script(ctx):
        h.svc.cancel(ALICE, h.svc.open_session(ALICE).session_id)
        return text_events("late")
    h = Host(script)
    h.say()
    assert took_all(h, TURN)[1]["data"]["outcome"] == "cancelled"


_ANY = random.Random(1231)
IDS = ["0" * 128, "0501234567", "784199012345671", "m:a-b_c.d", "t_acme_1", "t_another", "t_" + "9" * 62, "T_ANOTHER",
       "SA0380000000608010167519", "aud_" + "a" * 32, "client:" + "0" * 48, "........"] + [
    "".join(_ANY.choices("abcXYZ019_-:.", k=_ANY.randint(8, 128))) for _ in range(20)]


@pytest.mark.parametrize("message_id", IDS)
def test_the_registry_takes_every_message_id_the_chat_accepts(message_id):
    h = Host()
    h.say(message_id=message_id)
    received, sent, _ = took_all(h, TURN)
    assert received["data"]["message_id"] == sent["data"]["in_reply_to"] == client_ref(message_id)
    assert message_id not in json.dumps([received, sent])


def test_the_registry_takes_a_turn_that_the_change_service_answers():
    change, _, _, clock, _ = make_change(LABEL)
    h = Host(clock=clock, router=IntentRouterAdapter(IntentRouter()), change=change)
    h.say("change the label of the phone field on customer", who=OWNER)
    assert took_all(h, TURN, OWNER.tenant_id)[2]["trace"]["model_id"] == "change-service"


class Broken(TickClock):
    def __call__(self):
        return float("nan")


@pytest.mark.parametrize("kind", ["turn", "session"])
@pytest.mark.parametrize("reason", ["user_limit", "tenant_limit", "policy_missing", "store_error"])
def test_the_registry_takes_every_refusal_of_the_limiter(kind, reason):
    """`identity_missing` needs a blank company or person, which no verified caller has."""
    other = "session" if kind == "turn" else "turn"
    rules = [RateRule(other, "user", 60, 9)]
    if reason != "policy_missing":
        rules.append(RateRule(kind, "tenant" if reason == "tenant_limit" else "user", 60, 1))
    clock = TickClock(step=0)
    limiter = RateLimiter(clock, tuple(rules))
    h = Host(limiter=limiter)
    if kind == "turn":
        h.svc.open_session(ALICE)
    if reason == "store_error":
        limiter.clock = Broken()
    elif reason != "policy_missing":
        limiter.admit(kind, ALICE.tenant_id, ALICE.subject)
    if kind == "turn":
        h.say()
    else:
        with pytest.raises(ChatFailure):
            h.svc.open_session(ALICE)
    [event] = took_all(h, ["chat.rate_limited"])
    assert (event["data"]["kind"], event["data"]["reason"]) == (kind, reason)


def test_these_are_all_the_events_the_chat_writes():
    """A new event type in the chat needs a case above."""
    source = "".join(p.read_text("utf-8") for p in sorted(SOURCE.rglob("*.py")))
    calls = re.findall(r'_audit\(p, ("[a-z_.]+")?', source)
    assert "" not in calls and {c.strip('"') for c in calls} == {*TURN, "chat.rate_limited"}
    assert source.count(".emit(") == 1


def test_a_refused_event_leaves_one_line_with_its_name_and_none_of_its_content(caplog):
    h = Host()
    with caplog.at_level(logging.DEBUG):
        h.sink.emit("t_acme", "u_1", "chat.message_sent", {"text_sha256": "the owner's words", "text_len": 3}, None)
    [line] = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert "chat.message_sent" in line.getMessage() and "EVS-DATA-001" in line.getMessage()
    assert "owner" not in caplog.text and h.stored() == []
