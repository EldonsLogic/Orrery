"""WEB-061: the adapter of the public links, over a scripted store and payments service (no database needed).
What the store itself guarantees is in test_web_061_postgres.py."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import threading
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gateway.public_links import Checkout, PublicLinks, PublicLinksUnavailable, RequestRefused  # noqa: E402

REF, NONCE, RID = "ref_synthetic_0001", "nonceAAAAAA1", "r" * 22
KEY = uuid.UUID(int=7)
SOON = datetime.now(timezone.utc) + timedelta(hours=1)
LINK = {"ref": REF, "nonce": NONCE}
ACCEPT = {**LINK, "at": "2030-01-01T00:00:00.000Z", "doc_version": "rev-1", "locale": "ar", "link_kid": None}
GOOD = {"pay-start": LINK, "unsubscribe": LINK, "accept-document": {"ref": REF}, "accept": ACCEPT,
        "storefront": {"slug": "synthetic-shop"}}


def paying(**changes) -> Checkout:
    return Checkout(**{"tenant_id": "t_a", "invoice_id": "INV-1", "state": "open", "checkout_id": "c1",
                       "redirect_url": "https://pay.example.test/c1", "expires_at": SOON, **changes})


class FakeStore:
    timeout_s = 0.8

    def __init__(self, **answers) -> None:
        self.calls: list[tuple] = []
        self.answers = {"claim_request": True, "note_refusal": None, "unsubscribe": "ok", "accept": "ok",
                        "accept_document": {"status": "ok", "title": "Terms", "version": "rev-1"}, "storefront": "ok",
                        "pay_begin": {"status": "begun", "tenant_id": "t_a", "invoice_id": "INV-1",
                                      "idempotency_key": KEY}, "pay_finish": "ok", "pay_failed": False, "pay_told": None,
                        **answers}

    def __getattr__(self, name):
        def call(*args, **kw):
            self.calls.append((name, *args, *kw.values()))
            answer = self.answers[name]
            if isinstance(answer, Exception):
                raise answer
            return answer
        return call

    def names(self) -> list[str]:
        return [c[0] for c in self.calls]


class FakePayments:
    def __init__(self, answer=None) -> None:
        self.answer, self.asked = answer or paying(), []

    def checkout(self, **kw):
        self.asked.append(kw)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class AdapterCase(unittest.TestCase):
    def setUp(self) -> None:
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    @staticmethod
    def broken_alert(event, ref):
        raise OSError("pager down")

    def make(self, store=None, payments=None, **kw):
        self.store, self.payments, self.alerts = store or FakeStore(), payments or FakePayments(), []
        kw.setdefault("alert", lambda event, ref: self.alerts.append((event, ref)))
        self.links = PublicLinks(self.store, self.payments, **kw)
        return self.links

    def call(self, operation, fields=None, **kw):
        return self.links.call(operation, GOOD[operation] if fields is None else fields,
                               **{"request_id": RID, "key_id": "g1", **kw})

    def test_each_operation_answers_exactly_the_fields_of_the_wire_rules(self):
        self.make()
        self.assertEqual({op: self.call(op) for op in GOOD}, {
            "pay-start": {"status": "ok", "redirect_url": "https://pay.example.test/c1"},
            "unsubscribe": {"status": "ok"},
            "accept-document": {"status": "ok", "title": "Terms", "version": "rev-1"}, "accept": {"status": "ok"},
            "storefront": {"status": "ok", "slug": "synthetic-shop"}})

    def test_a_company_field_or_any_other_wrong_shape_is_refused_before_the_link_is_looked_at(self):
        bad = [("nope", LINK), (None, LINK), ("unsubscribe", []), ("unsubscribe", {"ref": REF})]
        bad += [(op, {**good, "tenant_id": "t_b"}) for op, good in GOOD.items()]
        bad += [("accept", {**ACCEPT, name: value}) for name, value in (
            ("ref", "short"), ("ref", REF + "\n"), ("nonce", 5), ("at", "2030-02-30T00:00:00.000Z"),
            ("at", "2030-01-01"),
            ("doc_version", ""), ("doc_version", "a\nb"), ("doc_version", "\U0001f600" * 65), ("doc_version", "\ud800"),
            ("locale", "fr"), ("locale", ["ar"]), ("link_kid", ""), ("link_kid", "k" * 17))]
        bad += [("storefront", {"slug": "Not A Slug"})]
        for operation, fields in bad:
            with self.subTest(operation=operation, fields=ascii(fields)):
                self.make()
                with self.assertRaises(RequestRefused):
                    self.call(operation, fields)
                self.assertEqual(self.store.names(), ["claim_request", "note_refusal"])

    def test_a_request_id_seen_before_stops_everything(self):
        self.make(FakeStore(claim_request=False))
        for operation in GOOD:
            with self.assertRaises(RequestRefused):
                self.call(operation)
        self.assertEqual(set(self.store.names()), {"claim_request"})
        for kw in ({"request_id": "short"}, {"key_id": ""}, {"key_id": None}):
            self.make()
            with self.assertRaises(RequestRefused):
                self.call("accept", **kw)
            self.assertEqual(self.store.calls, [])

    def test_a_store_that_fails_or_answers_nonsense_is_a_fault_and_never_unknown(self):
        used = {"unsubscribe": "unsubscribe", "accept": "accept", "storefront": "storefront",
                "accept-document": "accept_document", "pay-start": "pay_begin"}
        for operation, function in used.items():
            rows = operation in ("accept-document", "pay-start")
            for answer in (PublicLinksUnavailable("down"), {"status": "maybe"} if rows else "maybe"):
                with self.subTest(operation=operation, answer=answer):
                    self.make(FakeStore(**{function: answer}))
                    with self.assertRaises(PublicLinksUnavailable):
                        self.call(operation)
        self.make(FakeStore(claim_request=None))
        with self.assertRaises(PublicLinksUnavailable):
            self.call("accept")
        for title in ("", "x" * 301, "a\x85b", "a\u202eb", "a\u2066b", "a\ufffdb", None):  # the page shows none
            with self.subTest(title=ascii(title)):
                self.make(FakeStore(accept_document={"status": "ok", "title": title, "version": "rev-1"}))
                with self.assertRaises(PublicLinksUnavailable):
                    self.call("accept-document")

    def test_an_unknown_unsubscribe_reaches_a_person(self):
        self.make(FakeStore(unsubscribe="unknown"))
        self.assertEqual(self.call("unsubscribe"), {"status": "unknown"})
        self.assertEqual(self.alerts, [("public_links_unsubscribe_unknown", REF)])

    def test_a_link_that_cannot_be_ours_reaches_a_person_and_the_page_gets_unknown(self):
        opt_out = ("public_links_unsubscribe_unknown", REF)
        for status, event in (("not_issued", "public_links_number_not_issued"), ("no_link", "public_links_ref_not_issued"),
                              ("other_kind", "public_links_other_kind")):
            for operation, answers, more in (("pay-start", {"pay_begin": {"status": status}}, []),
                                             ("pay-start", {"pay_finish": status}, []),
                                             ("unsubscribe", {"unsubscribe": status}, [opt_out]),
                                             ("accept", {"accept": status}, []),
                                             ("accept-document", {"accept_document": {"status": status}}, [])):
                if (operation, status) == ("accept-document", "not_issued"):
                    continue  # it sends no number
                with self.subTest(answers=answers):
                    self.make(FakeStore(**answers))
                    self.assertEqual(self.call(operation), {"status": "unknown"})
                    self.assertEqual(self.alerts, [(event, REF), *more])
        for operation, answers in (("accept-document", {"accept_document": {"status": "not_issued"}}),
                                   *(("storefront", {"storefront": status}) for status in (
                                       "not_issued", "no_link", "other_kind", "removed"))):  # it sends no ref
            with self.subTest(answers=answers):
                self.make(FakeStore(**answers))
                with self.assertRaises(PublicLinksUnavailable):
                    self.call(operation)

    def test_a_link_that_was_removed_gets_the_same_answer_and_a_log_line_and_no_alert(self):
        logging.disable(logging.NOTSET)
        for operation, answers in (("pay-start", {"pay_begin": {"status": "removed"}}), ("pay-start", {"pay_finish": "removed"}),
                                   ("unsubscribe", {"unsubscribe": "removed"}), ("accept", {"accept": "removed"}),
                                   ("accept-document", {"accept_document": {"status": "removed"}})):
            with self.subTest(answers=answers):
                self.make(FakeStore(**answers))
                with self.assertLogs("gateway.public_links.adapter", "INFO") as log:
                    self.assertEqual(self.call(operation), {"status": "unknown"})
                self.assertEqual([(r.levelname, r.getMessage()) for r in log.records],
                                 [("INFO", f"public link was removed: operation={operation} ref={REF}")])
                self.assertEqual(self.alerts, [])

    def test_an_alert_that_cannot_be_raised_is_a_fault_and_stops_no_other_alert(self):
        tried = []

        def broken(event, ref):
            tried.append(event)
            raise OSError("pager down")
        self.make(FakeStore(unsubscribe="not_issued"), alert=broken)
        with self.assertRaises(PublicLinksUnavailable) as caught:
            self.call("unsubscribe")
        self.assertNotIn("pager", str(caught.exception))
        self.assertEqual(tried, ["public_links_number_not_issued", "public_links_unsubscribe_unknown"])

    def test_an_answer_for_another_company_or_invoice_or_checkout_is_refused_and_raised(self):
        cases = [(FakeStore(), paying(tenant_id="t_b")), (FakeStore(), paying(invoice_id="INV-2")),
                 (FakeStore(), paying(tenant_id="t_b", state="paid")), (FakeStore(), {"tenant_id": "t_a"}),
                 (FakeStore(pay_finish="mismatch"), paying())]
        for store, answer in cases:
            with self.subTest(answer=answer):
                self.make(store, FakePayments(answer))
                with self.assertRaises(PublicLinksUnavailable):
                    self.call("pay-start")
                self.assertEqual(self.alerts, [("public_links_payments_mismatch", REF)])
                self.assertEqual(self.store.calls[-1], ("note_refusal", RID, "pay-start", "payments_other_answer", REF))
        self.make(FakeStore(note_refusal=PublicLinksUnavailable("down")), FakePayments(paying(tenant_id="t_b")))
        with self.assertRaises(PublicLinksUnavailable):
            self.call("pay-start")
        self.assertEqual(self.alerts, [("public_links_payments_mismatch", REF)])  # also when it cannot be written down

    def test_a_payments_fault_or_bad_answer_is_a_fault_and_is_written_down(self):
        for answer in (TimeoutError("host pay.internal"), paying(state="done"),
                       paying(redirect_url="http://pay.example.test"),
                       paying(redirect_url="https://pay.example.test/a b"), paying(checkout_id=None),
                       paying(expires_at=None), paying(expires_at=datetime(2030, 1, 1)),
                       paying(expires_at=datetime.now(timezone.utc) + timedelta(days=1, minutes=6)),
                       paying(expires_at=datetime.max.replace(tzinfo=timezone.utc))):
            with self.subTest(answer=answer):
                self.make(payments=FakePayments(answer))
                with self.assertRaises(PublicLinksUnavailable) as caught:
                    self.call("pay-start")
                self.assertNotIn("pay.internal", str(caught.exception))
                self.assertEqual(self.store.names(), ["claim_request", "pay_begin", "pay_failed"])

    def test_only_so_many_calls_wait_for_the_payments_service_at_once(self):
        inside, go = threading.Event(), threading.Event()

        class Slow(FakePayments):
            def checkout(self, **kw):
                if not go.is_set():
                    inside.set()
                    go.wait(10)
                return super().checkout(**kw)
        self.make(FakeStore(pay_failed=True), Slow(), most_waiting=1)
        with ThreadPoolExecutor(1) as pool:
            first = pool.submit(self.call, "pay-start")
            try:
                self.assertTrue(inside.wait(10))
                with self.assertRaises(PublicLinksUnavailable):
                    self.call("pay-start")
                self.assertIn(("note_refusal", RID, "pay-start", "payments_unavailable", REF), self.store.calls)
                self.assertNotIn("pay_failed", self.store.names())  # not asked, so it does not count as a failure
                self.assertEqual(self.alerts, [])
                self.assertEqual(self.call("unsubscribe"), {"status": "ok"})
            finally:
                go.set()
            self.assertEqual(first.result(10)["status"], "ok")
        self.payments.answer = TimeoutError()
        for _ in range(2):  # a fault gives its place back
            with self.assertRaises(PublicLinksUnavailable):
                self.call("pay-start")
        self.payments.answer = paying()
        self.assertEqual(self.call("pay-start")["status"], "ok")

    def test_a_checkout_of_24_hours_is_taken_also_when_the_clocks_are_a_little_apart(self):
        for minutes in (0, 4):
            self.make(payments=FakePayments(paying(expires_at=datetime.now(timezone.utc) + timedelta(days=1, minutes=minutes))))
            self.assertEqual(self.call("pay-start")["status"], "ok")

    def test_the_payments_service_gets_the_time_that_is_left_and_a_late_answer_is_not_used(self):
        clock = [0.0]
        self.make(clock=lambda: clock[0])
        self.call("pay-start")
        self.assertEqual(self.payments.asked, [{"tenant_id": "t_a", "invoice_id": "INV-1", "idempotency_key": str(KEY),
                                                "timeout_s": 4.5 - 0.8}])
        slow = FakePayments()
        slow.checkout = lambda **kw: clock.__setitem__(0, clock[0] + 4) or paying()
        self.make(payments=slow, clock=lambda: clock[0])
        with self.assertRaises(PublicLinksUnavailable):
            self.call("pay-start")
        self.assertNotIn("pay_finish", self.store.names())

    def test_a_late_answer_for_another_company_or_invoice_still_raises_the_mismatch(self):
        for answer in (paying(tenant_id="t_b"), paying(invoice_id="INV-2"), {"tenant_id": "t_a"}):
            with self.subTest(answer=answer):
                clock, slow = [0.0], FakePayments()
                slow.checkout = lambda **kw: clock.__setitem__(0, 4.0) or answer
                self.make(payments=slow, clock=lambda: clock[0])
                with self.assertRaises(PublicLinksUnavailable):
                    self.call("pay-start")
                self.assertEqual(self.alerts, [("public_links_payments_mismatch", REF)])
                self.assertEqual(self.store.calls[-1], ("note_refusal", RID, "pay-start", "payments_other_answer", REF))

    def test_a_failed_checkout_reaches_a_person_when_the_store_says_so(self):
        """Which failure that is, is the store's to say: test_web_061_adapter_postgres.py."""
        for answer, note in ((TimeoutError(), "payments_unavailable"), (None, "payments_unavailable"),
                             (paying(redirect_url="http://x"), "payments_bad_answer")):
            for tell in (False, True, PublicLinksUnavailable("down")):
                for broken in (False, True):
                    with self.subTest(answer=answer, tell=tell, broken=broken):
                        self.make(FakeStore(pay_failed=tell), **({"alert": self.broken_alert} if broken else {}))
                        self.payments.answer = answer
                        with self.assertRaises(PublicLinksUnavailable):
                            self.call("pay-start")
                        told = [("pay_told", RID, REF, str(KEY))] if tell is True and not broken else []
                        self.assertEqual(self.store.calls[2:], [("pay_failed", RID, REF, str(KEY), note)] + told)
                        self.assertEqual(self.alerts, [("public_links_checkout_stuck", REF)] if told else [])

    def test_an_ended_checkout_is_replaced_once_and_a_second_one_reaches_a_person(self):
        self.make(FakeStore(pay_finish="expired"), FakePayments(Checkout("t_a", "INV-1", "ended")))
        with self.assertRaises(PublicLinksUnavailable):
            self.call("pay-start")
        self.assertEqual(self.store.names().count("pay_begin"), 2)
        self.assertEqual(self.alerts, [("public_links_checkout_stuck", REF)])
        for state in ("paid", "pending", "ended"):  # the store never says `ok` for these
            self.make(FakeStore(), FakePayments(paying(state=state)))
            with self.assertRaises(PublicLinksUnavailable):
                self.call("pay-start")
            self.assertEqual(self.store.names().count("pay_begin"), 1)

    def test_paid_pending_and_a_link_withdrawn_meanwhile_give_no_address(self):
        for finish, state in (("used", "paid"), ("pending", "pending"), ("unknown", "open")):
            self.make(FakeStore(pay_finish=finish), FakePayments(paying(state=state)))
            self.assertEqual(self.call("pay-start"), {"status": finish})
        self.make(FakeStore(pay_finish="expired"))
        with self.assertRaises(PublicLinksUnavailable):
            self.call("pay-start")
        self.assertEqual(self.store.names().count("pay_begin"), 2)


if __name__ == "__main__":
    unittest.main()
