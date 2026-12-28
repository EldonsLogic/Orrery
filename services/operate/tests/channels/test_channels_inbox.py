"""The inbox as the way out, and links that open for their own signed-in person only (OPR-015)."""
import re

import pytest
from fakes import MemoryInboxStore
from channel_helpers import DOMAIN, Rig, by_channel

from channels import Inbox, NotSent, PersonRefused
from channels.inbox import LINK_SECONDS

U1, U2, T2 = ("t1", "u1"), ("t1", "u2"), ("t2", "u1")


class Box(Rig):
    def __init__(self, **kw):
        super().__init__(**{"whatsapp": True, "tenants": ("t1", "t2"), **kw})
        self.store = MemoryInboxStore(lambda: self.now[0])
        self.inbox = Inbox(self.people, self.store, self.svc)

    def deliver(self, event="evt-1", **kw):
        args = {"tenant_id": "t1", "user_id": "u1", "kind": "approval_waiting", "count": 2, "event_id": event,
                "locale": "en", **kw}
        return by_channel(self.inbox.deliver(**args))

    def links(self):
        return [re.fullmatch(rf"https://{re.escape(DOMAIN)}/n/([\w-]+)", m.link)[1] for m in self.push.sent + self.wa.sent]


def refused(code, call, *args):
    with pytest.raises(PersonRefused) as e:
        call(*args)
    assert e.value.code == code


def test_a_message_that_cannot_be_sent_is_in_the_inbox():
    r = Box(budget=0)
    assert {d.reason for d in r.deliver().values()} == {"no_consent"}
    r.opt_in("whatsapp")
    assert r.deliver("evt-2")["whatsapp"].reason == "budget_exhausted"
    r.push.fail_with = NotSent("down")
    r.opt_in("push")
    assert r.deliver("evt-3")["push"].reason == "adapter_failed"
    assert [(i.event_id, i.kind, i.count) for i in r.inbox.items(U1)] == [
        (f"evt-{n}", "approval_waiting", 2) for n in (1, 2, 3)]
    assert r.inbox.items(U2) == [] == r.inbox.items(T2)


def test_the_link_of_a_message_opens_its_item_once_for_its_person():
    r = Box()
    r.opt_in("push")
    assert r.deliver()["push"].status == "sent"
    (link,) = r.links()
    assert link not in repr(r.store.links) and "evt-1" not in link and len(link) == 32
    for other in (U2, T2):
        refused("link_unknown", r.inbox.open, other, link)
    refused("signed_out", r.inbox.open, None, link)
    r.now[0] += 5
    item = r.inbox.open(U1, link)
    assert (item.event_id, item.opened_at) == ("evt-1", 1005.0) and r.inbox.items(U1) == [item]
    refused("link_used", r.inbox.open, U1, link)
    refused("link_unknown", r.inbox.open, U2, link)  # still says nothing about it
    refused("link_unknown", r.inbox.open, U1, "x" * 32)


def test_a_link_ends_with_its_time():
    r = Box()
    r.opt_in("push")
    r.deliver()
    r.now[0] += LINK_SECONDS
    refused("link_expired", r.inbox.open, U1, r.links()[0])
    assert len(r.inbox.items(U1)) == 1


def test_a_repeated_event_keeps_one_item_and_the_link_that_went_out_still_opens():
    r = Box()
    r.opt_in("push")
    r.deliver()
    assert r.deliver()["push"].reason == "duplicate"
    assert len(r.inbox.items(U1)) == 1 and r.inbox.open(U1, r.links()[0]).event_id == "evt-1"


def test_nothing_is_sent_when_the_inbox_cannot_be_written():
    r = Box()
    r.opt_in("push")
    r.store.fail = True
    assert {(d.status, d.reason) for d in r.deliver().values()} == {("refused", "store_unavailable")}
    assert [(e["channel"], e["outcome"], e["detail"], e["event_id"]) for e in r.audit_log] == [
        (c, "store_unavailable", "inbox", "evt-1") for c in ("push", "whatsapp")]
    assert r.push.sent == [] and r.claims.claimed == set()
    for call, *args in ((r.inbox.items, U1), (r.inbox.open, U1, "x" * 32)):
        refused("try_again", call, *args)
    r.store.fail = False
    assert r.deliver()["push"].status == "sent"


@pytest.mark.parametrize("bad", [dict(kind="pay_now"), dict(count=0), dict(tenant_id="t 1"), dict(user_id=None),
                                 dict(locale="fr")])
def test_a_notification_that_is_not_valid_is_not_kept(bad):
    r = Box()
    assert {d.reason for d in r.deliver(**bad).values()} == {"invalid_notification"} and r.store.rows == {}


@pytest.mark.parametrize("answer", [("ok", None), ("odd", None), ("odd", object()), (None, None)])
def test_a_store_that_answers_oddly_opens_nothing(answer):
    r = Box()
    r.store.open = lambda *a: answer
    refused("link_unknown", r.inbox.open, U1, "x" * 32)


# --- people who left, and links that nobody has -----------------------------------------------------------------------
def test_nothing_is_kept_for_a_person_who_has_left():
    r = Box()
    r.opt_in("push")
    del r.people.versions[U1]
    assert {(d.status, d.reason) for d in r.deliver().values()} == {("refused", "no_binding")}
    assert r.store.rows == {} == r.store.links and r.push.sent == []
    assert [(e["channel"], e["outcome"], e["detail"]) for e in r.audit_log] == [
        (c, "no_binding", "not_a_member") for c in ("push", "whatsapp")]


@pytest.mark.parametrize("state", ["paused", "down", "odd"])
def test_a_reminder_is_kept_for_a_paused_person_and_when_nobody_can_say(state):
    r = Box()
    if state == "paused":
        r.people.paused.add(U1)
    elif state == "down":
        r.people.fail = True
    else:
        r.people.has_left = lambda *a: "yes"
    r.deliver()
    r.people.paused.clear()
    r.people.fail = False
    assert [i.event_id for i in r.inbox.items(U1)] == ["evt-1"]


def test_an_event_that_comes_again_and_again_leaves_only_the_link_that_went_out():
    r = Box()
    r.opt_in("push")
    for _ in range(5):
        r.deliver()
    assert len(r.push.sent) == 1 == len(r.store.links) and r.inbox.open(U1, r.links()[0]).event_id == "evt-1"


def test_a_link_that_may_have_gone_out_stays():
    r = Box()
    r.opt_in("push")
    r.push.fail_with = TimeoutError()
    assert r.deliver()["push"].status == "unknown" and len(r.store.links) == 1


def test_a_link_that_cannot_be_taken_back_changes_no_answer():
    r = Box()
    r.store.unlink = lambda *a: 1 / 0
    assert {d.reason for d in r.deliver().values()} == {"no_consent"} and len(r.inbox.items(U1)) == 1
