"""WEB-061: the adapter over the store on PostgreSQL, the checkouts of pay links included. Set up as
test_web_061_postgres.py. The payments service is synthetic: no real one exists behind the port yet."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
import secrets
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_web_061_postgres as pg  # noqa: E402
from gateway.public_links import Checkout, PublicLinks, PublicLinksUnavailable, RequestRefused  # noqa: E402
from test_web_061_postgres import N1, TARGET, setUpModule, tearDownModule  # noqa: E402,F401


class FakePayments:
    """Keeps to the port: one checkout per key. `state` is per (company, invoice)."""

    def __init__(self) -> None:
        self.state, self.asked, self.life, self.meanwhile = {}, [], timedelta(hours=1), None

    def checkout(self, *, tenant_id, invoice_id, idempotency_key, timeout_s):
        self.asked.append((tenant_id, invoice_id, idempotency_key))
        if self.meanwhile:
            self.meanwhile()
        return Checkout(tenant_id, invoice_id, self.state.get((tenant_id, invoice_id), "open"), f"c-{idempotency_key}",
                        f"https://pay.example.test/{tenant_id}/{idempotency_key}",
                        datetime.now(timezone.utc) + self.life)


class AdapterCase(pg.PgCase):
    def setUp(self) -> None:
        super().setUp()
        self.payments, self.alerts = FakePayments(), []

    def call(self, operation, fields, store=None, request_id=None) -> dict:
        links = PublicLinks(store or self.store, self.payments, alert=lambda *a: self.alerts.append(a), budget_s=60)
        return links.call(operation, fields, request_id=request_id or secrets.token_urlsafe(16), key_id="g1")

    def fields(self, tenant="t_a") -> dict[str, dict]:
        """What the page sends for one link of each kind and for the company's shop."""
        self.document(tenant, title=f"Terms of {tenant}")
        shop = tenant.replace("_", "-")
        pg.DB.issuer("set_storefront", "u_1", tenant, shop, True)
        pay, opt_out, accept = (self.link(tenant, kind, TARGET[kind]) for kind in ("pay", "unsubscribe", "accept"))
        return {"pay-start": {"ref": pay, "nonce": self.numbers[pay]},
                "unsubscribe": {"ref": opt_out, "nonce": self.numbers[opt_out]}, "accept-document": {"ref": accept},
                "accept": {"ref": accept, "nonce": self.numbers[accept], "at": "2030-01-01T00:00:00.000Z",
                           "doc_version": "rev-1", "locale": "ar", "link_kid": "a1"},
                "storefront": {"slug": shop}}


class OperationTests(AdapterCase):
    def test_every_operation_serves_the_company_of_its_link(self):
        for tenant in ("t_a", "t_b"):
            sent = self.fields(tenant)
            got = {operation: self.call(operation, fields) for operation, fields in sent.items()}
            self.assertTrue(got["pay-start"].pop("redirect_url").startswith(f"https://pay.example.test/{tenant}/"))
            self.assertEqual(got, {
                "pay-start": {"status": "ok"}, "unsubscribe": {"status": "ok"}, "accept": {"status": "ok"},
                "accept-document": {"status": "ok", "title": f"Terms of {tenant}", "version": "rev-1"},
                "storefront": {"status": "ok", "slug": sent["storefront"]["slug"]}})
            self.assertEqual([self.call(op, sent[op])["status"] for op in ("unsubscribe", "accept")], ["used"] * 2)
            self.assertEqual(self.call("accept", {**sent["accept"], "doc_version": "rev-0"}), {"status": "used"})
            rows = pg.DB.issuer("acceptances_of", tenant, "DOC-1")
            self.assertEqual([(r["ref"], r["page_at"], r["locale"], r["link_kid"]) for r in rows],
                             [(sent["accept"]["ref"], pg.AT, "ar", "a1")])
        self.assertEqual(self.alerts, [])

    def test_a_call_that_names_a_company_is_refused_and_changes_nothing(self):
        for operation, fields in self.fields().items():
            for more in ({"tenant_id": "t_b"}, {"tenant_id": "t_a"}, {"company": "t_a"}):
                with self.subTest(operation=operation, more=more), self.assertRaises(RequestRefused):
                    self.call(operation, {**fields, **more})
                row = pg.DB.admin(pg.LAST_AUDIT)[0]
                self.assertEqual((row["action"], row["status"], row["reason"]), (operation, "refused", "bad_request"))
        self.assert_nothing_recorded()
        self.assertEqual(self.payments.asked, [])

    def test_the_same_request_twice_is_refused_the_second_time(self):
        for operation, fields in self.fields().items():
            request_id = secrets.token_urlsafe(16)
            self.assertEqual(self.call(operation, fields, request_id=request_id)["status"], "ok")
            with self.subTest(operation=operation), self.assertRaises(RequestRefused):
                self.call(operation, fields, request_id=request_id)
        self.assertEqual(len(self.payments.asked), 1)


class NotOnTheListTests(AdapterCase):
    def test_only_a_ref_or_number_that_was_not_issued_raises_its_alert_and_every_answer_is_unknown(self):
        sent, events = self.fields(), {"not_issued": "public_links_number_not_issued",
                                       "no_link": "public_links_ref_not_issued"}
        for operation in ("pay-start", "unsubscribe", "accept", "accept-document"):
            ref, kind = sent[operation]["ref"], operation.removesuffix("-start").removesuffix("-document")
            revoked, expired = self.link("t_a", kind, TARGET[kind]), self.link("t_a", kind, TARGET[kind])
            self.withdraw(revoked)
            pg.DB.admin("UPDATE gateway_public.link SET created_at = now() - interval '2 h', expires_at = now() - "
                        "interval '1 h' WHERE ref = $1", expired)
            for name, bad in (("not_issued", ref), ("no_link", "ref_never_made"), ("revoked", revoked),
                              ("expired", expired)):
                number = {} if operation == "accept-document" else {"nonce": N1}
                if name == "not_issued" and not number:
                    continue
                with self.subTest(operation=operation, reason=name):
                    self.alerts.clear()
                    self.assertEqual(self.call(operation, {**sent[operation], "ref": bad, **number}),
                                     {"status": "unknown"})
                    self.assertEqual(pg.DB.admin(pg.LAST_AUDIT)[0]["reason"], name)
                    self.assertEqual([a for a in self.alerts if a[0] != "public_links_unsubscribe_unknown"],
                                     [(events[name], bad)] if name in events else [])
        self.assert_nothing_recorded()
        self.assertEqual(self.payments.asked, [])

    def test_a_good_call_after_a_wrong_number_with_the_same_request_id_is_not_taken_for_one(self):
        fields, request_id = self.fields()["unsubscribe"], self.claimed()
        self.assertEqual(self.store.unsubscribe(request_id, fields["ref"], N1), "not_issued")
        self.assertEqual(self.store.unsubscribe(request_id, **fields), "ok")


class PayTests(AdapterCase):
    def setUp(self) -> None:
        super().setUp()
        self.ref = self.link("t_a", "pay", "INV-1")

    def pay(self, store=None, ref=None, nonce=None) -> dict:
        ref = ref or self.ref
        return self.call("pay-start", {"ref": ref, "nonce": nonce or self.numbers[ref]}, store)

    def test_the_same_invoice_number_in_two_companies(self):
        other = self.link("t_b", "pay", "INV-1")
        self.payments.state[("t_a", "INV-1")] = "paid"
        self.assertEqual([self.pay(ref=r)["status"] for r in (self.ref, other)], ["used", "ok"])
        self.assertEqual([x[:2] for x in self.payments.asked], [("t_a", "INV-1"), ("t_b", "INV-1")])

    def test_a_repeat_gets_the_same_checkout_until_it_has_expired(self):
        self.also_issued(self.ref, N1)
        self.assertEqual(len({self.pay(nonce=n)["redirect_url"] for n in (None, None, N1)}), 1)
        got = self.at_once([lambda store: self.pay(store)["redirect_url"]] * 3)
        self.assertEqual((len(set(got)), len({key for *_, key in self.payments.asked})), (1, 1))
        pg.DB.admin("UPDATE gateway_public.pay_session SET expires_at = now()")
        self.assertNotEqual(self.pay()["redirect_url"], got[0])
        self.assertEqual(pg.DB.one("SELECT count(*) FROM gateway_public.pay_session"), 2)

    def test_first_calls_at_the_same_moment_share_one_checkout(self):
        got = self.at_once([lambda store: self.pay(store)["redirect_url"]] * 5)
        self.assertEqual((len(set(got)), pg.DB.one("SELECT count(*) FROM gateway_public.pay_session")), (1, 1))

    def test_two_links_for_one_invoice_share_one_checkout(self):
        second = self.link("t_a", "pay", "INV-1")
        calls = [lambda store, ref=ref: self.pay(store, ref)["redirect_url"] for ref in (self.ref, second) * 2]
        # All have looked for a checkout before the first one is there, unless they wait for each other.
        pg.DB.admin("""CREATE FUNCTION public.slow() RETURNS trigger LANGUAGE plpgsql AS
                       $$ BEGIN PERFORM pg_sleep(0.3); RETURN NEW; END $$;
                       CREATE TRIGGER slow BEFORE INSERT ON gateway_public.pay_session
                       FOR EACH ROW EXECUTE FUNCTION public.slow()""", script=True)
        try:
            got = self.at_once(calls)
        finally:
            pg.DB.admin("DROP TRIGGER slow ON gateway_public.pay_session; DROP FUNCTION public.slow", script=True)
        self.assertEqual((len(set(got)), len({key for *_, key in self.payments.asked})), (1, 1))
        pg.DB.issuer("revoke_link", "u_1", "t_a", self.ref)
        self.assertEqual([self.pay(ref=r)["status"] for r in (self.ref, second)], ["unknown", "ok"])
        self.assertEqual(self.pay(ref=second)["redirect_url"], got[0])
        self.payments.state[("t_a", "INV-1")] = "paid"
        self.assertEqual(self.pay(ref=self.link("t_a", "pay", "INV-1")), {"status": "used"})
        self.assertEqual(pg.DB.one("SELECT count(*) FROM gateway_public.pay_session"), 1)

    def test_a_link_number_nobody_issued_gives_no_checkout(self):
        self.assertEqual(self.pay(nonce=N1), {"status": "unknown"})
        self.assertEqual(self.payments.asked, [])

    def test_used_only_when_payments_says_paid_also_after_a_checkout(self):
        for state, status in (("open", "ok"), ("pending", "pending"), ("open", "ok"), ("paid", "used")):
            self.payments.state[("t_a", "INV-1")] = state
            self.assertEqual(self.pay()["status"], status)

    def test_a_link_withdrawn_while_payments_is_asked_gives_no_address(self):
        self.payments.meanwhile = lambda: pg.DB.issuer("revoke_link", "u_1", "t_a", self.ref)
        self.assertEqual(self.pay(), {"status": "unknown"})

    def test_a_payments_fault_is_written_down_with_its_reason(self):
        def fail(**kw):
            raise TimeoutError
        good = self.payments.checkout
        for reason, checkout in (("payments_unavailable", fail),
                                 ("payments_bad_answer", lambda **kw: replace(good(**kw), redirect_url="http://x")),
                                 ("payments_other_answer", lambda **kw: replace(good(**kw), tenant_id="t_b"))):
            self.payments.checkout = checkout
            with self.subTest(reason=reason):
                with self.assertRaises(PublicLinksUnavailable):
                    self.pay()
                row = pg.DB.admin(pg.LAST_AUDIT)[0]
                self.assertEqual((row["action"], row["status"], row["reason"], row["ref"], row["tenant_id"]),
                                 ("pay-start", "refused", reason, self.ref, "t_a"))

    def test_another_checkout_for_the_same_key_is_refused(self):
        self.assertEqual(self.pay()["status"], "ok")
        pg.DB.admin("UPDATE gateway_public.pay_session SET checkout_id = 'c-other'")
        with self.assertRaises(PublicLinksUnavailable):
            self.pay()
        self.assertEqual(self.alerts, [("public_links_payments_mismatch", self.ref)])

    def test_the_database_refuses_a_checkout_of_another_link_or_a_wrong_shape_and_another_region(self):
        other, nonce = self.link("t_b", "pay", "INV-1"), self.numbers[self.ref]
        soon, key = datetime.now(timezone.utc) + timedelta(hours=1), self.store.pay_begin(
            self.claimed(), self.ref, nonce)["idempotency_key"]
        self.assertEqual(self.store.pay_finish(self.claimed(), other, self.numbers[other], key, "open", "c1", soon),
                         "mismatch")
        for state, checkout, end in (("open", "c" * 129, soon), ("open", "c 1", soon), ("open", None, soon),
                                     ("open", "c1", None), ("done", "c1", soon), (None, "c1", soon)):
            with self.subTest(state=state, checkout=checkout, end=end), self.assertRaises(PublicLinksUnavailable):
                self.store.pay_finish(self.claimed(), self.ref, nonce, key, state, checkout, end)
        self.assertIsNone(pg.DB.one("SELECT max(checkout_id) FROM gateway_public.pay_session"))
        hashed = hashlib.sha256(nonce.encode()).digest()
        for function, args in (("pay_begin", (self.ref, hashed)), ("not_on_list", ()),
                               ("pay_finish", (self.ref, hashed, key, "open", "c1", soon))):
            marks = ", ".join(f"${i + 1}" for i in range(len(args) + 1))
            with self.subTest(function=function), self.assertRaisesRegex(Exception, "another region"):
                pg.DB.admin(f"SELECT gateway_public.{function}('r2', {marks})", self.claimed(), *args, role="runtime")
        self.assertEqual(self.pay()["status"], "ok")

    def test_a_checkout_that_had_already_expired_is_replaced_once(self):
        self.payments.life = timedelta(seconds=-1)
        with self.assertRaises(PublicLinksUnavailable):
            self.pay()
        self.assertEqual(len({key for *_, key in self.payments.asked}), 2)


if __name__ == "__main__":
    unittest.main()
