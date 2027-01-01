"""CE-SEC-005: live security regressions over real HTTP RPC against the pinned bench.

HTTP assertions go through the running Gunicorn worker (``/api/method/...``) with
the internal gateway credential and a user API token, exercising the route guard,
Frappe's request handling, session and whitelist dispatch. Same skip and
fail-closed rules as ``test_ce_sec_005_real_bench`` (``CE_SEC_005_REAL_BENCH=1``).
"""
from __future__ import annotations

import inspect
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional, Tuple

from change_engine.tests.live_sec_004_bench_attacks import (
    SEC021_CLEANUP_REFUSED,
    SEC021_CLEANUP_SUPPORTED,
    sec021_by_id_routes,
    sec021_count_routes,
    sec021_list_routes,
    sec021_more_by_id_routes,
    sec021_more_list_routes,
)
from change_engine.tests.test_ce_sec_005_real_bench import RealBenchTestCase

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

if frappe is not None:
    from change_engine.api import endpoints
    from change_engine.guarded_apply import rollback_engine
    from change_engine.guarded_apply.policy_enforcer import policy_catalog

METHOD = "change_engine.api.endpoints."
WORKFLOW_ROLE = "Accounts Manager"


class TestCeSec005LiveHttp(RealBenchTestCase):
    """CE-SEC-001..004 regressions through the live HTTP worker."""

    _tokens: Dict[str, str] = {}

    # ------------------------------------------------------------------ helpers
    @classmethod
    def _token_user(cls, label: str, role: str) -> str:
        if label in cls._tokens:
            return cls._tokens[label]
        email = f"ce005-{label}-{cls._run_tag}@example.invalid"
        user = frappe.get_doc(
            {
                "doctype": "User",
                "email": email,
                "first_name": f"CE005 {label}",
                "enabled": 1,
                "send_welcome_email": 0,
                "user_type": "System User",
                "roles": [{"role": role}],
            }
        ).insert(ignore_permissions=True)
        api_key = frappe.generate_hash(length=15)
        api_secret = frappe.generate_hash(length=15)
        user.api_key = api_key
        user.api_secret = api_secret
        user.save(ignore_permissions=True)
        frappe.db.commit()  # the HTTP worker is another process
        cls._tokens[label] = f"token {api_key}:{api_secret}"
        return cls._tokens[label]

    def _rpc(
        self, method: str, auth: Optional[str], *, with_internal_token: bool = True, **kwargs: Any
    ) -> Tuple[int, Dict[str, Any]]:
        """Send an adapter RPC with the gateway credential unless testing ingress denial."""
        port = os.environ.get("ENGINE_PORT", "8000")
        headers = {"Host": self._site, "Content-Type": "application/json", "Accept": "application/json"}
        if auth:
            headers["Authorization"] = auth
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/method/{method}",
            data=json.dumps(kwargs).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        if with_internal_token:
            req.add_unredirected_header("X-Internal-Token", os.environ["ENGINE_INTERNAL_TOKEN"])
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as err:
            body = err.read() or b"{}"
            try:
                return err.code, json.loads(body)
            except ValueError:
                return err.code, {"raw": body.decode("utf-8", "replace")[:500]}

    def _staff(self) -> str:
        return self._token_user("staff", "Sales User")

    def _admin(self) -> str:
        return self._token_user("sysmgr", "System Manager")

    def _assert_unauthorized(self, method: str, **kwargs: Any) -> Dict[str, Any]:
        for supplied in ({}, {"caller_roles": ["System Manager"]}, {"user_roles": ["System Manager"]}):
            status, body = self._rpc(METHOD + method, self._staff(), **kwargs, **supplied)
            self.assertEqual(status, 200, body)
            out = body["message"]
            self.assertEqual(out.get("disposition"), "UNAUTHORIZED_ROLE", out)
            self.assertIs(out["success"], False, out)
            # The roles the decision used are from the authenticated session.
            used = re.search(r"(?:Found: |User roles )(\[[^\]]*\])", out.get("reason", ""))
            self.assertIsNotNone(used, out)
            self.assertIn("Sales User", used.group(1))
            self.assertNotIn("System Manager", used.group(1))
        return out

    # ------------------------------------------------------------------ CE-SEC-001 / 002 over HTTP
    def test_adapter_method_requires_the_internal_token(self) -> None:
        status, body = self._rpc(METHOD + "get_runtime_policies", self._admin(), with_internal_token=False)
        self.assertEqual(status, 404, body)
        self.assertEqual(body, {"raw": "Not Found"})

    def test_01_token_auth_positive_control(self) -> None:
        status, body = self._rpc(METHOD + "get_runtime_policies", self._admin())
        self.assertEqual(status, 200, body)
        status, body = self._rpc(METHOD + "revert_configuration_change", self._admin(), deployment_id="dep_ce005_none")
        self.assertEqual(status, 200, body)
        self.assertEqual(body["message"]["disposition"], "DEPLOYMENT_NOT_FOUND", body)

    def test_02_staff_cannot_apply_or_revert_over_http(self) -> None:
        tag = self._run_tag
        self._assert_unauthorized(
            "apply_configuration_change",
            doctype="Customer",
            field_def={"fieldname": f"custom_ce005_http_{tag}", "fieldtype": "Data", "label": "CE005 field"},
        )
        self._assert_unauthorized(
            "apply_property_setter_change",
            doctype="Customer",
            fieldname="customer_name",
            property_name="bold",
            value="1",
            property_type="Check",
        )
        self._assert_unauthorized(
            "apply_workflow_change",
            doctype="ToDo",
            workflow_def={"workflow_name": f"CE005 HTTP {tag}", "document_type": "ToDo", "states": [], "transitions": []},
        )
        self._assert_unauthorized(
            "apply_report_change",
            doctype="ToDo",
            report_def={"report_name": f"CE005 HTTP {tag}", "ref_doctype": "ToDo", "columns": []},
        )
        out = self._assert_unauthorized("revert_configuration_change", deployment_id="dep_ce005_none")
        self.assertEqual(out["status"], "REJECTED")
        # Nothing was written by the refused calls.
        self.assertFalse(frappe.db.exists("Custom Field", {"dt": "Customer", "fieldname": f"custom_ce005_http_{tag}"}))

    def test_03_staff_proposal_reports_missing_workflow_role(self) -> None:
        # The proposal validator warns when a workflow refers to a role the caller lacks.
        workflow = {
            "intent": "create_workflow",
            "workflow_def": {
                "workflow_name": f"CE005 Propose {self._run_tag}",
                "document_type": "ToDo",
                "states": [
                    {"state": "Open", "doc_status": 0, "allow_edit": WORKFLOW_ROLE},
                    {"state": "Closed", "doc_status": 0, "allow_edit": WORKFLOW_ROLE},
                ],
                "transitions": [{"state": "Open", "action": "Close", "next_state": "Closed", "allowed": WORKFLOW_ROLE}],
            },
        }
        status, body = self._rpc(
            METHOD + "propose_configuration_change",
            self._staff(),
            doctype="ToDo",
            proposal_payload=workflow,
        )
        self.assertEqual(status, 200, body)
        warnings = body["message"]["validation"]["warnings"]
        self.assertTrue(any(WORKFLOW_ROLE in w for w in warnings), warnings)

    # ------------------------------------------------------------------ CE-SEC-003 non-admin
    def _policy(self, suffix: str) -> Dict[str, Any]:
        return {
            "policy_id": f"POL_CE005_{suffix}_{self._run_tag}",
            "doctype": "ToDo",
            "policy_type": "INVARIANT_GUARD",
            "condition_expr": f"description == 'CE005_{suffix}'",
            "error_message": "CE005 non-admin probe",
        }

    def test_04_non_admin_cannot_register_or_unregister_policy(self) -> None:
        existing = self._policy("EXISTING")
        status, body = self._rpc(METHOD + "register_runtime_policy", self._admin(), policy_data=existing)
        self.assertEqual(status, 200)
        self.assertEqual(body["message"]["action"], "CREATED")
        staff_email = f"ce005-staff-{self._run_tag}@example.invalid"
        self._staff()
        try:
            # In process, as a real non-admin session, without caller_roles.
            frappe.set_user(staff_email)
            with self.assertRaisesRegex(PermissionError, "admin permission required"):
                endpoints.register_runtime_policy(self._policy("NEW"))
            with self.assertRaisesRegex(PermissionError, "admin permission required"):
                endpoints.unregister_runtime_policy(existing["policy_id"], doctype="ToDo")
            frappe.set_user("Administrator")

            # Over HTTP, as the same non-admin user, without caller_roles.
            status, body = self._rpc(METHOD + "register_runtime_policy", self._staff(), policy_data=self._policy("HTTP"))
            self.assertNotEqual(status, 200, body)
            self.assertEqual(body.get("exc_type"), "PermissionError")
            self.assertIn("admin permission required", json.dumps(body))
            status, body = self._rpc(
                METHOD + "unregister_runtime_policy", self._staff(), policy_id=existing["policy_id"], doctype="ToDo"
            )
            self.assertNotEqual(status, 200, body)
            self.assertEqual(body.get("exc_type"), "PermissionError")
            self.assertIn("admin permission required", json.dumps(body))

            # The existing policy is untouched and the refused ones were never stored.
            frappe.db.rollback()  # start a fresh read after the HTTP transactions
            ids = {p["policy_id"] for p in endpoints.get_runtime_policies(doctype="ToDo")}
            self.assertIn(existing["policy_id"], ids)
            self.assertNotIn(self._policy("NEW")["policy_id"], ids)
            self.assertNotIn(self._policy("HTTP")["policy_id"], ids)
            revisions = endpoints.get_policy_revisions(existing["policy_id"])
            self.assertEqual([row["revision"] for row in revisions], [1])
            status, body = self._rpc(
                METHOD + "unregister_runtime_policy", self._admin(), policy_id=existing["policy_id"], doctype="ToDo"
            )
            self.assertEqual(status, 200)
            self.assertTrue(body["message"]["success"])
        finally:
            frappe.set_user("Administrator")
            endpoints.unregister_runtime_policy(existing["policy_id"], doctype="ToDo")
            frappe.db.commit()

    def _evaluate_over_http(self, cases: Tuple[Tuple[str, bool, list], ...]) -> None:
        """The HTTP worker (another process) reads the rules from MariaDB through the policy evaluation RPC."""
        for description, allowed, violated in cases:
            with self.subTest(description=description):
                status, body = self._rpc(
                    METHOD + "evaluate_document_policies", self._admin(),
                    doctype="ToDo", doc={"description": description},
                )
                self.assertEqual(status, 200, body)
                self.assertIs(body["message"]["allowed"], allowed, body)
                self.assertEqual(body["message"]["violated_policies"], violated, body)

    def test_05_policy_update_cross_worker_and_site_scoping(self) -> None:
        """Revision 2 is what the other worker enforces; rows under another site id (a restored or renamed site,
        ERP-022, ADR-0155) refuse every evaluation until an operator re-keys them; after the re-key each rule has
        its own name `site::policy_id` and applies again."""
        from change_engine.guarded_apply import policy_store as store_module
        from change_engine.guarded_apply.policy_enforcer import POLICY_STORE_UNAVAILABLE

        v1 = self._policy("V1")
        v2 = dict(v1, condition_expr="description == 'CE005_V2'")
        other = self._policy("OTHERSITE")
        ids = (v1["policy_id"], other["policy_id"])
        old_site = f"ce005-old-{self._run_tag}.localhost"
        rules_apply = (
            ("CE005_V2", False, [v1["policy_id"]]),  # revision 2 replaced revision 1
            ("CE005_V1", True, []),
            ("CE005_OTHERSITE", False, [other["policy_id"]]),
        )
        try:
            endpoints.register_runtime_policy(v1)
            endpoints.register_runtime_policy(v2)
            endpoints.register_runtime_policy(other)
            frappe.db.commit()
            policy_catalog.reset()
            self._evaluate_over_http(rules_apply)

            # The rows now carry another site's id and names, as in a database restored under a new site name.
            frappe.db.sql(
                "UPDATE `tabChange Engine Policy` SET site_id = %s, name = CONCAT(%s, '::', policy_id) "
                "WHERE site_id = %s AND policy_id IN (%s, %s)",
                (old_site, old_site, self._site, *ids),
            )
            frappe.db.commit()
            policy_catalog.reset()
            refused = (False, [POLICY_STORE_UNAVAILABLE])
            self._evaluate_over_http(tuple((d, *refused) for d in ("CE005_V2", "CE005_V1", "CE005_OTHERSITE")))

            # The operator's re-key (by hand, outside a request) moves both rules back under this site.
            report = store_module.rekey_site_policies(from_site=old_site, actor="ce005-operator")
            self.assertEqual(sorted(report["rekeyed"]), sorted(ids), report)
            rows = frappe.db.sql(
                "SELECT policy_id, site_id, name FROM `tabChange Engine Policy` WHERE policy_id IN (%s, %s) "
                "ORDER BY policy_id", ids, as_dict=True,
            )
            self.assertEqual(
                [(r["policy_id"], r["site_id"], r["name"]) for r in rows],
                sorted((pid, self._site, f"{self._site}::{pid}") for pid in ids),
            )
            policy_catalog.reset()
            self._evaluate_over_http(rules_apply)
        finally:
            frappe.db.rollback()
            frappe.db.sql("DELETE FROM `tabChange Engine Policy` WHERE policy_id IN (%s, %s)", ids)
            frappe.db.commit()
            policy_catalog.reset()

    # ------------------------------------------------------------------ CE-SEC-002 holes (fixed)
    def test_06_rollback_role_lookup_fails_closed(self) -> None:
        orig = rollback_engine.frappe.get_roles
        try:
            def _broken(_user=None):
                raise RuntimeError("simulated role lookup outage")

            rollback_engine.frappe.get_roles = _broken
            out = rollback_engine.execute_rollback("dep_ce005_none", caller_roles=None)
            self.assertEqual(out["disposition"], "UNAUTHORIZED_ROLE", out)
        finally:
            rollback_engine.frappe.get_roles = orig

    def test_07_site_context_without_session_user_is_denied(self) -> None:
        session = frappe.local.session
        try:
            frappe.local.session = frappe._dict(user=None)
            self.assertEqual(endpoints._resolve_caller_roles({}), [])
            out = endpoints.apply_configuration_change(
                doctype="Customer",
                field_def={"fieldname": f"custom_ce005_nouser_{self._run_tag}", "fieldtype": "Data", "label": "No user"},
            )
            self.assertEqual(out["disposition"], "UNAUTHORIZED_ROLE", out)
            self.assertEqual(rollback_engine.execute_rollback("dep_ce005_none")["disposition"], "UNAUTHORIZED_ROLE")
        finally:
            frappe.local.session = session

    # ------------------------------------------------------------------ CE-SEC-004
    def test_08_no_llm_endpoint_or_client_key_parameter(self) -> None:
        engine_fns = [fn for fn in frappe.whitelisted if fn.__module__.startswith("change_engine.")]
        self.assertIn(endpoints.register_runtime_policy, engine_fns)
        for fn in engine_fns:
            params = set(inspect.signature(fn).parameters)
            self.assertFalse(params & {"api_key", "base_url", "llm_api_key", "llm_base_url"}, fn.__qualname__)

    def test_09_submit_and_update_after_submit_hooks(self) -> None:
        """Each hook must reject its own stage and permit the valid transition."""
        from change_engine.guarded_apply.policy_enforcer import RuntimePolicyViolation

        dt = f"CE005 Record {self._run_tag}"
        frappe.get_doc({
            "doctype": "DocType", "name": dt, "module": "Custom", "custom": 1, "is_submittable": 1,
            "fields": [{"fieldname": "memo", "fieldtype": "Data", "label": "Memo", "allow_on_submit": 1}],
            "permissions": [{"role": "System Manager", "read": 1, "write": 1, "create": 1, "submit": 1}],
        }).insert()
        doc = frappe.get_doc({"doctype": dt, "memo": "draft"}).insert()
        for stage in ("submit", "update_after_submit"):
            policy = dict(self._policy(stage), doctype=dt, stage=stage, condition_expr="memo == 'hold'")
            endpoints.register_runtime_policy(policy)
            frappe.db.commit()
            try:
                doc.memo = "hold"
                with self.assertRaisesRegex(RuntimePolicyViolation, re.escape(f"[{policy['policy_id']}]")):
                    if stage == "submit":
                        doc.submit()
                    else:
                        doc.save()
                frappe.db.rollback()
                doc.reload()
                self.assertEqual(doc.memo, "draft" if stage == "submit" else "released")
                doc.memo = "released" if stage == "submit" else "updated"
                if stage == "submit":
                    doc.submit()
                else:
                    doc.save()
                self.assertEqual(doc.reload().docstatus, 1)
            finally:
                endpoints.unregister_runtime_policy(policy["policy_id"], doctype=dt)
                frappe.db.commit()


    # ------------------------------------------------------------------ SEC-021 guard-on (R-032)
    def _raw(self, verb: str, path: str, auth: Optional[str], with_internal_token: bool, body: Optional[dict] = None):
        port = os.environ.get("ENGINE_PORT", "8000")
        headers = {"Host": self._site, "Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        if auth:
            headers["Authorization"] = auth
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers, method=verb)
        if with_internal_token:
            req.add_unredirected_header("X-Internal-Token", os.environ["ENGINE_INTERNAL_TOKEN"])
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as err:
            return err.code, err.read()

    @staticmethod
    def _other_db_sessions() -> set:
        """This site's DB sessions other than the test's own (without PROCESS a user sees only its own)."""
        return set(frappe.db.sql(
            "SELECT ID FROM information_schema.PROCESSLIST "
            "WHERE USER = SUBSTRING_INDEX(CURRENT_USER(), '@', 1) AND ID <> CONNECTION_ID()", pluck=True))

    def _end_sessions_left_open(self, before: set) -> set:
        """KILL the DB sessions a request opened and left open (a user may kill its own sessions); return them.

        When the response raises while it is built and upstream's error handler raises again on the same document
        (frappe/app.py `handle_exception`), the exception leaves `application` before `frappe.destroy` is set up.
        Without the engine's `end_unanswered_request` after-request hook (round 10), the worker thread keeps its
        connection and the request's read transaction until it serves another request, and the metadata locks of
        that transaction stall any DDL on the tables it read (round 9: BPL-068's `create_custom_fields` on Sales
        Order Item hung the CI suite). A normal request closes its session at once. The caller asserts that none
        was left; the KILL only keeps a failure here from hanging the rest of the suite."""
        deadline = time.monotonic() + 5
        while (left := self._other_db_sessions() - before) and time.monotonic() < deadline:
            time.sleep(0.2)
        for session in left:
            try:
                frappe.db.sql(f"KILL {int(session)}")
            except Exception as exc:
                if not exc.args or exc.args[0] != 1094:  # ER_NO_SUCH_THREAD: it closed on its own meanwhile
                    raise
        return left

    def _assert_no_transaction_holds(self, *doctypes: str) -> None:
        """No session still holds the tables a request read: `LOCK TABLES ... WRITE` waits on the same metadata
        locks as `ALTER TABLE` (whose wait, `lock_wait_timeout`, is a day by default), here for 10 seconds."""
        frappe.db.commit()  # LOCK TABLES ends the test's own transaction
        frappe.db.sql("SET SESSION lock_wait_timeout = 10")
        try:
            frappe.db.sql("LOCK TABLES " + ", ".join(f"`tab{doctype}` WRITE" for doctype in doctypes))
        except Exception as exc:
            message = f"a request left a transaction open on {doctypes}; later DDL on them would hang: {exc}"
            print(message, file=sys.stderr, flush=True)  # unittest reports failures at the end, which a hang cuts off
            self.fail(message)
        finally:
            frappe.db.sql("UNLOCK TABLES")
            frappe.db.sql("SET SESSION lock_wait_timeout = DEFAULT")

    def test_10_background_job_routes_are_not_served_through_the_guard(self) -> None:
        """SEC-021 guard-on: every route that lists, reads, counts or deletes background jobs answers the
        guard's blanket 404, with or without the gateway credential, even for a System Manager token.
        Round 2 (ADR-0099 3.3): the raw-bench (guard-off) tables in live_sec_004_bench_attacks.py are sent
        here too, so every guard-off route has its guard-on pair.
        Round 3: the sibling tables (v2 copy, reportview.get and get_list) are sent here too.
        Round 5: the sibling by-id table now also holds the Desk read, the doc-method routes and v1 PUT / v2 PATCH."""
        job_id = f"{self._site}::sec021-{self._run_tag}"
        job = urllib.parse.quote(job_id, safe="")
        failed = [["RQ Job", "queue", "=", "short"], ["RQ Job", "status", "=", "failed"]]
        listing = {"doctype": "RQ Job", "filters": [["RQ Job", "status", "=", "failed"]]}
        cleanup = "frappe.core.doctype.rq_job.rq_job.remove_failed_jobs"
        routes = [
            ("GET", "/api/resource/RQ%20Job", None),
            ("GET", f"/api/resource/RQ%20Job/{job}", None),
            ("DELETE", f"/api/resource/RQ%20Job/{job}", None),
            ("GET", "/api/v2/document/RQ%20Job", None),
            ("GET", "/api/method/frappe.core.doctype.rq_job.rq_job.remove_failed_jobs", None),
            ("POST", "/api/method/frappe.core.doctype.rq_job.rq_job.remove_failed_jobs", {}),
            ("POST", "/api/method/frappe.core.doctype.rq_job.rq_job.stop_job", {"job_id": "x"}),
            ("POST", "/api/method/frappe.client.get_list", listing),
            ("POST", "/api/method/frappe.client.get_count", listing),
            ("POST", "/api/method/frappe.desk.reportview.get_list", listing),
            ("POST", "/api/method/frappe.desk.reportview.get_count", listing),
            ("POST", "/api/method/frappe.desk.reportview.get", listing),
            # Round 1: the upload callbacks and re-exported aliases that skip the cleanup override.
            ("POST", "/api/method/upload_file", {"method": cleanup}),
            ("POST", "/api/method/uploadfile", {"method": cleanup}),
            ("POST", "/api/v2/method/upload_file", {"method": cleanup}),
            ("POST", "/api/method/frappe.tests.test_background_jobs.remove_failed_jobs", {}),
            ("POST", "/api/method/frappe.core.doctype.rq_job.test_rq_job.remove_failed_jobs", {}),
            # Round 2: the shared guard-off tables (cleanup refused and supported, by-id, list, count).
            *(("POST", path, form) for path, form in SEC021_CLEANUP_REFUSED + SEC021_CLEANUP_SUPPORTED),
            *((verb, path, form) for _, verb, path, form in sec021_by_id_routes(job_id)),
            *(("GET", path, None) for _, path in sec021_list_routes(failed) + sec021_count_routes(failed)),
            # Round 3: the sibling tables (v2 copy by id; reportview.get and get_list as GET).
            *((verb, path, form) for _, verb, path, form in sec021_more_by_id_routes(job_id)),
            *(("GET", path, None) for _, path in sec021_more_list_routes(failed)),
        ]
        # Positive control: the same credential reaches an allowlisted route through the guard.
        status, body = self._rpc(METHOD + "get_runtime_policies", self._admin())
        self.assertEqual(status, 200, body)
        for verb, path, body in routes:
            for internal in (True, False):
                with self.subTest(verb=verb, path=path, internal_token=internal):
                    status, raw = self._raw(verb, path, self._admin(), internal, body)
                    self.assertEqual((status, raw), (404, b"Not Found"))

    def test_11_property_setter_options_on_a_virtual_field_spare_the_prefix_twins_jobs(self) -> None:
        """SEC-021 round 7, guard on: upstream evaluates a virtual field's `options` on every read (with the full exec
        globals before frappe 15.131, with only the data helpers since). A read through the guard must not delete
        another site's job: neither through the upstream cleanup
        (needs a System Manager reader) nor through the Redis client of a job (any reader). Round 8 (ADR-0099 D3): the
        guarded property-setter engine refuses `options` on a virtual field, asserted in-process because the adapter
        RPC on this CI site refuses earlier with `site_unresolvable` (its answer is not asserted). The same property
        setter is then written directly, as a pre-round-8 or out-of-band value would be, so the sinks are still tested.
        Round 9: the refused read leaves the worker's DB session open with its read transaction (upstream's error
        handler raises again); the test ends that session and checks that no transaction still holds the tables.
        Round 10: the engine's after-request hook closes that session itself, so none may be left for the test to end.
        Round 11 (Eldon item 13): the read must be refused (HTTP 500).
        INF-006 (frappe 15.131): the read now evaluates `options` with only the data helpers, so upstream refuses
        both expressions before they run (no `frappe.call`, no `frappe.enqueue`). The same expression is evaluated
        twice in this process: as the read evaluates it, where it must raise upstream's exact refusal (and the cleanup
        alias's own-site job is still there, so nothing ran); and with the full exec globals the field had before,
        where the Redis-client read must raise the sink's refusal and the cleanup alias must run (positive control:
        this site's failed job is deleted, so the twin's job survives because the cleanup is exact). A last read with
        an expression the expression globals allow answers 200 with its value, so the read does evaluate `options`."""
        from frappe.custom.doctype.property_setter.property_setter import make_property_setter
        from frappe.utils.background_jobs import get_queue, get_redis_conn
        from frappe.utils.safe_exec import expression_safe_globals, get_safe_globals
        from rq.job import Job, JobStatus
        from werkzeug.test import EnvironBuilder

        import change_engine.sec_021_rq_sinks  # noqa: F401  (installs the sinks here, as every engine entry does)
        from change_engine.guarded_apply.property_setter_engine import execute_property_setter_deployment

        conn, queue = get_redis_conn(), get_queue("short")
        reader = self._token_user("sec021-reader", "System Manager")
        frappe.get_doc("User", f"ce005-sec021-reader-{self._run_tag}@example.invalid").add_roles("Sales User")
        order = frappe.new_doc("Sales Order")
        order.name = f"SEC021-{self._run_tag}"
        order.db_insert()
        frappe.db.commit()
        filters = {"doc_type": "Sales Order", "field_name": "last_scanned_warehouse", "property": "options"}
        cases = (
            ("cleanup alias", reader, "call",
             lambda _: "frappe.call('frappe.tests.test_background_jobs.remove_failed_jobs')"),
            ("job's Redis client", self._staff(), "enqueue",
             lambda twin: f"frappe.enqueue('frappe.handler.ping').connection.delete('rq:job:{twin}')"),
        )
        planted = []
        try:
            for label, auth, missing, options in cases:
                with self.subTest(route=label):
                    twin = f"{self._site}.sa::sec021-{self._run_tag}-{label[:3]}"  # a prefix twin's failed job
                    job = Job.create("frappe.ping", id=twin, connection=conn, origin=queue.name, status=JobStatus.FAILED)
                    job.save()
                    queue.failed_job_registry.add(job, ttl=900, exc_string="sec021")
                    planted.append(twin)
                    own = None
                    if label == "cleanup alias":  # positive control: the cleanup runs and deletes this site's job
                        own = f"{self._site}::sec021-{self._run_tag}-own"
                        job = Job.create("frappe.ping", id=own, connection=conn, origin=queue.name,
                                         status=JobStatus.FAILED)
                        job.save()
                        queue.failed_job_registry.add(job, ttl=900, exc_string="sec021")
                        planted.append(own)
                    # BPL-050: the bench's engine server runs with no machine name (CHANGE_ENGINE_ENV unset, counted as
                    # production), so the direct property endpoint refuses over HTTP before any write
                    status, body = self._rpc(
                        METHOD + "apply_property_setter_change", self._admin(), doctype="Sales Order",
                        fieldname="last_scanned_warehouse", property_name="options", value=options(twin),
                    )
                    self.assertEqual(status, 200, body)
                    self.assertEqual((body["message"]["status"], body["message"]["disposition"]),
                                     ("REJECTED", "DIRECT_CHANGE_CLOSED"), body)
                    refused = execute_property_setter_deployment(
                        db=endpoints.FrappeDeploymentAdapter(), deployment_id=f"dep_ps_sec021_{self._run_tag}_{label[:3]}",
                        site_id=self._site, doctype="Sales Order", fieldname="last_scanned_warehouse",
                        property_name="options", value=options(twin), property_type="Text", user_roles=["System Manager"],
                    )
                    self.assertEqual((refused["status"], refused["disposition"]), ("REJECTED", "ZONE_SAFETY_VIOLATION"),
                                     refused)
                    self.assertIn("Virtual Field Options Violation", refused["reason"])
                    self.assertFalse(frappe.db.exists("Property Setter", {**filters, "value": options(twin)}),
                                     "the refused apply wrote a property setter")
                    make_property_setter("Sales Order", "last_scanned_warehouse", "options", options(twin), "Text")
                    frappe.db.commit()  # the HTTP worker is another process
                    before = self._other_db_sessions()
                    left = set()
                    try:
                        status, raw = self._raw("GET", f"/api/resource/Sales%20Order/{order.name}", auth, True)
                    finally:
                        left = self._end_sessions_left_open(before)
                    self.assertNotIn(status, (401, 403, 404), raw[:300])  # the guard served the read
                    self.assertTrue(Job.exists(twin, connection=conn), f"the read deleted a prefix twin's job ({status})")
                    if own:
                        self.assertTrue(Job.exists(own, connection=conn), f"the refused read ran the cleanup ({status})")
                    self.assertEqual(left, set(), f"the read ({status}) left its DB session open")
                    self._assert_no_transaction_holds("Sales Order", "Sales Order Item")
                    # Upstream raises while it builds the answer and again in its error handler, so the server answers
                    # its bare 500 page, which has no text to check.
                    self.assertEqual(status, 500, f"the read was not refused: {raw[:300]!r}")
                    # As the read evaluates it (upstream model/document.py `get_valid_dict`): upstream's refusal.
                    with self.assertRaises(AttributeError) as here:
                        frappe.safe_eval(code=options(twin), eval_globals=expression_safe_globals(),
                                         eval_locals={"doc": order})
                    self.assertEqual(str(here.exception), f"module has no attribute '{missing}'")
                    # With the full exec globals (a real POST request object, as upstream execute_cmd needs one).
                    had_request, saved_request = hasattr(frappe.local, "request"), getattr(frappe.local, "request", None)
                    frappe.local.request = EnvironBuilder(method="POST", path="/api/resource/Sales Order").get_request()
                    try:
                        if own:  # positive control: the cleanup runs and deletes only this site's job
                            frappe.safe_eval(code=options(twin), eval_globals=get_safe_globals(),
                                             eval_locals={"doc": order})
                            self.assertFalse(Job.exists(own, connection=conn),
                                             "positive control: the full globals did not run the cleanup")
                        else:
                            with self.assertRaises(SyntaxError) as here:
                                frappe.safe_eval(code=options(twin), eval_globals=get_safe_globals(),
                                                 eval_locals={"doc": order})
                            self.assertEqual(str(here.exception), "Reading Job attributes is not allowed")
                    finally:
                        if had_request:
                            frappe.local.request = saved_request
                        else:
                            del frappe.local.request
                    self.assertTrue(Job.exists(twin, connection=conn), "the evaluation here deleted the twin's job")
            # Positive control over HTTP: the read does evaluate the field's `options`, so the 500s above are refusals
            # of those expressions, not a read that fails anyway. An expression the expression globals allow answers.
            make_property_setter("Sales Order", "last_scanned_warehouse", "options", "'sec021-ok-' + doc.name", "Text")
            frappe.db.commit()
            status, raw = self._raw("GET", f"/api/resource/Sales%20Order/{order.name}", reader, True)
            self.assertEqual(status, 200, raw[:300])
            self.assertEqual(json.loads(raw)["data"]["last_scanned_warehouse"], f"sec021-ok-{order.name}")
        finally:
            for twin in planted:
                queue.failed_job_registry.remove(twin, delete_job=Job.exists(twin, connection=conn))
            for name in frappe.get_all("Property Setter", filters=filters, pluck="name"):
                frappe.delete_doc("Property Setter", name, force=True, ignore_permissions=True)
            frappe.db.delete("Sales Order", {"name": order.name})
            frappe.db.commit()
            frappe.clear_cache(doctype="Sales Order")


if __name__ == "__main__":
    import unittest

    unittest.main()
