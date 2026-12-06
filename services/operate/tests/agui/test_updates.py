"""OPR-027: notifications and live updates for boards, the inbox and HR, on the agent stream's auth and wire gate."""
import json

import pytest

from agui import Principal, UpdatesConfig, handle_request, handle_updates_request
from agui.events import ALLOWED_CUSTOM_NAMES, sanitize
from agui.notifications import NOTIFICATION_KEYS, Notification, message_for
from agui.updates import UPDATES_CUSTOM_NAMES

from conftest import HOST, body, collect, make  # noqa: F401  (make is a fixture)

ROLES = {"inbox": ("sales",), "board": ("sales",), "hr": ("hr",)}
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


def cfg_for(feed, **kw):
    return UpdatesConfig(feed=feed, surface_roles=ROLES, cursor_key=KEY, **kw)


def updates(deps, feed=None, data=None, headers=None, token="tok-a", method="POST", cfg=None, polls=2, **kw):
    deps.updates = cfg or cfg_for(feed)
    h = {"authorization": f"Bearer {token}"}
    h.update(headers or {})
    b = json.dumps(data if data is not None else {"surfaces": ["inbox", "board", "hr"]}).encode()
    return handle_updates_request(deps, method=method, headers=h, host=HOST, body=b, sleep=lambda s: None,
                                  max_polls=polls, **kw)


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
    assert "agent.run_started" in [e["type"] for e in store.read("t_acme")]


def test_catalog_complete_in_both_languages():
    for key in NOTIFICATION_KEYS:
        en, ar = message_for(key, "en", {"name": "X"}), message_for(key, "ar", {"name": "X"})
        assert en and ar and en != ar and "{" not in en + ar
        assert any("؀" <= c <= "ۿ" for c in ar)
    assert len(NOTIFICATION_KEYS) == 15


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
    assert "<" not in vals[0]["params"]["name"] and "&lt;img" in vals[0]["params"]["name"]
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
    assert "#" not in raw and "color" not in raw.lower() and "rgb" not in raw.lower()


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
    deps.updates = UpdatesConfig(feed=FakeFeed(), surface_roles=ROLES, cursor_key=b"")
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
