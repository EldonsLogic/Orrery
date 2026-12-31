"""WEB-061: the signed route of the public pages, over the adapter with a scripted store (no database needed).
Wire rules: web/public/README.md, "Gateway wire rules". The page tests against the same vectors file."""
from __future__ import annotations

import base64
import io
import json
import logging
import os
from pathlib import Path
import re
import select
import socket
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock
from wsgiref.simple_server import WSGIRequestHandler, make_server

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_web_061_adapter import GOOD, LINK, REF, RID, FakePayments, FakeStore  # noqa: E402
from gateway.public_links import GatewayKeys, PublicLinks, PublicLinksRoute  # noqa: E402
from gateway.public_links.route import signature  # noqa: E402

NOW = 1893456000
SECRET, OLD = "synthetic-secret-of-the-route-tests-1-gkmpuv", "synthetic-secret-of-the-route-tests-2-gkmpuv"
RUNBOOK = Path(__file__).resolve().parents[3] / "docs/runbooks/public-gateway-keys.md"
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
    def test_the_signature_is_compared_in_constant_time_and_nothing_else_decides(self):
        """`==` gives the same answers and tells a caller by its time how much of a signature is right."""
        sent = request()
        good = sent["HTTP_X_SESHNA_SIGNATURE"].encode()
        for verdict, status in ((True, 200), (False, 401)):
            with self.subTest(verdict=verdict), mock.patch("gateway.public_links.route.hmac.compare_digest",
                                                           return_value=verdict) as compare:
                self.make()
                self.assertEqual(self.send(request())[0], status)
                self.assertEqual([set(call.args) for call in compare.call_args_list], [{good}])

    def test_the_shared_vectors_pass(self):
        keys = SimpleNamespace(secret={VECTORS["key_id"]: VECTORS["secret"]}.get)  # GatewayKeys refuses a published secret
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


class Drip:
    """A body that comes one byte at a time, and the clock moves on by `pause` with each read."""

    def __init__(self, raw: bytes, pause: float, clock: list[float]) -> None:
        self.raw, self.pause, self.clock, self.read_bytes = io.BytesIO(raw), pause, clock, 0

    def read(self, size: int) -> bytes:
        got = self.raw.read(size)
        self.clock[0] += self.pause * len(got)
        self.read_bytes += len(got)
        return got


class CallerNobodyKnowsTests(RouteCase):
    """What a caller without the secret can make the route do."""

    def drip(self, environ, pause=0.0) -> Drip:
        clock = [0.0]
        stream = Drip(environ["wsgi.input"].read(), pause, clock)
        environ["wsgi.input"] = stream
        self.route = PublicLinksRoute(self.route._links, self.route._keys, clock=lambda: NOW, ticks=lambda: clock[0])
        return stream

    def test_no_byte_of_the_body_is_read_before_the_key_id_and_the_time_fit(self):
        for environ, reason in ((request(HTTP_X_SESHNA_KEY_ID=None), "bad_header"), (request(HTTP_X_SESHNA_SIGNATURE=None),
                                "bad_header"), (request(key_id="test-9"), "unknown_key"), (request(at=NOW - 61), "bad_time")):
            with self.subTest(reason=reason):
                stream = self.drip(environ)
                self.refused(environ, 401, reason)
                self.assertEqual(stream.read_bytes, 0)

    def test_a_body_that_trickles_in_is_given_up_after_five_seconds_in_all(self):
        environ = request()
        size = int(environ["CONTENT_LENGTH"])
        stream = self.drip(environ, pause=4.9 / size)
        self.assertEqual(self.send(environ)[0], 200)
        environ = request()
        stream = self.drip(environ, pause=1.0)
        self.refused(environ, 408, "slow", called=True)
        self.assertEqual((stream.read_bytes, self.store.names().count("claim_request")), (6, 1))  # the good call before

    def test_a_slow_caller_over_a_real_connection_is_let_go(self):
        class Quiet(WSGIRequestHandler):
            def log_message(self, *args) -> None:
                pass
        self.enterContext(mock.patch("gateway.public_links.route.READ_S", 0.3))
        self.enterContext(mock.patch.object(logging.getLogger("gateway.public_links"), "disabled", True))
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        server = make_server("127.0.0.1", 0, self.route, handler_class=Quiet)
        thread = threading.Thread(target=server.handle_request)
        thread.start()
        self.addCleanup(lambda: (thread.join(10), server.server_close()))
        environ = request()
        raw = environ["wsgi.input"].read()
        head = "".join(f"{name[5:].replace('_', '-')}: {value}\r\n" for name, value in environ.items() if name.startswith("HTTP_"))
        with socket.create_connection(("127.0.0.1", server.server_port), timeout=10) as caller:
            caller.sendall((f"POST {environ['PATH_INFO']} HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
                            f"Content-Length: {len(raw)}\r\n{head}\r\n").encode())
            began = time.monotonic()
            for byte in raw[:-1]:
                try:
                    caller.sendall(bytes([byte]))
                except OSError:
                    break
                if select.select([caller], [], [], 0.05)[0]:
                    break
            self.assertIn(b" 408 ", caller.recv(100))
        self.assertLess(time.monotonic() - began, 2)
        self.assertEqual(self.store.calls, [])

    def test_unsigned_calls_write_sixty_lines_a_minute_and_then_how_many_there_were(self):
        clock = [0.0]
        self.route = PublicLinksRoute(self.route._links, self.route._keys, clock=lambda: NOW, ticks=lambda: clock[0])
        lines = []
        for _ in range(100):
            self.assertEqual(self.send(request(secret="x" * 43))[0], 401)
            lines += self.lines
        self.assertEqual(len(lines), 61)
        self.assertIn("unsigned calls with status 401 are not written one by one for the rest of this minute", lines[-1])
        self.make(FakeStore(unsubscribe=KeyError("x")))  # a fault of a signed call is always written
        route = PublicLinksRoute(self.route._links, self.route._keys, clock=lambda: NOW, ticks=lambda: clock[0])
        self.route = route
        for _ in range(70):
            self.send(request(secret="x" * 43))
        self.send(request())
        self.assertEqual([line for line in self.lines if "status=503" in line], self.lines)
        self.assertEqual(len(self.lines), 1)
        clock[0] = 60.0
        self.send(request(secret="x" * 43))
        self.assertEqual(len(self.lines), 2)
        self.assertIn("unsigned calls with status 401 not written in the last minute: 10", self.lines[0])
        self.assertIn("reason=bad_signature", self.lines[1])

    def test_calls_that_got_another_status_do_not_use_up_the_lines_of_401_and_the_other_way_round(self):
        """The runbook finds a wrong or a removed key by the lines of 401."""
        junk, wrong = {"PATH_INFO": "/nope"}, {"key_id": "test-9"}
        for first, then, reason, named in ((junk, wrong, "unknown_key", "other statuses"), (wrong, junk, "path", "status 401")):
            with self.subTest(reason=reason):
                clock = [0.0]
                self.make()
                self.route = PublicLinksRoute(self.route._links, self.route._keys, clock=lambda: NOW, ticks=lambda: clock[0])
                lines = []
                for _ in range(100):
                    self.send(request(**first))
                    lines += self.lines
                self.assertEqual(len(lines), 61)
                self.assertIn(f"unsigned calls with {named} are not written one by one", lines[-1])
                self.send(request(**then))
                self.assertEqual([f"reason={reason} " in line for line in self.lines], [True])
                clock[0] = 60.0  # what was left out is counted for each of the two by itself
                self.send(request(**then))
                self.assertEqual(len(self.lines), 1)
                self.send(request(**first))
                self.assertIn(f"unsigned calls with {named} not written in the last minute: 40", self.lines[0])


class RunbookTests(RouteCase):
    """The steps of docs/runbooks/public-gateway-keys.md, walked with the key sets that stand in them."""

    def test_every_step_keeps_the_pages_working_and_a_leaked_key_never_gets_in_again(self):
        text = RUNBOOK.read_text("utf-8")
        secrets = {n: f"synthetic-runbook-secret-{n}-".ljust(43, "A") for n in "123"}
        sets = {}
        for heading, steps in re.findall(r"^## Steps: ([^\n]+)\n(.*?)(?=^## )", text, re.DOTALL | re.MULTILINE):
            for number, step in re.findall(r"^(\d+)\. ([^\n]+)", steps, re.MULTILINE):
                for found in re.findall(r"`(\{[^`]*\})`", step):
                    sets[heading, int(number)] = re.sub(r"<secret (\d)>", lambda m: secrets[m[1]], found)
        self.assertEqual(list(sets), [("first setup", 1), ("routine change", 1), ("routine change", 4), ("after a leak", 1)])

        def takes(step, number) -> int:
            """The status of a page that signs with this key, at an instance started with the set of this step."""
            self.make(keys=GatewayKeys(sets[step], environment="prod"))
            return self.send(request(key_id=f"prod-{number}", secret=secrets[number]))[0]
        first, both, new, leak = sets
        self.assertEqual(takes(first, "1"), 200)
        # Routine change: old and new instances run side by side until each has started again, and so do old and new pages.
        self.assertEqual([takes(first, "1"), takes(both, "1"), takes(both, "2"), takes(new, "2")], [200] * 4)
        self.assertEqual(takes(new, "1"), 401)
        # Leak: key 2 is the one in use. The set of the one step that is done starts, without it and with the next one.
        self.assertEqual([takes(leak, "2"), takes(leak, "3")], [401, 200])
        with self.assertRaises(ValueError):  # what taking the only key out leaves
            GatewayKeys("{}", environment="prod")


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
                "only the environment": {"test-": SECRET}, "a region": {"test-eu-1": SECRET}, "a word": {"test-abc": SECRET},
                "a number and more": {"test-1x": SECRET}, "a line break": {"test-1\n": SECRET}, "zero": {"test-0": SECRET},
                "a zero in front": {"test-01": SECRET}, "other digits": {"test-\u0661": SECRET}, "long id": {"test-567890123456": SECRET},
                "one character": {"test-1": "a" * 43}, "two characters": {"test-1": "ab" * 22}, "the published one": {"test-1": VECTORS["secret"]},
                "an id twice": f'{{"test-1": "{SECRET}", "test-1": "{OLD}"}}', "deep": "[" * 100000}.items():
            with self.subTest(name), self.assertRaises(ValueError) as caught:
                GatewayKeys(text if isinstance(text, str) else json.dumps(text), environment="test")
            self.assertNotIn("synthetic-secret", repr(caught.exception))
            self.assertIsNone(caught.exception.__context__)
        for environment in ("", "Test", "a-b", None):
            with self.subTest(environment=environment), self.assertRaises(ValueError):
                GatewayKeys(json.dumps({f"{environment}-1": SECRET}), environment=environment)
        for _ in range(200):  # what the runbook's command makes always fits
            GatewayKeys(json.dumps({"test-1": base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")}), environment="test")
        self.assertNotIn(SECRET, repr(GatewayKeys(json.dumps({"test-1": SECRET}), environment="test")))


if __name__ == "__main__":
    unittest.main()
