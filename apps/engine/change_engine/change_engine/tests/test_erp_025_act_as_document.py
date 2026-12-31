"""ERP-025 slices 7b part 2 and 7c: the method's success path and the lease store, offline (contracts/document-routes.md section 4).

The engine is the stand-in of test_erp_025_act_as_hook; the reader and the PDF are replaced, so these tests prove the
method's order and forms: no lease store gives `other` to everything, the body is parsed again, the slot is taken
before the reader (a statement's ids are mapped inside it) and given back exactly once, a render starts only while its
lease outlasts it, and the PDF form carries exactly its headers with the statement's entry count. Nothing outside the
engine reaches the method yet (`RouteClosedTests`). The Redis lease store's own rules are checked here with a
recording client and on real Redis in the real-engine class.
"""
from __future__ import annotations

import ast
import io
import json
import unittest
from unittest import mock

from change_engine.api import act_as, render_leases
from change_engine.api import act_as_hook as hook
from change_engine.print_formats import document_reader as reader
from change_engine.print_formats import render_worker
from change_engine.print_formats.document_reader import DocumentReadRefused
from change_engine.tests import test_erp_025_act_as_hook as base  # the module, so its tests are not collected twice

RECEIPT = "ACC-PAY-2026-00001"
CUSTOMER_ID, COMPANY_ID = "rec_01KDQ0V3C70R000000000000C5", "rec_01KDQ0V3C70R000000000000C0"  # well-formed ids
PDF = b"%PDF-1.7 synthetic receipt"


class Store:
    """A test lease store with `slots` free slots; it records every call."""

    def __init__(self, slots=1, fail_acquire=False, fail_release=False):
        self.slots, self.fail_acquire, self.fail_release, self.calls = slots, fail_acquire, fail_release, []

    def acquire(self, site):
        self.calls.append(("acquire", site))
        if self.fail_acquire:
            raise ConnectionError("store down")
        if self.slots < 1:
            return None
        self.slots -= 1
        return "lease-1"

    def release(self, lease):
        self.calls.append(("release", lease))
        self.slots += 1
        if self.fail_release:
            raise ConnectionError("store down")


class DocumentCase(base.EngineCase):
    def setUp(self):
        super().setUp()
        self.reads = []

        def read(kind, request):
            self.reads.append((kind, request, self.frappe.session.user))
            return "<html>receipt</html>"

        self.pages = mock.patch.object(reader, "render_document_pdf_pages", return_value=(PDF, 2))
        self.read = mock.patch.object(reader, "render_document_for_user", side_effect=read)
        for p in (self.pages, self.read):
            p.start()
            self.addCleanup(p.stop)

    def store(self, store):
        p = mock.patch.object(hook, "LEASE_STORE", store)
        p.start()
        self.addCleanup(p.stop)
        return store

    def answer(self, body=None):
        body = json.dumps({"kind": "payment_receipt", "name": RECEIPT}, sort_keys=True,
                          separators=(",", ":")).encode() if body is None else body
        kind = act_as.body_object(body)["kind"]
        self.sent = getattr(self, "sent", 0) + 1  # a fresh nonce for each request of a test
        self.request(header=[base.mint(body=body, kind=kind, nonce=f"{self.sent:032x}")], body=body)
        self.run_hook()
        self.calls.clear()
        return hook.render_document_pdf_as_member()

    def code(self, response):
        self.assertEqual(response.headers.get("Content-Type"), "application/json")
        return json.loads(response.get_data())["code"]


class SuccessTests(DocumentCase):
    def test_receipt_is_the_pdf_form_with_exactly_its_headers(self):
        store = self.store(Store())
        response = self.answer()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(), PDF)
        self.assertEqual(sorted(response.headers.items()), [
            ("Content-Length", str(len(PDF))), ("Content-Type", "application/pdf"),
            ("X-Document-Entries", "0"), ("X-Document-Pages", "2")])
        shadow = base.shadow_user_email(base.MEMBER)
        self.assertEqual(self.reads, [("payment_receipt", {"name": RECEIPT}, shadow)])  # read as the shadow user
        self.assertEqual(store.calls, [("acquire", base.SITE), ("release", "lease-1")])
        self.assertEqual(self.calls, ["rollback", ("set_user", "Guest")])
        self.assertEqual(self.frappe.session.user, "Guest")
        self.assertEqual(self.logs, [{"method": act_as.METHOD, "outcome": "pdf",
                                      "audit_id": "aud_01KDQ0V3C70R00000000000001"}])
        self.assertEqual(list(self.db.rows), ["0" * 31 + "1"])  # only the nonce was committed

    def test_the_whitelisted_wrapper_returns_the_pdf(self):
        from change_engine.api import endpoints

        self.store(Store())
        body = b'{"kind":"payment_receipt","name":"ACC-PAY-2026-00001"}'
        self.request(header=[base.mint(body=body)], body=body)
        self.run_hook()
        response = endpoints.render_document_pdf_as_member()
        self.assertEqual((response.status_code, response.get_data()), (200, PDF))

    def test_slots_are_given_back_so_requests_in_a_row_all_print(self):
        store = self.store(Store(slots=1))
        for nonce in ("0" * 32, "1" * 32, "2" * 32):
            body = b'{"kind":"payment_receipt","name":"ACC-PAY-2026-00001"}'
            self.request(header=[base.mint(body=body, nonce=nonce)], body=body)
            self.run_hook()
            self.assertEqual(hook.render_document_pdf_as_member().get_data(), PDF)
        self.assertEqual(store.slots, 1)

    def test_a_failing_rollback_or_guest_restore_after_a_pdf_gives_no_bytes(self):
        """ADR-0145 1.7: if restoring Guest raises, the request ends in an error with no document bytes."""
        self.store(Store())
        self.answer()  # the stand-in works once, so the next request gets a fresh nonce
        for broken in ("rollback", "set_user"):
            with self.subTest(broken=broken):
                body = b'{"kind":"payment_receipt","name":"ACC-PAY-2026-00001"}'
                self.sent += 1
                self.request(header=[base.mint(body=body, nonce=f"{self.sent:032x}")], body=body)
                self.run_hook()
                target = self.db if broken == "rollback" else self.frappe
                with mock.patch.object(target, broken, side_effect=RuntimeError("x")), \
                        self.assertRaises(RuntimeError):
                    hook.render_document_pdf_as_member()
                if broken == "rollback":
                    self.assertEqual(self.frappe.session.user, "Guest")

    def test_pdf_cap_is_eight_mebibytes(self):
        self.store(Store())
        self.assertEqual(hook.MAX_PDF_BYTES, 8 * 1024 * 1024)
        exact = b"%PDF-" + b"0" * (hook.MAX_PDF_BYTES - 5)
        for pdf, want in ((exact, None), (exact + b"0", "document_pdf_too_long")):
            with self.subTest(size=len(pdf)), mock.patch.object(reader, "render_document_pdf_pages",
                                                                return_value=(pdf, 1)):
                response = self.answer()
                if want is None:
                    self.assertEqual(response.headers["Content-Length"], str(hook.MAX_PDF_BYTES))
                else:
                    self.assertEqual(self.code(response), want)


class RefusalTests(DocumentCase):
    def test_without_a_lease_store_every_request_is_other_and_nothing_is_read(self):
        self.store(None)  # the fail-closed path kept for a missing store
        for body in (None, b'{"customer":"C","from_date":"2026-01-01","kind":"customer_statement","to_date":"2026-01-31"}',
                     b'{"company":"X","kind":"payment_receipt","name":"R"}'):
            with self.subTest(body=body):
                self.assertEqual(self.code(self.answer(body)), "other")
        self.assertEqual(self.reads, [])
        self.assertEqual({entry["outcome"] for entry in self.logs}, {"other"})

    def test_body_not_in_its_form_is_request_invalid_before_any_slot(self):
        store = self.store(Store())
        bodies = [b'{"company":"X","kind":"payment_receipt","name":"R"}', b'{"kind":"payment_receipt"}',
                  b'{"kind":"payment_receipt","name":7}', b'{"kind":"payment_receipt","name":null}',
                  b'{"kind":"payment_receipt","name":["R"]}', b'{"kind":"payment_receipt","name":" R"}',
                  b'{"kind":"payment_receipt","name":""}', b'{"customer":"C","kind":"customer_statement"}',
                  b'{"account":"A","customer":"C","from_date":"2026-01-01","kind":"customer_statement",'
                  b'"to_date":"2026-01-31"}']
        for body in bodies:
            with self.subTest(body=body):
                self.assertEqual(self.code(self.answer(body)), "document_request_invalid")
        for body in (b'{"kind":"payment_receipt","kind":"payment_receipt","name":"R"}', b'[1]', b'\xff',
                     b'{"kind":"tax_invoice","name":"R"}', b'{"kind":["payment_receipt"],"name":"R"}'):
            with self.subTest(direct=body), self.assertRaises(DocumentReadRefused) as caught:
                hook._read_document(body, base.SITE)  # bodies the hook refuses first, refused here too
            self.assertEqual(caught.exception.code, "document_request_invalid")
        self.assertEqual((self.reads, store.calls), ([], []))
        reader.render_document_pdf_pages.assert_not_called()

    def test_shared_id_texts_pass_the_method_as_they_pass_the_reader(self):
        self.store(Store())
        for text in base.IDS["accepted"]:
            with self.subTest(accepted=text):
                self.reads.clear()
                body = json.dumps({"kind": "payment_receipt", "name": text}).encode()
                self.assertEqual(hook._read_document(body, base.SITE), (PDF, 0, 2))
                self.assertEqual(self.reads[0][1], {"name": text})
        for text in base.IDS["refused"]:
            with self.subTest(refused=ascii(text)), self.assertRaises(DocumentReadRefused) as caught:
                hook._read_document(json.dumps({"kind": "payment_receipt", "name": text}).encode(), base.SITE)
            self.assertEqual(caught.exception.code, "document_request_invalid")

    def statement(self, **over):
        body = {"customer": CUSTOMER_ID, "from_date": "2026-11-01", "kind": "customer_statement",
                "to_date": "2026-11-30", **over}
        return json.dumps({k: v for k, v in body.items() if v is not None}, sort_keys=True,
                          separators=(",", ":")).encode()

    def test_a_statement_is_read_inside_the_slot_as_the_user_and_carries_its_entries(self):
        """Cards 25 and 32: the method prints a statement; its ids are mapped inside the slot, the reader is the
        route's statement, and `X-Document-Entries` is the reader's count."""
        store = self.store(Store())
        asked = []

        def read(request):
            asked.append((request, self.frappe.session.user, list(store.calls)))
            return "<html>statement</html>", 7

        names = {("customer", CUSTOMER_ID): "Customer A", ("company", COMPANY_ID): "Company A"}
        with mock.patch.object(hook, "_record_name", side_effect=lambda entity, rid: names[(entity, rid)]), \
                mock.patch.object(reader, "read_member_statement", side_effect=read):
            for over, ask in (({}, {}), ({"company": COMPANY_ID}, {"company": "Company A"})):
                with self.subTest(over=over):
                    asked.clear()
                    store.calls.clear()
                    response = self.answer(self.statement(**over))
                    self.assertEqual(response.get_data(), PDF)
                    self.assertEqual((response.headers["X-Document-Entries"], response.headers["X-Document-Pages"]),
                                     ("7", "2"))
                    self.assertEqual(asked, [({"customer": "Customer A", "from_date": "2026-11-01",
                                               "to_date": "2026-11-30", **ask}, base.shadow_user_email(base.MEMBER),
                                              [("acquire", base.SITE)])])
                    self.assertEqual(store.calls, [("acquire", base.SITE), ("release", "lease-1")])
        reader.render_document_pdf_pages.assert_called_with("<html>statement</html>")

    def test_statement_refusals_pass_their_codes_and_release_the_slot(self):
        store = self.store(Store())
        for code in ("statement_entries_on_other_account", "document_pdf_too_long", "document_not_available",
                     "statement_account_not_receivable"):
            with self.subTest(code=code), mock.patch.object(hook, "_record_name", return_value="Customer A"), \
                    mock.patch.object(reader, "read_member_statement", side_effect=DocumentReadRefused(code, "x")):
                store.calls.clear()
                self.assertEqual(self.code(self.answer(self.statement())), code)
                self.assertEqual(store.calls, [("acquire", base.SITE), ("release", "lease-1")])

    def test_a_bad_period_answers_the_same_for_a_live_and_a_missing_id_before_any_lookup(self):
        self.store(Store())
        with mock.patch.object(hook, "_record_name", side_effect=AssertionError("looked up")), \
                mock.patch.object(reader, "read_member_statement", side_effect=AssertionError("read")):
            for customer in (CUSTOMER_ID, "rec_01KDQ0V3C70R0000000000ZZZZ"):
                for dates in ({"from_date": "2026-12-01", "to_date": "2026-11-30"}, {"from_date": "2026-02-30"}):
                    with self.subTest(customer=customer, dates=dates):
                        self.assertEqual(self.code(self.answer(self.statement(customer=customer, **dates))),
                                         "document_request_invalid")

    def test_a_render_starts_only_while_its_lease_outlasts_it(self):
        """Card 32 (never more renders at once than processors): a lease frees itself after `LEASE_SECONDS`, so a read
        that leaves less than the render's wall limit and the kill refuses before the render, and the slot is given
        back."""
        room = render_leases.LEASE_SECONDS - render_worker.WALL_SECONDS - hook.KILL_SECONDS
        self.assertEqual(room, 15)
        for spent, code in ((room, None), (room + 0.01, "document_render_limit")):
            with self.subTest(spent=spent):
                store = self.store(Store())
                reader.render_document_pdf_pages.reset_mock()
                with mock.patch.object(hook, "_clock", side_effect=[100.0, 100.0 + spent]):
                    response = self.answer()
                if code is None:
                    self.assertEqual(response.get_data(), PDF)
                else:
                    self.assertEqual(self.code(response), code)
                    reader.render_document_pdf_pages.assert_not_called()
                self.assertEqual(store.calls, [("acquire", base.SITE), ("release", "lease-1")])

    def test_no_free_slot_is_render_limit_and_nothing_is_read(self):
        store = self.store(Store(slots=0))
        self.assertEqual(self.code(self.answer()), "document_render_limit")
        self.assertEqual((self.reads, store.calls), ([], [("acquire", base.SITE)]))

    def test_store_faults_are_other_and_a_slot_is_released_once(self):
        store = self.store(Store(fail_acquire=True))
        self.assertEqual(self.code(self.answer()), "other")
        self.assertEqual((self.reads, store.calls), ([], [("acquire", base.SITE)]))
        store = self.store(Store(fail_release=True))
        self.assertEqual(self.code(self.answer()), "other")  # even after a finished PDF
        self.assertEqual(store.calls, [("acquire", base.SITE), ("release", "lease-1")])

    def test_a_release_fault_after_a_refusal_answers_other_and_logs_the_first_code(self):
        """The #1177 review's L4: the log keeps the reader's code; the answer stays `other` (no bytes either way)."""
        store = self.store(Store(fail_release=True))
        self.logs.clear()
        with mock.patch.object(reader, "render_document_for_user",
                               side_effect=DocumentReadRefused("document_not_available", "x")):
            self.assertEqual(self.code(self.answer()), "other")
        self.assertEqual([entry["outcome"] for entry in self.logs], ["document_not_available"])
        self.assertEqual(store.calls, [("acquire", base.SITE), ("release", "lease-1")])

    def test_a_lock_that_did_not_load_is_other_and_the_log_names_the_step(self):
        """#1183 L5: the answer stays `other`; the one log line's outcome names the step, a word of a closed list."""
        for exc, logged in ((DocumentReadRefused("document_pdf_unavailable", "x", "landlock"),
                             "document_pdf_unavailable:landlock"),
                            (DocumentReadRefused("document_pdf_unavailable", "x", "no_library"),
                             "document_pdf_unavailable:no_library"),
                            (DocumentReadRefused("document_pdf_unavailable", "x"), "document_pdf_unavailable")):
            if logged == "document_pdf_unavailable":
                exc.lock = "/etc/passwd"  # set past the reader's own check: the hook checks again
            for fail_release in (False, True):
                with self.subTest(logged=logged, fail_release=fail_release):
                    self.store(Store(fail_release=fail_release))
                    self.logs.clear()
                    with mock.patch.object(reader, "render_document_pdf_pages", side_effect=exc):
                        self.assertEqual(self.code(self.answer()), "other")
                    self.assertEqual(self.logs, [{"method": act_as.METHOD, "outcome": logged,
                                                  "audit_id": "aud_01KDQ0V3C70R00000000000001"}])

    def test_reader_refusals_pass_listed_codes_and_log_the_original(self):
        cases = [(DocumentReadRefused("document_not_available", "x"), "document_not_available", "document_not_available"),
                 (DocumentReadRefused("document_amount_inexact", "x"), "other", "document_amount_inexact"),
                 (RuntimeError("engine text with RECEIPT-1"), "other", "other"),
                 (DocumentReadRefused("made_up_code", "x"), "other", "other")]
        for exc, answered, logged in cases:
            with self.subTest(exc=exc):
                store = self.store(Store())
                self.logs.clear()
                with mock.patch.object(reader, "render_document_for_user", side_effect=exc):
                    response = self.answer()
                self.assertEqual(self.code(response), answered)
                self.assertNotIn("X-Document-Pages", response.headers)
                self.assertEqual(store.calls, [("acquire", base.SITE), ("release", "lease-1")])
                self.assertEqual([entry["outcome"] for entry in self.logs], [logged])
                self.assertNotIn("RECEIPT-1", json.dumps(self.logs))
                self.assertEqual(self.frappe.session.user, "Guest")

    def test_pdf_fault_is_released_and_answered(self):
        store = self.store(Store())
        with mock.patch.object(reader, "render_document_pdf_pages",
                               side_effect=DocumentReadRefused("document_pdf_failed", "x")):
            self.assertEqual(self.code(self.answer()), "other")
        self.assertEqual(store.calls, [("acquire", base.SITE), ("release", "lease-1")])


class _Fatal(BaseException):
    pass


class PageCountTests(unittest.TestCase):
    def pdf(self, finisher_document):
        class HTML:
            def __init__(self, **kwargs):
                pass

            def write_pdf(self, finisher=None):
                info = {"Title": "x", "Producer": "WeasyPrint 70.0"}
                if finisher_document is not None:
                    finisher(finisher_document, type("P", (), {"info": info})())
                return b"%PDF-1.7 synthetic"

        weasy = type("W", (), {"HTML": HTML})
        urls = type("U", (), {"URLFetcher": lambda **kw: object(), "FatalURLFetchingError": _Fatal})
        with mock.patch.dict("sys.modules", {"weasyprint": weasy, "weasyprint.urls": urls}), \
                mock.patch.object(render_worker, "render_pdf", render_worker.render_here):  # in process, mocked
            return reader.render_document_pdf_pages("<html></html>")

    def test_pages_come_from_the_laid_out_document(self):
        self.assertEqual(self.pdf(type("D", (), {"pages": [1, 2, 3]})()), (b"%PDF-1.7 synthetic", 3))

    def test_no_page_count_is_pdf_failed(self):
        for document in (None, type("D", (), {"pages": []})(), object()):
            with self.subTest(document=document), self.assertRaises(DocumentReadRefused) as caught:
                self.pdf(document)
            self.assertEqual(caught.exception.code, "document_pdf_failed")


class LeaseStoreTests(unittest.TestCase):
    def test_only_the_real_store_is_set_outside_tests(self):
        """ADR-0145 3.3: one setter outside tests/, the Redis store. A drift check, not a boundary: an AST scan cannot
        see `vars(module)`, `__dict__`, `setattr` with a built-up name or code outside this package (#1177 review L2);
        the fresh-process check in test_erp_025_render_worker and review cover the rest."""
        setters = []
        for path in sorted(base.PKG.rglob("*.py")):
            if "tests" in path.relative_to(base.PKG).parts:
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                targets = getattr(node, "targets", None) or [getattr(node, "target", None)]
                for target in targets:
                    name = getattr(target, "attr", None) or getattr(target, "id", None)
                    if name == "LEASE_STORE":
                        setters.append((path.name, ast.unparse(node.value)))
                if isinstance(node, ast.Call) and any(isinstance(a, ast.Constant) and a.value == "LEASE_STORE"
                                                      for a in node.args):
                    setters.append((path.name, ast.unparse(node)))
        self.assertEqual(setters, [("act_as_hook.py", "render_leases.RedisLeases()")])
        self.assertFalse((base.HERE / "erp_025_lease_test_wsgi.py").exists())  # the #1177 review's L1: removed


class RedisCalls:
    """A recording stand-in for the cache client: `eval` answers `taken`, the pipeline records its calls."""

    def __init__(self, taken=1):
        self.taken, self.calls = taken, []

    def eval(self, script, numkeys, *args):
        self.calls.append(("eval", numkeys) + args)
        if isinstance(self.taken, Exception):
            raise self.taken
        return self.taken

    def pipeline(self):
        outer = self

        class Pipe:
            def zrem(self, key, member):
                outer.calls.append(("zrem", key, member))

            def execute(self):
                outer.calls.append(("execute",))

        return Pipe()


class RedisLeasesTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(render_leases, "host_slots", return_value=4)
        p.start()
        self.addCleanup(p.stop)

    def test_keys_are_per_site_and_per_host_without_the_site_prefix(self):
        redis = RedisCalls()
        lease = render_leases.RedisLeases(redis, host="engine-a").acquire("t-one.example")
        site_key, host_key, member = lease
        self.assertEqual((site_key, host_key), ("seshna_render_lease:site:t-one.example",
                                                "seshna_render_lease:host:engine-a"))
        self.assertRegex(member, r"^[0-9a-f]{32}$")
        self.assertEqual(redis.calls, [("eval", 2, site_key, host_key, member, 2, 4, 40)])

    def test_the_script_checks_both_caps_on_the_servers_clock_and_sets_an_expiry(self):
        script = render_leases.ACQUIRE
        for part in ("redis.call('TIME')", "ZREMRANGEBYSCORE", "ZCARD', KEYS[1]) >= tonumber(ARGV[2])",
                     "ZCARD', KEYS[2]) >= tonumber(ARGV[3])", "now + tonumber(ARGV[4])", "EXPIRE"):
            self.assertIn(part, script)
        self.assertEqual((render_leases.TENANT_SLOTS, render_leases.HOST_SLOTS, render_leases.LEASE_SECONDS),
                         (2, 4, 40))

    def test_a_full_cap_is_none_and_a_strange_answer_or_a_fault_raises(self):
        self.assertIsNone(render_leases.RedisLeases(RedisCalls(taken=0), host="h").acquire("s"))
        for taken in (2, None, b"1", ConnectionError("down")):
            with self.subTest(taken=taken), self.assertRaises(Exception):
                render_leases.RedisLeases(RedisCalls(taken=taken), host="h").acquire("s")
        for site in ("", None):
            with self.subTest(site=site), self.assertRaises(ValueError):
                render_leases.RedisLeases(RedisCalls(), host="h").acquire(site)

    def test_release_removes_the_member_from_both_sets(self):
        redis = RedisCalls()
        store = render_leases.RedisLeases(redis, host="h")
        lease = store.acquire("s")
        redis.calls.clear()
        store.release(lease)
        self.assertEqual(redis.calls, [("zrem", lease[0], lease[2]), ("zrem", lease[1], lease[2]), ("execute",)])

    def test_the_host_is_this_machines_name_when_none_is_given(self):
        import socket

        self.assertTrue(render_leases.RedisLeases(RedisCalls()).keys("s")[1].endswith(":" + socket.gethostname()))


class HostSlotsTests(unittest.TestCase):
    """Card 32: never more renders at once on a host than the processors it may use, and never more than 4."""

    def slots(self, cpus, files):
        files = {render_leases._PROC_CGROUP: "0::/\n", **files}  # a container's own cgroup namespace unless set

        def read(path, *_, **__):
            if path not in files:
                raise FileNotFoundError(path)
            if isinstance(files[path], Exception):
                raise files[path]
            return io.StringIO(files[path])

        with mock.patch.object(render_leases.os, "sched_getaffinity", return_value=set(range(cpus)), create=True), \
                mock.patch("builtins.open", side_effect=read):
            return render_leases.host_slots()

    def test_the_smallest_of_four_the_affinity_and_the_quota(self):
        v2, q, p = render_leases._CPU_MAX, render_leases._CFS_QUOTA, render_leases._CFS_PERIOD
        for cpus, files, want in ((16, {}, 4), (2, {}, 2), (1, {}, 1), (16, {v2: "max 100000\n"}, 4),
                                  (16, {v2: "200000 100000\n"}, 2), (16, {v2: "150000 100000\n"}, 1),
                                  (16, {v2: "50000 100000\n"}, 1), (3, {v2: "800000 100000\n"}, 3),
                                  (16, {q: "200000\n", p: "100000\n"}, 2), (16, {q: "-1\n", p: "100000\n"}, 4)):
            with self.subTest(cpus=cpus, files=files):
                self.assertEqual(self.slots(cpus, files), want)

    def test_any_doubt_is_one_slot(self):
        v2 = render_leases._CPU_MAX
        for files in ({v2: "lots 100000\n"}, {v2: "200000\n"}, {v2: "0 100000\n"}, {v2: "200000 0\n"},
                      {v2: PermissionError("no")}, {render_leases._CFS_QUOTA: "x", render_leases._CFS_PERIOD: "1"}):
            with self.subTest(files=files):
                self.assertEqual(self.slots(16, files), 1)
        with mock.patch.object(render_leases.os, "sched_getaffinity", side_effect=OSError("x"), create=True):
            self.assertEqual(render_leases.host_slots(), 1)

    def test_no_quota_file_below_the_cgroup_root_is_one_slot(self):
        """#1221 review, Low 4: a container in the host's cgroup namespace (`--cgroupns=host --cpus=2` gave 4) or a
        service under a systemd CPU quota shows no quota file at the root it sees: one slot, never the affinity."""
        cg, v2, q, p = render_leases._PROC_CGROUP, render_leases._CPU_MAX, render_leases._CFS_QUOTA, \
            render_leases._CFS_PERIOD
        for files, want in (({cg: "0::/system.slice/docker-abc.scope\n"}, 1),
                            ({cg: "0::/user.slice/user-1000.slice\n"}, 1),
                            ({cg: "12:cpu,cpuacct:/docker/abc\n11:memory:/\n"}, 1),
                            ({cg: ""}, 1), ({cg: "garbage\n"}, 1), ({cg: PermissionError("no")}, 1),
                            ({cg: "0::/system.slice/x.scope\n", v2: "200000 100000\n"}, 2),  # a readable quota counts
                            ({cg: "12:cpu,cpuacct:/docker/abc\n", q: "300000\n", p: "100000\n"}, 3),
                            ({cg: "12:cpu,cpuacct:/\n11:memory:/\n"}, 4), ({cg: "0::/\n"}, 4)):
            with self.subTest(files=files):
                self.assertEqual(self.slots(16, files), want)
        files = {v2: "max 100000\n"}  # no limit set, below the root: the file is read, the path does not matter
        self.assertEqual(self.slots(16, {cg: "0::/system.slice/x.scope\n", **files}), 4)

    def test_acquire_passes_the_host_slots_to_the_script(self):
        redis = RedisCalls()
        with mock.patch.object(render_leases, "host_slots", return_value=2):
            render_leases.RedisLeases(redis, host="h").acquire("s")
        self.assertEqual(redis.calls[0][-3:], (2, 2, 40))


class RouteClosedTests(unittest.TestCase):
    """Brief point 5: the gateway route stays closed. Nothing outside the engine names the method, its path or the
    site key entry, and the engine method answers only after the hook accepted a proof."""

    NAMES = (act_as.METHOD, "/v1/documents/pdf", act_as.CONF_KEY)

    def test_nothing_outside_the_engine_names_the_method_the_route_or_the_key_entry(self):
        root = base.PKG.parents[3]
        tops = ("services", "infra", "web", "connectors")  # #1221 review, Low 6: the web apps and connectors too
        if any((root / top).is_dir() for top in tops):  # a whole checkout: none of them may be missing
            self.assertEqual([top for top in tops if not (root / top).is_dir()], [])
        skip = {"tests", "node_modules", ".next", "dist", "build", "coverage"}  # tests and installed or built files
        found = []
        for top in tops:
            for path in sorted((root / top).rglob("*")):
                if not path.is_file() or skip & set(path.relative_to(root).parts) or path.suffix in (".pyc", ".png"):
                    continue
                try:
                    text = path.read_text(encoding="utf-8")
                except (UnicodeDecodeError, OSError):
                    continue
                found += [(str(path.relative_to(root)), name) for name in self.NAMES if name in text]
        self.assertEqual(found, [])

    def test_the_only_caller_of_the_routes_statement_is_the_method(self):
        callers = []
        for path in sorted(base.PKG.rglob("*.py")):
            if "tests" in path.relative_to(base.PKG).parts:
                continue
            text = path.read_text(encoding="utf-8")
            if "read_member_statement(" in text and path.name != "document_reader.py":
                callers.append(path.name)
        self.assertEqual(callers, ["act_as_hook.py"])


if __name__ == "__main__":
    unittest.main()
