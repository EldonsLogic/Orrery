"""WEB-061: the signed route of the public pages, over the adapter with a scripted store (no database needed).
Wire rules: web/public/README.md, "Gateway wire rules". The page tests against the same vectors file."""
from __future__ import annotations

import base64
import io
import json
import logging
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_web_061_adapter import GOOD, LINK, REF, RID, FakePayments, FakeStore  # noqa: E402
from gateway.public_links import GatewayKeys, PublicLinks, PublicLinksRoute  # noqa: E402
from gateway.public_links.route import signature  # noqa: E402

NOW = 1893456000
SECRET, OLD = "synthetic-secret-of-the-route-tests-AAAAAAAA", "synthetic-secret-of-the-route-tests-BBBBBBBB"
VECTORS = json.loads((Path(__file__).resolve().parents[3] / "web/public/src/gateway-port.vectors.json").read_text("utf-8"))


def request(operation="unsubscribe", body=None, *, secret=SECRET, key_id="test-2", at=NOW, request_id=RID, **changes):
    """A signed call as a WSGI environment. `changes` are made after the signing; None takes a value out."""
    raw = body if isinstance(body, bytes) else json.dumps(GOOD.get(operation, LINK) if body is None else body).encode()
    path = f"/public-links/v1/{operation}"
    environ = {
        "REQUEST_METHOD": "POST", "SCRIPT_NAME": "", "PATH_INFO": path, "QUERY_STRING": "",
        "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw),
        "HTTP_X_SESHNA_KEY_ID": key_id, "HTTP_X_SESHNA_TIME": str(at), "HTTP_X_SESHNA_REQUEST_ID": request_id,
        "HTTP_X_SESHNA_SIGNATURE": signature(secret, key_id=key_id, path=path, time=str(at), request_id=request_id,
                                             body=raw), **changes}
    return {name: value for name, value in environ.items() if value is not None}


class RouteCase(unittest.TestCase):
    def setUp(self) -> None:
        self.make()

    def make(self, store=None, payments=None, keys=None, now=NOW, **kw):
        self.store, self.alerts = store or FakeStore(), []
        links = PublicLinks(self.store, payments or FakePayments(), alert=lambda *a: self.alerts.append(a), **kw)
        keys = keys or GatewayKeys(json.dumps({"test-2": SECRET, "test-1": OLD}), environment="test")
        self.route = PublicLinksRoute(links, keys, clock=lambda: now)

    def send(self, environ) -> tuple[int, dict, bytes]:
        got = []
        with self.assertLogs("gateway.public_links", "WARNING") as logs:
            logging.getLogger("gateway.public_links").warning("start")  # assertLogs wants one line
            body = b"".join(self.route(environ, lambda status, headers: got.append((int(status[:3]), dict(headers)))))
        self.lines = logs.output[1:]
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0][1]["Content-Length"], str(len(body)))
        self.assertEqual(got[0][1]["Cache-Control"], "no-store")
        return *got[0], body

    def refused(self, environ, status, reason, called=False) -> None:
        got, _, body = self.send(environ)
        self.assertEqual((got, body), (status, b""))
        self.assertEqual(bool(self.store.calls), called)
        self.assertEqual(len(self.lines), 1)
        self.assertIn(f"status={status} reason={reason} ", self.lines[0])


class SignatureTests(RouteCase):
    def test_the_shared_vectors_pass(self):
        keys = GatewayKeys(json.dumps({VECTORS["key_id"]: VECTORS["secret"]}), environment="vector")
        self.assertEqual(len(VECTORS["vectors"]), 3)
        for v in VECTORS["vectors"]:
            with self.subTest(path=v["path"]):
                self.assertEqual(signature(VECTORS["secret"], key_id=VECTORS["key_id"], path=v["path"], time=v["time"],
                                           request_id=v["request_id"], body=v["body"].encode()), v["signature"])
                self.make(keys=keys, now=int(v["time"]))
                environ = request(v["path"].rsplit("/", 1)[1], v["body"].encode(), at=v["time"],
                                  key_id=VECTORS["key_id"], secret=VECTORS["secret"], request_id=v["request_id"])
                status, headers, body = self.send(environ)
                self.assertEqual((status, headers["Content-Type"]), (200, "application/json"))
                self.assertEqual(json.loads(body)["request_id"], v["request_id"])
                self.assertEqual(self.store.calls[0], ("claim_request", v["request_id"], VECTORS["key_id"]))

    def test_a_call_changed_after_the_signing_is_refused_before_the_store_is_asked(self):
        good = request()["HTTP_X_SESHNA_SIGNATURE"]
        spare = good[:-1] + chr(ord(good[-1]) + 1)  # the last character holds bits that a decoder ignores
        self.assertEqual(base64.urlsafe_b64decode(good[3:] + "="), base64.urlsafe_b64decode(spare[3:] + "="))
        other = json.dumps({**LINK, "ref": "ref_synthetic_0002"}).encode()
        for name, environ in {
                "body": request(**{"wsgi.input": io.BytesIO(other), "CONTENT_LENGTH": str(len(other))}),
                "operation": request(PATH_INFO="/public-links/v1/pay-start"),
                "time": request(HTTP_X_SESHNA_TIME=str(NOW + 1)), "request id": request(HTTP_X_SESHNA_REQUEST_ID="q" * 22),
                "the other key id": request(HTTP_X_SESHNA_KEY_ID="test-1"),
                "a secret nobody has": request(secret="x" * 43), "spare bits": request(HTTP_X_SESHNA_SIGNATURE=spare),
                "an empty signature": request(HTTP_X_SESHNA_SIGNATURE="v1=" + "A" * 43)}.items():
            with self.subTest(changed=name):
                self.refused(environ, 401, "bad_signature")

    def test_a_missing_or_odd_header_or_an_unknown_key_is_refused(self):
        for name, value in (("KEY_ID", None), ("TIME", None), ("REQUEST_ID", None), ("SIGNATURE", None),
                            ("KEY_ID", "test 2"), ("TIME", "1893456000.0"), ("TIME", "-1"), ("TIME", " 1893456000"),
                            ("TIME", "\u0661\u0668\u0669"), ("TIME", "9" * 5000), ("REQUEST_ID", "short"),
                            ("REQUEST_ID", RID + "," + RID), ("SIGNATURE", "v2=" + "A" * 43), ("SIGNATURE", "\u00e9")):
            with self.subTest(header=name, value=value and value[:12]):
                self.refused(request(**{f"HTTP_X_SESHNA_{name}": value}), 401, "bad_header")
        self.refused(request(key_id="test-9"), 401, "unknown_key")

    def test_a_time_is_good_for_sixty_seconds_either_way(self):
        for seconds in (-60, 60):
            self.make()
            self.assertEqual(self.send(request(at=NOW + seconds))[0], 200)
        for seconds in (-61, 61):
            self.make()
            self.refused(request(at=NOW + seconds), 401, "bad_time")
        self.make(now=NOW + 0.5)
        self.refused(request(at=NOW - 60), 401, "bad_time")

    def test_both_keys_work_while_a_key_is_changed_and_the_old_one_stops_when_it_is_taken_out(self):
        old = {"secret": OLD, "key_id": "test-1"}
        self.assertEqual([self.send(request(**k))[0] for k in ({}, old)], [200, 200])
        self.make(keys=GatewayKeys(json.dumps({"test-2": SECRET}), environment="test"))
        self.refused(request(**old), 401, "unknown_key")


class ShapeTests(RouteCase):
    def test_a_call_of_the_wrong_shape_is_refused_unread(self):
        for name, environ, status, reason in (
                ("query", request(QUERY_STRING="ref=x"), 400, "query"), ("method", request(REQUEST_METHOD="GET"), 405, "method"),
                ("path", request(PATH_INFO="/public-links/v1/"), 404, "path"), ("root", request(PATH_INFO="/"), 404, "path"),
                ("deeper", request(PATH_INFO="/public-links/v1/accept/x"), 404, "path"),
                ("version", request(PATH_INFO="/public-links/v2/accept"), 404, "path"),
                ("newline", request(PATH_INFO="/public-links/v1/accept\n"), 404, "path"),
                ("form", request(CONTENT_TYPE="application/x-www-form-urlencoded"), 415, "content_type"),
                ("charset", request(CONTENT_TYPE="application/json; charset=utf-16"), 415, "content_type"),
                ("no type", request(CONTENT_TYPE=None), 415, "content_type"),
                ("no length", request(CONTENT_LENGTH=None), 411, "length"),
                ("odd length", request(CONTENT_LENGTH="+80"), 411, "length"),
                ("chunked", request(HTTP_TRANSFER_ENCODING="chunked"), 411, "length"),
                ("large", request(body=b" " * 2049), 413, "size"),
                ("cut off", request(CONTENT_LENGTH="2000"), 400, "cut_off")):
            with self.subTest(name):
                self.refused(environ, status, reason)
        for environ in (request(CONTENT_TYPE="Application/JSON; charset=UTF-8"), request(SCRIPT_NAME="/public-links/v1",
                                                                                      PATH_INFO="/unsubscribe")):
            self.assertEqual(self.send(environ)[0], 200)

    def test_a_body_of_exactly_two_kibibytes_is_read(self):
        raw = json.dumps(LINK).encode()
        self.assertEqual(self.send(request(body=raw + b" " * (2048 - len(raw))))[0], 200)

    def test_a_signed_body_that_makes_no_sense_spends_its_request_id_and_is_written_down(self):
        link = json.dumps(LINK)
        for name, raw in {
                "a field twice": link[:-1] + f', "ref": "{REF}"}}', "a company": link[:-1] + ', "tenant_id": "t_b"}',
                "a company twice": link[:-1] + ', "tenant_id": "t_a", "tenant_id": "t_b"}', "a list": f"[{link}]",
                "a number": '{"ref": 5, "nonce": NaN}', "nothing": "", "deep": "[" * 2048, "two": link + link,
                "marked": "\ufeff" + link}.items():
            with self.subTest(name):
                self.make()
                self.refused(request(body=raw.encode()), 400, "refused", called=True)
                self.assertEqual(self.store.names(), ["claim_request", "note_refusal"])
        for encoding in ("utf-16", "latin-1"):
            self.make()
            self.refused(request(body=(link[:-1] + ', "at": "\u00e9"}').encode(encoding)), 400, "refused", called=True)
        self.make()
        with mock.patch.object(json, "loads", side_effect=RecursionError):  # how deep is too deep varies by version
            self.refused(request(), 400, "refused", called=True)
        self.make()
        self.refused(request("nope"), 400, "refused", called=True)
        self.assertEqual(self.store.calls[1][2:4], ("other", "bad_request"))


class AnswerTests(RouteCase):
    def test_an_answer_is_the_request_id_the_status_and_the_fields_of_its_operation(self):
        got = {}
        for operation in GOOD:
            self.make()
            got[operation] = json.loads(self.send(request(operation))[2])
        self.assertEqual({op: a.pop("request_id") for op, a in got.items()}, dict.fromkeys(GOOD, RID))
        self.assertEqual(got, {
            "pay-start": {"status": "ok", "redirect_url": "https://pay.example.test/c1"}, "unsubscribe": {"status": "ok"},
            "accept-document": {"status": "ok", "title": "Terms", "version": "rev-1"}, "accept": {"status": "ok"},
            "storefront": {"status": "ok", "slug": "synthetic-shop"}})

    def test_the_largest_answer_is_one_the_page_still_reads(self):
        self.make(FakeStore(accept_document={"status": "ok", "title": "\u062a" * 300, "version": "\u062b" * 128}))
        self.assertLessEqual(len(self.send(request("accept-document"))[2]), 8192)

    def test_a_request_id_seen_before_is_refused(self):
        self.make(FakeStore(claim_request=False))
        self.refused(request(), 400, "refused", called=True)
        self.assertEqual(self.store.names(), ["claim_request"])

    def test_a_refused_link_is_an_answer_and_the_alert_is_raised(self):
        self.make(FakeStore(unsubscribe="no_link"))
        status, _, body = self.send(request())
        self.assertEqual((status, json.loads(body)), (200, {"request_id": RID, "status": "unknown"}))
        self.assertEqual(self.alerts, [("public_links_ref_not_issued", REF), ("public_links_unsubscribe_unknown", REF)])

    def test_a_fault_says_nothing_outside_and_its_log_line_has_the_request_id_and_no_link(self):
        from gateway.public_links import PublicLinksUnavailable
        for error, reason in ((PublicLinksUnavailable("text of ours"), "unavailable"), (KeyError(REF), "internal_KeyError")):
            with self.subTest(reason=reason):
                self.make(FakeStore(unsubscribe=error))
                self.refused(request(), 503, reason, called=True)
                self.assertIn(f"operation=unsubscribe key_id=test-2 request_id={RID}", self.lines[0])
                for secret in (REF, LINK["nonce"], SECRET):
                    self.assertNotIn(secret, self.lines[0])
        self.refused(request(HTTP_X_SESHNA_REQUEST_ID="a b", HTTP_X_SESHNA_KEY_ID="k\nx", PATH_INFO="/public-links/v1/nope"),
                     401, "bad_header", called=True)
        self.assertIn("operation=other key_id=none request_id=none", self.lines[0])


class KeyTests(unittest.TestCase):
    def test_a_key_set_that_is_not_exactly_right_is_refused_and_the_error_holds_no_secret(self):
        for name, text in {
                "empty": "", "no object": "[]", "no key": "{}", "short": {"test-1": "x" * 42}, "a space": {"test-1": SECRET + " "},
                "not text": {"test-1": 5}, "the secret of two ids": {"test-1": SECRET, "test-2": SECRET},
                "another environment": {"test-1": SECRET, "prod-1": OLD}, "no environment": {"1": SECRET},
                "only the environment": {"test-": SECRET}, "long id": {"test-567890123456": SECRET},
                "an id twice": f'{{"test-1": "{SECRET}", "test-1": "{OLD}"}}', "deep": "[" * 100000}.items():
            with self.subTest(name), self.assertRaises(ValueError) as caught:
                GatewayKeys(text if isinstance(text, str) else json.dumps(text), environment="test")
            self.assertNotIn("synthetic-secret", repr(caught.exception))
            self.assertIsNone(caught.exception.__context__)
        for environment in ("", "Test", "a-b", None):
            with self.subTest(environment=environment), self.assertRaises(ValueError):
                GatewayKeys(json.dumps({f"{environment}-1": SECRET}), environment=environment)
        self.assertNotIn(SECRET, repr(GatewayKeys(json.dumps({"test-1": SECRET}), environment="test")))


if __name__ == "__main__":
    unittest.main()
