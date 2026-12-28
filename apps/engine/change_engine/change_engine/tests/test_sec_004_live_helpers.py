"""SEC-004: offline tests for the pure helpers of the live isolation bench.

The live suite (`live_sec_004_bench_attacks.py`) only runs against a Docker bench, so its decision helpers
are tested here with fake responses: what counts as the adapter's refusal, when an RQ Job page is too full
to prove a negative, and which Compose project names the harness accepts. Standard library only; both
modules are loaded by file path.

SEC-021 / R-032: the exact `<site>::` job-id predicate the engine app uses for the RQ Job list, and the
hooks that route the list, count and failed-job cleanup through it (read with ast, no engine import).
"""
from __future__ import annotations

import ast
import importlib.util
import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[5]
LIVE_PATH = Path(__file__).with_name("live_sec_004_bench_attacks.py")
PROJECT_PATH = REPO_ROOT / "infra/dev/docker/isolation/sec004_project.py"
ENGINE_PKG = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


live = _load("live_sec_004_bench_attacks", LIVE_PATH)
project = _load("sec004_project", PROJECT_PATH)
scope = _load("sec021_rq_job_scope", ENGINE_PKG / "rq_job_scope.py")


def _error_body(*tracebacks: str, exception: str | None = None) -> bytes:
    """A frappe-style JSON error: `exc` is a JSON string holding a list of tracebacks."""
    doc = {"exc": json.dumps(list(tracebacks))}
    if exception is not None:
        doc["exception"] = exception
    return json.dumps(doc).encode()


REFUSAL_TB = (
    "Traceback (most recent call last):\n  File \"endpoints.py\", line 182, in _require_deploy\n"
    "PermissionError: Not permitted\n"
)
CHAINED_CRASH_TB = (
    "Traceback (most recent call last):\n  File \"endpoints.py\", line 182, in _require_deploy\n"
    "PermissionError: Not permitted\n\nDuring handling of the above exception, another exception occurred:\n\n"
    "Traceback (most recent call last):\n  File \"other.py\", line 9, in cleanup\nRuntimeError: database is gone\n"
)


class AppRefusalTests(unittest.TestCase):
    def test_final_permission_error_is_a_refusal(self):
        self.assertTrue(live.is_app_refusal(500, _error_body(REFUSAL_TB)))
        detailed = REFUSAL_TB.replace("Not permitted", "Not permitted: admin permission required")
        self.assertTrue(live.is_app_refusal(500, _error_body(detailed)))

    def test_chained_traceback_ending_in_another_exception_is_not_a_refusal(self):
        body = _error_body(CHAINED_CRASH_TB)
        self.assertIn(b"PermissionError: Not permitted", body)  # the old substring check accepted this
        self.assertFalse(live.is_app_refusal(500, body))

    def test_unrelated_final_exception_quoting_the_refusal_is_not_a_refusal(self):
        crash = "Traceback (most recent call last):\nRuntimeError: PermissionError: Not permitted was swallowed\n"
        self.assertFalse(live.is_app_refusal(500, _error_body(crash)))

    def test_last_traceback_decides(self):
        self.assertFalse(live.is_app_refusal(500, _error_body(REFUSAL_TB, "Traceback:\nValueError: x\n")))
        self.assertTrue(live.is_app_refusal(500, _error_body("Traceback:\nValueError: x\n", REFUSAL_TB)))

    def test_exception_field_used_when_there_is_no_traceback_field(self):
        ok = json.dumps({"exception": "PermissionError: Not permitted"}).encode()
        bad = json.dumps({"exception": "RuntimeError: boom"}).encode()
        self.assertTrue(live.is_app_refusal(500, ok))
        self.assertFalse(live.is_app_refusal(500, bad))

    def test_non_json_or_other_status_is_not_a_refusal(self):
        self.assertFalse(live.is_app_refusal(500, b"PermissionError: Not permitted"))
        self.assertFalse(live.is_app_refusal(500, b"[1, 2]"))
        self.assertFalse(live.is_app_refusal(500, b"{}"))
        self.assertFalse(live.is_app_refusal(200, _error_body(REFUSAL_TB)))


class BucketCompletenessTests(unittest.TestCase):
    @staticmethod
    def _page(n: int) -> bytes:
        return json.dumps({"data": [{"name": f"job-{i}"} for i in range(n)]}).encode()

    def test_short_page_is_complete(self):
        self.assertEqual(len(live.assert_bucket_complete(self._page(19), "A default/queued")), 19)
        self.assertEqual(live.assert_bucket_complete(self._page(0), "A default/queued"), [])

    def test_full_page_is_inconclusive(self):
        with self.assertRaisesRegex(AssertionError, "inconclusive"):
            live.assert_bucket_complete(self._page(live.RQ_PAGE), "A default/queued")

    def test_unparseable_page_is_inconclusive(self):
        for body in (b"not json", b"{}", b'{"data": null}'):
            with self.subTest(body=body), self.assertRaisesRegex(AssertionError, "inconclusive"):
                live.assert_bucket_complete(body, "A default/queued")


class ProjectNameTests(unittest.TestCase):
    def test_accepts_the_names_the_harness_uses(self):
        for name in ("sec004", "sec004-isolation", "sec004-ci-isolation", "sec004_run2"):
            with self.subTest(name=name):
                self.assertTrue(project.is_sec004_project(name))

    def test_refuses_names_that_only_contain_the_token(self):
        for name in ("prod-sec004", "sec004prod", "shared-sec004-isolation", "sec004-", "-sec004", "SEC004", "", "dev"):
            with self.subTest(name=name):
                self.assertFalse(project.is_sec004_project(name))


class RqJobSiteScopeTests(unittest.TestCase):
    """SEC-021 / R-032: a site sees only job ids with its exact `<site>::` prefix, in both directions."""

    IDS = ["acme::1", "acme2::2", "acme.sa::3", "acme3", "acme", "xacme::4", "acme::", "ACME::5", "acme2::acme::6"]

    def test_acme_and_acme2_never_see_each_other(self):
        self.assertEqual(scope.site_job_ids(self.IDS, "acme"), ["acme::1", "acme::"])
        self.assertEqual(scope.site_job_ids(self.IDS, "acme2"), ["acme2::2", "acme2::acme::6"])

    def test_dotted_prefix_twin_in_both_directions(self):
        ids = ["sec004-tenant-a.localhost::a", "sec004-tenant-a.localhost.sa::t"]
        self.assertEqual(scope.site_job_ids(ids, "sec004-tenant-a.localhost"), ["sec004-tenant-a.localhost::a"])
        self.assertEqual(scope.site_job_ids(ids, "sec004-tenant-a.localhost.sa"), ["sec004-tenant-a.localhost.sa::t"])

    def test_fails_closed(self):
        for site in (None, "", 7, b"acme", "acme::", "a::b"):
            with self.subTest(site=site):
                self.assertEqual(scope.site_job_ids(self.IDS, site), [])
        self.assertEqual(scope.site_job_ids([None, 3, b"acme::x", "acme::ok"], "acme"), ["acme::ok"])

    def test_site_with_any_colon_matches_nothing(self):
        """Round 2 (ADR-0099 2.2): any `:` in the current site is refused, each case with an id that would match."""
        for site, candidate in (
            ("acme:", "acme:::x"),          # single trailing colon: prefix `acme:::` matched before round 2
            (":acme", ":acme::x"),          # leading colon
            ("ac:me", "ac:me::x"),          # single colon inside the name
            ("ac::me", "ac::me::x"),        # `::` inside the name
            ("acme::", "acme::::x"),        # trailing separator
            (":", ":::x"),
        ):
            with self.subTest(site=site):
                self.assertTrue(candidate.startswith(site + "::"))  # the candidate would match without the refusal
                self.assertEqual(scope.site_job_ids([candidate, "acme::y"], site), [])

    def test_empty_site_and_prefix_twins_with_colon_ids(self):
        ids = ["acme::1", "acme:::2", "acme::x::3", "acme2::4", "acme.sa::5"]
        self.assertEqual(scope.site_job_ids(ids, ""), [])
        # ADR-0099 2.3: a well-formed `acme` still matches ids that start with `acme::`; refusing site names
        # with `:` at creation stops a site `acme:` or `acme::x` from existing. Prefix twins never match.
        self.assertEqual(scope.site_job_ids(ids, "acme"), ["acme::1", "acme:::2", "acme::x::3"])
        self.assertEqual(scope.site_job_ids(ids, "acme2"), ["acme2::4"])
        self.assertEqual(scope.site_job_ids(ids, "acme.sa"), ["acme.sa::5"])

    def test_hooks_route_list_count_and_cleanup_through_the_override(self):
        hooks = {}
        for node in ast.parse((ENGINE_PKG / "hooks.py").read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                try:
                    hooks[node.targets[0].id] = ast.literal_eval(node.value)
                except ValueError:
                    pass
        self.assertEqual(hooks["override_doctype_class"], {
            "RQ Job": "change_engine.rq_job_controller.SiteScopedRQJob",
            "RQ Worker": "change_engine.rq_worker_controller.SiteScopedRQWorker",  # SEC-021 slice 2a
            "Scheduled Job Type": "change_engine.rq_job_controller.HookOnlyScheduledJobType",  # round 7
            "Email Queue": "change_engine.queued_invoice_email.SenderRightsEmailQueue",  # ERP-025 slice 8b
            "Auto Repeat": "change_engine.outgoing_mail.NoInvoiceMailAutoRepeat",  # ERP-025 slice 8d
        })
        self.assertEqual(
            hooks["override_whitelisted_methods"],
            {"frappe.core.doctype.rq_job.rq_job.remove_failed_jobs": "change_engine.rq_job_controller.remove_failed_jobs"},
        )

    def test_controller_overrides_every_upstream_list_entry_point(self):
        """Upstream get_list and get_count call `RQJob.get_matching_job_ids` by name: all three must be overridden."""
        tree = ast.parse((ENGINE_PKG / "rq_job_controller.py").read_text(encoding="utf-8"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "SiteScopedRQJob")
        methods = {n.name for n in cls.body if isinstance(n, ast.FunctionDef)}
        self.assertLessEqual({"get_matching_job_ids", "get_list", "get_count"}, methods)
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "remove_failed_jobs")
        self.assertTrue(any("whitelist" in ast.unparse(d) for d in fn.decorator_list))
        self.assertIn("frappe.only_for('System Manager')", ast.unparse(fn))

    def _hooks(self):
        hooks = {}
        for node in ast.parse((ENGINE_PKG / "hooks.py").read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                try:
                    hooks[node.targets[0].id] = ast.literal_eval(node.value)
                except ValueError:
                    pass
        return hooks

    def test_bypass_refusal_runs_after_the_guard_on_every_request(self):
        """Round 1: the refusal is its own before_request hook, so it still runs when the SEC-004 harness drops the guard."""
        self.assertEqual(
            self._hooks()["before_request"],
            ["change_engine.api.route_guard.enforce_internal_only", "change_engine.rq_job_controller.refuse_override_bypass",
             "change_engine.api.act_as_hook.enforce_act_as"],  # ERP-025 7b: last, it sets the user on its one path
        )

    def test_single_job_load_is_overridden_and_refuses_once(self):
        """Round 1: foreign and missing ids share one refusal, raised before any fetch for a foreign id."""
        tree = ast.parse((ENGINE_PKG / "rq_job_controller.py").read_text(encoding="utf-8"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "SiteScopedRQJob")
        load = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "load_from_db")
        raises = [n for n in ast.walk(load) if isinstance(n, ast.Raise)]
        self.assertEqual([ast.unparse(r.exc) for r in raises], ["frappe.DoesNotExistError"])
        self.assertFalse([n for n in ast.walk(load) if isinstance(n, ast.Try)], "the refusal must not be raised in an except block")
        own = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_own_job")
        first = ast.unparse(own.body[1] if isinstance(own.body[0], ast.Expr) else own.body[0])
        self.assertIn("site_job_ids", first)  # the scope check comes before Job.fetch

    def test_bypass_refusal_is_the_plain_guard_response(self):
        """Round 2 (ADR-0016): the refusal is a fixed plain 404, never an engine exception that could carry a traceback."""
        tree = ast.parse((ENGINE_PKG / "rq_job_controller.py").read_text(encoding="utf-8"))
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "refuse_override_bypass")
        raises = [ast.unparse(n.exc) for n in ast.walk(fn) if isinstance(n, ast.Raise)]
        self.assertEqual(raises, ["NotFound(response=Response('Not Found', status=404, mimetype='text/plain'))"])
        guard = ast.parse((ENGINE_PKG / "api" / "route_guard.py").read_text(encoding="utf-8"))
        guard_fn = next(n for n in guard.body if isinstance(n, ast.FunctionDef) and n.name == "enforce_internal_only")
        self.assertEqual([ast.unparse(n.exc) for n in ast.walk(guard_fn) if isinstance(n, ast.Raise)], raises)
        imports = {ast.unparse(n) for n in tree.body if isinstance(n, ast.ImportFrom)}
        self.assertIn("from werkzeug.exceptions import NotFound", imports)
        self.assertIn("from werkzeug.wrappers import Response", imports)


class Sec021RouteTableTests(unittest.TestCase):
    """Round 2 (ADR-0099 3.3): the shared route tables name every path the review listed, and both the raw-bench
    (guard-off) tests and the guard-on test use them, so no route is tested on one side only."""

    def test_tables_cover_the_named_paths(self):
        refused = {(path, tuple(sorted(form.items()))) for path, form in live.SEC021_CLEANUP_REFUSED}
        alias = live.RQ_CLEANUP_ALIASES[0]
        for path, form in (
            ("/api/method/upload_file", {"method": live.RQ_CLEANUP}),
            ("/api/method/uploadfile", {"method": live.RQ_CLEANUP}),
            ("/api/v2/method/upload_file", {"method": live.RQ_CLEANUP}),
            (f"/api/v2/method/{alias}", {}),
            ("/", {"cmd": alias}),
            ("/api/resource/ToDo", {"cmd": alias}),
            ("/api/v2/method/RQ%20Job/remove_failed_jobs", {}),
        ):
            with self.subTest(refused=path, form=form):
                self.assertIn((path, tuple(sorted(form.items()))), refused)
        supported = [path for path, _ in live.SEC021_CLEANUP_SUPPORTED]
        self.assertEqual(supported, [f"/api/method/{live.RQ_CLEANUP}", f"/api/v2/method/{live.RQ_CLEANUP}", "/"])
        by_id = {label: (verb, path, form) for label, verb, path, form in live.sec021_by_id_routes("x.sa::j 1")}
        self.assertEqual(set(by_id), {"v1 read", "v2 read", "client.get", "v1 stop", "v2 stop", "v1 delete", "v2 delete"})
        self.assertEqual(by_id["v2 read"][:2], ("GET", "/api/v2/document/RQ%20Job/x.sa%3A%3Aj%201"))
        self.assertEqual(by_id["v2 stop"][2], {"job_id": "x.sa::j 1"})
        f = [["RQ Job", "status", "=", "failed"]]
        self.assertEqual([label for label, _ in live.sec021_list_routes(f)], ["v1 list", "v2 list", "client.get_list"])
        self.assertEqual([label for label, _ in live.sec021_count_routes(f)],
                         ["v2 count", "client.get_count", "reportview.get_count"])
        # Round 3 sibling tables: exact labels, verbs and paths, so a dropped or relabelled route fails here
        # (a "v2 copy" renamed to end in "stop" would skip the read control in the guard-off by-id test).
        more = {label: (verb, path, form) for label, verb, path, form in live.sec021_more_by_id_routes("x.sa::j 1")}
        doc, job = '{"doctype": "RQ Job", "name": "x.sa::j 1"}', "/RQ%20Job/x.sa%3A%3Aj%201"
        self.assertEqual(more, {
            "v2 copy": ("GET", f"/api/v2/document{job}/copy", None),
            # Round 5 (Eldon item 10)
            "form.load.getdoc": ("GET", "/api/method/frappe.desk.form.load.getdoc?doctype=RQ+Job&name=x.sa%3A%3Aj+1", None),
            "v1 run_doc_method dt/dn": ("POST", "/api/method/run_doc_method",
                                        {"method": "add_comment", "dt": "RQ Job", "dn": "x.sa::j 1",
                                         "args": '{"text": "SEC-021"}'}),
            "v1 run_doc_method docs": ("POST", "/api/method/run_doc_method", {"method": "add_comment", "docs": doc}),
            "v1 run_doc_method docs __islocal": ("POST", "/api/method/run_doc_method",
                                                 {"method": "stop_job", "docs": doc[:-1] + ', "__islocal": 1}'}),
            "v2 run_doc_method document": ("POST", "/api/v2/method/run_doc_method",
                                           {"method": "add_comment", "document": doc}),
            "v2 document method": ("POST", f"/api/v2/document{job}/method/add_comment", {}),
            "v1 run_method GET": ("GET", f"/api/resource{job}?run_method=stop_job", None),
            "v1 run_method POST": ("POST", f"/api/resource{job}", {"run_method": "add_comment"}),
            "v1 update": ("PUT", f"/api/resource{job}", {"data": "{}"}),
            "v2 update": ("PATCH", f"/api/v2/document{job}", {}),
        })
        self.assertFalse(set(more) & set(by_id), "sibling by-id labels must not shadow round-2 labels")
        self.assertFalse([label for label in more if label.endswith("stop")], "a 'stop' label skips the read control")
        self.assertLessEqual(set(live.SEC021_MISSING_STATUS) | set(live.SEC021_OWNER_ANSWER), set(more))
        more_list = live.sec021_more_list_routes(f)
        self.assertEqual([label for label, _ in more_list], ["reportview.get", "reportview.get_list"])
        for label, path in more_list:
            with self.subTest(more_list=label):
                self.assertTrue(path.startswith(f"/api/method/frappe.desk.{label}?doctype=RQ+Job&filters="), path)
        self.assertFalse({label for label, _ in more_list} & {label for label, _ in live.sec021_list_routes(f)})

    def test_refused_routes_are_refused_by_the_predicate(self):
        overrides = {live.RQ_CLEANUP: "change_engine.rq_job_controller.remove_failed_jobs"}
        for path, form in live.SEC021_CLEANUP_REFUSED:
            wire = path.replace("%20", " ")  # the engine sees the decoded request path
            with self.subTest(path=path, form=form):
                self.assertTrue(scope.bypasses_override(wire, form.get("cmd"), form.get("method"), overrides))
        for path, form in live.SEC021_CLEANUP_SUPPORTED:
            with self.subTest(supported=path):
                self.assertFalse(scope.bypasses_override(path, form.get("cmd"), form.get("method"), overrides))

    @staticmethod
    def _names_used(path, func):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        fns = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == func]
        return {n.id for fn in fns for n in ast.walk(fn) if isinstance(n, ast.Name)}

    def test_guard_off_and_guard_on_tests_share_the_tables(self):
        tables = {"SEC021_CLEANUP_REFUSED", "SEC021_CLEANUP_SUPPORTED", "sec021_by_id_routes",
                  "sec021_list_routes", "sec021_count_routes",
                  "sec021_more_by_id_routes", "sec021_more_list_routes"}  # round 3 siblings
        guard_on = self._names_used(LIVE_PATH.with_name("test_ce_sec_005_live_http.py"),
                                    "test_10_background_job_routes_are_not_served_through_the_guard")
        self.assertLessEqual(tables, guard_on)
        guard_off = set()
        for fn in ("cleanup_spares_other_site", "test_prefix_twin_job_by_id_on_every_route_both_ways",
                   "test_prefix_twin_list_and_count_on_every_route_both_ways"):
            guard_off |= self._names_used(LIVE_PATH, fn)
        self.assertLessEqual(tables, guard_off)

    def test_cleanup_runs_in_both_directions(self):
        tree = ast.parse(LIVE_PATH.read_text(encoding="utf-8"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PrefixTwinJobLeak")
        calls = [ast.unparse(n) for n in ast.walk(cls) if isinstance(n, ast.Call)
                 and ast.unparse(n.func) == "self.cleanup_spares_other_site"]
        self.assertEqual(sorted(c.split("(", 1)[1].split(",")[0] for c in calls), ["self.A", "self.T"])


class ListRowsTests(unittest.TestCase):
    """Round 3: `list_rows` turns every list route's payload into row dicts, so the guard-off list test can read
    `name` from reportview.get's compressed `{"keys", "values"}` answer as from the plain list routes."""

    def test_reportview_get_compressed_shape(self):
        payload = {"keys": ["name", "status"], "values": [["a.sa::j1", "failed"], ["a.sa::j2", "failed"]]}
        self.assertEqual(live.list_rows(payload),
                         [{"name": "a.sa::j1", "status": "failed"}, {"name": "a.sa::j2", "status": "failed"}])
        self.assertEqual(live.list_rows({"keys": ["name"], "values": []}), [])

    def test_plain_list_and_empty_answer_pass_through(self):
        rows = [{"name": "a.sa::j1"}, {"name": "a.sa::j2"}]
        self.assertIs(live.list_rows(rows), rows)
        self.assertEqual(live.list_rows([]), [])  # reportview.get answers [] when nothing matches

    def test_through_response_payload(self):
        body = json.dumps({"message": {"keys": ["name"], "values": [["t.sa::j9"]]}}).encode()
        self.assertEqual(live.list_rows(live.response_payload(body)), [{"name": "t.sa::j9"}])
        body = json.dumps({"data": [{"name": "t.sa::j9"}]}).encode()
        self.assertEqual(live.list_rows(live.response_payload(body)), [{"name": "t.sa::j9"}])


class StableAnswerTests(unittest.TestCase):
    """Round 5: foreign and missing answers are compared without the random error id the engine adds to a raised
    message; nothing else in the body is changed."""

    BODY = (b'{"exc_type":"PermissionError","_server_messages":"[\\"{\\\\\\"message\\\\\\": \\\\\\"Function x is not '
            b'whitelisted.\\\\\\", \\\\\\"__frappe_exc_id\\\\\\": \\\\\\"%s\\\\\\"}\\"]"}')

    def test_only_the_error_id_differs(self):
        one, two = self.BODY % (b"f6e3" * 14), self.BODY % (b"9e16" * 14)
        self.assertNotEqual(one, two)
        self.assertEqual(live.stable_answer((403, one, None)), live.stable_answer((403, two, None)))
        self.assertIn(b"<id>", live.stable_answer((403, one, None))[1])
        self.assertNotEqual(live.stable_answer((403, one, None)), live.stable_answer((404, two, None)))
        other = one.replace(b"Function x", b"Function y")
        self.assertNotEqual(live.stable_answer((403, one, None)), live.stable_answer((403, other, None)))
        self.assertEqual(live.stable_answer((404, b'{"exc_type":"DoesNotExistError"}', None)),
                         (404, b'{"exc_type":"DoesNotExistError"}'))


class OverrideBypassTests(unittest.TestCase):
    """SEC-021 round 1: a request may not reach the overridden upstream cleanup except through the override."""

    KEY = "frappe.core.doctype.rq_job.rq_job.remove_failed_jobs"
    OURS = "change_engine.rq_job_controller.remove_failed_jobs"
    OVERRIDES = {KEY: OURS}
    ALIASES = ("frappe.tests.test_background_jobs.remove_failed_jobs", "frappe.core.doctype.rq_job.test_rq_job.remove_failed_jobs")

    def check(self, path, cmd=None, method=None, overrides=None):
        return scope.bypasses_override(path, cmd, method, self.OVERRIDES if overrides is None else overrides)

    def test_supported_routes_pass(self):
        for path in (f"/api/method/{self.KEY}", f"/api/v1/method/{self.KEY}", f"/api/v2/method/{self.KEY}", f"/api/method/{self.OURS}"):
            with self.subTest(path=path):
                self.assertFalse(self.check(path))
        self.assertFalse(self.check("/", cmd=self.KEY))
        self.assertFalse(self.check("/api/method/upload_file", method=self.OURS))
        self.assertFalse(self.check("/api/method/upload_file", method="frappe.client.get_list"))
        self.assertFalse(self.check("/api/resource/ToDo"))

    def test_upload_callbacks_naming_the_upstream_cleanup_are_refused(self):
        for path in ("/api/method/upload_file", "/api/method/frappe.handler.upload_file", "/api/method/uploadfile",
                     "/api/v2/method/upload_file", "/api/resource/File", "/"):
            with self.subTest(path=path):
                self.assertTrue(self.check(path, method=self.KEY))
                self.assertTrue(self.check(path, method=f" {self.KEY} "))

    def test_aliases_of_the_upstream_cleanup_are_refused_everywhere(self):
        for alias in self.ALIASES:
            with self.subTest(alias=alias):
                self.assertTrue(self.check(f"/api/method/{alias}"))
                self.assertTrue(self.check(f"/api/v2/method/{alias}"))
                self.assertTrue(self.check(f"/api/method/{alias}/extra"))
                self.assertTrue(self.check("/api/resource/ToDo", cmd=alias))
                self.assertTrue(self.check("/api/method/upload_file", method=alias))
        self.assertTrue(self.check("/api/v2/method/RQ Job/remove_failed_jobs"))  # narrowed: use the v1 route

    def test_non_string_values_and_no_overrides_never_refuse(self):
        self.assertFalse(self.check(None, cmd=["x"], method={"m": self.KEY}))
        self.assertFalse(self.check(f"/api/method/{self.ALIASES[0]}", method=self.KEY, overrides={}))
        self.assertTrue(self.check("/", method=self.KEY, overrides={self.KEY: [self.OURS]}))  # list form, as get_hooks returns


class JobOverrideBypassTests(unittest.TestCase):
    """Round 5 (Eldon item 27): a background job resolves its function by name with no override, so a job whose
    method, Scheduled Job Type `job_type` or `frappe.enqueue` `function` names the upstream cleanup, an alias of it
    or the exact upstream path is refused; only the replacement and unrelated jobs pass."""

    KEY, OURS, ALIASES = OverrideBypassTests.KEY, OverrideBypassTests.OURS, OverrideBypassTests.ALIASES
    RUN_SCHEDULED = "frappe.core.doctype.scheduled_job_type.scheduled_job_type.run_scheduled_job"
    CALL_WHITELISTED = "frappe.utils.safe_exec.call_whitelisted_function"

    def check(self, method, kwargs=None):
        return scope.job_bypasses_override(method, kwargs, {self.KEY: self.OURS})

    def test_upstream_cleanup_and_aliases_are_refused_by_method_and_by_kwarg(self):
        for name in (self.KEY, *self.ALIASES, f" {self.KEY} "):
            with self.subTest(name=name):
                self.assertTrue(self.check(name, {}))
                self.assertTrue(self.check(self.RUN_SCHEDULED, {"job_type": name}))
                self.assertTrue(self.check(self.CALL_WHITELISTED, {"function": name}))

    def test_replacement_and_unrelated_jobs_pass(self):
        self.assertFalse(self.check(self.OURS, {}))
        self.assertFalse(self.check(self.RUN_SCHEDULED, {"job_type": self.OURS}))
        self.assertFalse(self.check(self.CALL_WHITELISTED, {"function": self.OURS}))
        self.assertFalse(self.check(self.RUN_SCHEDULED, {"job_type": "change_engine.adapter.record_events.publish_pending"}))
        self.assertFalse(self.check("frappe.ping", {"queue": "short"}))

    def test_odd_values_never_raise_and_never_refuse(self):
        for method, kwargs in ((None, None), (["x"], {"job_type": 3}), (self.RUN_SCHEDULED, "not a dict"),
                               (b"x", {"function": {"m": self.KEY}})):
            with self.subTest(method=method, kwargs=kwargs):
                self.assertFalse(self.check(method, kwargs))


class LogValueTests(unittest.TestCase):
    """Round 5 (Eldon New 2): the bypass hooks log caller-supplied values before auth, each cut to 200 characters."""

    def test_every_value_is_cut_to_200_characters(self):
        for value in ("x" * 5000, ["y" * 5000], {"m": "z" * 5000}, b"b" * 5000):
            with self.subTest(kind=type(value).__name__):
                self.assertEqual(scope.log_value(value), repr(value)[:200])
        self.assertEqual(len(scope.log_value("x" * 5000)), 200)

    def test_short_values_are_whole_and_bad_values_do_not_raise(self):
        self.assertEqual(scope.log_value("frappe.client.get_list"), "'frappe.client.get_list'")
        self.assertEqual(scope.log_value(None), "None")

        class Unprintable:
            def __repr__(self):
                raise RuntimeError("no repr")

        self.assertEqual(scope.log_value(Unprintable()), "<unprintable>")


class JobAndScheduledJobHookTests(unittest.TestCase):
    """Round 5: the job and Scheduled Job Type refusals are registered, and every refusal logs through `log_value`."""

    def setUp(self):
        self.tree = ast.parse((ENGINE_PKG / "rq_job_controller.py").read_text(encoding="utf-8"))
        self.fns = {n.name: n for n in self.tree.body if isinstance(n, ast.FunctionDef)}

    def test_hooks_register_the_job_and_scheduled_job_type_refusals(self):
        tree = ast.parse((ENGINE_PKG / "hooks.py").read_text(encoding="utf-8"))
        values = {n.targets[0].id: n.value for n in tree.body
                  if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)}
        self.assertEqual(ast.literal_eval(values["before_job"]), ["change_engine.rq_job_controller.refuse_override_bypass_job"])
        # doc_events holds a comprehension, so read its literal entries one by one.
        entries = {ast.literal_eval(k): v for k, v in zip(values["doc_events"].keys, values["doc_events"].values) if k}
        self.assertEqual(ast.literal_eval(entries["Scheduled Job Type"]),
                         {"validate": "change_engine.rq_job_controller.refuse_overridden_scheduled_job"})

    def test_refusal_shapes(self):
        def raises(name):
            return [ast.unparse(n.exc) for n in ast.walk(self.fns[name]) if isinstance(n, ast.Raise)]

        plain_404 = "NotFound(response=Response('Not Found', status=404, mimetype='text/plain'))"
        self.assertEqual(raises("refuse_overridden_scheduled_job"), [plain_404])  # may be an HTTP answer (ADR-0016)
        self.assertEqual(raises("refuse_override_bypass_job"), ["frappe.PermissionError"])  # a job, never HTTP
        for name in ("refuse_override_bypass_job", "refuse_overridden_scheduled_job"):
            with self.subTest(name=name):
                self.assertIn("bypasses_override", ast.unparse(self.fns[name]))

    def test_refusals_log_only_bounded_values(self):
        for name in ("refuse_override_bypass", "refuse_override_bypass_job", "refuse_overridden_scheduled_job"):
            with self.subTest(name=name):
                calls = {ast.unparse(n.func) for n in ast.walk(self.fns[name]) if isinstance(n, ast.Call)}
                self.assertIn("_log_refusal", calls)
                self.assertFalse({c for c in calls if "logger" in c}, "log only through _log_refusal")
        log = ast.unparse(self.fns["_log_refusal"])
        self.assertIn("log_value(value)", log)
        self.assertIn("error('refused %s: %s', what, detail)", log)


class SinkTests(unittest.TestCase):
    """Round 7: the upstream sinks are scoped once, for every route, when `rq_job_controller` is imported."""

    SINKS = ENGINE_PKG / "sec_021_rq_sinks.py"

    def test_scheduled_methods_are_the_hook_registered_ones(self):
        events = {
            "all": ["a.b.one", 7, None],
            "daily_long": ("a.b.two",),
            "cron": {"0/15 * * * *": ["a.b.three"], "45 0 * * *": [], "bad": "a.b.not_a_list"},
            "weekly": "a.b.not_a_list_either",
        }
        self.assertEqual(scope.scheduled_methods(events), {"a.b.one", "a.b.two", "a.b.three"})
        for empty in (None, {}, {"all": None}, {"cron": {}}):
            with self.subTest(empty=empty):
                self.assertEqual(scope.scheduled_methods(empty), set())

    def test_controller_import_installs_the_sinks(self):
        """before_request and before_job import rq_job_controller before any handler or job runs (ADR-0099 2.2)."""
        tree = ast.parse((ENGINE_PKG / "rq_job_controller.py").read_text(encoding="utf-8"))
        imported = {ast.unparse(n) for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))}
        self.assertIn("import change_engine.sec_021_rq_sinks", imported)
        sinks = ast.parse(self.SINKS.read_text(encoding="utf-8"))
        self.assertEqual(ast.unparse(sinks.body[-1]), "install()")
        install = next(n for n in sinks.body if isinstance(n, ast.FunctionDef) and n.name == "install")
        assigned = {ast.unparse(t) for n in ast.walk(install) if isinstance(n, ast.Assign) for t in n.targets}
        self.assertEqual(assigned, {
            "upstream_rq_job.filter_current_site_jobs",
            "upstream_jobs.truncate_failed_registry",
            "upstream_jobs.Callback",
            "upstream_safe_exec._validate_attribute_read",
            "SandboxedEnvironment.is_safe_attribute",
        })

    def test_sinks_use_the_exact_predicate_and_refuse_by_type(self):
        sinks = ast.parse(self.SINKS.read_text(encoding="utf-8"))
        fns = {n.name: ast.unparse(n) for n in sinks.body if isinstance(n, ast.FunctionDef)}
        self.assertIn("site_job_ids(job_ids, getattr(frappe.local, 'site', None))", fns["filter_current_site_jobs"])
        self.assertIn("site_job_ids(registry.get_job_ids(), site)[limit:]", fns["truncate_failed_registry"])
        self.assertIn("isinstance(object, QUEUE_OBJECT_TYPES)", fns["_refuse_queue_objects"])
        self.assertIn("isinstance(obj, QUEUE_OBJECT_TYPES)", fns["_refuse_queue_objects_in_jinja"])
        types = next(n for n in sinks.body if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "QUEUE_OBJECT_TYPES")
        self.assertEqual(ast.unparse(types.value), "(Job, Queue, BaseRegistry, Worker, Redis)")
        callback = next(n for n in sinks.body if isinstance(n, ast.ClassDef) and n.name == "FunctionCallback")
        self.assertEqual([ast.unparse(b) for b in callback.bases], ["Callback"])
        init = ast.unparse(callback.body[-1])
        self.assertIn("if isinstance(func, str):\n        raise frappe.PermissionError(", init)
        self.assertIn("super().__init__(func, timeout)", init)

    def test_scheduled_job_type_runs_only_hook_methods(self):
        tree = ast.parse((ENGINE_PKG / "rq_job_controller.py").read_text(encoding="utf-8"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "HookOnlyScheduledJobType")
        execute = ast.unparse(next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "execute"))
        self.assertIn("scheduled_methods(frappe.get_hooks('scheduler_events'))", execute)
        self.assertIn("not self.server_script", execute)
        self.assertIn("raise frappe.PermissionError", execute)
        self.assertIn("_log_refusal(", execute)
        self.assertIn("return super().execute()", execute)


if __name__ == "__main__":
    unittest.main()
