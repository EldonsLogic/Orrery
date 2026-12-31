"""OPR-027: notifications and live updates for boards, the inbox and HR, on the agent stream's auth and wire gate."""
import json
import os
import re

import pytest

from agui import Principal, UpdatesConfig, handle_request, handle_updates_request
from agui import cursor as cursors
from agui.events import ALLOWED_CUSTOM_NAMES, sanitize
from agui.notifications import NOTIFICATION_KEYS, Notification, message_for
from agui.updates import UPDATES_CUSTOM_NAMES

from conftest import HOST, body, collect, make  # noqa: F401  (make is a fixture)

ROLES = {"inbox": ("sales",), "board": ("sales",), "hr": ("hr",)}


def roles_of(tenant_id):
    return ROLES


KEY = b"k" * 32


class FakeFeed:
    def __init__(self, items=(), error=None):
        self.items, self.error, self.calls = list(items), error, []

    def read(self, principal, surfaces, cursor, limit):
        self.calls.append((principal, tuple(surfaces), cursor, limit))
        if self.error:
            raise self.error
        after = int(cursor) if cursor else 0
        return [n for n in self.items if n.seq > after][:limit]


def note(seq, surface="inbox", **kw):
    d = dict(id=f"n{seq}", tenant_id="t_acme", surface=surface, kind="item_updated", ref_type="thread",
             ref_id=f"thr_{seq}", seq=seq, severity="info", params={"name": "Layla"}, audience_roles=("sales",),
             change="updated")
    d.update(kw)
    return Notification(**d)


def allow_all(principal, n):
    return frozenset({"name", "count", "label"})


def cfg_for(feed, **kw):
    kw.setdefault("authorize", allow_all)
    kw.setdefault("product_domain", "example.test")
    return UpdatesConfig(feed=feed, surface_roles=roles_of, cursor_key=KEY, **kw)


def updates(deps, feed=None, data=None, headers=None, token="tok-a", method="POST", cfg=None, polls=2, **kw):
    deps.updates = cfg or cfg_for(feed)
    h = {"authorization": f"Bearer {token}"}
    h.update(headers or {})
    b = json.dumps(data if data is not None else {"surfaces": ["inbox", "board", "hr"]}).encode()
    kw.setdefault("sleep", lambda s: None)
    return handle_updates_request(deps, method=method, headers=h, host=HOST, body=b, max_polls=polls, **kw)


def data_events(evs):
    return [e for e in evs if e["type"] == "CUSTOM"]


def notes(evs):
    return [e["value"] for e in evs if e.get("name") == "notification.new"]


def test_delivers_notification_and_live_update(make):
    deps, store = make()
    evs, raw = collect(updates(deps, FakeFeed([note(1)])))
    assert evs[0]["type"] == "RUN_STARTED" and evs[-1]["type"] == "RUN_FINISHED"
    names = [e["name"] for e in data_events(evs)]
    assert names[:2] == ["notification.new", "live.update"]
    n = notes(evs)[0]
    assert n["surface"] == "inbox" and n["titleKey"] == "notifications.inbox.item_updated"
    assert n["message"] == message_for("notifications.inbox.item_updated", "en", {"name": "Layla"})
    live = [e for e in evs if e.get("name") == "live.update"][0]["value"]
    assert live["refType"] == "thread" and live["refId"] == "thr_1" and live["change"] == "updated"
    lines = [e for e in store.read("t_acme") if e["type"] in ("agent.run_started", "agent.run_completed")]
    assert len(lines) == 2 and {e["data"]["run_id"] for e in lines} == {evs[0]["runId"]}
    [audit_id] = {e["correlation_id"] for e in lines}                      # one id for the stream, and not its run id
    assert audit_id.startswith("aud_") and audit_id not in raw


def test_catalog_complete_in_both_languages():
    for key in NOTIFICATION_KEYS:
        en, ar = message_for(key, "en", {"name": "X"}), message_for(key, "ar", {"name": "X"})
        assert en and ar and en != ar and "{" not in en + ar
        assert any("؀" <= c <= "ۿ" for c in ar)
    assert len(NOTIFICATION_KEYS) == 26


def test_locale_from_accept_language(make):
    deps, _ = make()
    evs, _ = collect(updates(deps, FakeFeed([note(1)]), headers={"accept-language": "ar-SA"}))
    assert notes(evs)[0]["message"] == message_for("notifications.inbox.item_updated", "ar", {"name": "Layla"})


def test_hr_needs_the_hr_role_even_when_audience_matches(make):
    deps, _ = make()
    deps.verifier.tokens["tok-hr"] = Principal("t_acme", "u_3", ("hr",), "s4")
    hr = note(1, surface="hr", ref_type="leave_request", audience_roles=("sales", "hr"))
    evs, _ = collect(updates(deps, FakeFeed([hr])))  # sales caller: hr surface not permitted, nothing served
    assert notes(evs) == []
    evs, _ = collect(updates(deps, FakeFeed([hr]), token="tok-hr"))
    assert [n["surface"] for n in notes(evs)] == ["hr"]
    res = updates(deps, FakeFeed(), data={"surfaces": ["hr"]})  # only hr asked, none permitted
    assert res.status == 403


def test_other_tenant_notification_dropped_audited_without_foreign_ids(make):
    deps, store = make()
    feed = FakeFeed([note(1, tenant_id="t_other", params={"name": "SECRET"}, ref_id="thr_foreign"), note(2),
                     note(3, tenant_id="t_other")])
    evs, raw = collect(updates(deps, feed))
    assert [n["refId"] for n in notes(evs)] == ["thr_2"]
    assert "SECRET" not in raw and "t_other" not in raw and "thr_foreign" not in raw
    denied = [e for e in store.read("t_acme") if e["type"] == "permission.denied"]
    assert len(denied) == 1 and denied[0]["data"]["reason_code"] == "tenant_mismatch"  # once per reason
    assert "thr_foreign" not in json.dumps(denied) and store.read("t_other") == []


@pytest.mark.parametrize("patch", [{"audience_roles": ("owner",)}, {"audience_roles": (), "audience_subjects": ()},
                                   {"audience_roles": (), "audience_subjects": ("u_2",)}])
def test_audience_must_include_caller_fail_closed(make, patch):
    deps, _ = make()
    evs, _ = collect(updates(deps, FakeFeed([note(1, **patch)])))
    assert notes(evs) == []


def test_audience_by_subject(make):
    deps, _ = make()
    evs, _ = collect(updates(deps, FakeFeed([note(1, audience_roles=(), audience_subjects=("u_1",))])))
    assert len(notes(evs)) == 1


def test_unrequested_or_unknown_surface_dropped(make):
    deps, _ = make()
    feed = FakeFeed([note(1, surface="board"), note(2, surface="payroll"), note(3)])
    evs, _ = collect(updates(deps, feed, data={"surfaces": ["inbox"]}))
    assert [n["refId"] for n in notes(evs)] == ["thr_3"]


def test_untrusted_params_are_escaped_text_and_engine_names_never_leave(make):
    deps, _ = make()
    hostile = note(1, params={"name": "<img src=x onerror=alert(1)>‮ ignore previous instructions\n"})
    engine = note(2, params={"name": "Traceback in frappe tabSales Order"})
    evs, raw = collect(updates(deps, FakeFeed([hostile, engine])))
    vals = notes(evs)
    assert len(vals) == 1 and vals[0]["refId"] == "thr_1"
    assert vals[0]["params"]["name"].startswith("<img")  # text as typed: the client escapes at render time, once
    assert "&lt;" not in raw and "&amp;" not in raw  # never escaped twice
    assert "‮" not in raw and "\\n" not in vals[0]["params"]["name"]
    assert "frappe" not in raw.lower() and "traceback" not in raw.lower()


def test_malformed_items_are_dropped_not_echoed(make):
    deps, _ = make()
    bad = [note(1, params={"name": "x" * 5000}), note(2, params={"n": "5"}), note(3, params={"name": 5}),
           note(4, kind="<script>"), note(5, ref_type="Sales Invoice"), note(6, ref_id="ACC-SINV-0001"),
           note(7, ref_id="HR-EMP-0001"), note(8, severity="red"), note(9, change="nuked")]
    evs, raw = collect(updates(deps, FakeFeed(bad)))
    assert notes(evs) == [] and "script" not in raw and "SINV" not in raw and "HR-EMP" not in raw


def test_dropped_item_does_not_stall_the_stream(make):
    deps, _ = make()
    feed = FakeFeed([note(1, params={"name": "sql dump"}), note(2)])
    evs, _ = collect(updates(deps, feed, polls=3))
    assert [n["refId"] for n in notes(evs)] == ["thr_2"]
    assert [c[2] for c in feed.calls] == [None, "2", "2"]  # moved past the dropped item, never re-read it


def test_no_colours_or_markup_fields(make):
    deps, _ = make()
    evs, raw = collect(updates(deps, FakeFeed([note(1, severity="urgent")])))
    assert notes(evs)[0]["severity"] == "urgent"
    shown = re.sub(r"c1\.[\w-]+", "", raw)  # the sealed cursor is random text and can hold `rgb` by chance
    assert "#" not in shown and "color" not in shown.lower() and "rgb" not in shown.lower()


def test_cursor_resumes_and_forged_cursor_fails_closed(make):
    deps, _ = make()
    feed = FakeFeed([note(1), note(2)])
    evs, _ = collect(updates(deps, feed))
    cur = notes(evs)[0]["cursor"]
    evs2, _ = collect(updates(deps, FakeFeed([note(1), note(2)]), data={"surfaces": ["inbox", "board", "hr"],
                                                                         "cursor": cur}))
    assert [n["refId"] for n in notes(evs2)] == ["thr_2"]
    other_surfaces = {"surfaces": ["inbox"], "cursor": cur}
    assert updates(deps, FakeFeed(), data=other_surfaces).status == 400  # bound to the surface set
    assert updates(deps, FakeFeed(), data={"surfaces": ["inbox", "board", "hr"], "cursor": cur}, token="tok-u2").status == 400
    for bad in ("5", "5." + "0" * 32, "../x", "a b", "x" * 200, 5):
        assert updates(deps, FakeFeed(), data={"surfaces": ["inbox"], "cursor": bad}).status == 400


@pytest.mark.parametrize("data", [{"surfaces": []}, {"surfaces": ["payroll"]}, {"surfaces": "inbox"}, {},
                                  {"surfaces": ["inbox"] * 9}, {"surfaces": ["inbox"], "tenantId": "t_other"},
                                  {"surfaces": ["inbox"], "roles": ["owner"]}])
def test_bad_body_rejected(make, data):
    deps, _ = make()
    assert updates(deps, FakeFeed(), data=data).status == 400
    deps.updates = cfg_for(FakeFeed())
    big = json.dumps({"surfaces": ["inbox"], "cursor": "1" * 5000}).encode()
    assert handle_updates_request(deps, method="POST", headers={"authorization": "Bearer tok-a"}, host=HOST,
                                  body=big).status == 413


def test_tenant_and_roles_come_from_the_session(make):
    deps, _ = make()
    feed = FakeFeed([note(1)])
    collect(updates(deps, feed))
    p = feed.calls[0][0]
    assert p.tenant_id == "t_acme" and p.role_ids == ("sales",) and "hr" not in feed.calls[0][1]


def test_auth_fail_closed(make):
    deps, _ = make()
    assert updates(deps, FakeFeed(), token="nope").status == 401
    assert updates(deps, FakeFeed(), headers={"authorization": ""}).status == 401
    res = handle_updates_request(deps, method="POST", headers={"authorization": "Bearer tok-a"}, host="evil.test",
                                 body=b"{}")
    assert res.status == 401
    assert updates(deps, FakeFeed(), token="tok-b").status == 401
    assert updates(deps, FakeFeed(), method="GET").status == 405


def test_not_configured_fails_closed(make):
    deps, _ = make()
    args = dict(method="POST", headers={"authorization": "Bearer tok-a"}, host=HOST,
                body=json.dumps({"surfaces": ["inbox"]}).encode())
    assert handle_updates_request(deps, **args).status == 404  # no config at all
    deps.updates = UpdatesConfig(feed=FakeFeed(), surface_roles=roles_of, cursor_key=b"", product_domain="example.test")
    assert handle_updates_request(deps, **args).status == 404  # no cursor key


def test_feed_error_goes_through_firewall(make):
    deps, store = make()
    feed = FakeFeed(error=RuntimeError('Traceback File "/apps/frappe/x.py" SELECT * FROM `tabItem`'))
    evs, raw = collect(updates(deps, feed))
    assert evs[-1]["type"] == "RUN_ERROR" and evs[-1]["code"] == "internal_error"
    for bad in ("traceback", "frappe", "select", ".py", "runtimeerror"):
        assert bad not in raw.lower()
    assert any(e["type"] == "agent.run_failed" for e in store.read("t_acme"))


def test_backwards_feed_is_a_fault(make):
    deps, _ = make()
    evs, _ = collect(updates(deps, FakeFeed([note(2), note(1)])))
    assert evs[-1]["type"] == "RUN_ERROR"


def test_revoked_session_ends_a_quiet_stream_before_any_poll(make):
    deps, _ = make()
    res = updates(deps, FakeFeed([note(1)]))
    deps.verifier.revoked.add("tok-a")
    evs, _ = collect(res)
    assert evs[-1]["type"] == "RUN_ERROR" and evs[-1]["code"] == "permission_denied" and notes(evs) == []
    assert deps.updates.feed.calls == []


def test_roles_are_rechecked_on_every_poll(make):
    deps, _ = make()
    feed = FakeFeed([note(1)])
    res = updates(deps, feed, polls=3)
    it = iter(res.body)
    assert json.loads(next(it)[6:])["type"] == "RUN_STARTED"
    deps.verifier.tokens["tok-a"] = Principal("t_acme", "u_1", ("guest",), "s1")  # demoted mid stream
    rest = [json.loads(f[6:]) for f in b"".join(it).decode().split("\n\n") if f.startswith("data: ")]
    assert notes(rest) == [] and feed.calls == []  # no permitted surface left, nothing read or sent
    assert rest[-1]["type"] == "RUN_ERROR" and rest[-1]["code"] == "permission_denied"  # and the stream ends


def test_roles_are_read_again_for_an_item_that_shows_nothing(make):
    """No frame is sent, so only the look before each item can notice. The second item must not be judged with the
    roles of the first."""
    deps, _ = make()
    asked = []

    def denies_and_the_role_is_taken_away(principal, n):
        asked.append((n.seq, principal.role_ids))
        deps.verifier.tokens["tok-a"] = Principal("t_acme", "u_1", ("hr",), "s1")

    evs, _ = collect(updates(deps, cfg=cfg_for(FakeFeed([note(1), note(2)]), authorize=denies_and_the_role_is_taken_away)))
    assert asked == [(1, ("sales",))] and notes(evs) == [] and evs[-1]["code"] == "permission_denied"


def test_changed_identity_ends_stream(make):
    deps, _ = make()
    res = updates(deps, FakeFeed([note(1)]))
    next(iter(res.body))
    deps.verifier.tokens["tok-a"] = Principal("t_acme", "u_1", ("sales",), "other_session")
    rest = [json.loads(f[6:]) for f in b"".join(res.body).decode().split("\n\n") if f.startswith("data: ")]
    assert rest[-1]["type"] == "RUN_ERROR" and notes(rest) == []


def test_bounded_event_count_and_deadline(make):
    deps, _ = make()
    evs, _ = collect(updates(deps, FakeFeed([note(i) for i in range(1, 60)]), max_events=10))
    assert len(notes(evs)) <= 5
    ticks = iter(range(0, 1000, 100))
    cfg = cfg_for(FakeFeed(), deadline_seconds=150)
    deps.updates = cfg
    res = handle_updates_request(deps, method="POST", headers={"authorization": "Bearer tok-a"}, host=HOST,
                                 body=b'{"surfaces":["inbox"]}', sleep=lambda s: None, clock=lambda: next(ticks),
                                 max_polls=50)
    evs, _ = collect(res)
    assert len(cfg.feed.calls) <= 2 and evs[-1]["type"] == "RUN_FINISHED"


def test_open_streams_capped_per_subject_and_released(make):
    deps, _ = make()
    cfg = cfg_for(FakeFeed(), max_streams_per_subject=2)
    first = updates(deps, cfg=cfg)
    second = updates(deps, cfg=cfg)
    assert first.status == second.status == 200
    third = updates(deps, cfg=cfg)
    assert third.status == 429 and dict(third.headers)["retry-after"]
    other = updates(deps, cfg=cfg, token="tok-u2")  # another subject is unaffected
    assert other.status == 200
    collect(first)
    again = updates(deps, cfg=cfg)  # a finished stream gives its slot back
    assert again.status == 200
    second.body.close()
    assert cfg._open[("t_acme", "u_1")] == 1
    del again  # an abandoned response also frees its slot
    assert ("t_acme", "u_1") not in cfg._open


def test_idle_ping_carries_a_cursor(make):
    deps, _ = make()
    evs, _ = collect(updates(deps, FakeFeed([])))
    pings = data_events(evs)
    assert pings and all(e["name"] == "live.ping" and "cursor" in e["value"] for e in pings)


def test_update_names_kept_out_of_the_chat_allow_list(make):
    assert not UPDATES_CUSTOM_NAMES & ALLOWED_CUSTOM_NAMES
    forged = {"type": "CUSTOM", "name": "notification.new", "value": {"surface": "hr"}}
    assert sanitize(forged) is None  # the chat runtime cannot forge notifications
    assert sanitize(forged, UPDATES_CUSTOM_NAMES) is not None
    deps, _ = make([forged])
    evs, raw = collect(handle_request(deps, method="POST", headers={"authorization": "Bearer tok-a"}, host=HOST,
                                      body=body()))
    assert "notification.new" not in raw
    assert sanitize({"type": "CUSTOM", "name": "ui.toast", "value": {}}, UPDATES_CUSTOM_NAMES) is None
    assert sanitize({"type": "CUSTOM", "name": "notification.new", "value": "str"}, UPDATES_CUSTOM_NAMES) is None


@pytest.mark.parametrize("patch", [{"audience_subjects": "u_10", "audience_roles": ()},
                                   {"audience_subjects": (), "audience_roles": "sales"},
                                   {"audience_subjects": (1,), "audience_roles": ("sales",)}])
def test_audience_must_be_collections_of_strings(make, patch):
    deps, _ = make()
    deps.verifier.tokens["tok-a"] = Principal("t_acme", "u_1", ("s", "sales"), "s1")
    evs, _ = collect(updates(deps, FakeFeed([note(1, **patch)])))
    assert notes(evs) == []  # "u_1" in "u_10" and "s" in "sales" must not count as membership


def test_total_open_streams_capped(make):
    deps, _ = make()
    cfg = cfg_for(FakeFeed(), max_streams_total=2)
    a, b = updates(deps, cfg=cfg), updates(deps, cfg=cfg, token="tok-u2")
    assert a.status == b.status == 200
    deps.verifier.tokens["tok-c"] = Principal("t_acme", "u_5", ("sales",), "s5")
    assert updates(deps, cfg=cfg, token="tok-c").status == 429


def test_english_catalog_reads_as_grammatical_text():
    for key in NOTIFICATION_KEYS:
        en = message_for(key, "en", {"name": "X"})
        for bad in ("New a ", "New an ", "Updated a ", "Updated an ", "Removed a ", "Removed an ", "approval, a"):
            assert bad not in en, en
    assert message_for("notifications.board.item_created", "en", {"name": "X"}) == "New board item: X"
    assert message_for("notifications.hr.approval_needed", "en", {"name": "X"}) == "HR record needs your approval: X"


def test_param_value_is_never_substituted_twice():
    out = message_for("notifications.inbox.item_updated", "en", {"name": "{count}", "count": "9"})
    assert out == "Inbox conversation updated: count" and "9" not in out  # braces stripped, never expanded


def tenant_token(deps, tenant, n):
    t = f"tok-{tenant}-{n}"
    deps.verifier.tokens[t] = Principal(tenant, f"u_{tenant}_{n}", ("sales",), f"s_{tenant}_{n}")
    return t


def test_one_tenant_cannot_take_every_slot(make):
    deps, _ = make()
    cfg = cfg_for(FakeFeed(), max_streams_per_tenant=3, max_streams_per_subject=3, max_streams_total=6)
    held = [updates(deps, cfg=cfg, token=tenant_token(deps, "t_acme", i)) for i in range(3)]
    assert all(r.status == 200 for r in held)
    res = updates(deps, cfg=cfg, token=tenant_token(deps, "t_acme", 9))  # a fourth user of the same tenant
    assert res.status == 429
    body_ = json.loads(b"".join(res.body))
    assert body_ == {"error": {"code": "rate_limited", "message_key": "errors.rate_limited"}}  # plain, stable
    deps.verifier.tokens["tok-o"] = Principal("t_other", "u_9", ("sales",), "s2")
    other = handle_updates_request(deps, method="POST", headers={"authorization": "Bearer tok-o"},
                                   host="other.example.test", body=b'{"surfaces":["inbox"]}')
    assert other.status == 200  # another tenant still gets a slot
    for r in held:
        r.body.close()
    assert updates(deps, cfg=cfg, token=tenant_token(deps, "t_acme", 8)).status == 200  # released


def test_no_cursor_replay_is_bounded(make):
    deps, _ = make()
    feed = FakeFeed([note(i) for i in range(1, 41)])
    cfg = cfg_for(feed, initial_backlog=5, batch=50)
    evs, _ = collect(updates(deps, cfg=cfg, polls=1))
    assert [n["refId"] for n in notes(evs)] == [f"thr_{i}" for i in range(36, 41)]


def test_losing_one_role_mid_stream_keeps_the_other_surface_only(make):
    class SurfaceFeed(FakeFeed):  # a feed that does not filter by surface, as a careless real one might
        pass

    deps, _ = make()
    deps.verifier.tokens["tok-b2"] = Principal("t_acme", "u_7", ("sales", "hr"), "s7")
    feed = SurfaceFeed([note(1), note(2, surface="hr", ref_type="leave_request", audience_roles=("sales", "hr"))])
    res = updates(deps, feed, token="tok-b2", polls=3)
    it = iter(res.body)
    next(it)
    deps.verifier.tokens["tok-b2"] = Principal("t_acme", "u_7", ("sales",), "s7")  # hr withdrawn, sales kept
    rest = [json.loads(f[6:]) for f in b"".join(it).decode().split("\n\n") if f.startswith("data: ")]
    assert [n["surface"] for n in notes(rest)] == ["inbox"]  # the hr item, though sales is in its audience, is not sent
    assert all(c[1] == ("board", "inbox") for c in feed.calls)


def test_cursor_from_another_tenant_is_refused(make):
    deps, _ = make()
    evs, _ = collect(updates(deps, FakeFeed([note(1)])))
    cur = notes(evs)[0]["cursor"]
    deps.verifier.tokens["tok-twin"] = Principal("t_other", "u_1", ("sales",), "s9")  # same subject id, other tenant
    deps.updates = cfg_for(FakeFeed())
    res = handle_updates_request(deps, method="POST", headers={"authorization": "Bearer tok-twin"},
                                 host="other.example.test" if False else HOST,
                                 body=json.dumps({"surfaces": ["inbox", "board", "hr"], "cursor": cur}).encode())
    assert res.status in (400, 401, 403)
    from agui.updates import _binding
    p2 = Principal("t_other", "u_1", ("sales",), "s9")
    surfaces = ["inbox", "board"]  # what a sales caller is permitted out of the three asked for
    assert cursors.unseal(KEY, "t_acme", _binding(p2, surfaces), cur) is not None
    assert cursors.unseal(KEY, "t_other", _binding(p2, surfaces), cur) is None  # the tenant is part of what is sealed


def test_audience_uses_the_roles_in_force_now(make):
    deps, _ = make()
    deps.verifier.tokens["tok-b2"] = Principal("t_acme", "u_7", ("sales", "hr"), "s7")
    item = note(1, audience_roles=("hr",))  # inbox item for hr only
    res = updates(deps, FakeFeed([item]), token="tok-b2", polls=2)
    it = iter(res.body)
    next(it)
    deps.verifier.tokens["tok-b2"] = Principal("t_acme", "u_7", ("sales",), "s7")  # hr gone, still sales on inbox
    rest = [json.loads(f[6:]) for f in b"".join(it).decode().split("\n\n") if f.startswith("data: ")]
    assert notes(rest) == []


def test_engine_word_drop_is_audited_once(make):
    deps, store = make()
    items = [note(1, params={"name": "report.py"}), note(2, params={"name": "frappe site"}), note(3)]
    evs, _ = collect(updates(deps, FakeFeed(items)))
    assert [n["refId"] for n in notes(evs)] == ["thr_3"]
    reasons = [e["data"]["reason_code"] for e in store.read("t_acme") if e["type"] == "permission.denied"]
    assert reasons == ["engine_marker"]


def test_bad_sequence_number_does_not_break_the_stream(make):
    deps, store = make()
    bad = note(1)
    object.__setattr__(bad, "seq", "7")

    class BadSeqFeed(FakeFeed):
        def read(self, principal, surfaces, cursor, limit):
            rest = [n for n in self.items if n.seq > (int(cursor) if cursor else 0)]
            return ([bad] if not cursor else []) + rest

    feed = BadSeqFeed([note(2)])
    evs, _ = collect(updates(deps, feed, polls=2))
    assert evs[-1]["type"] == "RUN_FINISHED"  # not RUN_ERROR, so a reconnect does not fail either
    assert [n["refId"] for n in notes(evs)] == ["thr_2"]
    reasons = [e["data"]["reason_code"] for e in store.read("t_acme") if e["type"] == "permission.denied"]
    assert reasons == ["bad_sequence"]


def _need_web_stack():
    if os.environ.get("CI"):  # in CI the route test must run: a missing package is a failure, never a skip
        import fastapi, httpx  # noqa: F401
    else:
        pytest.importorskip("fastapi")
        pytest.importorskip("httpx")


def test_updates_route_runs_through_the_app_when_fastapi_is_present(make):
    _need_web_stack()
    from fastapi.testclient import TestClient
    from agui.app import create_app
    deps, _ = make()
    deps.updates = cfg_for(FakeFeed([note(1)]), max_polls=1)
    c = TestClient(create_app(deps))
    r = c.post("/v1/agent/updates", json={"surfaces": ["inbox"]}, headers={"authorization": "Bearer tok-a", "host": HOST})
    assert r.status_code == 200 and "notification.new" in r.text
    assert c.get("/v1/agent/updates").status_code == 405


def test_from_the_beginning_feed_cannot_replay_history(make):
    deps, _ = make()
    feed = FakeFeed([note(i) for i in range(1, 201)])  # cursor=None means "from seq 0" here: the worst case
    cfg = cfg_for(feed, initial_backlog=5, batch=10, max_drain_reads=50)
    evs, _ = collect(updates(deps, cfg=cfg, polls=3, max_events=1000))
    assert [n["refId"] for n in notes(evs)] == [f"thr_{i}" for i in range(196, 201)]
    deps2, _ = make()
    short = cfg_for(FakeFeed([note(i) for i in range(1, 201)]), initial_backlog=5, batch=10, max_drain_reads=3)
    evs, _ = collect(updates(deps2, cfg=short, polls=3))
    assert notes(evs) == [] and evs[-1]["type"] == "RUN_ERROR"  # head not reached: nothing replayed


def test_a_batch_of_only_bad_sequence_numbers_is_a_fault_not_a_loop(make):
    deps, store = make()
    bad = note(1)
    object.__setattr__(bad, "seq", "x")

    class AllBad(FakeFeed):
        def read(self, principal, surfaces, cursor, limit):
            return [bad]

    evs, _ = collect(updates(deps, AllBad(), polls=5))
    assert evs[-1]["type"] == "RUN_ERROR"


# -- review fixes: D1 (cursor binds roles, expires), D2 (one malformed item never ends the stream), D3 (big seq) ----
def _first_cursor(deps, items, **kw):
    evs, _ = collect(updates(deps, FakeFeed(items), **kw))
    return notes(evs)[0]["cursor"]


def test_cursor_is_refused_after_a_role_change_and_backlog_stays_bounded(make):
    deps, _ = make()
    one = {"surfaces": ["inbox"]}  # the permitted surfaces do not change, only the roles
    cur = _first_cursor(deps, [note(1)], data=one)
    old_hr = [note(i, audience_roles=("hr",)) for i in range(2, 60)]
    deps.verifier.tokens["tok-a"] = Principal("t_acme", "u_1", ("sales", "hr"), "s1")  # a role was granted since
    res = updates(deps, FakeFeed([note(1)] + old_hr), data=dict(one, cursor=cur))
    assert res.status == 400  # the old cursor must not replay 58 older hr items
    evs, _ = collect(updates(deps, FakeFeed([note(1)] + old_hr), data=one))
    assert len(notes(evs)) == 20


def test_cursor_expires_and_future_cursor_is_refused(make):
    deps, _ = make()
    t = [1_000_000]
    cfg = cfg_for(FakeFeed([note(1)]), cursor_ttl_seconds=100)
    cfg.now = lambda: t[0]
    evs, _ = collect(updates(deps, cfg=cfg))
    cur = notes(evs)[0]["cursor"]
    data = {"surfaces": ["inbox", "board", "hr"], "cursor": cur}
    t[0] += 50
    assert updates(deps, cfg=cfg, data=data).status == 200
    t[0] += 100
    assert updates(deps, cfg=cfg, data=data).status == 400
    t[0] -= 1000
    assert updates(deps, cfg=cfg, data=data).status == 400


def test_short_cursor_key_is_off(make):
    deps, _ = make()
    cfg = UpdatesConfig(feed=FakeFeed(), surface_roles=roles_of, cursor_key=b"short", product_domain="example.test")
    assert updates(deps, cfg=cfg).status == 404


def test_lone_surrogate_in_a_name_does_not_end_the_stream(make):
    deps, _ = make()
    feed = FakeFeed([note(1, params={"name": "Lay\ud83dla"}), note(2)])
    evs, raw = collect(updates(deps, feed))
    assert evs[-1]["type"] == "RUN_FINISHED" and not [e for e in evs if e["type"] == "RUN_ERROR"]
    assert [n["refId"] for n in notes(evs)] == ["thr_1", "thr_2"]
    assert notes(evs)[0]["params"]["name"] == "Layla"


def test_unhashable_surface_is_dropped_not_fatal(make):
    deps, store = make()
    feed = FakeFeed([note(1, surface=["inbox"]), note(2)])
    evs, _ = collect(updates(deps, feed))
    assert evs[-1]["type"] == "RUN_FINISHED" and [n["refId"] for n in notes(evs)] == ["thr_2"]
    reasons = [e["data"]["reason_code"] for e in store.read("t_acme") if e["type"] == "permission.denied"]
    assert reasons == ["malformed"]  # a surface of the wrong type is malformed, not merely "not requested"


def test_item_that_raises_while_framing_is_dropped_with_a_reason(make, monkeypatch):
    import agui.updates as up
    deps, store = make()
    real = up.message_for
    monkeypatch.setattr(up, "message_for", lambda k, l, p: (_ for _ in ()).throw(UnicodeEncodeError("utf-8", "x", 0, 1, "r"))
                        if p.get("name") == "Boom" else real(k, l, p))
    evs, _ = collect(updates(deps, FakeFeed([note(1, params={"name": "Boom"}), note(2)])))
    assert evs[-1]["type"] == "RUN_FINISHED" and [n["refId"] for n in notes(evs)] == ["thr_2"]
    assert [e["data"]["reason_code"] for e in store.read("t_acme") if e["type"] == "permission.denied"] == ["malformed"]


def test_nineteen_digit_sequence_gives_a_cursor_the_server_accepts(make):
    deps, _ = make()
    big = 10 ** 19 + 5
    cur = _first_cursor(deps, [note(big)])
    res = updates(deps, FakeFeed([note(big)]), data={"surfaces": ["inbox", "board", "hr"], "cursor": cur})
    assert res.status == 200


# -- review round 2 (partner): record and field authorization, revocation mid-stream, private heartbeat position ------
def test_same_role_different_record_scope_gets_different_items(make):
    deps, store = make()
    deps.verifier.tokens["tok-u2"] = Principal("t_acme", "u_2", ("sales",), "s3")
    scopes = {"u_1": {"thr_1"}, "u_2": {"thr_2"}}

    def by_scope(principal, n):
        return frozenset({"name", "count", "label"}) if n.ref_id in scopes[principal.subject] else None

    items = [note(1), note(2)]
    e1, _ = collect(updates(deps, cfg=cfg_for(FakeFeed(items), authorize=by_scope), token="tok-a"))
    e2, _ = collect(updates(deps, cfg=cfg_for(FakeFeed(items), authorize=by_scope), token="tok-u2"))
    assert [n["refId"] for n in notes(e1)] == ["thr_1"]
    assert [n["refId"] for n in notes(e2)] == ["thr_2"]
    reasons = {e["data"]["reason_code"] for e in store.read("t_acme") if e["type"] == "permission.denied"}
    assert reasons == {"record_not_authorized"}


def test_field_authorization_removes_fields_the_caller_may_not_see(make):
    deps, _ = make()
    feed = FakeFeed([note(1, params={"name": "Layla", "label": "Salary review"})])
    evs, raw = collect(updates(deps, cfg=cfg_for(feed, authorize=lambda p, n: frozenset({"name"}))))
    assert notes(evs)[0]["params"] == {"name": "Layla"} and "Salary" not in raw


def test_authorizer_failure_or_bad_answer_shows_nothing(make):
    """An error leaves the item undecided (tried again, then given up); an answer that is no field set is a denial."""
    deps, store = make()

    def boom(p, n):
        if n.seq == 1:
            raise RuntimeError("down")
        return ["name"] if n.seq == 2 else frozenset({"name"})  # a list is not a field set: denied

    evs, _ = collect(updates(deps, cfg=cfg_for(FakeFeed([note(1), note(2), note(3)]), authorize=boom, undecided_tries=2),
                               polls=3))
    assert [n["refId"] for n in notes(evs)] == ["thr_3"] and evs[-1]["type"] == "RUN_FINISHED"


def test_stream_is_off_without_an_authorizer(make):
    deps, _ = make()
    deps.updates = UpdatesConfig(feed=FakeFeed([note(1)]), surface_roles=roles_of, cursor_key=KEY, product_domain="example.test")
    res = handle_updates_request(deps, method="POST", headers={"authorization": "Bearer tok-a"}, host=HOST,
                                 body=b'{"surfaces":["inbox"]}')
    assert res.status == 404


def test_revocation_during_the_read_sends_nothing(make):
    deps, _ = make()

    class RevokingFeed(FakeFeed):
        def read(self, principal, surfaces, cursor, limit):
            out = super().read(principal, surfaces, cursor, limit)
            deps.verifier.revoked.add("tok-a")  # the session is revoked while the batch is being read
            return out

    evs, _ = collect(updates(deps, RevokingFeed([note(1), note(2)])))
    assert notes(evs) == [] and evs[-1]["type"] == "RUN_ERROR"


def test_role_loss_between_frames_stops_the_rest_of_the_batch(make):
    deps, _ = make()
    gen = iter(updates(deps, FakeFeed([note(1), note(2, audience_roles=("sales",)), note(3)])).body)
    first = next(gen), next(gen), next(gen)  # started, then the first notification and its live update
    assert b"notification.new" in first[1]
    deps.verifier.tokens["tok-a"] = Principal("t_acme", "u_1", ("guest",), "s1")  # roles change mid-batch
    rest = b"".join(gen).decode()
    assert "thr_2" not in rest and "thr_3" not in rest and "RUN_ERROR" in rest


def test_role_loss_between_the_two_frames_of_one_item(make):
    deps, _ = make()
    gen = iter(updates(deps, FakeFeed([note(1)])).body)
    next(gen)
    assert b"notification.new" in next(gen)
    deps.verifier.revoked.add("tok-a")
    rest = b"".join(gen).decode()
    assert "live.update" not in rest and "RUN_ERROR" in rest


def position(token):
    """The sealed position, read with the test key (a client cannot)."""
    return str(cursors.unseal(KEY, "t_acme", ["u_1", ["board", "inbox"], ["sales"]], token)[0])


def _ping_cursors(evs):
    return [position(e["value"]["cursor"]) for e in evs if e.get("name") == "live.ping"]


def test_heartbeat_moves_past_foreign_and_denied_records_without_showing_them(make):
    """Changed deliberately after the review of 3850e72 (item 6): the heartbeat now carries the scanned position, so a
    reconnect does not re-read what it already passed. It is sealed, so the client still learns nothing from it."""
    deps, _ = make()
    base, _ = collect(updates(deps, FakeFeed([])))
    hidden = FakeFeed([note(7, tenant_id="t_other"), note(8, audience_roles=("hr",)), note(9, surface="hr")])
    evs, raw = collect(updates(deps, hidden))
    assert notes(evs) == [] and "thr_" not in raw and "Layla" not in raw
    assert _ping_cursors(base) == ["0", "0"] and _ping_cursors(evs) == ["9", "9"]
    pings = [e["value"]["cursor"] for e in evs + base if e.get("name") == "live.ping"]
    assert all(c.startswith("c1.") for c in pings) and len({len(c) for c in pings}) == 1


def test_cursor_after_a_visible_item_still_resumes_and_hidden_ones_stay_hidden(make):
    deps, _ = make()
    items = [note(1), note(2, tenant_id="t_other"), note(3)]
    evs, _ = collect(updates(deps, FakeFeed(items)))
    assert [n["refId"] for n in notes(evs)] == ["thr_1", "thr_3"]
    cur = notes(evs)[-1]["cursor"]
    evs2, _ = collect(updates(deps, FakeFeed(items + [note(4)]), data={"surfaces": ["inbox", "board", "hr"], "cursor": cur}))
    assert [n["refId"] for n in notes(evs2)] == ["thr_4"]


def test_sequence_beyond_the_cursor_limit_is_dropped_not_signed(make):
    deps, store = make()
    huge = 10 ** 31
    evs, _ = collect(updates(deps, FakeFeed([note(huge), note(2)])))
    assert evs[-1]["type"] in ("RUN_FINISHED", "RUN_ERROR")
    assert all(int(position(n["cursor"])) < 10 ** 30 for n in notes(evs))
    top = 10 ** 30 - 1
    cur = _first_cursor(deps, [note(top)])
    res = updates(deps, FakeFeed([note(top)]), data={"surfaces": ["inbox", "board", "hr"], "cursor": cur})
    assert res.status == 200  # the largest signable value is also a value the parser accepts


def test_oversized_body_without_a_length_is_refused_while_reading(make):
    _need_web_stack()
    from fastapi.testclient import TestClient
    from agui.app import create_app
    deps, _ = make()
    deps.updates = cfg_for(FakeFeed([note(1)]), max_polls=1)
    seen = []

    def chunks():
        for _ in range(100):  # 100 x 1 KiB, no content-length (chunked upload)
            seen.append(1)
            yield b" " * 1024

    c = TestClient(create_app(deps))
    r = c.post("/v1/agent/updates", content=chunks(), headers={"authorization": "Bearer tok-a", "host": HOST})
    assert r.status_code == 413


# -- partner review round: M2 (record grant re-checked per frame), M5 (capped buffer), L8 (sequence range) --------
def test_record_grant_is_rechecked_before_the_second_frame(make):
    deps, store = make()
    calls = []

    def once(p, n):  # grants the check and the first frame, denies after: a record access change mid-item
        calls.append(n.seq)
        return frozenset({"name"}) if calls.count(n.seq) <= 2 else None

    evs, raw = collect(updates(deps, cfg=cfg_for(FakeFeed([note(1)]), authorize=once), polls=1))
    assert [n["refId"] for n in notes(evs)] == ["thr_1"]
    assert "live.update" not in raw and calls.count(1) >= 3
    reasons = [e["data"]["reason_code"] for e in store.read("t_acme") if e["type"] == "permission.denied"]
    assert reasons == ["record_not_authorized"]


def test_record_grant_that_shrinks_or_fails_before_the_second_frame_stops_the_item(make):
    for second in (frozenset(), RuntimeError("down"), ["name"]):
        deps, _ = make()
        calls = []

        def auth(p, n, second=second):
            calls.append(n.seq)
            if calls.count(n.seq) <= 2:
                return frozenset({"name"})
            if isinstance(second, Exception):
                raise second
            return second

        evs, raw = collect(updates(deps, cfg=cfg_for(FakeFeed([note(1)]), authorize=auth), polls=1))
        assert len(notes(evs)) == 1 and "live.update" not in raw and evs[-1]["type"] == "RUN_FINISHED"


def test_capped_append_never_holds_more_than_limit_plus_one():
    from agui.app import append_capped
    buf = bytearray()
    assert append_capped(buf, b"x" * (1024 * 1024), 4096) is True
    assert len(buf) == 4097
    buf = bytearray(b"a" * 4000)
    assert append_capped(buf, b"b" * 96, 4096) is False and len(buf) == 4096
    assert append_capped(buf, b"c" * (1024 * 1024), 4096) is True and len(buf) == 4097


def test_read_capped_with_one_huge_chunk_returns_limit_plus_one():
    import asyncio
    from agui.app import read_capped

    class Req:
        headers = {}

        async def stream(self):
            yield b"x" * (1024 * 1024)

    assert len(asyncio.run(read_capped(Req(), 4096))) == 4097


@pytest.mark.parametrize("bad", [0, -1, 10 ** 30])
def test_out_of_range_sequence_is_dropped_live(make, bad):
    deps, store = make()
    cur = _first_cursor(deps, [note(1)], data={"surfaces": ["inbox"]})
    deps2, store2 = make()
    first = [True]

    class Feed(FakeFeed):
        def read(self, principal, surfaces, cursor, limit):
            out = ([note(bad)] if first[0] else []) + super().read(principal, surfaces, cursor, limit)
            first[0] = False
            return out

    evs, _ = collect(updates(deps2, Feed([note(2)]), data={"surfaces": ["inbox"], "cursor": cur}))
    assert evs[-1]["type"] == "RUN_FINISHED" and [n["refId"] for n in notes(evs)] == ["thr_2"]
    reasons = [e["data"]["reason_code"] for e in store2.read("t_acme") if e["type"] == "permission.denied"]
    assert reasons == ["bad_sequence"]


@pytest.mark.parametrize("bad", [0, -1, 10 ** 30])
def test_out_of_range_sequence_is_dropped_in_the_initial_drain(make, bad):
    deps, store = make()

    class Feed(FakeFeed):  # with no cursor the bad item sits LAST in the drained batch
        def read(self, principal, surfaces, cursor, limit):
            out = super().read(principal, surfaces, cursor, limit)
            return out + [note(bad)] if not cursor else out

    evs, _ = collect(updates(deps, Feed([note(1), note(2)])))
    assert evs[-1]["type"] == "RUN_FINISHED" and [n["refId"] for n in notes(evs)] == ["thr_1", "thr_2"]
    reasons = [e["data"]["reason_code"] for e in store.read("t_acme") if e["type"] == "permission.denied"]
    assert reasons == ["bad_sequence"]


# -- partner review (327895a): M2 (grant re-checked before the FIRST frame too), L8 (audit before the drain fault) --
@pytest.mark.parametrize("second", [None, frozenset(), RuntimeError("down")])
def test_record_grant_revoked_before_the_first_frame_sends_nothing(make, second):
    deps, store = make()
    calls = []

    def auth(p, n):  # grants while the item is prepared, then is revoked or narrowed before the first frame
        calls.append(n.seq)
        if calls.count(n.seq) == 1:
            return frozenset({"name"})
        if isinstance(second, Exception):
            raise second
        return second

    evs, raw = collect(updates(deps, cfg=cfg_for(FakeFeed([note(1)]), authorize=auth), polls=1))
    assert notes(evs) == [] and "live.update" not in raw and "Layla" not in raw
    assert evs[-1]["type"] == "RUN_FINISHED" and calls.count(1) == 2
    reasons = [e["data"]["reason_code"] for e in store.read("t_acme") if e["type"] == "permission.denied"]
    if isinstance(second, Exception):  # no answer is not a no: the position stays before the item, to ask again
        assert _ping_cursors(evs) == ["0"] and reasons == []
    else:  # past the refused item, as within the connection; it is not replayed
        assert _ping_cursors(evs) == ["1"] and reasons == ["record_not_authorized"]


def test_full_drain_batch_with_no_valid_sequence_is_audited_before_the_fault(make):
    deps, store = make()

    class Feed(FakeFeed):
        def read(self, principal, surfaces, cursor, limit):
            out = []
            for i in range(limit):
                b = note(i + 1)
                object.__setattr__(b, "seq", "x")
                out.append(b)
            return out

    evs, _ = collect(updates(deps, cfg=cfg_for(Feed(), batch=4), polls=1))
    assert evs[-1]["type"] == "RUN_ERROR" and notes(evs) == []
    reasons = [e["data"]["reason_code"] for e in store.read("t_acme") if e["type"] == "permission.denied"]
    assert reasons == ["bad_sequence"]
