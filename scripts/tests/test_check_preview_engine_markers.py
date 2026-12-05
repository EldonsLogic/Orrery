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


if __name__ == "__main__":
    unittest.main()
