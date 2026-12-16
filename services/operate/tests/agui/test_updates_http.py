"""OPR-027 SSE transport, end to end through the ASGI app: what the web client's port sees on the wire.

Scope, auth and resume are each covered at the handler level in test_updates.py; these run the same promises
through `create_app` (HTTP status, content type, SSE framing), the path the browser uses."""
import json

from agui import Principal
from conftest import HOST
from test_updates import FakeFeed, _need_web_stack, cfg_for, note

PATH = "/v1/agent/updates"
ALL = {"surfaces": ["inbox", "board", "hr"]}


def client(deps, feed, **kw):
    _need_web_stack()
    from fastapi.testclient import TestClient
    from agui.app import create_app
    kw.setdefault("max_polls", 1)
    kw.setdefault("poll_seconds", 0)
    deps.updates = cfg_for(feed, **kw)
    return TestClient(create_app(deps))


def post(c, data=None, token="tok-a", host=HOST):
    headers = {"host": host}
    if token is not None:
        headers["authorization"] = f"Bearer {token}"
    return c.post(PATH, json=data if data is not None else ALL, headers=headers)


def frames(r):
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    return [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]


def notes(evs):
    return [e["value"] for e in evs if e.get("name") == "notification.new"]


def last_cursor(evs):
    return [e["value"]["cursor"] for e in evs if e["type"] == "CUSTOM"][-1]


def test_stream_carries_only_the_callers_tenant_and_permitted_surfaces(make):
    deps, _ = make()
    feed = FakeFeed([note(1, tenant_id="t_other", params={"name": "FOREIGN"}),
                     note(2, surface="hr", ref_type="leave_request", audience_roles=("sales", "hr")),
                     note(3, audience_roles=("owner",)),
                     note(4)])
    r = post(client(deps, feed))
    shown = notes(frames(r))
    assert [n["refId"] for n in shown] == ["thr_4"]  # foreign tenant, hr surface (no hr role), other audience: dropped
    assert "FOREIGN" not in r.text and "t_other" not in r.text and "t_acme" not in r.text
    assert all(call[0].tenant_id == "t_acme" and "hr" not in call[1] for call in feed.calls)


def test_another_tenants_session_on_this_host_gets_no_stream(make):
    deps, _ = make()
    feed = FakeFeed([note(1)])
    r = post(client(deps, feed), token="tok-b")  # valid token for t_other, presented at t_acme's host
    assert r.status_code == 401 and not r.headers["content-type"].startswith("text/event-stream")
    assert feed.calls == [] and deps.updates._open == {}


def test_unauthenticated_expired_and_revoked_sessions_get_no_stream(make):
    deps, _ = make()
    feed = FakeFeed([note(1)])
    c = client(deps, feed)
    deps.verifier.revoked.add("tok-a")  # expired or signed out: the verifier refuses it
    for token in (None, "", "tok-unknown", "tok-a"):
        r = post(c, token=token)
        assert r.status_code == 401, token
        assert not r.headers["content-type"].startswith("text/event-stream")
        assert "data:" not in r.text and "notification" not in r.text
    assert feed.calls == [] and deps.updates._open == {}  # the feed was never read; no slot held


def test_session_that_expires_mid_stream_ends_with_an_error_and_nothing_after(make):
    deps, _ = make()

    class ExpiringFeed(FakeFeed):
        def read(self, principal, surfaces, cursor, limit):
            if self.calls:  # second poll: a new item arrives and the session ends while it is read
                self.items.append(note(2))
                deps.verifier.revoked.add("tok-a")
            return super().read(principal, surfaces, cursor, limit)

    evs = frames(post(client(deps, ExpiringFeed([note(1)]), max_polls=3)))
    assert [n["id"] for n in notes(evs)] == ["n1"]
    kinds = [e["type"] for e in evs]
    assert kinds[-1] == "RUN_ERROR" and "RUN_FINISHED" not in kinds
    assert "thr_2" not in json.dumps(evs)  # read before the expiry was seen, never sent
    assert deps.updates._open == {}


def test_reconnect_resumes_after_the_last_frame_without_duplicates(make):
    deps, _ = make()
    feed = FakeFeed([note(1), note(2), note(3)])
    c = client(deps, feed)
    first = frames(post(c))
    feed.items += [note(4), note(5)]
    second = frames(post(c, dict(ALL, cursor=last_cursor(first))))
    a, b = [n["id"] for n in notes(first)], [n["id"] for n in notes(second)]
    assert a == ["n1", "n2", "n3"] and b == ["n4", "n5"] and not set(a) & set(b)
    third = frames(post(c, dict(ALL, cursor=last_cursor(second))))  # nothing new: a ping, no replay
    assert notes(third) == [] and any(e.get("name") == "live.ping" for e in third)


def test_reconnect_from_a_heartbeat_skips_what_was_hidden_and_shows_only_new_items(make):
    deps, _ = make()
    feed = FakeFeed([note(1), note(2, audience_roles=("owner",))])
    c = client(deps, feed, max_polls=2)
    first = frames(post(c))
    assert [n["id"] for n in notes(first)] == ["n1"] and first[-2]["name"] == "live.ping"
    feed.items.append(note(3))
    second = frames(post(c, dict(ALL, cursor=last_cursor(first))))
    assert [n["id"] for n in notes(second)] == ["n3"]


def test_a_cursor_from_another_session_or_tenant_is_refused_not_replayed(make):
    deps, _ = make()
    feed = FakeFeed([note(1)])
    c = client(deps, feed)
    cur = last_cursor(frames(post(c)))
    assert post(c, dict(ALL, cursor=cur), token="tok-u2").status_code == 400  # same tenant, other user
    # the same subject and roles in another tenant: the cursor is bound to the tenant
    deps.verifier.tokens["tok-o"] = Principal("t_other", "u_1", ("sales",), "s1")
    assert post(c, dict(ALL, cursor=cur), token="tok-o", host="other.example.test").status_code == 400
