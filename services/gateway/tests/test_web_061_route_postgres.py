"""WEB-061: the public links end to end. A real HTTP server with the signed route, over the adapter and the store on
PostgreSQL: two companies side by side, and the WEB-057 conformance suite, unchanged, through the page's real client.
Set up as test_web_061_postgres.py, and the suite needs node. The payments service is synthetic."""
from __future__ import annotations

from datetime import timezone
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import shutil
from socketserver import ThreadingMixIn
import subprocess
import sys
import threading
import time
import unittest
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_web_061_postgres as pg  # noqa: E402
from test_web_061_adapter_postgres import AdapterCase, FakePayments  # noqa: E402
from test_web_061_postgres import N1, N2, setUpModule, tearDownModule  # noqa: E402,F401
from gateway.public_links import GatewayKeys, PublicLinks, PublicLinksRoute  # noqa: E402
from gateway.public_links.route import signature  # noqa: E402

PAGES = Path(__file__).resolve().parents[3] / "web/public/src"
SECRET = "synthetic-secret-of-the-route-tests-AAAAAAAA"


class Server(ThreadingMixIn, WSGIServer):
    daemon_threads, request_queue_size = True, 32


class Quiet(WSGIRequestHandler):
    def log_message(self, *args) -> None:
        pass


class RouteCase(AdapterCase):
    def setUp(self) -> None:
        super().setUp()
        self.route_port = self.serve(self.route())

    def route(self, alert=None) -> PublicLinksRoute:
        links = PublicLinks(self.store, self.payments, alert=alert or (lambda *a: self.alerts.append(a)), budget_s=60)
        return PublicLinksRoute(links, GatewayKeys(json.dumps({"test-1": SECRET}), environment="test"))

    def node(self, script, **env) -> subprocess.CompletedProcess:
        """A script of web/public over the route."""
        node = shutil.which("node")
        if node is None:
            if os.environ.get("REQUIRE_PG_TESTS") == "1":
                self.fail("REQUIRE_PG_TESTS=1, but node is not installed")
            self.skipTest("node is not installed")
        return subprocess.run([node, str(PAGES / script)], capture_output=True, text=True, timeout=120, env={
            "PATH": os.environ["PATH"], "GATEWAY_URL": f"http://127.0.0.1:{self.route_port}", "GATEWAY_KEY_ID": "test-1",
            "GATEWAY_SECRET": SECRET, **env})

    def serve(self, app) -> int:
        server = make_server("127.0.0.1", 0, app, Server, Quiet)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), thread.join(), server.server_close()))
        return server.server_port

    def send(self, operation, fields, *, request_id=None, secret=SECRET) -> tuple[int, dict | None]:
        path, body = f"/public-links/v1/{operation}", json.dumps(fields).encode()
        signed = {"key_id": "test-1", "time": str(int(time.time())), "request_id": request_id or secrets.token_urlsafe(16)}
        caller = http.client.HTTPConnection("127.0.0.1", self.route_port, timeout=30)
        try:
            caller.request("POST", path, body, {
                "Content-Type": "application/json", "X-Seshna-Key-Id": signed["key_id"], "X-Seshna-Time": signed["time"],
                "X-Seshna-Request-Id": signed["request_id"],
                "X-Seshna-Signature": signature(secret, path=path, body=body, **signed)})
            got = caller.getresponse()
            text = got.read()
        finally:
            caller.close()
        answer = json.loads(text) if text else None
        if answer:
            self.assertEqual(answer.pop("request_id"), signed["request_id"])
        return got.status, answer


class CompanyTests(RouteCase):
    def test_two_companies_with_the_same_invoice_contact_and_document_numbers_stay_apart(self):
        sent = {tenant: self.fields(tenant) for tenant in ("t_a", "t_b")}
        for tenant, other in (("t_a", "t_b"), ("t_b", "t_a")):
            mine = sent[tenant]
            self.assertIsNone(pg.DB.issuer("opted_out_at", tenant, "CON-1")[0][0])
            got = {operation: self.send(operation, fields) for operation, fields in mine.items()}
            self.assertEqual({status for status, _ in got.values()}, {200})
            address = got["pay-start"][1]["redirect_url"]
            self.assertTrue(address.startswith(f"https://pay.example.test/{tenant}/"), address)
            self.assertEqual(got["accept-document"][1]["title"], f"Terms of {tenant}")
            self.assertEqual([got[op][1]["status"] for op in ("unsubscribe", "accept")], ["ok", "ok"])
            self.assertEqual([r["ref"] for r in pg.DB.issuer("acceptances_of", tenant, "DOC-1")], [mine["accept"]["ref"]])
            self.assertIsNotNone(pg.DB.issuer("opted_out_at", tenant, "CON-1")[0][0])
            if tenant == "t_a":  # the first company's calls left the second one's records alone
                self.assertEqual(pg.DB.issuer("acceptances_of", other, "DOC-1"), [])
                self.assertIsNone(pg.DB.issuer("opted_out_at", other, "CON-1")[0][0])
        self.assertEqual(self.payments.asked and {x[:2] for x in self.payments.asked}, {("t_a", "INV-1"), ("t_b", "INV-1")})
        rows = pg.DB.admin("SELECT DISTINCT a.tenant_id AS noted, l.tenant_id AS owner FROM gateway_public.audit a "
                           "JOIN gateway_public.link l USING (ref)")
        self.assertEqual({(r["noted"], r["owner"]) for r in rows}, {("t_a", "t_a"), ("t_b", "t_b")})

    def test_a_link_number_of_one_company_opens_nothing_of_the_other(self):
        a, b = self.fields("t_a"), self.fields("t_b")
        for operation in ("pay-start", "unsubscribe", "accept"):
            self.alerts.clear()
            mixed = {**b[operation], "nonce": a[operation]["nonce"]}
            self.assertEqual(self.send(operation, mixed), (200, {"status": "unknown"}))
            self.assertIn(("public_links_number_not_issued", mixed["ref"]), self.alerts)
        self.assert_nothing_recorded()
        self.assertEqual(self.payments.asked, [])

    def test_a_request_that_names_a_company_is_refused_and_changes_nothing(self):
        for operation, fields in self.fields("t_a").items():
            for name in ("tenant_id", "tenant", "company"):
                for value in ("t_a", "t_b"):
                    with self.subTest(operation=operation, name=name, value=value):
                        self.assertEqual(self.send(operation, {**fields, name: value}), (400, None))
                        row = pg.DB.admin(pg.LAST_AUDIT)[0]
                        self.assertEqual((row["action"], row["status"], row["reason"]), (operation, "refused", "bad_request"))
        self.assert_nothing_recorded()
        self.assertEqual(self.payments.asked, [])

    def test_a_signed_call_sent_again_is_refused_and_an_unsigned_one_leaves_no_trace(self):
        rows = "SELECT count(*) FROM gateway_public.audit"
        for operation, fields in self.fields("t_a").items():
            with self.subTest(operation=operation):
                before, request_id = pg.DB.one(rows), secrets.token_urlsafe(16)
                self.assertEqual(self.send(operation, fields, secret="x" * 43, request_id=request_id), (401, None))
                self.assertEqual(pg.DB.one(rows), before)
                self.assertEqual(self.send(operation, fields, request_id=request_id)[0], 200)
                self.assertEqual(self.send(operation, fields, request_id=request_id), (400, None))
                self.assertEqual(pg.DB.admin(pg.LAST_AUDIT)[0]["reason"], "replayed")
        self.assertEqual(len(self.payments.asked), 1)


class JourneyTests(RouteCase):
    """From `issue_link` to the record in one piece: signed as a real link is, opened and pressed on the page's own handler."""

    def journey(self, *links) -> list[dict]:
        got = self.node("gateway-journey.mjs", LINKS=json.dumps(links))
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        return json.loads(got.stdout)

    def test_a_link_of_each_kind_from_the_store_to_its_effect(self):
        sent = self.fields("t_a")
        links = [{"purpose": kind, "ref": sent[op]["ref"], "nonce": sent[op]["nonce"]}
                 for kind, op in (("pay", "pay-start"), ("unsubscribe",) * 2, ("accept",) * 2)]
        pay, opt_out, accept = self.journey(*links)
        self.assertEqual((pay["opened"], pay["pressed"]), (200, 303))
        self.assertTrue(pay["location"].startswith("https://pay.example.test/t_a/"), pay)
        self.assertEqual((opt_out["opened"], opt_out["pressed"]), (200, 200))
        self.assertIsNotNone(pg.DB.issuer("opted_out_at", "t_a", "CON-1")[0][0])
        self.assertEqual((accept["opened"], accept["terms"], accept["pressed"]), (200, True, 200))
        rows = pg.DB.issuer("acceptances_of", "t_a", "DOC-1")
        self.assertEqual([(r["ref"], r["version"], r["link_kid"], r["starts"]) for r in rows],
                         [(links[2]["ref"], "rev-1", "a1", True)])
        self.assertEqual([r["pressed"] for r in self.journey(*links)], [303, 200, 409])  # once more: nothing new
        self.assertEqual(len(pg.DB.issuer("acceptances_of", "t_a", "DOC-1")), 1)
        self.assertEqual(self.alerts, [])

    def test_a_signed_link_with_a_number_of_the_signers_own_does_nothing_and_a_person_hears(self):
        ref = self.fields("t_a")["unsubscribe"]["ref"]
        self.assertEqual(self.journey({"purpose": "unsubscribe", "ref": ref, "nonce": N1})[0]["pressed"], 200)
        self.assertIsNone(pg.DB.issuer("opted_out_at", "t_a", "CON-1")[0][0])
        self.assertEqual(self.alerts, [("public_links_number_not_issued", ref), ("public_links_unsubscribe_unknown", ref)])


class SyntheticSide:
    """What the seeds and questions of the conformance suite mean in the store: one company, `t_a`. Links are written
    with the suite's own refs and its two numbers, because `issue_link` makes its own."""

    def __init__(self, case: RouteCase) -> None:
        self.case = case

    def __call__(self, environ, start_response):
        name, args = json.loads(environ["wsgi.input"].read(int(environ["CONTENT_LENGTH"])))
        body = json.dumps(getattr(self, name)(*args)).encode()
        start_response("200 OK", [("Content-Type", "application/json"), ("Content-Length", str(len(body)))])
        return [body]

    def reset(self) -> None:
        self.case.empty()
        self.case.alerts.clear()
        self.case.payments.__init__()

    def link(self, ref, kind) -> str:
        pg.DB.admin("INSERT INTO gateway_public.link VALUES ($1, 't_a', $2, $1, now(), now() + interval '1 day') "
                    "ON CONFLICT DO NOTHING", ref, kind)
        for nonce in (N1, N2):
            pg.DB.admin("INSERT INTO gateway_public.issued VALUES ($1, $2) ON CONFLICT DO NOTHING", ref, sha256(nonce))
        return ref

    def invoice(self, ref, state="open") -> None:
        self.link(ref, "pay")
        self.case.payments.state["t_a", ref] = "open" if state == "checkout" else state
        if state == "checkout":  # one that was started before
            pg.DB.admin("INSERT INTO gateway_public.pay_session SELECT k, $1, 1, 't_a', $1, 'c-' || k, now() + interval "
                        "'1 h' FROM gen_random_uuid() k", ref)

    def contact(self, ref) -> None:
        self.link(ref, "unsubscribe")

    def document(self, ref, version, title="Synthetic terms") -> None:
        self.case.document("t_a", self.link(ref, "accept"), version, title)

    def revoke(self, ref) -> None:
        self.case.withdraw(ref)

    def storefront(self, slug) -> None:
        pg.DB.issuer("set_storefront", "u_1", "t_a", slug, True)

    def alerts(self) -> list:
        return [{"event": event, "ref": ref} for event, ref in self.case.alerts]

    def acceptance(self, ref, nonce) -> dict | None:
        rows = pg.DB.admin("SELECT * FROM gateway_public.acceptance WHERE ref = $1 AND nonce_hash = $2", ref, sha256(nonce))
        return {"at": rows[0]["page_at"].astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                "docVersion": rows[0]["version"], "locale": rows[0]["locale"]} if rows else None

    def subscribed(self, ref) -> bool:
        return pg.DB.issuer("opted_out_at", "t_a", ref)[0][0] is None

    def checkout(self, address) -> str | None:
        """The invoice the payments service was asked for when it made this address."""
        return next((invoice for _, invoice, key in self.case.payments.asked if address.endswith(f"/{key}")), None)


def sha256(nonce: str) -> bytes:
    return hashlib.sha256(nonce.encode()).digest()


class ConformanceTests(RouteCase):
    def suite(self, route_port=None) -> subprocess.CompletedProcess:
        side = self.serve(SyntheticSide(self))
        return self.node("gateway-conformance.mjs", GATEWAY_URL=f"http://127.0.0.1:{route_port or self.route_port}",
                         SYNTHETIC_SIDE_URL=f"http://127.0.0.1:{side}")

    def fails(self, *checks, route_port=None) -> None:
        got = self.suite(route_port)
        self.assertEqual((got.returncode, got.stdout), (1, ""))
        for check in checks:
            self.assertIn(f"{check} (", got.stderr)

    def without(self, function, rule, instead="") -> None:
        """Takes one rule out of a function of the store until the end of the test."""
        whole = pg.DB.one(f"SELECT pg_get_functiondef('gateway_public.{function}'::regproc)")
        self.assertEqual(whole.count(rule), 1)
        self.addCleanup(pg.DB.admin, whole, script=True)
        pg.DB.admin(whole.replace(rule, instead), script=True)

    def test_the_unchanged_suite_passes(self):
        got = self.suite()
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(len(json.loads(got.stdout)), 14)

    def test_the_suite_fails_when_the_store_forgets_withdrawn_links(self):
        self.without("find_link", "WHEN l.revoked_at IS NOT NULL THEN 'revoked'")
        self.fails("revoked-refs-refused", "revoked-after-use-refused", "unsubscribe-takes-effect", "unsubscribe-unknown-alerted")

    def test_the_suite_fails_when_the_store_takes_an_old_text(self):
        self.without("accept", "v_current IS DISTINCT FROM p_version", "false")
        self.fails("accept-refuses-stale-revision")

    def test_the_suite_fails_when_nobody_is_told_of_an_opt_out_that_was_not_stored(self):
        self.fails("unsubscribe-unknown-alerted", route_port=self.serve(self.route(alert=lambda *a: None)))


if __name__ == "__main__":
    unittest.main()
