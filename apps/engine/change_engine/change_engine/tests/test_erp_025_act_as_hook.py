"""ERP-025 slice 7b part 1: the act-as proof, the S09 key loading, the spent-proof table, the hook and the method.

Offline: the engine is a stand-in, so these tests prove the checks and their order, not the engine image (the
real-engine tests of contracts/document-routes.md section 6 are part 2). Every refusal is the same 404, so each test
also asserts the internal reason the alert carries: a test that only saw the 404 could pass on the wrong check.
"""
from __future__ import annotations

import ast
import base64
import hashlib
import hmac
import json
import os
import pathlib
import struct
import subprocess
import sys
import types
import unittest
from unittest import mock

from werkzeug.datastructures import Headers
from werkzeug.exceptions import NotFound

from change_engine.api import act_as
from change_engine.api import act_as_hook as hook
from change_engine.api import route_guard as rg
from change_engine.adapter.frappe_backend import enabled_shadow_user, shadow_user_email

HERE = pathlib.Path(__file__).resolve().parent
PKG = HERE.parent
VECTOR = json.loads((HERE / "erp_025_act_as_vector.json").read_text(encoding="utf-8"))
IDS = json.loads((HERE / "erp_025_document_ids.json").read_text(encoding="utf-8"))
TOKEN = "T" * 40
REAL_KEY = bytes(range(100, 132))
NOW = 1798000010
SITE, TENANT, MEMBER = "t-vector-1.localhost", "t_vector_1", "m_Vector0001"
BODY = b'{"kind":"payment_receipt","name":"ACC-PAY-2026-00001"}'


def _items(**over):
    base = dict(VERSION=act_as.VERSION, key_id="live-1", principal="human", site=SITE, tenant=TENANT,
                member=MEMBER, method=act_as.METHOD, kind="payment_receipt",
                digest=hashlib.sha256(over.pop("body", BODY)).hexdigest(), audit="aud_01KDQ0V3C70R00000000000001",
                session="sV3ct0r_session-01", issued="1798000000", expires="1798000030",
                nonce="00112233445566778899aabbccddeeff")
    base.update(over)
    return list(base.values())


def _pack(items):
    return b"".join(struct.pack(">I", len(i.encode())) + i.encode() for i in items)


def _header(payload, key=REAL_KEY, stamp=None):
    stamp = hmac.new(key, payload, hashlib.sha256).digest() if stamp is None else stamp
    return "v1." + base64.urlsafe_b64encode(payload + stamp).rstrip(b"=").decode()


def mint(key=REAL_KEY, body=BODY, **over):
    return _header(_pack(_items(body=body, **over)), key)


def verify(header, body=BODY, now=NOW, keys=None, site=SITE, tenant=TENANT):
    headers = header if isinstance(header, list) else [header]
    return act_as.verify(headers, site=site, tenant=tenant, body=body, keys=keys or {"live-1": REAL_KEY}, now=now)


class VectorTests(unittest.TestCase):
    def test_vector_byte_for_byte(self):
        """Built here with struct, not with act_as.encode_items: the vector cannot agree with the code by construction."""
        key = bytes.fromhex(VECTOR["key_hex"])
        payload = _pack(VECTOR["items"])
        self.assertEqual(payload.hex(), VECTOR["payload_hex"])
        self.assertEqual(payload, act_as.encode_items(VECTOR["items"]))
        self.assertEqual(hmac.new(key, payload, hashlib.sha256).hexdigest(), VECTOR["stamp_hex"])
        self.assertEqual(_header(payload, key), VECTOR["header"])
        self.assertEqual(VECTOR["items"][8], hashlib.sha256(VECTOR["body"].encode()).hexdigest())
        self.assertEqual(VECTOR["body"], json.dumps(json.loads(VECTOR["body"]), sort_keys=True, separators=(",", ":")))
        proof = act_as.verify([VECTOR["header"]], site=VECTOR["items"][3], tenant=VECTOR["items"][4],
                              body=VECTOR["body"].encode(), keys={VECTOR["key_id"]: key}, now=VECTOR["now"])
        self.assertEqual((proof.member_ref, proof.nonce, proof.expires_at), (VECTOR["items"][5], VECTOR["items"][13], 1798000030))
        self.assertLessEqual(len(VECTOR["header"]), act_as.MAX_HEADER)

    def test_version_item_carries_its_length(self):
        self.assertEqual(bytes.fromhex(VECTOR["payload_hex"])[:4], struct.pack(">I", len(act_as.VERSION)))

    def test_public_test_key_is_refused_by_value(self):
        self.assertEqual(hashlib.sha256(bytes.fromhex(VECTOR["key_hex"])).hexdigest(), act_as.PUBLIC_TEST_KEY_SHA256)
        test = {"id": "test-1", "key": VECTOR["key_hex"]}
        real = {"id": "live-1", "key": REAL_KEY.hex()}
        for conf in ({"current": test}, {"current": real, "previous": test, "rotated_at": NOW}):
            with self.subTest(conf=list(conf)), self.assertRaises(act_as.Refused) as caught:
                act_as.load_keys({"act_as_keys": conf}, NOW)
            self.assertEqual(caught.exception.reason, "key_config")


class ProofTests(unittest.TestCase):
    def refused(self, reason, header, **kw):
        with self.assertRaises(act_as.Refused) as caught:
            verify(header, **kw)
        self.assertEqual(caught.exception.reason, reason)

    def test_accepted(self):
        proof = verify(mint())
        self.assertEqual((proof.site, proof.tenant, proof.member_ref, proof.kind), (SITE, TENANT, MEMBER, "payment_receipt"))

    def test_header_form(self):
        good = mint()
        self.refused("header", [])
        self.refused("header", [good, good])
        self.refused("header", good + "=")  # padded
        self.refused("header", good + "A")  # a length no encoding produces, or trailing bits
        self.refused("header", "v2." + good[3:])
        self.refused("header", good.replace("v1.", "V1."))
        self.refused("header", good + "," + good)
        self.refused("header", "v1." + "A" * 1100)

    def test_non_canonical_base64url(self):
        good = next(h for h in (mint(session="s" * n) for n in range(1, 4)) if len(h[3:]) % 4 in (2, 3))
        body = good[3:]
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        last = alphabet.index(body[-1])
        unused = {2: 0b1111, 3: 0b11}[len(body) % 4]  # bits the last character carries beyond the bytes
        self.assertEqual(last & unused, 0)
        self.refused("header", "v1." + body[:-1] + alphabet[last | 1])

    def test_item_framing(self):
        items = _items()
        self.refused("items", _header(_pack(items) + b"\x00"))  # a byte left before the stamp, re-signed
        self.refused("items", _header(_pack(items[:13])))
        self.refused("items", _header(_pack(items + ["x"])))
        payload = _pack(items)
        self.refused("items", _header(struct.pack(">I", len(act_as.VERSION) + 1) + payload[4:]))  # prefix too long
        shorter = struct.pack(">I", len(act_as.VERSION) - 1) + payload[4:]
        self.assertRaises(act_as.Refused, verify, _header(shorter))  # prefix too short
        self.refused("items", "v1." + base64.urlsafe_b64encode(b"\x00" * 32).rstrip(b"=").decode())

    def test_version_principal_key_and_stamp(self):
        self.refused("version", mint(VERSION="seshna.engine_act_as.v2"))
        self.refused("principal", mint(principal="agent"))
        self.refused("key_unknown", mint(key_id="live-2"))
        self.refused("stamp", mint(key=bytes(32)))
        self.refused("format", mint(member="m_short"))
        self.refused("format", mint(issued="01798000000"))
        self.refused("format", mint(audit="aud_81KDQ0V3C70R00000000000001"))

    def test_one_byte_changed_in_each_item_with_the_original_stamp(self):
        items = _items()
        stamp = hmac.new(REAL_KEY, _pack(items), hashlib.sha256).digest()
        for index in range(14):
            with self.subTest(item=index):
                changed = list(items)
                text = changed[index]
                changed[index] = text[:-1] + ("0" if text[-1] != "0" else "1")
                with self.assertRaises(act_as.Refused):
                    verify(_header(_pack(changed), stamp=stamp))

    def test_context_bindings_re_signed(self):
        self.refused("site", mint(site="t-other-1.localhost"))
        self.refused("tenant", mint(tenant="t_other_1"))
        self.refused("method", mint(method="render_document_pdf_as_membe"))
        self.refused("digest", mint(), body=b'{"kind":"payment_receipt","name":"ACC-PAY-2026-00002"}')
        self.refused("kind", mint(kind="customer_statement"))
        tax = b'{"kind":"tax_invoice","name":"X"}'
        self.refused("kind", mint(kind="tax_invoice", body=tax), body=tax)
        twice = b'{"kind":"payment_receipt","kind":"payment_receipt","name":"X"}'
        self.refused("kind", mint(body=twice), body=twice)
        for bad in (b"[]", b'{"kind":1}', b"\xff", b"{"):
            self.refused("kind", mint(body=bad), body=bad)

    def test_times(self):
        self.refused("time", mint(expires="1798000031"))
        self.refused("time", mint(expires="1798000000"))
        self.refused("time", mint(expires="1797999999"))
        header = mint()
        verify(header, now=1798000000 - 5)
        verify(header, now=1798000030 + 5)
        self.refused("time", header, now=1798000000 - 6)
        self.refused("time", header, now=1798000030 + 6)

    def test_life_not_above_zero_with_now_inside_the_window(self):
        """#1157 L1: only the `0 <` guard refuses these; the clock window alone would accept them."""
        self.refused("time", mint(expires="1798000000"), now=1798000000)  # expires-at equal to issued-at
        self.refused("time", mint(expires="1797999999"), now=1798000000)  # expires-at before issued-at
        verify(mint(expires="1798000001"), now=1798000000)  # one second of life is accepted


class KeyLoadingTests(unittest.TestCase):
    CUR = {"id": "live-2", "key": bytes(range(1, 33)).hex()}
    PREV = {"id": "live-1", "key": REAL_KEY.hex()}

    def load(self, entry, now=NOW):
        return act_as.load_keys({} if entry is None else {"act_as_keys": entry}, now)

    def test_current_only(self):
        self.assertEqual(self.load({"current": self.CUR}), {"live-2": bytes(range(1, 33))})

    def test_previous_counts_for_one_hour(self):
        entry = {"current": self.CUR, "previous": self.PREV, "rotated_at": NOW}
        self.assertEqual(set(self.load(entry, NOW)), {"live-1", "live-2"})
        self.assertEqual(set(self.load(entry, NOW + 3600)), {"live-1", "live-2"})
        self.assertEqual(set(self.load(entry, NOW + 3601)), {"live-2"})
        self.assertEqual(act_as.PREVIOUS_KEY_SECONDS, 3600)

    def test_fails_closed(self):
        bad_hex = dict(self.CUR, key=self.CUR["key"].upper())
        cases = {
            "no key": None, "not a mapping": "x", "empty": {}, "extra key": {"current": self.CUR, "x": 1},
            "previous without time": {"current": self.CUR, "previous": self.PREV},
            "damaged key": {"current": bad_hex}, "short key": {"current": dict(self.CUR, key="ab" * 31)},
            "bad id": {"current": dict(self.CUR, id="Live 2")}, "extra field": {"current": dict(self.CUR, x=1)},
            "two keys one id": {"current": self.CUR, "previous": dict(self.PREV, id="live-2"), "rotated_at": NOW},
            "one key twice": {"current": self.CUR, "previous": dict(self.PREV, key=self.CUR["key"]), "rotated_at": NOW},
            "time not int": {"current": self.CUR, "previous": self.PREV, "rotated_at": True},
            "time negative": {"current": self.CUR, "previous": self.PREV, "rotated_at": -1},
            "clock before rotation": {"current": self.CUR, "previous": self.PREV, "rotated_at": NOW + 1},
        }
        for name, entry in cases.items():
            with self.subTest(name), self.assertRaises(act_as.Refused) as caught:
                self.load(entry)
            self.assertEqual(caught.exception.reason, "key_config")


class DuplicateEntry(Exception):
    """Shaped like the driver's error for a taken primary key (MariaDB 1062)."""

    def __init__(self):
        super().__init__(1062, "Duplicate entry for key 'PRIMARY'")


class FakeDB:
    @staticmethod
    def is_duplicate_entry(exc):  # the engine's own test (frappe.database.mariadb.database)
        return bool(exc.args) and exc.args[0] == 1062

    def __init__(self, calls, users=None):
        self.calls, self.rows, self.fail = calls, {}, None
        self.users = {shadow_user_email(MEMBER): 1} if users is None else users

    def rollback(self):
        self.calls.append("rollback")
        self.pending = None

    def commit(self):
        self.calls.append("commit")
        if getattr(self, "pending", None):
            self.rows.update([self.pending])
            self.pending = None

    def sql(self, query, values=None):
        self.calls.append("sql")
        if self.fail:
            raise self.fail
        if query.startswith("INSERT"):
            if values[0] in self.rows:
                raise DuplicateEntry()
            self.pending = (values[0], values[1])

    def exists(self, doctype, name):
        return name in self.users

    def get_value(self, doctype, name, field):
        return self.users[name]


class FakeCache:
    def __init__(self):
        self.data, self.down = {}, False

    def make_key(self, key):
        return "site|" + key

    def incr(self, key):
        if self.down:
            raise ConnectionError("down")
        self.data[key] = self.data.get(key, 0) + 1
        return self.data[key]

    def expire(self, key, seconds):
        pass

    def get(self, key):
        return self.data.get(key)

    def delete(self, key):
        self.data.pop(key, None)


class EngineCase(unittest.TestCase):
    """A stand-in engine on the one route: valid token, Guest, the site's tenant and key."""

    def setUp(self):
        self.calls, self.alerts, self.logs = [], [], []
        self.db = FakeDB(self.calls)
        self.cache = FakeCache()
        self.conf = {"tenant_id": TENANT, "act_as_keys": {"current": {"id": "live-1", "key": REAL_KEY.hex()}}}
        session = types.SimpleNamespace(user="Guest")

        def set_user(user):
            self.calls.append(("set_user", user))
            session.user = user

        self.levels = []
        logger = lambda name, **kw: types.SimpleNamespace(  # noqa: E731
            error=lambda msg: self.alerts.append(json.loads(msg)), info=lambda msg: self.logs.append(json.loads(msg)),
            setLevel=self.levels.append)
        self.frappe = types.SimpleNamespace(
            local=types.SimpleNamespace(site=SITE, conf=self.conf, request=None), conf=self.conf, session=session, db=self.db,
            flags=types.SimpleNamespace(read_only=False), set_user=set_user, logger=logger, cache=self.cache,
            get_common_site_config=lambda: self.shared)
        self.shared = {}
        patches = [mock.patch.object(hook, "frappe", self.frappe), mock.patch("time.time", return_value=NOW),
                   mock.patch.dict("os.environ", {rg.TOKEN_ENV: TOKEN}),
                   mock.patch("change_engine.adapter.record_events.frappe", self.frappe, create=True)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def request(self, header=None, body=BODY, path=hook.PATH, method="POST", query=b"", **extra):
        headers = Headers({rg.TOKEN_HEADER: TOKEN, "Content-Type": "application/json",
                           "Content-Length": str(len(body))})
        for value in ([mint()] if header is None else header):
            headers.add(act_as.HEADER, value)
        for name, value in extra.items():
            if value is None:
                headers.remove(name.replace("_", "-"))
            else:
                headers[name.replace("_", "-")] = value
        self.frappe.local.request = types.SimpleNamespace(path=path, method=method, headers=headers,
                                                          query_string=query, get_data=lambda cache=True: body)

    def run_hook(self):
        hook.enforce_act_as()

    def refused(self, reason, alert=True):
        with self.assertRaises(NotFound) as caught:
            self.run_hook()
        self.assertEqual(caught.exception.response.status_code, 404)
        self.assertEqual(caught.exception.response.get_data(), b"Not Found")
        self.assertEqual([a["reason"] for a in self.alerts], [reason] if alert else [])
        self.assertEqual(self.frappe.session.user, "Guest")
        self.assertIsNone(getattr(self.frappe.local, "act_as_user", None))


class HookTests(EngineCase):
    def test_accepted_sets_the_shadow_user_after_the_nonce_commit(self):
        self.request()
        self.run_hook()
        user = shadow_user_email(MEMBER)
        self.assertEqual(self.frappe.session.user, user)
        self.assertEqual(self.frappe.local.act_as_user, user)
        self.assertEqual(self.calls, ["rollback", "sql", "commit", ("set_user", user)])
        self.assertEqual(self.db.rows, {"00112233445566778899aabbccddeeff": 1798000030})
        self.assertEqual(self.alerts, [])

    def test_other_paths_are_left_alone(self):
        self.request(path=rg.METHOD_PREFIX + "apply_configuration_change")
        self.assertIsNone(self.run_hook())
        self.assertEqual((self.calls, self.frappe.session.user), ([], "Guest"))

    def test_wrong_or_missing_internal_token_raises_no_alert(self):
        for token in (None, "U" * 40):
            with self.subTest(token=token):
                self.request(X_Internal_Token=token)
                self.refused(None, alert=False)
        self.assertEqual(self.db.rows, {})

    def test_request_form(self):
        cases = {
            "query string": dict(query=b"a=1"),
            "charset": dict(Content_Type="application/json; charset=utf-8"),
            "form": dict(Content_Type="application/x-www-form-urlencoded"),
            "authorization": dict(Authorization="token a:b"), "cookie": dict(Cookie="sid=x"),
            "site header": dict(X_Frappe_Site_Name=SITE), "no length": dict(Content_Length=None),
            "length differs": dict(Content_Length="10"),
            "body over 4 KiB": dict(body=b'{"kind":"payment_receipt","name":"' + b"x" * 4096 + b'"}'),
        }
        for name, kw in cases.items():
            with self.subTest(name):
                self.alerts.clear()
                self.cache.data.clear()
                self.request(**kw)
                self.refused("request")
        self.assertEqual(self.db.rows, {})

    def test_other_http_method_is_the_route_guards_refusal(self):
        self.request(method="GET")
        self.refused(None, alert=False)
        with self.assertRaises(act_as.Refused) as caught:  # the hook's own check behind the route guard's
            hook._request_checks(self.frappe.local.request)
        self.assertEqual(caught.exception.reason, "request")

    def test_alert_fault_keeps_the_one_404(self):
        self.request(header=[])
        with mock.patch.object(hook, "_send", side_effect=OSError("log file")):
            with self.assertRaises(NotFound):
                self.run_hook()

    def test_non_guest_incoming_user(self):
        self.frappe.session.user = "someone@example.invalid"
        self.request()
        with self.assertRaises(NotFound):
            self.run_hook()
        self.assertEqual([a["reason"] for a in self.alerts], ["request"])
        self.assertEqual(self.db.rows, {})

    def test_no_or_two_proofs(self):
        self.request(header=[])
        self.refused("header")
        self.alerts.clear()
        self.cache.data.clear()
        self.request(header=[mint(), mint()])
        self.refused("header")

    def test_site_without_a_key_and_public_test_key(self):
        del self.conf["act_as_keys"]
        self.request()
        self.refused("key_config")
        self.alerts.clear()
        self.cache.data.clear()
        self.request(header=[])  # the proof's form is checked before the keys are loaded (contract section 4 order)
        self.refused("header")
        self.alerts.clear()
        self.cache.data.clear()
        self.conf["act_as_keys"] = {"current": {"id": "live-1", "key": VECTOR["key_hex"]}}
        self.request(header=[mint(key=bytes.fromhex(VECTOR["key_hex"]))])
        self.refused("key_config")

    def test_key_in_the_file_every_site_shares_is_refused(self):
        """#1157 L7: a key in the shared file would verify on every site; refused even beside the site's own entry."""
        self.shared = {"act_as_keys": self.conf["act_as_keys"]}
        self.request()
        self.refused("key_config")
        self.alerts.clear()
        self.cache.data.clear()
        self.frappe.get_common_site_config = mock.Mock(side_effect=OSError("unreadable"))
        self.request()
        self.refused("error")
        self.assertEqual(self.db.rows, {})

    def test_site_tenant_missing(self):
        del self.conf["tenant_id"]
        self.request()
        self.refused("tenant")

    def test_replay_and_replay_on_a_second_process(self):
        """One site database for every process: a second hook run (a new request object) sees the committed row."""
        header = mint()
        self.request(header=[header])
        self.run_hook()
        self.frappe.session.user = "Guest"
        self.request(header=[header])
        self.refused("nonce")
        self.assertEqual(len(self.db.rows), 1)

    def test_used_at_the_first_second_and_replayed_at_the_last(self):
        header = mint()
        with mock.patch("time.time", return_value=1798000000 - 5):
            self.request(header=[header])
            self.run_hook()
        self.frappe.session.user = "Guest"
        with mock.patch("time.time", return_value=1798000030 + 5):
            self.request(header=[header])
            self.refused("nonce")

    def test_nonce_insert_failing(self):
        for name, setup in {
            "database error": lambda: setattr(self.db, "fail", RuntimeError("gone")),
            "read-only flag": lambda: setattr(self.frappe.flags, "read_only", True),
            "maintenance": lambda: self.conf.__setitem__("maintenance_mode", 1),
            "read-only conf": lambda: self.conf.__setitem__("read_only", 1),
            "missing table": lambda: setattr(self.db, "fail", RuntimeError(1146, "Table doesn't exist")),
            "duplicate test fails": lambda: (setattr(self.db, "fail", DuplicateEntry()),
                                             setattr(self.db, "is_duplicate_entry", mock.Mock(side_effect=TypeError))),
        }.items():
            with self.subTest(name):
                self.setUp()
                setup()
                self.request()
                self.refused("nonce_store")  # #1157 L4: told apart from a replay, same 404
                self.assertEqual(self.db.rows, {})

    def test_replay_is_its_own_reason(self):
        self.db.fail = DuplicateEntry()
        self.request()
        self.refused("nonce")

    def test_shadow_user_missing_disabled_or_reserved(self):
        email = shadow_user_email(MEMBER)
        for name, users in {"missing": {}, "disabled": {email: 0}}.items():
            with self.subTest(name):
                self.setUp()
                self.db.users = users
                self.request()
                self.refused("shadow_user")
                # #1157 L2 (H14): the nonce is spent before the user check, so a refused proof cannot be sent again
                self.assertEqual(self.db.rows, {"00112233445566778899aabbccddeeff": 1798000030})
                self.db.users = {email: 1}
                self.alerts.clear()
                self.cache.data.clear()
                self.request()
                self.refused("nonce")
        for reserved in ("Administrator", "Guest"):
            with self.subTest(reserved):
                self.setUp()
                self.request()
                with mock.patch("change_engine.adapter.frappe_backend.enabled_shadow_user", return_value=reserved):
                    self.refused("shadow_user")

    def test_unexpected_fault_is_the_404_with_an_alert(self):
        self.request()
        with mock.patch.object(act_as, "verify", side_effect=KeyError("x")):
            self.refused("error")

    def test_alert_holds_no_proof_value(self):
        self.request(header=[mint(site="t-other-1.localhost")])
        self.refused("site")
        text = json.dumps(self.alerts)
        for secret in (MEMBER, "00112233445566778899aabbccddeeff", "aud_01KDQ0V3C70R", "sV3ct0r", "t-other-1"):
            self.assertNotIn(secret, text)
        self.assertEqual(self.alerts, [{"alert": "act_as_refused", "reason": "site", "site": SITE}])


class AlertLimiterTests(EngineCase):
    def refuse_once(self):
        self.request(header=[mint(key=bytes(32))])
        with self.assertRaises(NotFound):
            self.run_hook()

    def test_one_alert_a_minute_then_the_count_at_the_end_of_the_minute(self):
        for _ in range(3):
            self.refuse_once()
        self.assertEqual(len(self.alerts), 1)
        hook.send_held_alerts()  # same minute: nothing ended yet
        self.assertEqual(len(self.alerts), 1)
        with mock.patch("time.time", return_value=NOW + 60):
            hook.send_held_alerts()
            hook.send_held_alerts()  # sent once
        self.assertEqual(self.alerts[1:], [{"alert": "act_as_refused", "reason": "stamp", "site": SITE, "held_back": 2}])

    def test_store_down_sends_every_alert(self):
        self.cache.down = True
        for _ in range(3):
            self.refuse_once()
        self.assertEqual([a["reason"] for a in self.alerts], ["stamp"] * 3)

    def test_unknown_reason_is_sent_as_error(self):
        hook.raise_alert("free text")
        self.assertEqual(self.alerts[0]["reason"], "error")


class MethodTests(EngineCase):
    def accepted(self):
        self.request()
        self.run_hook()
        self.calls.clear()

    def test_answers_other_in_the_refusal_form_and_ends_as_guest(self):
        self.accepted()
        response = hook.render_document_pdf_as_member()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(), b'{"code": "other"}')
        self.assertEqual(sorted(response.headers.items()),
                         [("Content-Length", "17"), ("Content-Type", "application/json")])
        self.assertEqual(self.calls, ["rollback", ("set_user", "Guest")])
        self.assertEqual(self.frappe.session.user, "Guest")
        self.assertIsNone(self.frappe.local.act_as_user)
        self.assertEqual(self.logs, [{"method": act_as.METHOD, "outcome": "other",
                                      "audit_id": "aud_01KDQ0V3C70R00000000000001"}])
        self.assertEqual(self.levels, [20])  # INFO: the default ERROR level would drop the outcome line
        self.assertEqual(list(self.db.rows), ["00112233445566778899aabbccddeeff"])  # only the nonce was committed

    def test_the_whitelisted_wrapper_returns_the_method_answer(self):
        """#1157 N3: the engine dispatches the thin wrapper in `endpoints`, which imports the hook when called."""
        from change_engine.api import endpoints

        self.accepted()
        self.assertIsNot(endpoints.render_document_pdf_as_member, hook.render_document_pdf_as_member)
        response = endpoints.render_document_pdf_as_member()
        self.assertIsNotNone(response)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(), b'{"code": "other"}')
        self.assertEqual(self.frappe.session.user, "Guest")
        self.assertEqual([entry["outcome"] for entry in self.logs], ["other"])

    def test_without_an_accepted_proof_or_with_a_switched_user(self):
        with self.assertRaises(NotFound):
            hook.render_document_pdf_as_member()
        self.assertEqual([a["reason"] for a in self.alerts], ["request"])  # #1157 L3: no bare 404 without an alert
        self.alerts.clear()
        self.cache.data.clear()
        self.accepted()
        self.frappe.session.user = "Administrator"
        with self.assertRaises(NotFound):
            hook.render_document_pdf_as_member()
        self.assertEqual([a["reason"] for a in self.alerts], ["switched_user"])

    def test_failing_rollback_still_restores_guest(self):
        self.accepted()
        self.db.rollback = mock.Mock(side_effect=RuntimeError("db"))
        with self.assertRaises(RuntimeError):
            hook.render_document_pdf_as_member()
        self.assertEqual(self.frappe.session.user, "Guest")

    def test_failing_restore_of_guest_gives_no_bytes(self):
        self.accepted()
        self.frappe.set_user = mock.Mock(side_effect=RuntimeError("x"))
        with self.assertRaises(RuntimeError):
            hook.render_document_pdf_as_member()

    def test_refusal_form_only_carries_listed_codes(self):
        self.assertEqual(hook.refusal("receipt_not_posted").get_data(), b'{"code": "receipt_not_posted"}')
        self.assertEqual(hook.refusal("statement_report_failed").get_data(), b'{"code": "other"}')
        self.assertLessEqual(max(len(hook.refusal(c).get_data()) for c in hook.PASSED_ON), 256)


def _raised_codes():
    """Every code literal the four readers can raise, read with ast (contract section 3: exactly one row each)."""
    classes = {"DocumentReadRefused", "PaymentReceiptRefused", "StatementRefused"}
    codes = set()
    for name in ("document_reader", "payment_receipt", "customer_statement", "document_labels"):
        tree = ast.parse((PKG / "print_formats" / f"{name}.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in classes
                    and node.args and isinstance(node.args[0], ast.Constant)):
                codes.add(node.args[0].value)
            if isinstance(node, ast.Assign) and any(getattr(t, "id", None) in (
                    "code", "_NOT_AVAILABLE", "OTHER_ACCOUNT", "FINANCE_BOOK", "OPENING_IN_PERIOD")
                                                    for t in node.targets) and isinstance(node.value, ast.Constant):
                codes.add(node.value.value)
    return codes


class CodeTableTests(unittest.TestCase):
    def test_every_reader_code_is_in_exactly_one_row(self):
        codes = _raised_codes()
        self.assertGreater(len(codes), 40)
        self.assertFalse(set(hook.PASSED_ON) & set(hook.AS_OTHER))
        for code in sorted(codes):
            with self.subTest(code=code):
                self.assertEqual((code in hook.PASSED_ON) + (code in hook.AS_OTHER), 1)

    def test_answer_code(self):
        from change_engine.print_formats.document_labels import UnreviewedArabicLabelError
        from change_engine.print_formats.document_reader import DocumentReadRefused
        from change_engine.print_formats.payment_receipt import PaymentReceiptRefused

        self.assertEqual(hook.answer_code(DocumentReadRefused("document_not_available", "x")), "document_not_available")
        self.assertEqual(hook.answer_code(PaymentReceiptRefused("receipt_invalid", "x")), "receipt_invalid")
        self.assertEqual(hook.answer_code(UnreviewedArabicLabelError("k")), "unreviewed_arabic_label")
        self.assertEqual(hook.answer_code(DocumentReadRefused("document_pdf_failed", "x")), "other")
        self.assertEqual(hook.answer_code(DocumentReadRefused("new_code", "x")), "other")
        bogus = ValueError("x")
        bogus.code = "document_not_available"
        self.assertEqual(hook.answer_code(bogus), "other")

    # Codes the engine hands back that the contract adds in its next minor version (written for Eldon's side; card 25
    # A, and #1221 review Low 2 and Medium 2). Take each code out of this set in the same change that adds it to the
    # contract: the test fails while the set holds a code the contract lists (#1221 review, Low 9).
    AWAITING_CONTRACT = {"statement_entries_on_other_account", "statement_finance_book_entry",
                         "statement_opening_entry_in_period"}

    def test_codes_match_the_contract_hand_back_list(self):
        text = (PKG.parents[3] / "contracts" / "document-routes.md").read_text(encoding="utf-8")
        hand_back = text[text.index("**Refused after an accepted proof:**"):text.index("**Proof refused**")]
        for code in hook.PASSED_ON:
            with self.subTest(code=code):
                if code in self.AWAITING_CONTRACT:
                    self.assertNotIn(code, text)  # listed now: take it out of the set
                else:
                    self.assertIn(code, text)
        self.assertLessEqual(self.AWAITING_CONTRACT, set(hook.PASSED_ON))
        for code in ("document_not_available", "document_request_invalid", "document_kind_unsupported",
                     "statement_rows_may_be_hidden", "document_render_limit", "unreviewed_arabic_label"):
            self.assertIn(code, hand_back)
            self.assertIn(code, hook.PASSED_ON)  # #1157 L2 (H33): the contract's list is in the table, too
        # The list's counted parts: the four 422 reader codes and the fourteen `receipt_*` codes of section 3.
        listed = [c for c in hook.PASSED_ON if c not in self.AWAITING_CONTRACT]
        reader_codes = len(listed) - 4 - 14 - 2
        self.assertIn(reader_codes, (4, 5, 6, 7))
        self.assertIn(f"the {('four', 'five', 'six', 'seven')[reader_codes - 4]} 422 reader codes, the fourteen "
                      "`receipt_*` codes", hand_back)
        self.assertEqual(len([c for c in hook.PASSED_ON if c.startswith("receipt_")]), 14)
        self.assertEqual(len(hook.PASSED_ON), 7 + 4 + 14 + 2)

    def test_kinds_match_the_reader(self):
        from change_engine.print_formats.document_reader import KINDS
        self.assertEqual(act_as.KINDS, KINDS)


class WiringTests(unittest.TestCase):
    def test_registered(self):
        from change_engine import hooks
        self.assertEqual(hooks.before_request[0], "change_engine.api.route_guard.enforce_internal_only")
        self.assertEqual(hooks.before_request[-1], "change_engine.api.act_as_hook.enforce_act_as")
        self.assertIn(act_as.METHOD, rg.ADAPTER_METHODS)
        self.assertTrue(rg.decide("POST", hook.PATH, TOKEN, TOKEN).allowed)
        self.assertFalse(rg.decide("GET", hook.PATH, TOKEN, TOKEN).allowed)
        self.assertIn("change_engine.api.act_as_hook.delete_spent_nonces", hooks.scheduler_events["daily"])
        self.assertEqual(hooks.scheduler_events["cron"]["* * * * *"], ["change_engine.api.act_as_hook.send_held_alerts"])
        patch = "change_engine.patches.erp_025_create_act_as_nonce_table"
        self.assertIn(patch, (PKG / "patches.txt").read_text().split())
        self.assertIn(patch + ".execute", hooks.after_install)
        self.assertNotIn(patch, hooks.never_skip_patches)  # a missing table refuses every proof; no migration stops

    def test_adapter_imports_without_werkzeug(self):
        """M1 of the #1157 review: services/studio loads the real adapter in a step with no werkzeug installed, and
        skips its tests when the import fails. A fresh process where any werkzeug import raises must still load it."""
        code = ("import sys\n"
                "sys.modules['werkzeug'] = None\n"
                "import change_engine.adapter, change_engine.adapter.harness, change_engine.api.endpoints\n"
                "assert callable(change_engine.api.endpoints.render_document_pdf_as_member)\n"
                "assert 'change_engine.api.act_as_hook' not in sys.modules\n")
        run = subprocess.run([sys.executable, "-c", code], cwd=str(PKG.parent), capture_output=True, text=True,
                             timeout=60, env=dict(os.environ, PYTHONPATH=str(PKG.parent)))
        self.assertEqual(run.returncode, 0, run.stderr[-2000:])

    def test_patch_creates_the_table_with_the_nonce_as_primary_key(self):
        from change_engine.patches import erp_025_create_act_as_nonce_table as patch
        ddl = []
        fake = types.SimpleNamespace(db=types.SimpleNamespace(sql_ddl=ddl.append))
        with mock.patch.dict("sys.modules", {"frappe": fake}):
            patch.execute()
        self.assertIn(f"CREATE TABLE IF NOT EXISTS `{hook.NONCE_TABLE}`", ddl[0])
        self.assertIn("nonce CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL PRIMARY KEY", ddl[0])

    def test_daily_job_uses_the_earlier_clock(self):
        sql = []
        fake = types.SimpleNamespace(db=types.SimpleNamespace(sql=lambda q, v: sql.append((q, v)), commit=lambda: None))
        with mock.patch.object(hook, "frappe", fake), mock.patch("time.time", return_value=NOW):
            hook.delete_spent_nonces()
        self.assertIn("LEAST(%(now)s, UNIX_TIMESTAMP()) - %(keep)s", sql[0][0])
        self.assertEqual(sql[0][1], {"now": NOW, "keep": 3600})


class SharedHelperTests(unittest.TestCase):
    def test_enabled_shadow_user(self):
        email = shadow_user_email(MEMBER)
        db = types.SimpleNamespace(exists=lambda d, n: n == email, get_value=lambda d, n, f: 1)
        self.assertEqual(enabled_shadow_user(db, MEMBER), email)
        self.assertIsNone(enabled_shadow_user(types.SimpleNamespace(exists=lambda d, n: n == email,
                                                                    get_value=lambda d, n, f: 0), MEMBER))
        self.assertIsNone(enabled_shadow_user(types.SimpleNamespace(exists=lambda d, n: False), MEMBER))
        self.assertIsNone(enabled_shadow_user(object(), MEMBER))

    def test_resolve_frappe_user_refuses_a_missing_or_disabled_user(self):
        """#1157 L6: the adapter path of the shared helper, and a malformed id failing before any site session."""
        import contextlib

        from change_engine.adapter.frappe_backend import FrappeBackendError, FrappeRuntimeBackend

        email, sessions = shadow_user_email(MEMBER), []
        users = {}
        db = types.SimpleNamespace(exists=lambda d, n: n in users, get_value=lambda d, n, f: users[n])

        @contextlib.contextmanager
        def site_session(tenant_id):
            sessions.append(tenant_id)
            yield types.SimpleNamespace(db=db), None

        backend = FrappeRuntimeBackend.__new__(FrappeRuntimeBackend)
        backend._site_session = site_session
        caller = {"onBehalfOf": {"kind": "user", "id": MEMBER}}
        for state in ({}, {email: 0}):
            users.clear()
            users.update(state)
            with self.subTest(users=state), self.assertRaises(FrappeBackendError) as caught:
                backend.resolve_frappe_user(TENANT, caller)
            self.assertEqual(caught.exception.code, "permission_denied")
        users[email] = 1
        self.assertEqual(backend.resolve_frappe_user(TENANT, caller), email)
        sessions.clear()
        with self.assertRaises(UnicodeEncodeError):
            backend.resolve_frappe_user(TENANT, {"onBehalfOf": {"kind": "user", "id": "m_\ud800"}})
        self.assertEqual(sessions, [])

    def test_resolve_frappe_user_calls_the_helper(self):
        tree = ast.parse((PKG / "adapter" / "frappe_backend.py").read_text(encoding="utf-8"))
        fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "resolve_frappe_user")
        called = {n.func.id for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        self.assertIn("enabled_shadow_user", called)


class SharedIdTextTests(unittest.TestCase):
    def test_id_texts(self):
        from change_engine.print_formats.document_text import DocumentTextError, clean_text
        self.assertTrue(any(len(t) == 140 for t in IDS["accepted"]))
        self.assertTrue(any(len(t) == 141 for t in IDS["refused"]))
        for text in IDS["accepted"]:
            with self.subTest(accepted=text):
                self.assertEqual(clean_text("id", text), text)
        for text in IDS["refused"]:
            with self.subTest(refused=ascii(text)):
                try:
                    self.assertNotEqual(clean_text("id", text), text)
                except DocumentTextError:
                    pass


if __name__ == "__main__":
    unittest.main()
