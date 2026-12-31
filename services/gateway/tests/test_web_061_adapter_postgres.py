"""WEB-061: the adapter over the store on PostgreSQL, the checkouts of pay links included. Set up as
test_web_061_postgres.py. The payments service is synthetic: no real one exists behind the port yet."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
import re
import secrets
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_web_061_postgres as pg  # noqa: E402
from gateway.public_links import Checkout, PublicLinks, PublicLinksUnavailable, RequestRefused  # noqa: E402
from test_web_061_postgres import N1, TARGET, setUpModule, tearDownModule  # noqa: E402,F401

ADR = Path(__file__).resolve().parents[3] / "docs/decisions/ADR-0190-the-store-behind-the-public-links.md"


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


    @contextmanager
    def slow_checkouts(self, change="INSERT"):
        """A new checkout, or a change of one, takes 0.3 seconds to be written."""
        pg.DB.admin(f"""CREATE FUNCTION public.slow() RETURNS trigger LANGUAGE plpgsql AS
                       $$ BEGIN PERFORM pg_sleep(0.3); RETURN NEW; END $$;
                       CREATE TRIGGER slow BEFORE {change} ON gateway_public.pay_session
                       FOR EACH ROW EXECUTE FUNCTION public.slow()""", script=True)
        try:
            yield
        finally:
            pg.DB.admin("DROP TRIGGER slow ON gateway_public.pay_session; DROP FUNCTION public.slow", script=True)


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


class AlertTests(AdapterCase):
    def test_a_link_that_cannot_be_ours_raises_its_alert_whatever_state_the_link_is_in(self):
        """A made-up number, a made-up ref and a link of another kind; the page gets the same answer for all."""
        sent, wrong = self.fields(), {"pay": "accept", "unsubscribe": "pay", "accept": "unsubscribe"}
        for operation in ("pay-start", "unsubscribe", "accept", "accept-document"):
            kind = operation.removesuffix("-start").removesuffix("-document")
            live, revoked, expired = (self.link("t_a", kind, TARGET[kind]) for _ in range(3))
            other = self.link("t_a", wrong[kind], TARGET[wrong[kind]])
            self.withdraw(revoked)
            pg.DB.admin("UPDATE gateway_public.link SET created_at = now() - interval '2 h', expires_at = now() - "
                        "interval '1 h' WHERE ref = $1", expired)
            for reason, ref in ((None, live), ("revoked", revoked), ("expired", expired), ("other_kind", other),
                                ("no_link", "ref_never_made")):
                for number in ("issued", "made up"):
                    event = {"no_link": "ref_not_issued", "other_kind": "other_kind"}.get(reason)
                    fields = {**sent[operation], "ref": ref}
                    if operation == "accept-document":  # it sends no number
                        if number == "made up" or reason is None:
                            continue
                    else:
                        fields["nonce"] = self.numbers.get(ref, N1) if number == "issued" else N1
                        if number == "made up" and reason != "no_link":
                            event = "number_not_issued"
                        elif reason is None:
                            continue
                    with self.subTest(operation=operation, reason=reason, number=number):
                        self.alerts.clear()
                        self.assertEqual(self.call(operation, fields), {"status": "unknown"})
                        self.assertEqual(pg.DB.admin(pg.LAST_AUDIT)[0]["reason"], reason or "not_issued")
                        more = [("public_links_unsubscribe_unknown", ref)] if operation == "unsubscribe" else []
                        self.assertEqual(self.alerts, ([(f"public_links_{event}", ref)] if event else []) + more)
        self.assert_nothing_recorded()
        self.assertEqual(self.payments.asked, [])

    def test_a_good_call_after_a_wrong_number_with_the_same_request_id_is_not_taken_for_one(self):
        fields, request_id = self.fields()["unsubscribe"], self.claimed()
        self.assertEqual(self.store.unsubscribe(request_id, fields["ref"], N1), "not_issued")
        self.assertEqual(self.store.unsubscribe(request_id, **fields), "ok")


class RemovedTests(AdapterCase):
    """The two removals of ADR-0190, run as they stand there."""

    def remove(self, what: int, **names) -> None:
        sql = re.findall(r"```sql\n(.*?)```", ADR.read_text(encoding="utf-8"), re.DOTALL)[what]
        for name, value in names.items():
            self.assertIn(f"'<{name}>'", sql)
            sql = sql.replace(f"<{name}>", value)
        self.assertNotIn("<", sql)
        pg.DB.admin(f"BEGIN; SET LOCAL ROLE gateway_public_owner; {sql} COMMIT", script=True)

    def test_an_old_link_of_a_removed_contact_is_unknown_and_quiet_and_a_made_up_number_on_it_is_not(self):
        mine, other = self.fields("t_a")["unsubscribe"], self.fields("t_b")["unsubscribe"]
        used = self.link("t_a", "unsubscribe", "CON-1")
        self.assertEqual(self.call("unsubscribe", {"ref": used, "nonce": self.numbers[used]}), {"status": "ok"})
        self.remove(0, company="t_a", contact="CON-1")
        for ref in (mine["ref"], used):
            self.assertEqual(self.call("unsubscribe", {"ref": ref, "nonce": self.numbers[ref]}), {"status": "unknown"})
        self.assertEqual(self.alerts, [])
        self.assertEqual(self.call("unsubscribe", {**mine, "nonce": N1}), {"status": "unknown"})
        self.assertEqual(self.alerts, [("public_links_number_not_issued", mine["ref"]),
                                       ("public_links_unsubscribe_unknown", mine["ref"])])
        self.assertEqual(self.call("unsubscribe", other), {"status": "ok"})

    def test_the_list_of_checkouts_to_end_before_a_company_is_removed(self):
        """A withdrawn link and a removed company end nothing at the payments service (ADR-0190)."""
        sql = re.search(r"`(SELECT invoice_id, [^`]*)`", ADR.read_text(encoding="utf-8"))[1].replace("<company>", "t_a")
        keys, soon = {}, datetime.now(timezone.utc) + timedelta(hours=1)
        for tenant, invoice in (("t_a", "INV-1"), ("t_a", "INV-2"), ("t_a", "INV-3"), ("t_a", "INV-4"), ("t_b", "INV-1")):
            ref = self.link(tenant, "pay", invoice)
            keys[tenant, invoice] = key = self.store.pay_begin(self.claimed(), ref, self.numbers[ref])["idempotency_key"]
            state = "ended" if invoice == "INV-3" else "open"
            if invoice != "INV-4":  # no answer yet, so it may be payable
                self.store.pay_finish(self.claimed(), ref, self.numbers[ref], key, state, f"c-{tenant}-{invoice}", soon)
            self.withdraw(ref)
        pg.DB.admin("UPDATE gateway_public.pay_session SET expires_at = now() WHERE invoice_id = 'INV-2'")
        self.assertEqual(sorted((r["invoice_id"], r["idempotency_key"], r["checkout_id"]) for r in pg.DB.admin(sql)),
                         [("INV-1", keys["t_a", "INV-1"], "c-t_a-INV-1"), ("INV-4", keys["t_a", "INV-4"], None)])

    def test_the_links_of_a_removed_company_are_unknown_and_quiet_and_the_mark_names_no_one(self):
        mine, other = self.fields("t_a"), self.fields("t_b")
        for operation, fields in mine.items():
            self.assertEqual(self.call(operation, fields)["status"], "ok")
        self.call("storefront", other["storefront"])
        pg.DB.issuer("set_storefront", "u_1", "t_a", "shop-of-a", False)
        self.assertEqual(self.call("storefront", {"slug": "shop-of-a"}), {"status": "unknown"})  # its row names no company
        self.remove(1, company="t_a")
        for table in pg.TABLES:
            rows = repr([tuple(r) for r in pg.DB.admin(f"SELECT * FROM gateway_public.{table}")])
            for name in ("'t_a'", "'t-a'", "storefront t-a", "shop-of-a", *(fields["ref"] for fields in mine.values() if "ref" in fields)):
                self.assertNotIn(name, rows, table)
        self.assertEqual(pg.DB.one("SELECT count(*) FROM gateway_public.removed_link"), 3)
        self.assertEqual(pg.DB.one("SELECT count(*) FROM gateway_public.audit WHERE action = 'storefront'"), 1)
        self.assertEqual(pg.DB.one("SELECT count(*) FROM gateway_public.seen_request"), 1)
        for table in ("audit", "acceptance", "document_revision"):  # closed again
            with self.assertRaisesRegex(Exception, "only added"):
                pg.DB.admin(f"DELETE FROM gateway_public.{table}")
        self.assertEqual({op: self.call(op, fields)["status"] for op, fields in mine.items()}, dict.fromkeys(mine, "unknown"))
        self.assertEqual(self.alerts, [])
        self.assertEqual({op: self.call(op, fields)["status"] for op, fields in other.items()}, dict.fromkeys(other, "ok"))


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
        with self.slow_checkouts():  # all have looked before the first one is there, unless they wait for each other
            got = self.at_once(calls)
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
                self.payments.checkout = good
                self.assertEqual(self.pay()["status"], "ok")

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
        for function, args in (("pay_begin", (self.ref, hashed)), ("refusal_of", ()), ("pay_told", (self.ref, key)),
                               ("pay_failed", (self.ref, key, "payments_unavailable")),
                               ("pay_finish", (self.ref, hashed, key, "open", "c1", soon))):
            marks = ", ".join(f"${i + 1}" for i in range(len(args) + 1))
            with self.subTest(function=function), self.assertRaisesRegex(Exception, "another region"):
                pg.DB.admin(f"SELECT gateway_public.{function}('r2', {marks})", self.claimed(), *args, role="runtime")
        self.assertEqual(self.pay()["status"], "ok")

    def test_a_checkout_that_ends_later_than_the_contract_allows_is_not_taken_and_no_second_one_is_opened(self):
        self.payments.life = timedelta(days=365)
        for _ in range(3):
            with self.assertRaises(PublicLinksUnavailable):
                self.pay()
            self.assertEqual(pg.DB.admin("SELECT reason FROM gateway_public.audit WHERE status = 'refused' "
                                         "AND reason <> 'payments_stuck' ORDER BY id DESC LIMIT 1")[0][0], "payments_bad_answer")
        self.assertEqual([tuple(r) for r in pg.DB.admin("SELECT checkout_id, expires_at FROM gateway_public.pay_session")],
                         [(None, None)])
        self.assertEqual(self.alerts, [("public_links_checkout_stuck", self.ref)])
        self.payments.life = timedelta(hours=1)
        self.assertEqual(self.pay()["status"], "ok")
        self.assertEqual(len({key for *_, key in self.payments.asked}), 1)

    def test_a_checkout_that_had_already_expired_is_replaced_once(self):
        self.payments.life = timedelta(seconds=-1)
        with self.assertRaises(PublicLinksUnavailable):
            self.pay()
        self.assertEqual(len({key for *_, key in self.payments.asked}), 2)
        self.assertEqual(self.alerts, [("public_links_checkout_stuck", self.ref)])


class StuckTests(AdapterCase):
    """A person hears of a checkout at its second failure in a row, once, and again at most once a day until it has worked."""

    STUCK = "public_links_checkout_stuck"

    def setUp(self) -> None:
        super().setUp()
        self.ref, self.good = self.link("t_a", "pay", "INV-1"), self.payments.checkout

    def click(self, state=None, ref=None) -> None:
        """One click: payments answers `state`, or not in time."""
        ref = ref or self.ref
        fields = {"ref": ref, "nonce": self.numbers[ref]}

        def fail(**kw):
            raise TimeoutError
        self.payments.checkout = self.good if state else fail
        self.payments.state[("t_a", "INV-1")] = state
        if state:
            self.assertEqual(self.call("pay-start", fields)["status"], {"open": "ok"}.get(state, state))
        else:
            with self.assertRaises(PublicLinksUnavailable):
                self.call("pay-start", fields)

    def begin(self) -> str:
        return self.store.pay_begin(self.claimed(), self.ref, self.numbers[self.ref])["idempotency_key"]

    def later(self, more: str) -> None:
        """As if the last alert, or the one that is being sent, were that much older."""
        pg.DB.admin(f"UPDATE gateway_public.pay_session SET alert_after = alert_after - interval '{more}'")

    def failed(self, key, ref=None, store=None) -> bool:
        return (store or self.store).pay_failed(self.claimed(), ref or self.ref, key, "payments_unavailable")

    def test_one_failure_after_a_call_that_worked_is_quiet_and_two_in_a_row_are_told_once(self):
        for state in ("open", "pending"):
            self.alerts.clear()
            with self.subTest(state=state):
                for _ in range(3):
                    self.click(state)
                    self.click()
                self.assertEqual(self.alerts, [])
                self.click()
                self.assertEqual(self.alerts, [(self.STUCK, self.ref)])
                for _ in range(3):
                    self.click()
                self.assertEqual(self.alerts, [(self.STUCK, self.ref)])
                self.click(state)  # it works again, so what comes after is a new spell
                self.click()
                self.assertEqual(self.alerts, [(self.STUCK, self.ref)])
                self.click()
                self.click()
                self.assertEqual(self.alerts, [(self.STUCK, self.ref)] * 2)
                self.click(state)
        self.assertEqual(pg.DB.one("SELECT count(*) FROM gateway_public.pay_session"), 1)

    def test_the_failures_of_two_links_for_one_invoice_count_together(self):
        second = self.link("t_a", "pay", "INV-1")
        self.click()
        self.click(ref=second)
        self.click()
        self.assertEqual(self.alerts, [(self.STUCK, second)])
        told = pg.DB.admin("SELECT ref, tenant_id FROM gateway_public.audit WHERE reason = 'payments_stuck'")
        self.assertEqual([tuple(r) for r in told], [(second, "t_a")])

    def test_failures_at_the_same_moment_are_told_once(self):
        key = self.begin()
        self.assertIs(self.failed(key), False)
        got = self.at_once([lambda store: self.failed(key, store=store)] * 6,
                           held="SELECT FROM gateway_public.pay_session FOR UPDATE")
        self.assertEqual(sorted(got), [False] * 5 + [True])
        self.store.pay_told(self.claimed(), self.ref, key)
        self.assertIs(self.failed(key), False)

    def test_while_it_stays_stuck_a_person_hears_again_once_a_day(self):
        self.click()
        self.click()
        for day in (1, 2, 3):
            self.assertEqual(self.alerts, [(self.STUCK, self.ref)] * day)
            self.later("23 hours 59 minutes")
            self.click()
            self.assertEqual(self.alerts, [(self.STUCK, self.ref)] * day)
            self.later("1 minute")
            self.click()
            self.click()
        self.click("open")
        self.later("2 days")  # of no use to a checkout that works: the next spell needs two failures again
        self.click()
        self.assertEqual(self.alerts, [(self.STUCK, self.ref)] * 4)

    def test_an_alert_that_did_not_go_out_goes_out_at_a_failure_a_minute_later(self):
        def broken(event, ref):
            raise OSError("pager down")
        self.click()
        links = PublicLinks(self.store, self.payments, alert=broken, budget_s=60)
        with self.assertRaises(PublicLinksUnavailable):
            links.call("pay-start", {"ref": self.ref, "nonce": self.numbers[self.ref]},
                       request_id=secrets.token_urlsafe(16), key_id="g1")
        self.later("59 seconds")
        self.click()
        self.assertEqual(self.alerts, [])
        self.later("1 second")
        self.click()
        self.click()
        self.assertEqual(self.alerts, [(self.STUCK, self.ref)])

    def test_a_late_failure_of_a_checkout_that_was_replaced_is_quiet(self):
        nonce = self.numbers[self.ref]
        for end in (lambda key: self.store.pay_finish(self.claimed(), self.ref, nonce, key, "ended", None, None),
                    lambda key: pg.DB.admin("UPDATE gateway_public.pay_session SET expires_at = now()")):
            key = self.begin()
            end(key)
            self.assertNotEqual(self.begin(), key)
            self.assertEqual([self.failed(key) for _ in range(3)], [False] * 3)

    def test_a_checkout_that_worked_while_the_person_was_told_starts_a_new_count(self):
        key, soon = self.begin(), datetime.now(timezone.utc) + timedelta(hours=1)
        self.assertEqual([self.failed(key) for _ in range(2)], [False, True])
        self.assertEqual(self.store.pay_finish(self.claimed(), self.ref, self.numbers[self.ref], key, "open", "c1", soon), "ok")
        self.store.pay_told(self.claimed(), self.ref, key)
        self.assertEqual([self.failed(key) for _ in range(2)], [False, True])

    def test_a_link_withdrawn_meanwhile_ends_the_spell_and_another_checkout_does_not(self):
        key, soon = self.begin(), datetime.now(timezone.utc) + timedelta(hours=1)
        second = self.link("t_a", "pay", "INV-1")
        for ref, checkout, status in ((self.ref, "c1", "ok"), (self.ref, "c2", "mismatch"), (second, "c1", "unknown")):
            self.assertIs(self.failed(key), False)
            if ref == second:
                self.withdraw(second)
            self.assertEqual(self.store.pay_finish(self.claimed(), ref, self.numbers[ref], key, "open", checkout, soon), status)
            self.assertIs(self.failed(key), status == "mismatch")
            if status != "unknown":
                self.assertEqual(self.store.pay_finish(self.claimed(), self.ref, self.numbers[self.ref], key, "open", "c1", soon), "ok")

    def test_a_link_of_another_company_or_invoice_counts_nothing_and_quiets_nothing(self):
        key = self.begin()
        self.assertIs(self.failed(key), False)
        for other in (self.link("t_b", "pay", "INV-1"), self.link("t_a", "pay", "INV-2")):
            self.assertEqual([self.failed(key, other) for _ in range(3)], [False] * 3)
        self.assertIs(self.failed(key), True)
        self.store.pay_told(self.claimed(), other, key)
        self.later("1 minute")
        self.assertIs(self.failed(key), True)
        self.store.pay_told(self.claimed(), self.ref, key)
        self.assertIs(self.failed(key), False)


class SyntheticPayments:
    """A payments service with amounts, that keeps to the port and to section 3.1 of contracts/connector-payments.md: it
    ends an older checkout before it makes a new one, and refuses when it cannot confirm the end. While a payment is being
    confirmed it says so for every key and makes nothing."""

    def __init__(self) -> None:
        self.owed, self.made, self.asked, self.most_payable = 100, {}, [], 0
        self.lose_answers, self.can_end, self.lock = 0, True, threading.Lock()
        self.confirming = False

    def payable(self) -> list[int]:
        return [c["amount"] for c in self.made.values() if c["open"]]

    def end(self, checkout) -> None:
        if checkout["open"] and not self.can_end:
            raise RuntimeError("idempotency_conflict, and the end of the old checkout is not confirmed")
        checkout["open"] = False

    def checkout(self, *, tenant_id, invoice_id, idempotency_key, timeout_s):
        with self.lock:
            self.asked.append(idempotency_key)
            mine, state = self.made.get(idempotency_key), "open"
            if self.owed == 0:
                state = "paid"
            elif self.confirming:
                state = "pending"
            elif mine is None:
                for older in self.made.values():
                    self.end(older)
                self.made[idempotency_key] = {"amount": self.owed, "open": True}
            elif not mine["open"] or mine["amount"] != self.owed:
                self.end(mine)
                state = "ended"
            self.most_payable = max(self.most_payable, len(self.payable()))
            if self.lose_answers:
                self.lose_answers -= 1
                raise TimeoutError
            address = f"https://pay.example.test/{idempotency_key}"
            return Checkout(tenant_id, invoice_id, state, *((f"c-{idempotency_key}", address, datetime.now(timezone.utc)
                                                             + timedelta(hours=1)) if state == "open" else ()))


class AmountTests(AdapterCase):
    """The amount of an invoice changes while a checkout may be open: it can always be paid again, and never twice."""

    def setUp(self) -> None:
        super().setUp()
        self.payments, self.ref = SyntheticPayments(), self.link("t_a", "pay", "INV-1")

    def pay(self, store=None, ref=None) -> dict:
        return self.call("pay-start", {"ref": ref or self.ref, "nonce": self.numbers[ref or self.ref]}, store)

    def fails(self) -> None:
        with self.assertRaises(PublicLinksUnavailable):
            self.pay()

    def amount_at(self, answer) -> int:
        return self.payments.made[answer["redirect_url"].rsplit("/", 1)[1]]["amount"]

    def test_a_lost_first_answer_and_a_part_payment_leave_an_invoice_that_can_be_paid_once(self):
        self.payments.lose_answers = 1
        self.fails()
        self.payments.owed = 60
        self.assertEqual(self.amount_at(self.pay()), 60)
        self.assertEqual((self.payments.payable(), self.payments.most_payable, self.alerts), ([60], 1, []))
        self.payments.owed = 0
        self.assertEqual(self.pay(), {"status": "used"})

    def test_a_part_payment_replaces_a_checkout_that_has_not_expired(self):
        self.assertEqual(self.amount_at(self.pay()), 100)
        self.payments.owed = 60
        self.assertEqual(self.amount_at(self.pay()), 60)
        self.assertEqual((self.payments.payable(), self.payments.most_payable, self.alerts), ([60], 1, []))

    def test_while_the_end_of_the_old_checkout_is_not_confirmed_nothing_new_is_opened_and_a_person_hears(self):
        self.payments.lose_answers, self.payments.can_end = 1, False
        self.fails()
        self.assertEqual(self.alerts, [])
        self.payments.owed = 60
        self.fails()
        self.fails()
        self.assertEqual(self.alerts, [("public_links_checkout_stuck", self.ref)])
        self.assertEqual((len(set(self.payments.asked)), self.payments.payable()), (1, [100]))
        self.payments.can_end = True
        self.assertEqual(self.amount_at(self.pay()), 60)
        self.assertEqual((self.payments.payable(), self.payments.most_payable), ([60], 1))

    def test_a_payment_that_is_being_confirmed_when_its_checkout_expires_opens_no_second_one(self):
        self.assertEqual(self.amount_at(self.pay()), 100)
        self.payments.confirming = True
        pg.DB.admin("UPDATE gateway_public.pay_session SET expires_at = now()")
        for _ in range(3):
            self.assertEqual(self.pay(), {"status": "pending"})
        self.assertEqual((len(self.payments.made), len(set(self.payments.asked)), self.alerts), (1, 2, []))
        self.payments.confirming = False  # it failed at the payment company, so the invoice can be paid again
        self.assertEqual(self.amount_at(self.pay()), 100)
        self.assertEqual((self.payments.payable(), self.payments.most_payable), ([100], 1))

    def test_calls_that_hear_of_the_end_at_the_same_moment_share_the_next_checkout(self):
        second = self.link("t_a", "pay", "INV-1")
        self.pay()
        self.payments.owed = 60
        got = self.at_once([lambda store, ref=ref: self.pay(store, ref)["redirect_url"] for ref in (self.ref, second) * 2])
        self.assertEqual((len(set(got)), len(set(self.payments.asked)), self.payments.most_payable), (1, 2, 1))

    def test_an_answer_waits_for_the_next_checkout_that_is_being_made(self):
        second, soon = self.link("t_a", "pay", "INV-1"), datetime.now(timezone.utc) + timedelta(hours=1)
        key = self.store.pay_begin(self.claimed(), self.ref, self.numbers[self.ref])["idempotency_key"]
        pg.DB.admin("UPDATE gateway_public.pay_session SET expires_at = now()")

        def begin():
            return self.open().pay_begin(self.claimed(), second, self.numbers[second])
        with self.slow_checkouts(), ThreadPoolExecutor(1) as pool:
            begun, request_id = pool.submit(begin), self.claimed()
            for _ in range(200):  # until the insert is under way
                if pg.DB.one("SELECT count(*) FROM pg_stat_activity WHERE wait_event = 'PgSleep' AND datname = $1", pg.DB.name):
                    break
            late = self.store.pay_finish(request_id, self.ref, self.numbers[self.ref], key, "open", "c1", soon)
            self.assertNotEqual(begun.result(10)["idempotency_key"], key)
        self.assertEqual(late, "expired")

    def test_an_open_answer_waits_for_the_end_that_is_being_written(self):
        """Two links of one invoice, asked at the same moment: one hears `open`, the other that the checkout ended."""
        second, soon = self.link("t_a", "pay", "INV-1"), datetime.now(timezone.utc) + timedelta(hours=1)
        key = self.store.pay_begin(self.claimed(), self.ref, self.numbers[self.ref])["idempotency_key"]

        def end():
            return self.open().pay_finish(self.claimed(), second, self.numbers[second], key, "ended", None, None)
        with self.slow_checkouts("UPDATE"), ThreadPoolExecutor(1) as pool:
            ended, request_id = pool.submit(end), self.claimed()
            for _ in range(200):  # until the end is being written
                if pg.DB.one("SELECT count(*) FROM pg_stat_activity WHERE wait_event = 'PgSleep' AND datname = $1", pg.DB.name):
                    break
            opened = self.store.pay_finish(request_id, self.ref, self.numbers[self.ref], key, "open", "c1", soon)
            self.assertEqual((ended.result(10), opened), ("expired", "expired"))

    def test_an_answer_for_a_checkout_that_was_replaced_meanwhile_gives_no_address(self):
        nonce, soon = self.numbers[self.ref], datetime.now(timezone.utc) + timedelta(hours=1)

        def begin():
            return self.store.pay_begin(self.claimed(), self.ref, nonce)

        def finish(key, state="open"):
            return self.store.pay_finish(self.claimed(), self.ref, nonce, key, state, "c1" if state == "open" else None,
                                         soon if state == "open" else None)
        first = begin()
        self.assertEqual(begin()["idempotency_key"], first["idempotency_key"])
        self.assertEqual(finish(first["idempotency_key"], "ended"), "expired")
        self.assertEqual(finish(first["idempotency_key"]), "expired")  # ended, and nothing took its place yet
        second = begin()
        self.assertNotEqual(second["idempotency_key"], first["idempotency_key"])
        self.assertEqual(finish(second["idempotency_key"]), "ok")
        pg.DB.admin("UPDATE gateway_public.pay_session SET expires_at = now()")
        third = begin()
        self.assertEqual([finish(b["idempotency_key"]) for b in (first, second, third)], ["expired", "expired", "ok"])
        other = self.link("t_b", "pay", "INV-1")
        self.assertEqual(self.store.pay_finish(self.claimed(), other, self.numbers[other], third["idempotency_key"],
                                               "ended", None, None), "mismatch")
        self.assertEqual(begin()["idempotency_key"], third["idempotency_key"])


if __name__ == "__main__":
    unittest.main()
