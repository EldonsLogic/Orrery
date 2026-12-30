"""ERP-025 slice 7b: the act-as hook and the method on the real engine image, over raw HTTP.

Runs inside the pinned bench through the CE-SEC-005 live connection (`RealBenchTestCase`): with
`CE_SEC_005_REAL_BENCH=1` a missing engine or site fails closed; offline it skips. It checks what the offline
suite cannot (contracts/document-routes.md section 4): that the engine passes the method's own response object
through with no framework wrapper, exactly one `Content-Length` and no `Transfer-Encoding`, and closes right after
the last byte; that the spent-proof table, the install step and both scheduled jobs exist on a fresh site; that a
proof sent many times at once is accepted exactly once, the others alerted as a replay (`nonce`, not `nonce_store`);
that a refusal is the bare 404 and is alerted in the log; and that an `act_as_keys` entry in the file every site of the
bench shares refuses a proof the site's own key would accept (`key_config`).
A random key is written into this site's configuration for the run and removed at the end. test_06 also puts an entry
with another random key into the shared file for one request and removes it again; nothing else is changed.
"""
from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import hmac
import json
import os
import secrets
import socket
import struct
import time
import unittest

from change_engine.tests.test_ce_sec_005_real_bench import RealBenchTestCase

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

if frappe is not None:
    from frappe.installer import update_site_config

    from change_engine.adapter.frappe_backend import shadow_user_email
    from change_engine.api import act_as
    from change_engine.api.act_as_hook import NONCE_TABLE, PATH

KEY_ID = "bench-1"
BODY = b'{"kind":"payment_receipt","name":"ACC-PAY-2026-00001"}'


class TestErp025ActAsRealBench(RealBenchTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.key = secrets.token_bytes(32)
        cls.member = "m_" + secrets.token_hex(8)
        cls.user = shadow_user_email(cls.member)
        cls.tenant = frappe.conf.get("tenant_id")
        cls.old_keys = frappe.conf.get("act_as_keys")
        update_site_config("act_as_keys", {"current": {"id": KEY_ID, "key": cls.key.hex()}})
        if not frappe.db.exists("User", cls.user):
            frappe.get_doc({"doctype": "User", "email": cls.user, "first_name": "Member Bench", "enabled": 1,
                            "send_welcome_email": 0, "user_type": "System User"}).insert(ignore_permissions=True)
        frappe.db.commit()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            update_site_config("act_as_keys", cls.old_keys if cls.old_keys is not None else "None")
            frappe.delete_doc("User", cls.user, ignore_permissions=True, force=True)
            frappe.db.commit()
        finally:
            super().tearDownClass()

    def mint(self, **over):
        now = int(time.time())
        items = dict(version=act_as.VERSION, key_id=KEY_ID, principal="human", site=self._site, tenant=self.tenant,
                     member=self.member, method=act_as.METHOD, kind="payment_receipt",
                     digest=hashlib.sha256(BODY).hexdigest(), audit="aud_01KDQ0V3C70R0000000000BNCH",
                     session="bench_session", issued=str(now), expires=str(now + 30), nonce=secrets.token_hex(16))
        items.update(over)
        payload = b"".join(struct.pack(">I", len(v.encode())) + v.encode() for v in items.values())
        stamp = hmac.new(self.key, payload, hashlib.sha256).digest()
        return "v1." + base64.urlsafe_b64encode(payload + stamp).rstrip(b"=").decode(), items["nonce"]

    def raw(self, header, body=BODY, token=None):
        """One request on its own connection; returns (status line, header lines, body, seconds from head to close)."""
        token = token or os.environ["ENGINE_INTERNAL_TOKEN"]
        head = (f"POST {PATH} HTTP/1.1\r\nHost: {self._site}\r\nContent-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\nConnection: close\r\nX-Internal-Token: {token}\r\n"
                + (f"X-Act-As: {header}\r\n" if header else "") + "\r\n").encode()
        port = int(os.environ.get("ENGINE_PORT", "8000"))
        with socket.create_connection(("127.0.0.1", port), timeout=30) as conn:
            conn.sendall(head + body)
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                data += chunk
            started = time.monotonic()
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                data += chunk
            closed_after = time.monotonic() - started
        head_bytes, _, rest = data.partition(b"\r\n\r\n")
        lines = head_bytes.decode("latin-1").split("\r\n")
        return lines[0], lines[1:], rest, closed_after

    @staticmethod
    def values(lines, name):
        return [line.split(":", 1)[1].strip() for line in lines if line.split(":", 1)[0].strip().lower() == name.lower()]

    @staticmethod
    def alert_log():
        return os.path.abspath(frappe.get_site_path("logs", "act_as_alert.log"))

    def alert_text_since(self, offset):
        with open(self.alert_log(), encoding="utf-8") as handle:
            handle.seek(offset)
            return handle.read()

    def log_offset(self):
        log = self.alert_log()
        return os.path.getsize(log) if os.path.exists(log) else 0

    @staticmethod
    def write_shared(update):
        """Change the shared configuration file in place (temporary file and rename, as the engine writes it)."""
        path = os.path.join(frappe.local.sites_path, "common_site_config.json")
        with open(path, encoding="utf-8") as handle:
            conf = json.load(handle)
        update(conf)
        temp = f"{path}.{os.getpid()}.act_as.tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(conf, handle, indent=1, sort_keys=True)
        os.chmod(temp, os.stat(path).st_mode & 0o777)
        os.replace(temp, path)

    def nonce_rows(self, nonce):
        frappe.db.rollback()
        return frappe.db.sql(f"SELECT COUNT(*) FROM `{NONCE_TABLE}` WHERE nonce = %s", (nonce,))[0][0]

    def test_01_table_install_step_and_jobs_exist(self):
        self.assertTrue(frappe.db.sql(f"SHOW TABLES LIKE '{NONCE_TABLE}'"))
        self.assertIn("change_engine.api.act_as_hook.enforce_act_as", frappe.get_hooks("before_request"))
        for method in ("change_engine.api.act_as_hook.send_held_alerts", "change_engine.api.act_as_hook.delete_spent_nonces"):
            with self.subTest(method=method):
                self.assertTrue(frappe.db.exists("Scheduled Job Type", {"method": method}))
        self.assertTrue(self.tenant, "the site carries its tenant_id")

    def _footprint(self):
        frappe.db.rollback()
        user = frappe.db.get_value("User", self.user, ["last_active", "last_login", "modified"])
        return (user, frappe.db.sql("SELECT COUNT(*) FROM `tabSessions`")[0][0],
                frappe.db.sql(f"SELECT COUNT(*) FROM `{NONCE_TABLE}`")[0][0])

    def test_02_accepted_proof_answers_the_refusal_form_on_the_wire(self):
        header, nonce = self.mint()
        user, sessions, nonces = self._footprint()
        status, lines, body, closed_after = self.raw(header)
        self.assertEqual(status, "HTTP/1.1 200 OK", body[:200])
        # the method's own object, no {"message": ...} wrapper; since 7c the real lease store gives a slot and the
        # reader, as the shadow user, finds no such receipt
        self.assertEqual(body, b'{"code": "document_not_available"}')
        self.assertEqual(self.values(lines, "Content-Length"), [str(len(body))])
        self.assertEqual(self.values(lines, "Transfer-Encoding"), [])
        self.assertEqual(self.values(lines, "Content-Type"), ["application/json"])
        self.assertEqual([v for v in lines if v.lower().startswith("x-document-")], [])
        self.assertLess(closed_after, 2.0, "the engine closes right after the last byte")
        self.assertEqual(self.nonce_rows(nonce), 1)
        cookies = self.values(lines, "Set-Cookie")
        for cookie in cookies:
            self.assertFalse(cookie.startswith("sid=") and not cookie.startswith("sid=Guest"), "no live session cookie")
        self.assertIn("user_id=Guest; Path=/; SameSite=Lax", cookies)  # the engine answered as Guest
        self.assertEqual(self._footprint(), (user, sessions, nonces + 1))  # only the nonce was committed

    def test_03_same_proof_many_times_at_once_is_accepted_once(self):
        header, nonce = self.mint()
        before = self.log_offset()
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda _: self.raw(header), range(8)))
        statuses = sorted(r[0] for r in results)
        self.assertEqual(statuses.count("HTTP/1.1 200 OK"), 1, statuses)
        self.assertEqual(statuses.count("HTTP/1.1 404 NOT FOUND"), 7, statuses)
        self.assertEqual(self.nonce_rows(nonce), 1)
        text = self.alert_text_since(before)  # one line per reason and minute: the label, not the count
        self.assertIn('"reason": "nonce"', text)  # the database said the key is taken (MariaDB 1062)
        self.assertNotIn('"reason": "nonce_store"', text)

    def test_04_refusals_are_the_bare_404_and_alerted(self):
        log = os.path.abspath(frappe.get_site_path("logs", "act_as_alert.log"))
        before = os.path.getsize(log) if os.path.exists(log) else 0
        cases = {
            "stamp": self.mint()[0][:-4] + "AAAA",
            "site": self.mint(site="t-other-1.localhost")[0],
            "time": self.mint(issued="1000", expires="1030")[0],
            "none": None,
        }
        for name, header in cases.items():
            with self.subTest(name):
                status, lines, body, _ = self.raw(header)
                self.assertTrue(status.startswith("HTTP/1.1 404"), status)
                self.assertEqual(body, b"Not Found")
        status, _, body, _ = self.raw(self.mint()[0], token="W" * 40)  # wrong internal token: no alert
        self.assertTrue(status.startswith("HTTP/1.1 404"))
        with open(log, encoding="utf-8") as handle:
            handle.seek(before)
            text = handle.read()
        self.assertIn('"alert": "act_as_refused"', text)
        self.assertIn(self._site, text)
        self.assertNotIn(self.member, text)

    def test_05_disabled_shadow_user_is_refused(self):
        frappe.db.set_value("User", self.user, "enabled", 0)
        frappe.db.commit()
        try:
            header, nonce = self.mint()
            status, _, body, _ = self.raw(header)
            self.assertTrue(status.startswith("HTTP/1.1 404"), status)
            self.assertEqual(body, b"Not Found")
            self.assertEqual(self.nonce_rows(nonce), 1)  # spent before the user check
        finally:
            frappe.db.set_value("User", self.user, "enabled", 1)
            frappe.db.commit()

    def test_06_a_key_in_the_shared_file_refuses_every_proof(self):
        shared_path = os.path.join(frappe.local.sites_path, "common_site_config.json")
        with open(shared_path, encoding="utf-8") as handle:
            self.assertNotIn(act_as.CONF_KEY, json.load(handle), "the bench starts without a shared key")
        self.addCleanup(self.write_shared, lambda conf: conf.pop(act_as.CONF_KEY, None))
        other = {"current": {"id": "shared-1", "key": secrets.token_bytes(32).hex()}}
        self.write_shared(lambda conf: conf.__setitem__(act_as.CONF_KEY, other))
        before = self.log_offset()
        header, nonce = self.mint()  # stamped with this site's own key, which alone would be accepted
        status, _, body, _ = self.raw(header)
        self.assertTrue(status.startswith("HTTP/1.1 404"), status)
        self.assertEqual(body, b"Not Found")
        self.assertEqual(self.nonce_rows(nonce), 0)  # refused before the nonce is spent
        self.assertIn('"reason": "key_config"', self.alert_text_since(before))
        self.write_shared(lambda conf: conf.pop(act_as.CONF_KEY, None))
        header, nonce = self.mint()
        status, _, body, _ = self.raw(header)
        self.assertEqual(status, "HTTP/1.1 200 OK", body[:200])  # the shared entry alone caused the refusal
        self.assertEqual(self.nonce_rows(nonce), 1)


if __name__ == "__main__":
    unittest.main()
