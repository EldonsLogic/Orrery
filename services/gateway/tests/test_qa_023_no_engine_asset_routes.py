"""QA-023 (ADR-0080, ADR-0016, PLT-024): the gateway serves no engine asset, UI or website route.

Every engine asset or UI path (`/assets/...`, Desk under `/app` or `/desk`, login, website pages, files, the
engine API, print view, socket.io, templates, well-known paths) must get exactly our 404: the same status,
headers and body (apart from the audit id) as any unknown path, no engine word, no handler call, and one
`path_denied` outcome audit record. A registered `/v1/` route must still work, so the test is not vacuous.
Synthetic paths only; the engine is never contacted.
"""
from __future__ import annotations

import dataclasses
import importlib
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gateway.edge import Gateway, GatewayRequest, Route, UpstreamResponse, contains_engine_marker  # noqa: E402

ENGINE_WORDS = ("frappe", "erpnext", "desk", "traceback", "/api/method", "/api/resource", "/assets", "/app",
                "werkzeug", "socket.io", "jinja", "printview", "gunicorn")
METHODS = ("GET", "HEAD", "POST")  # POST also checks that a denial writes no intent record
SCHEMA = {"ok": bool, "name": str}

# Engine asset and UI routes, by group. Raw request paths, exactly as a client would send them.
ASSETS = [
    "/assets", "/assets/", "/assets/frappe", "/assets/frappe/js/frappe.min.js", "/assets/frappe/js/frappe-web.bundle.js",
    "/assets/frappe/dist/js/desk.bundle.AB12CD34.js", "/assets/frappe/dist/css/desk.bundle.EF56.css",
    "/assets/erpnext/css/erpnext.css", "/assets/erpnext/js/erpnext.bundle.js", "/assets/css/desk.min.css",
    "/assets/js/desk.min.js", "/assets/js/frappe-web.min.js", "/assets/frappe/images/frappe-logo.png",
    "/assets/frappe/images/favicon.ico", "/assets/frappe/icons/timeless/icons.svg", "/assets/frappe/fonts/Inter/Inter-Regular.woff2",
    "/assets/frappe/js/frappe.min.js.map", "/assets/frappe/sounds/alert.mp3", "/assets/frappe/js/lib/jquery/jquery.min.js",
    "/assets/frappe/node_modules/vue/dist/vue.js", "/assets/our-app/bundle.js", "/assets/index.js", "/assets/x.png",
]
DESK = [
    "/app", "/app/", "/app/home", "/app/sales-invoice", "/app/sales-invoice/new", "/app/customer/view/list",
    "/app/customer/CUST-0001", "/app/user-settings", "/desk", "/desk/", "/desk/sales-invoice", "/login", "/login/",
    "/login?redirect-to=/app", "/logout", "/update-password", "/signup", "/me", "/printview", "/printview/",
    "/printpreview", "/printview?doctype=Sales%20Invoice&name=X", "/socket.io", "/socket.io/", "/socket.io/?EIO=4&transport=polling",
    "/socket.io/socket.io.js",
]
WEBSITE = [
    "/", "/?x=1", "/index", "/index.html", "/about", "/about/", "/contact", "/contact/", "/blog", "/blog/", "/blog/hello-world",
    "/404", "/robots.txt", "/sitemap.xml", "/favicon.ico", "/manifest.json", "/sw.js", "/website_script.js",
    "/search", "/portal", "/products",
]
FILES = [
    "/files", "/files/", "/files/logo.png", "/files/a/b/c.pdf", "/private", "/private/", "/private/files", "/private/files/",
    "/private/files/secret.pdf", "/private/files/a/b.xlsx", "/private/backups/x.sql.gz", "/backups/x.sql.gz",
]
ENGINE_API = [
    "/api", "/api/", "/api/method", "/api/method/", "/api/method/ping", "/api/method/login", "/api/method/logout",
    "/api/method/frappe.auth.get_logged_user", "/api/method/frappe.desk.form.load.getdoc", "/api/method/erpnext.x.y",
    "/api/resource", "/api/resource/", "/api/resource/Customer", "/api/resource/Customer/CUST-0001",
    "/api/resource/Sales%20Invoice", "/api/v1/ping", "/api/v2/document/Customer", "/api/method/ping?x=1",
]
TEMPLATES = [
    "/templates", "/templates/", "/templates/pages/x.html", "/templates/includes/navbar.html", "/templates/web.html",
    "/templates/emails/x.html", "/templates/print_formats/standard.html", "/www/index.html", "/public/js/x.js",
    "/public/css/x.css", "/js/x.js", "/css/x.css", "/static/js/x.js", "/static/css/x.css", "/node_modules/x/index.js",
]
WELL_KNOWN = [
    "/.well-known", "/.well-known/", "/.well-known/security.txt", "/.well-known/openid-configuration",
    "/.well-known/assetlinks.json", "/.well-known/acme-challenge/token", "/.well-known/frappe-site",
    "/.well-known/oauth-authorization-server", "/.well-known/apple-app-site-association",
]
# Percent-encoded, mixed-case, trailing slash, query string, fragment, and our own prefix in front of engine routes.
VARIANTS = [
    "/%61pp", "/%61pp/home", "/%41PP", "/%61ssets/frappe/js/frappe.min.js", "/assets/%66rappe/js/frappe.min.js",
    "/assets/frappe/js/frappe%2Emin%2Ejs", "/%64esk", "/%6cogin", "/api/%6dethod/ping", "/api%2Fmethod/ping",
    "/assets%2Ffrappe/js/x.js", "/app%2Fhome", "/private%2Ffiles/x.pdf", "/%2e/app", "/assets/%2e%2e/app",
    "/assets/%252e%252e/app", "/app/%00", "/assets/%ff",
    "/App", "/APP/", "/App/Home", "/ASSETS/frappe/js/frappe.min.js", "/Assets/Frappe/CSS/desk.css", "/Desk", "/DESK/",
    "/Login", "/LOGIN", "/API/METHOD/ping", "/Api/Resource/Customer", "/PrintView", "/Socket.IO/", "/Private/Files/x.pdf",
    "/Files/x.png", "/Templates/pages/x.html", "/About", "/Blog", "/.WELL-KNOWN/security.txt",
    "/assets/frappe/js/frappe.min.js/", "/app/home/", "/api/method/ping/",
    "/assets/frappe/js/frappe.min.js?v=1", "/assets/css/desk.min.css?v=2&x=%20", "/app?x=1", "/app/home?x=1#top",
    "/desk#/", "/login?x=1", "/blog?page=2", "/files/logo.png?download=1", "/private/files/x.pdf?token=abc",
    "/api/resource/Customer?fields=[\"name\"]", "/.well-known/security.txt?x=1",
    "/v1/app", "/v1/app/home", "/v1/desk", "/v1/login", "/v1/assets/frappe/js/frappe.min.js", "/v1/api/method/ping",
    "/v1/api/resource/Customer", "/v1/files/x.png", "/v1/private/files/x.pdf", "/v1/socket.io/", "/v1/printview",
    "/v1/ping/assets/x.js", "/v1/ping/app/home", "/v1/ping/private/files/x.pdf", "/v1/ping/api/method/ping",
    "/V1/assets/frappe/js/x.js", "//assets/frappe/js/x.js", "//app", "/./app", "/../app", "/v1/../assets/frappe/js/x.js",
    "/v1/%2e%2e/app", "/v1/ping/%2e%2e/%2e%2e/desk",
]

# Engine-shaped paths below our own prefix that WOULD match a registered route if the engine-structure guard in
# `Gateway._match` were gone: a valid parameter slot (customers max_params=1, documents max_params=2) filled with
# a segment the guard rejects (`site-packages`, `_server_messages`, `exc_type`, `apps/frappe`, `apps/erpnext`).
GUARDED_V1 = [
    "/v1/customers/site-packages", "/v1/customers/_server_messages", "/v1/customers/exc_type",
    "/v1/invoices/site-packages", "/v1/documents/site-packages", "/v1/documents/apps/frappe", "/v1/documents/apps/erpnext",
    "/v1/documents/apps/frappe/", "/v1/documents/%61pps/frappe", "/v1/customers/%73ite-packages",
    # Engine-route half of the guard: `~` is a legal segment character outside the guard's lookbehind class, so the
    # engine route right after it is seen as a path start and a route with free parameters would otherwise match.
    "/v1/items~/app", "/v1/items~/app/home", "/v1/items~/desk", "/v1/items~/printview", "/v1/items~/assets/frappe",
    "/v1/items~/api/method", "/v1/items~/private/files",
]
# The same routes with an ordinary parameter: these must dispatch (the positive control for GUARDED_V1).
SAFE_V1 = ["/v1/customers/CUST-0001", "/v1/invoices/INV-1", "/v1/documents/apps/our-app", "/v1/documents/CUST-0001/INV-1",
           "/v1/items~/CUST-0001", "/v1/items~/our-app/home"]

# Required base cases, exact paths per group: a removed `/` or `/app/` must fail, whatever else remains.
REQUIRED_BASE = {
    "assets": ["/assets", "/assets/"],
    "desk": ["/app", "/app/", "/desk", "/desk/", "/login", "/printview", "/printview/", "/socket.io", "/socket.io/"],
    "website": ["/", "/about", "/about/", "/contact", "/contact/", "/blog", "/blog/"],
    "files": ["/files", "/files/", "/private/files", "/private/files/"],
    "engine_api": ["/api/method", "/api/method/", "/api/resource", "/api/resource/"],
    "templates": ["/templates", "/templates/"],
    "well_known": ["/.well-known", "/.well-known/"],
}

GROUPS = {
    "assets": ASSETS, "desk": DESK, "website": WEBSITE, "files": FILES, "engine_api": ENGINE_API,
    "templates": TEMPLATES, "well_known": WELL_KNOWN, "variants": VARIANTS,
}



def variants_of(base: str) -> list[str]:
    """Percent-encoded, mixed-case, trailing-slash and query-string forms of one base path."""
    out: list[str] = []
    if base != "/" and "?" not in base:
        i = next((n for n, c in enumerate(base) if n > 0 and c.isalpha()), None)
        if i is not None:
            out.append(base[:i] + "%{:02x}".format(ord(base[i])) + base[i + 1:])  # first letter encoded
        j = max((n for n, c in enumerate(base) if c.isalpha()), default=None)
        if j is not None and j != i:
            out.append(base[:j] + "%{:02X}".format(ord(base[j])) + base[j + 1:])  # last letter encoded
        out.append(base.swapcase())
        out.append(base.upper())
        out.append(base[:-1] if base.endswith("/") and len(base) > 2 else base + "/")
        out.append(base + "?v=1&x=%20")
        out.append(base.rstrip("/") + "/?v=1")
    elif base == "/":
        out += ["/?v=1", "//", "/%2f"]
    return out


BASE_GROUPS = {name: paths for name, paths in GROUPS.items() if name != "variants"}
GENERATED = list(dict.fromkeys(
    v for paths in BASE_GROUPS.values() for base in paths for v in variants_of(base)
    if v not in {p for paths in GROUPS.values() for p in paths}))
GROUPS["generated_variants"] = GENERATED


def ok_json(body: dict) -> UpstreamResponse:
    return UpstreamResponse(200, [("Content-Type", "application/json")], json.dumps(body).encode())


def make_gateway(ulid=None):
    """A gateway with a realistic spread of our own /v1/ routes; every handler records its calls."""
    called: list = []
    events: list[dict] = []

    def handler(req):
        called.append(req)
        return ok_json({"ok": True, "name": "synthetic"})

    pdf = Route(lambda req: called.append(req) or UpstreamResponse(200, [("Content-Type", "application/pdf")], b"%PDF-1.4\n%%EOF"),
                own_content_type="application/pdf", filename="invoice.pdf", max_params=1)
    routes = {
        "/v1/ping": Route(handler, schema=SCHEMA),
        "/v1/customers": Route(handler, schema=SCHEMA, max_params=1),
        "/v1/invoices": Route(handler, schema=SCHEMA, max_params=1),
        "/v1/invoices/pdf": pdf,
        "/v1/reports/sales": Route(handler, schema=SCHEMA),
        "/v1/documents": Route(handler, schema=SCHEMA, max_params=2),
        "/v1/items~": Route(handler, schema=SCHEMA, max_params=2),
    }
    return Gateway(routes, audit_sink=events.append, ulid=ulid), events, called


def request(path: str, method: str = "GET", headers=None, body: bytes = b"") -> GatewayRequest:
    return GatewayRequest(method, path, headers or [], body)


def wire(resp) -> str:
    """Body and headers, lowercased, for the engine-word scan. Only the per-request audit id value is masked: its random
    Crockford characters can spell an engine word such as "desk" (a flake), and it is our own id, never engine text."""
    aid = resp.audit_id

    def mask(text: str) -> str:  # an empty id must not mask anything (str.replace("") would break every word apart)
        return text.replace(aid, "<id>") if aid else text

    return (mask(resp.body.decode("utf-8", "replace")) + "\n"
            + "\n".join(f"{n}: {mask(v)}" for n, v in resp.headers)).lower()


def shape(resp):
    """Status, headers and body with the per-request audit id masked, so two denials compare equal."""
    aid = resp.audit_id
    return (resp.status, [(n, v.replace(aid, "<id>")) for n, v in resp.headers], resp.body.replace(aid.encode(), b"<id>"))


class NoEngineAssetRouteTests(unittest.TestCase):
    def assert_our_404(self, gw, events, called, reference, path, method):
        before = len(events)
        resp = gw.handle(request(path, method))
        self.assertEqual(shape(resp), reference[method])  # same status, headers, body as any unknown path
        err = json.loads(resp.body)["error"]
        self.assertEqual((resp.status, err["code"], err["message_key"]), (404, "not_found", "errors.not_found"))
        text = wire(resp)
        self.assertEqual([w for w in ENGINE_WORDS if w in text], [])
        self.assertFalse(contains_engine_marker(text))
        if path != "/":
            self.assertNotIn(path.lower(), text)  # the path is not echoed back
        self.assertEqual(called, [])  # no handler (so nothing reached the engine)
        new = events[before:]
        self.assertEqual([(e["phase"], e["status"], e["reason"], e["audit_id"]) for e in new],
                         [("outcome", 404, "path_denied", resp.audit_id)])  # one outcome, no intent record

    def reference_404s(self, gw):
        return {m: shape(gw.handle(request("/v1/unregistered-reference-path", m))) for m in METHODS}

    def test_engine_asset_and_ui_paths_get_exactly_our_404(self):
        gw, events, called = make_gateway()
        reference = self.reference_404s(gw)
        events.clear()
        seen = 0
        for group, paths in GROUPS.items():
            for path in paths:
                for method in METHODS:
                    seen += 1  # counted before the check, so a failing subtest cannot skip it
                    with self.subTest(group=group, path=path, method=method):
                        self.assert_our_404(gw, events, called, reference, path, method)
        self.assertEqual(seen, 3 * sum(len(paths) for paths in GROUPS.values()))  # the loop really ran
        self.assertEqual(called, [])

    def test_an_audit_id_that_spells_an_engine_word_does_not_fail_the_scan(self):
        class FixedUlid:  # a valid 26-character Crockford id whose random part spells "desk" three times
            def generate(self):
                return "0123456789DESKDESKDESKDESK"

        gw, events, called = make_gateway(ulid=FixedUlid())
        resp = gw.handle(request("/app/home"))
        self.assertIn("DESK", resp.audit_id)
        self.assertIn(resp.audit_id.encode(), resp.body)  # the id really is in the body, so the mask is exercised
        self.assertEqual([w for w in ENGINE_WORDS if w in wire(resp)], [])
        reference = self.reference_404s(gw)
        events.clear()
        for method in METHODS:
            self.assert_our_404(gw, events, called, reference, "/app/home", method)

    def test_a_real_engine_word_outside_the_audit_id_still_fails_the_scan(self):
        gw, _, _ = make_gateway()
        resp = gw.handle(request("/app/home"))
        for body_extra, header_extra, word in ((b" desk", (), "desk"), (b"", (("X-Powered-By", "Frappe"),), "frappe"),
                                               (b" /api/method/x", (), "/api/method")):
            with self.subTest(word=word):
                bad = dataclasses.replace(resp, body=resp.body + body_extra, headers=list(resp.headers) + list(header_extra))
                self.assertEqual([w for w in ENGINE_WORDS if w in wire(bad)], [word])
        # a real "desk" next to an audit id that also spells it is still caught
        spelled = dataclasses.replace(resp, audit_id="aud_0123456789DESKDESKDESKDESK")
        spelled = dataclasses.replace(spelled, body=spelled.audit_id.encode() + b" Desk")
        self.assertEqual([w for w in ENGINE_WORDS if w in wire(spelled)], ["desk"])

    def test_every_base_path_has_all_four_variant_kinds(self):
        every = {p for paths in GROUPS.values() for p in paths}
        for group, bases in BASE_GROUPS.items():
            for base in bases:
                if base == "/" or "?" in base:
                    continue
                kinds = {"encoded": lambda v: "%" in v and v != base, "case": lambda v: v != base and v.lower() == base.lower(),
                         "trailing slash": lambda v: v.split("?")[0].rstrip("/") == base.rstrip("/") and v.split("?")[0].endswith("/") != base.endswith("/"),
                         "query": lambda v: v.startswith(base.rstrip("/")) and "?" in v}
                for kind, test in kinds.items():
                    if kind == "case" and not any(c.isalpha() for c in base):
                        continue  # nothing to change the case of
                    with self.subTest(group=group, base=base, kind=kind):
                        self.assertTrue(any(test(v) for v in variants_of(base) if v in every), (base, kind))

    def test_every_group_has_cases_and_the_required_kinds_are_covered(self):
        every = [p for paths in GROUPS.values() for p in paths]
        self.assertEqual(len(every), len(set(every)), "duplicate path in the QA-023 lists")
        base_lists = {name: set(paths) for name, paths in BASE_GROUPS.items()}
        for group, required in REQUIRED_BASE.items():
            for path in required:
                with self.subTest(group=group, path=path):
                    self.assertIn(path, base_lists[group])  # exact membership: `/app` does not stand in for `/app/`
        for kind, test in (("js", lambda p: ".js" in p), ("css", lambda p: ".css" in p), ("image", lambda p: p.endswith((".png", ".svg", ".ico"))),
                           ("font", lambda p: ".woff" in p), ("bundle", lambda p: "bundle" in p), ("encoded", lambda p: "%" in p),
                           ("mixed case", lambda p: p != p.lower()), ("trailing slash", lambda p: len(p) > 1 and p.endswith("/")),
                           ("query", lambda p: "?" in p)):
            self.assertTrue(any(test(p) for p in every), kind)

    def test_denied_paths_are_audited_with_the_raw_path_and_normalisation_state(self):
        gw, events, _ = make_gateway()
        gw.handle(request("/assets/frappe/js/frappe.min.js"))
        gw.handle(request("/ASSETS/frappe/css/x.css?v=1"))
        outcomes = [e for e in events if e["phase"] == "outcome"]
        self.assertEqual([(e["path"], e["path_normalisation"], e["status"], e["reason"]) for e in outcomes], [
            ("/assets/frappe/js/frappe.min.js", "unchanged", 404, "path_denied"),
            ("/ASSETS/frappe/css/x.css?v=1", "rejected", 404, "path_denied"),
        ])

    def test_registered_v1_routes_still_work(self):
        gw, events, called = make_gateway()
        for path in ("/v1/ping", "/v1/ping/", "/v1/customers", "/v1/customers/CUST-0001", "/v1/invoices/INV-1", "/v1/reports/sales"):
            for method in ("GET", "HEAD"):
                with self.subTest(path=path, method=method):
                    resp = gw.handle(request(path, method))
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(json.loads(resp.body), {"ok": True, "name": "synthetic"})
                    self.assertFalse([w for w in ENGINE_WORDS if w in wire(resp)])
        pdf = gw.handle(request("/v1/invoices/pdf/INV-1"))
        self.assertEqual((pdf.status, dict(pdf.headers)["Content-Type"]), (200, "application/pdf"))
        self.assertEqual([c.path for c in called][:3], ["/v1/ping", "/v1/ping", "/v1/ping"])
        self.assertEqual(sum(1 for e in events if e["phase"] == "outcome" and e["reason"] == "ok"), 13)
        self.assertEqual({e["reason"] for e in events if e["phase"] == "outcome"}, {"ok"})

    def test_engine_shaped_v1_paths_that_would_match_a_route_are_denied_by_the_guard(self):
        engine_edge = importlib.import_module("gateway.edge.gateway")
        # Non-vacuity control: with the engine-structure guard switched off, every GUARDED_V1 path dispatches.
        for path in GUARDED_V1:
            with self.subTest(control="guard off", path=path), mock.patch.object(engine_edge, "contains_engine_structure", lambda p: False):
                gw, _, called = make_gateway()
                resp = gw.handle(request(path))
                self.assertEqual((resp.status, len(called)), (200, 1))
        # With the guard on, the same paths get exactly our 404 and no handler runs.
        gw, events, called = make_gateway()
        reference = self.reference_404s(gw)
        events.clear()
        for path in GUARDED_V1:
            for method in METHODS:
                with self.subTest(path=path, method=method):
                    self.assert_our_404(gw, events, called, reference, path, method)
        # Positive control: a safe sibling of the same route dispatches normally.
        for path in SAFE_V1:
            with self.subTest(safe=path):
                before = len(called)
                self.assertEqual(gw.handle(request(path)).status, 200)
                self.assertEqual(len(called), before + 1)

    def test_a_denied_asset_path_never_reaches_a_registered_handler(self):
        gw, _, called = make_gateway()
        gw.handle(request("/v1/customers"))
        self.assertEqual(len(called), 1)
        for path in ("/assets/frappe/js/frappe.min.js", "/app/customers", "/files/customers", "/v1/customers/../../app"):
            self.assertEqual(gw.handle(request(path)).status, 404)
        self.assertEqual(len(called), 1)

    @unittest.expectedFailure  # FINDING (QA-023): gateway.py:99-102 only bans application/json and text/html
    def test_a_route_cannot_declare_a_script_or_style_content_type(self):
        """ADR-0080 / engine-adapter.md: no engine JS, CSS or templates reach a browser. A route that declares one of
        these as its own content type is passed the upstream bytes unscanned (gateway.py:252-254)."""
        for ctype in ("text/javascript", "application/javascript", "application/x-javascript", "text/css", "image/svg+xml"):
            with self.subTest(ctype=ctype), self.assertRaises(ValueError):
                Route(lambda req: None, own_content_type=ctype)

    def test_an_engine_route_cannot_be_registered(self):
        route = Route(lambda req: None, schema=SCHEMA)
        for bad in ("/assets", "/assets/frappe/js/frappe.min.js", "/app", "/app/home", "/desk", "/login", "/", "/about", "/files/x",
                    "/private/files/x", "/api/method/ping", "/api/resource/Customer", "/printview", "/socket.io/", "/templates/x",
                    "/.well-known/security.txt"):
            with self.subTest(route=bad), self.assertRaises(ValueError):
                Gateway({bad: route}, audit_sink=lambda e: None)


if __name__ == "__main__":
    unittest.main()
