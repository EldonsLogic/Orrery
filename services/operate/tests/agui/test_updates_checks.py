"""OPR-027, ADR-0097 item 11: the audit log holds each refusal and each opening of a stream by itself, and the repeated
checks that said yes as a number per person, screen and minute. The records are those of the real identity service."""
import asyncio
import threading
from collections import Counter

import pytest

from agui.ports import IdentityAdapter

from conftest import make  # noqa: F401  (make is a fixture)
from test_updates import collect, notes
from test_updates_alerts import soon
from test_updates_async import until
from test_updates_rights import T0, tools, world  # noqa: F401  (fixtures)

from identity import MembershipStatus  # on the path since test_updates_rights

MINUTE = T0 // 60 * 60


@pytest.fixture
def checks(world, monkeypatch):
    """Every check the stream asks the identity service for, in order; True: asked as a repeated one."""
    asked, real = [], world.identity.verify_customer_token

    def verify(token, tenant_id, *, repeated=False):
        asked.append(repeated)
        return real(token, tenant_id, repeated=repeated)

    monkeypatch.setattr(world.identity, "verify_customer_token", verify)
    return asked


def records(world, action, decision="allow"):
    return [e for e in world.identity.audit.events() if (e.action, e.decision) == (action, decision)]


def numbers(world):
    """(screen, minute) -> the number of repeated checks on record."""
    out = Counter()
    for e in records(world, "token.verify.repeated"):
        assert (e.subject, e.tenant, e.code) == ("u_1", "t_acme", "OK")
        d = dict(part.split("=") for part in e.detail.split())
        out[d["screen"], int(d["minute"])] += int(d["count"])
    return out


def test_the_opening_is_one_record_and_the_repeated_checks_are_a_number(world, checks):
    evs, _ = collect(world.stream(world.sign_in("u_1", "staff"), now=lambda: T0))
    assert notes(evs) and evs[-1]["type"] == "RUN_FINISHED"
    assert checks[0] is False and all(checks[1:]) and len(checks) > 3
    assert len(records(world, "token.verify")) == 1 and len(records(world, "token.verify.repeated")) == 2
    assert numbers(world) == {("board", MINUTE): len(checks) - 1, ("hr", MINUTE): len(checks) - 1}


def test_each_minute_has_its_own_number_and_none_is_lost(world, checks):
    collect(world.stream(world.sign_in("u_1", "staff"), now=lambda: T0 + 60 * (len(checks) // 3)))
    got = {minute: n for (screen, minute), n in numbers(world).items() if screen == "hr"}
    assert len(got) > 1 and sum(got.values()) == len(checks) - 1 and max(got.values()) <= 3


def test_a_refusal_in_an_open_stream_is_a_record_by_itself(world, checks):
    res = world.stream(world.sign_in("u_1", "staff"), polls=9, now=lambda: T0)
    seen = []
    for frame in res.body:
        seen.append(frame)
        if len(seen) == 2:
            world.identity.repo.bump_membership_session("u_1", "t_acme", status=MembershipStatus.SUSPENDED)
    assert b"permission_denied" in seen[-1]
    assert [e.code for e in records(world, "token.verify", "deny")] == ["IDN-009"]
    assert numbers(world)["hr", MINUTE] == len(checks) - 2  # neither the opening nor the refusal


def test_a_stream_the_client_leaves_still_records_its_number(world, checks):
    res = world.stream(world.sign_in("u_1", "staff"), polls=9, now=lambda: T0)
    next(res.body), next(res.body)
    res.body.close()
    res.body.close()
    assert numbers(world)["hr", MINUTE] == len(checks) - 1 > 0 and len(records(world, "token.verify.repeated")) == 2


def test_the_last_record_is_not_written_on_the_event_loop(world, checks):
    res = world.stream(world.sign_in("u_1", "staff"), polls=9, now=lambda: T0, poll_seconds=30)
    cfg, on = world.deps.updates, []
    real = cfg.ask
    cfg.ask = lambda kind, *a, **kw: (
        kind == "count" and on.append(threading.current_thread().name), real(kind, *a, **kw))[1]

    async def leave():
        frames = res.body.aiter()
        await anext(frames), await anext(frames)
        await frames.aclose()
        await until(lambda: numbers(world))

    asyncio.run(leave())
    assert numbers(world)["hr", MINUTE] == len(checks) - 1 and [n.split("_")[0] for n in on] == ["agui-updates"]


def test_a_number_that_cannot_be_written_ends_the_stream_alerts_and_is_in_the_log(world, checks, monkeypatch, caplog):
    def down(*a, **kw):
        raise OSError("audit down")

    monkeypatch.setattr(world.identity, "record_repeated", down)
    alerts = []
    evs, _ = collect(world.stream(world.sign_in("u_1", "staff"), polls=9, now=lambda: T0 + 60 * len(checks),
                                  on_alert=lambda *a: alerts.append(a)))
    assert notes(evs) == [] and evs[-1]["code"] == "internal_error" and world.deps.updates._open == {}
    assert soon(lambda: ("checks_not_recorded", "t_acme") in alerts)
    for minute in (MINUTE + 120, MINUTE + 180):  # the second check of the stream, and the one that ended it
        assert f"tenant=t_acme person=u_1 screens=board,hr minute={minute} count=1 error=OSError" in caplog.text


def test_a_yes_after_which_the_roles_cannot_be_read_is_in_the_number_and_ends_the_stream(world, checks, monkeypatch):
    res, read = world.stream(world.sign_in("u_1", "staff"), polls=9, now=lambda: T0), world.identity.caller_roles

    def roles(*a):
        if len(checks) == 4:
            raise OSError("roles down")
        return read(*a)

    monkeypatch.setattr(world.identity, "caller_roles", roles)
    evs, _ = collect(res)
    assert evs[-1]["code"] == "permission_denied" and len(checks) == 4
    assert numbers(world) == {("board", MINUTE): 3, ("hr", MINUTE): 3} and len(records(world, "token.verify")) == 1


@pytest.mark.parametrize("missing", ["verify_again", "record_count"])
def test_a_verifier_that_cannot_do_both_records_every_check(world, checks, monkeypatch, missing):
    monkeypatch.setattr(IdentityAdapter, missing, None)
    evs, _ = collect(world.stream(world.sign_in("u_1", "staff"), now=lambda: T0))
    assert notes(evs) and evs[-1]["type"] == "RUN_FINISHED" and len(checks) > 3
    assert not any(checks) and len(records(world, "token.verify")) == len(checks) and not numbers(world)
