"""WEB-062, ADR-0141 item 7: the online judge demo serves the pages of web/app/demo-pages.json and no other."""
from __future__ import annotations

import json
import re
import shutil

import pytest

from services.studio import _paths as P
from services.studio import online
from services.studio.online_store import Store
from services.studio.server import StudioConfigError
from test_online import END, HOST_KEY, ORIGIN, PASS, Browser, make  # noqa: F401  (make is a fixture)

LIST = json.loads((P.REPO / "web/app/demo-pages.json").read_text(encoding="utf-8"))


@pytest.fixture()
def static(tmp_path):
    """Every page of the list, ready or not, and pages the list does not name."""
    root = tmp_path / "out"
    for page in [*(x["path"] for x in LIST), "login", "preview", "design-system", "settings", "settings/team", "records/item", "."]:
        (root / page).mkdir(parents=True, exist_ok=True)
        (root / page / "index.html").write_text(page)
    return root


def test_the_ready_pages_are_served_and_every_other_address_leads_to_the_sign_in(make):
    b = Browser(make())
    ready = [x["path"] for x in LIST if x["ready"]]
    assert {"demo", "chat", "approval", "home", "ask", "reminders", "settings/users", "settings/branding", "console"} <= set(ready)
    for page in [*ready, "records/item"]:
        r = b.call("GET", f"/{page}/")
        assert r.status == 200 and r.raw == page.encode() and "default-src 'self'" in r.headers["Content-Security-Policy"], page
        assert b.call("GET", f"/{page}").headers["Location"] == f"/{page}/"
    closed = [x["path"] for x in LIST if not x["ready"]]
    for page in [*closed, "login", "preview", "design-system", "settings", "settings/team", "home2", "Home", "approvalx",
                 "settings/branding2", "settings/../login", "home/../login", "settings/branding/../team", ""]:
        r = b.call("GET", f"/{page}/" if page else "/")
        assert (r.status, r.headers.get("Location"), r.raw) == (302, "/demo/", b""), page


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    """A copy of the two files the pages depend on, so the list can be damaged."""
    app = tmp_path / "repo" / "web" / "app"
    app.mkdir(parents=True)
    for name in ("vercel.json", "demo-pages.json"):
        shutil.copy(P.REPO / "web" / "app" / name, app / name)
    monkeypatch.setattr(P, "REPO", tmp_path / "repo")
    return app / "demo-pages.json"


def page(path="chat", ready=True):
    return {"path": path, "group": "plan", "ready": ready}


DEMO = {"path": "demo", "group": None, "ready": True}
BROKEN = {
    "missing": None, "empty": "", "no json": "[{", "no list": json.dumps({"demo": True}), "empty list": "[]", "text": json.dumps(["chat", "demo"]),
    "no sign-in page": json.dumps([page()]), "sign-in page closed": json.dumps([page(), {**DEMO, "ready": False}]),
    "ready is a word": json.dumps([DEMO, page(ready="false")]), "ready is a number": json.dumps([DEMO, page(ready=1)]),
    "ready left out": json.dumps([DEMO, {"path": "chat"}]), "path left out": json.dumps([DEMO, {"ready": True}]),
    **{f"path {p!r}": json.dumps([DEMO, page(p)]) for p in ("", "/", ".", "..", "chat/", "/chat", "chat/../login", "*", "chat//x", "Chat", None, 5, ["chat"],
                                                            "v1", "_next", "healthz", "v1/demo")},
}


@pytest.mark.parametrize("name", BROKEN)
def test_a_missing_or_broken_page_list_stops_the_start(repo, static, name):
    if BROKEN[name] is None:
        repo.unlink()
    else:
        repo.write_text(BROKEN[name], encoding="utf-8")
    with pytest.raises(StudioConfigError, match="demo-pages.json"):
        online.App(origin=ORIGIN, passcode=PASS, secret=HOST_KEY, end_day=END, store=Store(":memory:"), static=static)


def test_the_list_decides_and_nothing_in_the_code_adds_a_page(repo, make):
    repo.write_text(json.dumps([DEMO, page("chat", False), page("reports")]), encoding="utf-8")
    b = Browser(make())
    assert b.call("GET", "/reports/").status == 200
    for closed in ("chat", "blueprint", "approval", "home"):
        assert b.call("GET", f"/{closed}/").headers["Location"] == "/demo/"


def test_the_container_holds_every_file_of_the_web_app_the_service_reads():
    dockerfile = (P.REPO / "services/studio/Dockerfile").read_text(encoding="utf-8")
    read = {name for file in (P.REPO / "services/studio").glob("*.py")
            for name in re.findall(r'P\.REPO / "web" / "app" / "([\w.-]+)"', file.read_text(encoding="utf-8"))}
    assert {"demo-pages.json", "vercel.json", "messages"} <= read
    for name in read:
        assert f"COPY web/app/{name} web/app/{name}\n" in dockerfile, name
