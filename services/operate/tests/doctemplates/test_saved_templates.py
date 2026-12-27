"""WEB-009: saving, rights, tenants, versions, limits and the audit row of the document template settings."""
import json
import sqlite3
import stat
import sys
import threading

import pytest

from dt_support import (BLUEPRINT, FOOTER, HEADER, HOST, LOGO, OTHER_HOST, PATH, REPO, call, events, save)
from doctemplates import StoreUnavailable, TemplateStore


def test_a_company_starts_with_what_its_blueprint_says(deps):
    status, body = call(deps())
    assert status == 200 and body["version"] == 0 and body["mayChange"] is True
    assert body["settings"] == {"documentHeader": BLUEPRINT["branding"]["documentHeader"], "logoAssetId": None}


def test_a_saved_template_survives_a_restart(deps, tmp_path):
    assert save(deps(), header={**HEADER, "footerText": FOOTER}, logo=LOGO["assetId"])[0] == 200
    again = deps(store=TemplateStore(tmp_path / "templates.db"), assets=None)  # a new process on the same disk
    status, body = call(again)
    assert status == 200 and body["version"] == 1
    assert body["settings"] == {"documentHeader": {**HEADER, "footerText": FOOTER}, "logoAssetId": LOGO["assetId"]}
    assert again.store.current("t_acme").settings["logo"] == LOGO


def test_the_file_is_readable_by_the_service_only(deps, tmp_path):
    deps()
    assert stat.S_IMODE((tmp_path / "templates.db").stat().st_mode) == 0o600


# ---- rights and companies -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("who", ["tok-owner", "tok-admin"])
def test_every_admin_role_saves(deps, who):
    assert save(deps(), who=who)[0] == 200


def test_another_role_reads_but_cannot_save(deps):
    d = deps()
    assert call(d, who="tok-clerk")[1]["mayChange"] is False
    assert save(d, who="tok-clerk") == (403, {"code": "DTP-001"})
    assert d.store.current("t_acme") is None
    (event,) = events(d)
    assert (event["type"], event["actor"]["id"]) == ("permission.denied", "u_clerk")
    assert event["data"] == {"action": "document_templates.save", "resource": "document_templates", "reason_code": "not_admin"}


def test_the_live_blueprint_decides_who_is_an_admin(deps):
    owner_without = {**BLUEPRINT, "roles": [{"id": "owner", "function": "owner"}, {"id": "accountant", "isAdmin": "yes"}]}
    d = deps(blueprint=lambda tenant: owner_without)
    assert save(d)[0] == 403 and save(d, who="tok-clerk")[0] == 403


def test_a_role_or_company_in_the_body_is_refused(deps):
    d = deps()
    good = {"expectedVersion": 0, "settings": {"documentHeader": HEADER, "logoAssetId": None}}
    for extra in ({"tenantId": "t_globex"}, {"roles": ["owner"]}):
        assert call(d, "POST", body={**good, **extra}) == (400, {"code": "bad_request"})
    assert d.store.current("t_acme") is None and d.store.current("t_globex") is None


def test_companies_do_not_see_or_touch_each_other(deps):
    d = deps()
    assert save(d, header={**HEADER, "footerText": FOOTER})[0] == 200
    assert call(d, who="tok-globex", host=OTHER_HOST)[1]["version"] == 0
    assert save(d, who="tok-globex", host=OTHER_HOST, header={**HEADER, "logoPosition": "center"})[1]["version"] == 1
    assert call(d)[1]["settings"]["documentHeader"]["logoPosition"] == "end"
    # a session of one company on the address of another
    assert save(d, expected=1, who="tok-globex", host=HOST) == (401, {"code": "denied"})
    assert call(d, who="tok-globex", host=HOST)[0] == 401
    assert d.store.current("t_acme").version == 1
    assert [e["data"]["action"] for e in events(d, "t_globex") if e["data"]["reason_code"] == "wrong_host"] == [
        "document_templates.save", "document_templates.read"]


def test_a_logo_of_another_company_is_unknown(deps):
    d = deps()
    assert save(d, who="tok-globex", host=OTHER_HOST, logo=LOGO["assetId"]) == (422, {"code": "DTP-004"})
    assert d.store.current("t_globex") is None


@pytest.mark.parametrize("headers, status", [({"cookie": None}, 401), ({"cookie": "__Host-session=other"}, 401),
                                             ({"origin": "https://evil.example.test"}, 403), ({"origin": None}, 403),
                                             ({"sec-fetch-site": "cross-site"}, 403), ({"sec-fetch-site": None}, 403),
                                             ({"content-type": "text/plain"}, 415)])
def test_a_request_from_elsewhere_saves_nothing(deps, headers, status):
    d = deps()
    assert save(d, headers=headers)[0] == status
    assert d.store.current("t_acme") is None


def test_off_until_the_server_turns_it_on(deps):
    for value in (False, None, "true", 1):
        assert call(deps(enabled=value)) == (404, None)
    assert call(deps(), query="tenant=t_globex") == (400, {"code": "bad_request"})
    assert call(deps(), "OPTIONS") == (404, None) and call(deps(), path=PATH + "/") == (404, None)


# ---- two people, one version ----------------------------------------------------------------------------------------

def test_the_second_of_two_people_is_told_and_overwrites_nothing(deps):
    d = deps()
    assert save(d, header={**HEADER, "logoPosition": "center"})[1]["version"] == 1
    assert save(d, who="tok-admin") == (409, {"code": "DTP-002"})
    assert call(d)[1]["settings"]["documentHeader"]["logoPosition"] == "center"
    assert save(d, expected=1, who="tok-admin")[1]["version"] == 2
    assert save(d, expected=7)[0] == 409


def test_the_same_save_sent_again_is_answered_once_done(deps):
    d = deps()
    assert save(d) == save(d)  # the first answer was lost on the way
    assert save(d, expected=1)[1]["version"] == 1  # nothing changed, so no new version
    assert save(d, who="tok-admin")[0] == 409  # another person, who did not see it
    assert len(events(d)) == 1


def test_servers_that_save_at_the_same_moment_leave_one_version(deps, tmp_path):
    path = tmp_path / "templates.db"
    d = [deps(store=TemplateStore(path), limiter=deps().limiter) for _ in range(6)]
    gate, got = threading.Barrier(6), []

    def one(n):
        gate.wait()
        got.append(save(d[n], header={**HEADER, "footerText": {"ar": f"نص {n}", "en": f"Text {n}"}})[0])
    threads = [threading.Thread(target=one, args=(n,)) for n in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(got) == [200, 409, 409, 409, 409, 409]
    assert d[0].store.current("t_acme").version == 1 and len(events(d[0])) == 1


def test_nobody_saves_between_the_look_and_the_write(tmp_path, monkeypatch):
    path, look, tried = tmp_path / "templates.db", TemplateStore._current, []
    first, second = TemplateStore(path), TemplateStore(path, busy_s=0.05)

    def save_as(store, who):
        return store.save("t_acme", 0, {"by": who}, who, "2026-12-25T09:00:00Z", lambda *_: {"tenant_id": "t_acme"})

    def look_and_wait(db, tenant):
        seen = look(db, tenant)
        if not tried:
            tried.append(True)
            with pytest.raises(StoreUnavailable):  # it has to wait, and here it may not wait long enough
                save_as(second, "u_admin")
        return seen
    monkeypatch.setattr(TemplateStore, "_current", staticmethod(look_and_wait))
    assert save_as(first, "u_owner").version == 1
    assert first.current("t_acme").changed_by == "u_owner"


# ---- what may be saved ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("footer", [
    {"ar": "نص", "en": "x" * 201}, {"ar": "", "en": "Hello"}, {"ar": "نص", "en": "   "}, {"en": "Hello"}, "Hello", None,
    {"ar": "نص", "en": "two\nlines"}, {"ar": "نص", "en": "turned \u202e round"}, {"ar": "نص", "en": "hidden\u200b"},
    {"ar": "نص", "en": "Hello", "fr": "Bonjour"}, {"ar": 5, "en": "Hello"}])
def test_a_footer_that_cannot_be_printed_as_typed_is_refused(deps, footer):
    d = deps()
    assert save(d, header={**HEADER, "footerText": footer}) == (422, {"code": "DTP-003"})
    assert d.store.current("t_acme") is None and events(d) == []


def test_a_footer_line_passes_or_is_refused_as_on_the_screen(deps):
    """The cases are the contract's; web/app/src/settings/documents/httpPort.test.ts runs the same ones."""
    cases = json.loads((REPO / "contracts/document-templates-conformance.json").read_text(encoding="utf-8"))["footer"]
    assert len(cases["allowed"]) >= 12 and len(cases["refused"]) >= 39
    for name, line in cases["allowed"].items():
        d, footer = deps(), {"ar": line, "en": line}
        before = d.store.current("t_acme")
        status, body = save(d, expected=before.version if before else 0, header={**HEADER, "footerText": footer})
        assert status == 200 and body["settings"]["documentHeader"]["footerText"] == footer, name
    d = deps()
    kept = d.store.current("t_acme")
    for name, line in cases["refused"].items():
        for footer in ({"ar": line, "en": "Hello"}, {"ar": "نص", "en": line}):
            d = deps()
            assert save(d, expected=kept.version, header={**HEADER, "footerText": footer}) == (422, {"code": "DTP-003"}), name
    assert d.store.current("t_acme") == kept


def test_a_footer_is_counted_in_characters_as_the_screen_counts_it(deps):
    """200 emoji are 200 characters (JavaScript's `length` says 400): web/app/src/settings/documents/footer.ts."""
    d, footer = deps(), {"ar": "\U0001f600" * 200, "en": "\U0001f9fe" * 200}

    def send(expected, footer):  # as a browser writes it, in UTF-8 and without escapes: the longest footer fits the body
        body = {"expectedVersion": expected,
                "settings": {"documentHeader": {**HEADER, "footerText": footer}, "logoAssetId": None}}
        return call(d, "POST", body=json.dumps(body, ensure_ascii=False).encode())
    assert send(0, footer)[0] == 200
    assert call(d)[1]["settings"]["documentHeader"]["footerText"] == footer
    assert send(1, {**footer, "en": footer["en"] + "\U0001f9fe"}) == (422, {"code": "DTP-003"})


@pytest.mark.parametrize("patch", [{"logoPosition": "left"}, {"showLogo": 1}, {"accentOnDocuments": "#ff0000"}, {"css": "x"}])
def test_only_the_contracts_settings_are_saved(deps, patch):
    assert save(deps(), header={**HEADER, **patch}) == (422, {"code": "DTP-003"})
    assert save(deps(), header={k: v for k, v in HEADER.items() if k != "showAddress"})[0] == 422


@pytest.mark.parametrize("patch, code", [
    ({"mediaType": "image/svg+xml"}, "DTP-005"), ({"mediaType": "image/gif"}, "DTP-005"),
    ({"mediaType": "text/html"}, "DTP-005"), ({"bytes": 2 * 1024 * 1024 + 1}, "DTP-005"), ({"bytes": 0}, "DTP-005"),
    ({"bytes": True}, "DTP-005"), ({"widthPx": 4097}, "DTP-005"), ({"heightPx": None}, "DTP-005"),
    ({"sanitised": False}, "DTP-004"), ({"sanitised": "yes"}, "DTP-004"), ({"sha256": "a"}, "DTP-004"),
    ({"assetId": "logo-other-0001"}, "DTP-004")])
def test_the_asset_record_decides_about_a_logo(deps, patch, code):
    d = deps(assets=lambda tenant, asset: {**LOGO, **patch})
    assert save(d, logo=LOGO["assetId"]) == (422, {"code": code})
    assert d.store.current("t_acme") is None


@pytest.mark.parametrize("logo", ["../../etc/passwd", "LOGO-ACME-0001", "x", 5, {"assetId": LOGO["assetId"]}, LOGO])
def test_a_logo_is_named_by_its_id_only(deps, logo):
    """The asset service is not even asked about anything else."""
    asked = []
    d = deps(assets=lambda tenant, asset: asked.append(asset) or {**LOGO, "assetId": asset})
    assert save(d, logo=logo) == (422, {"code": "DTP-004"}) and asked == []


def test_without_the_asset_service_no_own_logo_is_taken(deps):
    assert save(deps(assets=None), logo=LOGO["assetId"]) == (422, {"code": "DTP-004"})
    assert save(deps(assets=None))[0] == 200


GOOD = json.dumps({"expectedVersion": 0, "settings": {"documentHeader": HEADER, "logoAssetId": None}})


@pytest.mark.parametrize("body", ["", "[]", "{", "[" * 4000, GOOD + " " * 4096,
                                  GOOD.replace('"expectedVersion": 0', '"expectedVersion": 7, "expectedVersion": 0'),
                                  *(GOOD.replace(": 0,", f": {v},") for v in ("false", "-1", "0.0", '"0"', "null")),
                                  GOOD.replace('"logoAssetId": null', '"logoAssetId": null, "logo": {}')])
def test_a_broken_body_is_refused(deps, body):
    d = deps()
    assert call(d, "POST", body=body.encode()) == (400, {"code": "bad_request"})
    assert d.store.current("t_acme") is None
    assert call(d, "POST", body=GOOD.encode())[0] == 200  # each of them is this good body with one thing wrong


def test_saved_settings_fit_the_blueprint_contract(deps):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((REPO / "contracts/blueprint.schema.json").read_text(encoding="utf-8"))
    d = deps()
    assert save(d, header={**HEADER, "footerText": FOOTER}, logo=LOGO["assetId"])[0] == 200
    saved = d.store.current("t_acme").settings
    for part, value in ((schema["$defs"]["branding"]["properties"]["documentHeader"], saved["documentHeader"]),
                        (schema["$defs"]["assetRef"], saved["logo"])):
        jsonschema.validate(value, {**part, "$defs": schema["$defs"]}, cls=jsonschema.Draft202012Validator)


# ---- audit ----------------------------------------------------------------------------------------------------------

def test_every_saved_version_has_its_audit_event(deps):
    d = deps()
    save(d, header={**HEADER, "footerText": FOOTER}, logo=LOGO["assetId"])
    save(d, expected=1, who="tok-admin")
    first, second = events(d)
    assert (first["type"], first["tenant_id"], first["actor"]["id"]) == ("branding.changed", "t_acme", "u_owner")
    assert first["data"]["changed"] == ["showLogo", "logoPosition", "accentOnDocuments", "logo"]
    assert (second["actor"]["id"], second["data"]["version"]) == ("u_admin", 2)
    assert second["data"]["changed"] == ["footerText", "logo"]
    assert second["data"]["before_sha256"] == first["data"]["after_sha256"] != second["data"]["after_sha256"]
    assert FOOTER["en"] not in json.dumps([first, second])


def test_no_version_without_its_event_and_no_event_without_its_version(deps, monkeypatch):
    d = deps()
    monkeypatch.setattr("doctemplates.core.build_event", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    assert save(d) == (500, {"code": "other"})
    assert d.store.current("t_acme") is None and events(d) == []


def test_the_relay_of_the_outbox_hands_the_events_over_once(deps):
    sys.path.insert(0, str(REPO / "services/control-plane"))
    from evstream import MemoryStore
    from reconciliation.outbox import relay
    d, sink = deps(), MemoryStore()
    save(d)
    save(d, who="tok-globex", host=OTHER_HOST)
    assert relay(d.store.outbox("t_acme"), sink, lambda *a: pytest.fail(str(a))) == 1
    assert relay(d.store.outbox("t_acme"), sink, lambda *a: None) == 0
    assert [e["type"] for e in sink.read("t_acme")] == ["branding.changed"] and sink.read("t_globex") == []
    assert len(events(d, "t_globex")) == 1


def test_an_event_the_event_store_refuses_waits_and_holds_up_no_other(deps):
    sys.path.insert(0, str(REPO / "services/control-plane"))
    from evstream import MemoryStore
    from reconciliation.outbox import MAX_REFUSALS, relay
    d, sink, alerts = deps(), MemoryStore(), []

    class Refused(Exception):
        code = "EVS-TYPE-001"

    class Refusing:
        def append(self, event):
            if event["data"]["version"] == 1:
                raise Refused()
            return sink.append(event)
    for n, position in enumerate(("start", "end")):
        assert save(d, expected=n, header={**HEADER, "logoPosition": position})[0] == 200
    runs = [relay(d.store.outbox("t_acme"), Refusing(), lambda *a: alerts.append(a)) for _ in range(MAX_REFUSALS + 1)]
    assert runs == [1] + [0] * MAX_REFUSALS and [e["data"]["version"] for e in events(d)] == [1]
    assert [(kind, detail["reason"]) for kind, detail in alerts] == [("outbox_event_refused", "EVS-TYPE-001")] * len(runs)
    assert relay(d.store.outbox("t_acme"), sink, lambda *a: pytest.fail(str(a))) == 1 and events(d) == []


def test_a_run_of_the_relay_sends_at_most_100_events_and_refused_ones_starve_no_other(deps):
    sys.path.insert(0, str(REPO / "services/control-plane"))
    from reconciliation.outbox import relay
    store, tried = deps().store, []

    class Refused(Exception):
        code = "EVS-TYPE-001"

    class Refusing:
        def append(self, event):
            tried.append(event["event_id"])
            if event["event_id"] != "e249":
                raise Refused()
            return {**event, "sequence": 1}
    for n in range(250):
        store.record("t_acme", {"tenant_id": "t_acme", "event_id": f"e{n}"})
    runs = []
    for _ in range(3):
        before = len(tried)
        sent = relay(store.outbox("t_acme"), Refusing(), lambda *a: None)
        runs.append((len(tried) - before, sent))
    assert runs == [(100, 0), (100, 0), (100, 1)]
    assert tried == [f"e{n}" for n in range(250)] + [f"e{n}" for n in range(50)]  # each once, then the oldest again


def test_one_relay_at_a_time_for_a_company(deps):
    store = deps().store
    with store.outbox("t_acme").relaying:
        assert store.outbox("t_acme").relaying.locked() and not store.outbox("t_globex").relaying.locked()


def test_an_event_of_another_company_is_not_written(deps):
    d = deps()
    for event in ({"tenant_id": "t_globex"}, {}):
        with pytest.raises(ValueError):
            d.store.record("t_acme", event)
    assert events(d) == []


def test_saved_rows_cannot_be_rewritten(deps, tmp_path):
    save(deps())
    db = sqlite3.connect(tmp_path / "templates.db")
    for sql in ("UPDATE template_versions SET changed_by = 'x'", "UPDATE template_audit SET event = '{}'"):
        with pytest.raises(sqlite3.DatabaseError):
            db.execute(sql)
    db.close()


# ---- failures -------------------------------------------------------------------------------------------------------

def test_a_damaged_row_is_refused_and_not_replaced(deps, tmp_path):
    d = deps()
    save(d)
    with sqlite3.connect(tmp_path / "templates.db") as db:
        db.execute("DROP TRIGGER template_versions_kept")
        db.execute("UPDATE template_versions SET settings = replace(settings, 'end', 'start')")
    db.close()
    assert call(d) == (503, {"code": "DTP-006"}) and save(d, expected=1) == (503, {"code": "DTP-006"})


def test_a_locked_file_refuses_and_says_so(deps, tmp_path):
    d = deps(store=TemplateStore(tmp_path / "templates.db", busy_s=0.05))
    db = sqlite3.connect(tmp_path / "templates.db", isolation_level=None)
    db.execute("BEGIN IMMEDIATE")
    assert save(d) == (503, {"code": "DTP-006"})
    db.execute("ROLLBACK")
    db.close()
    assert save(d)[0] == 200


def test_no_answer_about_the_company_refuses(deps):
    def down(tenant):
        raise OSError("no blueprint")
    d = deps(blueprint=down)
    assert call(d) == (503, {"code": "DTP-006"}) and save(d) == (503, {"code": "DTP-006"})
    d = deps(blueprint=lambda tenant: {})  # no roles: nobody is an admin by mistake
    assert save(d) == (503, {"code": "DTP-006"}) and d.store.current("t_acme") is None


def test_a_missing_part_of_the_service_refuses(deps):
    for name in ("store", "limiter", "slots", "blueprint", "verifier"):
        d = deps()
        setattr(d, name, None)
        assert call(d) == (500, {"code": "other"})


def test_too_many_saves_wait(deps):
    d = deps()
    for n in range(10):
        assert save(d, expected=n, header={**HEADER, "footerText": {"ar": f"{n}", "en": f"{n}"}})[0] == 200
    assert save(d, expected=10) == (429, {"code": "rate_limited"})
    assert save(d, who="tok-globex", host=OTHER_HOST)[0] == 200  # another company is not held up
    assert call(d)[0] == 200


def test_a_company_whose_service_hangs_keeps_no_place_of_another(deps):
    hang = threading.Event()

    def blueprint(tenant):
        if tenant == "t_acme":
            hang.wait(10)
        return BLUEPRINT
    d = deps(blueprint=blueprint, time_limit_s=0.2)
    got = []
    threads = [threading.Thread(target=lambda: got.append(call(d)[0])) for _ in range(8)]
    try:
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert sorted(set(got)) == [429, 503]  # four waited for the time limit, the rest got no slot
        assert save(d) == (429, {"code": "rate_limited"}) and d.store.current("t_acme") is None
        assert call(d, who="tok-globex", host=OTHER_HOST)[0] == 200
        assert save(d, who="tok-globex", host=OTHER_HOST)[0] == 200
    finally:
        hang.set()


def test_the_file_must_be_writable(tmp_path):
    with pytest.raises((StoreUnavailable, OSError)):
        TemplateStore(tmp_path / "missing" / "templates.db")
