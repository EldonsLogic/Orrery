"""QA-017: the preview smoke check, including planted violations that must fail."""
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_preview_engine_markers as m  # noqa: E402

HTML = '<html><head><title>Seshna</title><script src="/a.js"></script></head><body>hello</body></html>'
H = [("Content-Type", "text/html; charset=utf-8"), ("Server", "Vercel")]


def fake(pages):
    return lambda url, bypass=None: pages[url.split("example.test")[1] or "/"]


class Pure(unittest.TestCase):
    def test_clean_page_passes(self):
        self.assertEqual(m.check_page(200, H, HTML), [])

    def test_planted_title(self):
        self.assertTrue(m.check_page(200, H, HTML.replace("Seshna", "ERPNext app")))

    def test_planted_body(self):
        self.assertTrue(m.check_page(200, H, HTML.replace("hello", "powered by Frappe")))

    def test_planted_header(self):
        self.assertTrue(m.check_page(200, H + [("X-Powered-By", "frappe")], HTML))

    def test_planted_cookie(self):
        self.assertTrue(m.check_page(200, H + [("Set-Cookie", "sid=1; frappe_session=2")], HTML))

    def test_no_false_positive_inside_words(self):
        self.assertEqual(m.check_page(200, H, HTML.replace("hello", "scaffrapped")), [])

    def test_not_loading_or_no_title(self):
        self.assertTrue(m.check_page(500, H, HTML))
        self.assertTrue(m.check_page(200, H, "<html><body>x</body></html>"))
        self.assertTrue(m.check_page(200, [("Content-Type", "application/json")], HTML))


class Run(unittest.TestCase):
    def test_clean_with_asset(self):
        pages = {"/": (200, H, HTML), "/a.js": (200, [("Content-Type", "text/javascript")], "var a=1")}
        self.assertEqual(m.run("https://example.test/", None, 40, fake(pages))[0], 0)

    def test_planted_in_asset_fails(self):
        pages = {"/": (200, H, HTML), "/a.js": (200, [], "import 'frappe'")}
        code, problems = m.run("https://example.test/", None, 40, fake(pages))
        self.assertEqual(code, 1)
        self.assertIn("[/a.js]", problems[0])

    def test_missing_asset_fails(self):
        pages = {"/": (200, H, HTML), "/a.js": (404, [], "")}
        self.assertEqual(m.run("https://example.test/", None, 40, fake(pages))[0], 1)

    def test_protected_without_secret_is_not_checked(self):
        pages = {"/": (401, [("Set-Cookie", "_vercel_sso_nonce=1")], "")}
        self.assertEqual(m.run("https://example.test/", None, 40, fake(pages))[0], 2)

    def test_protected_with_secret_is_failure(self):
        pages = {"/": (401, [], "")}
        self.assertEqual(m.run("https://example.test/", "s", 40, fake(pages))[0], 1)


class Live(unittest.TestCase):
    """End to end over real HTTP on localhost, clean and planted."""

    def serve(self, body, extra=()):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                for k, v in extra:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        return f"http://localhost:{srv.server_port}/"

    def test_clean_exit_0(self):
        self.assertEqual(m.main([self.serve(HTML.replace('<script src="/a.js"></script>', ""))]), 0)

    def test_planted_exit_1(self):
        self.assertEqual(m.main([self.serve(HTML.replace("hello", "ERPNext").replace('<script src="/a.js"></script>', ""))]), 1)
        self.assertEqual(m.main([self.serve(HTML.replace('<script src="/a.js"></script>', ""), [("X-Frappe-Site", "x")])]), 1)

    def test_rejects_plain_http_remote(self):
        self.assertEqual(m.main(["http://example.com/"]), 1)


class Redirects(unittest.TestCase):
    """INF-012 (was QA-037): the bypass secret never reaches another origin through a redirect."""

    def server(self, handler_body):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get(m.BYPASS_HEADER)))
                handler_body(self)

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        return srv.server_port, seen

    def ok(self, h):
        h.send_response(200)
        h.send_header("Content-Type", "text/html")
        h.end_headers()
        h.wfile.write(HTML.replace('<script src="/a.js"></script>', "").encode())

    def redirect(self, location):
        def body(h):
            h.send_response(302)
            h.send_header("Location", location)
            h.end_headers()
        return body

    def test_secret_not_sent_to_other_origin(self):
        other_port, other_seen = self.server(self.ok)
        port, seen = self.server(self.redirect(f"http://127.0.0.1:{other_port}/landing"))
        status, _, _ = m.fetch(f"http://127.0.0.1:{port}/", "s3cret")
        self.assertEqual(seen, [("/", "s3cret")])
        self.assertEqual([v for _, v in other_seen if v], [], "bypass secret leaked to another origin")
        self.assertEqual(status, 302)

    def test_off_origin_redirect_fails_closed(self):
        other_port, _ = self.server(self.ok)
        port, _ = self.server(self.redirect(f"http://127.0.0.1:{other_port}/"))
        code, problems = m.run(f"http://127.0.0.1:{port}/", "s3cret", 40)
        self.assertEqual(code, 1)
        self.assertTrue(any("redirect" in p for p in problems), problems)

    def test_same_origin_redirect_is_followed(self):
        state = {}

        def body(h):
            if h.path == "/":
                self.redirect("/en")(h)
            else:
                self.ok(h)
        port, seen = self.server(body)
        state["port"] = port
        code, problems = m.run(f"http://127.0.0.1:{port}/", "s3cret", 40)
        self.assertEqual((code, problems), (0, []))
        self.assertEqual([p for p, _ in seen], ["/", "/en"])

    def test_redirect_loop_fails_closed(self):
        port, seen = self.server(self.redirect("/"))
        self.assertEqual(m.run(f"http://127.0.0.1:{port}/", None, 40)[0], 1)
        self.assertLessEqual(len(seen), m.MAX_REDIRECTS + 1)


class SecretScope(unittest.TestCase):
    """INF-012: the secret goes only over https to a preview host; http only to an exact local host."""

    def test_secret_only_for_https_preview_hosts(self):
        self.assertTrue(m.may_send_secret("https://seshna-git-x.vercel.app/"))
        self.assertFalse(m.may_send_secret("http://seshna-git-x.vercel.app/"))
        self.assertFalse(m.may_send_secret("https://evil.example/"))
        self.assertFalse(m.may_send_secret("https://vercel.app.evil.example/"))
        self.assertFalse(m.may_send_secret("https://evilvercel.app/"))
        self.assertFalse(m.may_send_secret("https://.vercel.app/"))
        self.assertTrue(m.may_send_secret("http://127.0.0.1:8000/"))

    def test_odd_hosts_never_requested(self):
        for url in ("https://evil.com\\@a.vercel.app/", "https://evil.com%23.vercel.app/",
                    "https://evil.com%2f.vercel.app/", "https://u:p@a.vercel.app/"):
            self.assertFalse(m.is_allowed_url(url), url)
            self.assertEqual(m.fetch(url, "s3cret")[0], 0, url)

    def test_secret_for_other_host_fails_closed(self):
        import os
        os.environ["SMOKE_TEST_SECRET"] = "s3cret"
        self.addCleanup(os.environ.pop, "SMOKE_TEST_SECRET")
        self.assertEqual(m.main(["https://seshna.example/", "--bypass-env", "SMOKE_TEST_SECRET"]), 1)

    def test_localhost_prefix_trick_rejected(self):
        self.assertEqual(m.main(["http://localhost.evil.example/"]), 1)
        self.assertEqual(m.main(["http://localhost@evil.example/"]), 1)


if __name__ == "__main__":
    unittest.main()
