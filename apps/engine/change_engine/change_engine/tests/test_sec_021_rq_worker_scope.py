"""SEC-021 / R-032 slice 2a (ADR-0099 section 4): RQ Worker data is withheld from tenants on all three read paths.

Offline. The engine runtime is not installed here, so each test loads `change_engine.rq_worker_controller` against a
stub upstream module that repeats the pinned upstream RQ Worker read path (frappe v15.131.0,
frappe/core/doctype/rq_worker/rq_worker.py lines 39-66 and 83-110, commit 60bcacf2d515f87b31365c9c236740c1d9d938bb,
https://raw.githubusercontent.com/frappe/frappe/60bcacf2d515f87b31365c9c236740c1d9d938bb/frappe/core/doctype/rq_worker/rq_worker.py,
accessed 2026-12-18), its line-90 prefix check included, so the control test shows what the override withholds.
The stubs live only inside each test (`patch.dict(sys.modules)`), so no other test file in the same run sees them.

Workers are shared by every site on the bench and no tenant owns them: the list has no rows, the count is 0 and a
real worker's name answers as a missing one. Synthetic data only.
"""
from __future__ import annotations

import ast
import contextlib
import importlib
import sys
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

from werkzeug.exceptions import NotFound
from werkzeug.serving import WSGIRequestHandler, make_server
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request, Response

from change_engine import wsgi
from change_engine.api import route_guard
from change_engine.tests import live_sec_004_bench_attacks as live
from change_engine.tests.live_sec_004_bench_attacks import (
    sec021_worker_by_id_routes,
    sec021_worker_count_routes,
    sec021_worker_list_routes,
)

ENGINE_PKG = Path(__file__).resolve().parents[1]
CONTROLLER = "change_engine.rq_worker_controller"
SITE = "a.sa"
OWN = "a.sa::own-1"
OWN_ODD = "a.sa:::own-2"  # still `a.sa::` + id (the RQ Job predicate keeps it too)
TWINS = ("a.sa.sa::twin-1", "a.saX::twin-2", "a.sa2::twin-3")
UNREADABLE_SITES = (None, "", 7, "a.sa:", ":")


class _Dict(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


class _Worker:
    def __init__(self, name, job, pid=100):
        self.name, self.pid, self._job = name, pid, job

    def get_current_job_id(self):
        return self._job


def _stub_modules(state):
    """`frappe` and the pinned upstream RQ Worker module, reduced to the read path the override wraps."""
    frappe = types.ModuleType("frappe")
    frappe.local = types.SimpleNamespace(site=state["site"])
    frappe._dict = _Dict

    class DoesNotExistError(Exception):
        pass

    class PermissionError(Exception):  # noqa: A001 (upstream name)
        pass

    frappe.DoesNotExistError, frappe.PermissionError = DoesNotExistError, PermissionError

    def get_workers():
        state["upstream_reads"] += 1
        return list(state["workers"])

    def serialize_worker(worker):
        current_job = worker.get_current_job_id()
        if current_job and not current_job.startswith(frappe.local.site):  # upstream line 90, unchanged
            current_job = None
        return frappe._dict(  # the shared fields upstream lines 93-110 return, reduced to synthetic values
            name=worker.name, worker_name=worker.name, pid=worker.pid, current_job_id=current_job,
            status="busy" if worker.get_current_job_id() else "idle", queue_type="short",
            failed_job_count=3, utilization_percent=40.0,
        )

    class Document:
        def __init__(self, name):
            self.name = name
            self.load_from_db()

        def init_from_dict(self, d):
            for key, value in d.items():
                setattr(self, key, value)

    class RQWorker(Document):  # upstream lines 39-66
        def load_from_db(self):
            workers = [w for w in get_workers() if w.name == self.name]
            if not workers:
                raise frappe.DoesNotExistError
            self.init_from_dict(serialize_worker(workers[0]))

        @staticmethod
        def get_list(args):
            start, page_length = int(args.get("start") or 0), int(args.get("page_length") or 0)
            valid = [w for w in get_workers() if w.pid]
            valid = valid[start : start + page_length] if page_length else valid[start:]
            return [serialize_worker(w) for w in valid]

        @staticmethod
        def get_count(args):
            return len(get_workers())

    upstream = types.ModuleType("frappe.core.doctype.rq_worker.rq_worker")
    upstream.RQWorker, upstream.serialize_worker, upstream.get_workers = RQWorker, serialize_worker, get_workers
    modules = {"frappe": frappe, "frappe.core.doctype.rq_worker.rq_worker": upstream}
    for parent in ("frappe.core", "frappe.core.doctype", "frappe.core.doctype.rq_worker"):
        modules[parent] = types.ModuleType(parent)
    return modules


@contextlib.contextmanager
def _controller(site=SITE, jobs=()):
    """The override and the stub upstream class, with one worker per job (None = idle) and one without a pid."""
    workers = [_Worker(f"w{i}", job) for i, job in enumerate(jobs)] + [_Worker("starting", None, pid=None)]
    state = {"site": site, "workers": workers, "upstream_reads": 0}
    with mock.patch.dict(sys.modules, _stub_modules(state)):
        sys.modules.pop(CONTROLLER, None)
        module = importlib.import_module(CONTROLLER)
        upstream = sys.modules["frappe.core.doctype.rq_worker.rq_worker"].RQWorker
        yield module, upstream, state


ALL_JOBS = (OWN, OWN_ODD, *TWINS, None)


def _health_report_summary(workers):
    """System Health Report `fetch_background_jobs` lines 165-179 at the pin: it sums and divides over the rows."""
    summary = {}
    for worker in workers:
        summary.setdefault(worker.queue_type, []).append(worker)
    return len(workers), [
        (queue_type, len(rows), sum(w.failed_job_count for w in rows), sum(w.utilization_percent for w in rows) / len(rows))
        for queue_type, rows in summary.items()
    ]


class UpstreamControlTests(unittest.TestCase):
    def test_upstream_shows_shared_worker_data_and_the_twins_running_jobs(self):
        """Control: the stub repeats the pinned upstream, so the tests below would catch any of it coming back."""
        with _controller(jobs=ALL_JOBS) as (_, upstream, _state):
            rows = upstream.get_list({})
            self.assertLessEqual(set(TWINS), {row.current_job_id for row in rows})  # line 90's prefix leak
            self.assertEqual({row.status for row in rows}, {"busy", "idle"})
            self.assertTrue(all(row.pid and row.name for row in rows))
            self.assertEqual(upstream.get_count({}), len(ALL_JOBS) + 1)  # bench-wide, the pid-less worker included
            self.assertEqual(upstream("w0").current_job_id, OWN)


class WithheldTests(unittest.TestCase):
    def test_list_has_no_rows_on_any_page(self):
        for args in ({}, {"start": 1, "page_length": 3}, {"start": 0, "page_length": 0}):
            with self.subTest(args=args), _controller(jobs=ALL_JOBS) as (module, _, state):
                self.assertEqual(module.SiteScopedRQWorker.get_list(args), [])
                self.assertEqual(state["upstream_reads"], 0)

    def test_count_is_zero(self):
        for jobs in ((), (None,), ALL_JOBS):
            with self.subTest(jobs=jobs), _controller(jobs=jobs) as (module, _, state):
                self.assertEqual(module.SiteScopedRQWorker.get_count({}), 0)
                self.assertEqual(state["upstream_reads"], 0)

    def test_a_real_worker_answers_as_a_missing_one(self):
        """Busy with this site's job, with a twin's job, or idle: the same exception as a name that does not exist."""
        with _controller(jobs=ALL_JOBS) as (module, _, state):
            frappe = sys.modules["frappe"]
            answers = {}
            for name in [f"w{i}" for i in range(len(ALL_JOBS))] + ["starting", "no-such-worker"]:
                with self.subTest(worker=name), self.assertRaises(frappe.DoesNotExistError) as caught:
                    module.SiteScopedRQWorker(name)
                answers[name] = (type(caught.exception), caught.exception.args)
            self.assertEqual(len(set(answers.values())), 1, answers)
            self.assertEqual(state["upstream_reads"], 0)

    def test_shorter_site_sees_nothing_of_the_longer_twins_running_job(self):
        """Site `a` against a job of `a.sa` (upstream line 90 would show it), and `a.sa` against its own job."""
        for site in ("a", SITE):
            with self.subTest(site=site), _controller(site=site, jobs=(OWN,)) as (module, _, _state):
                frappe = sys.modules["frappe"]
                self.assertEqual(module.SiteScopedRQWorker.get_list({}), [])
                self.assertEqual(module.SiteScopedRQWorker.get_count({}), 0)
                with self.assertRaises(frappe.DoesNotExistError):
                    module.SiteScopedRQWorker("w0")

    def test_system_health_report_summary_still_runs(self):
        """The report reads the list with `get_all`; with no rows it reports no workers and divides by nothing."""
        with _controller(jobs=ALL_JOBS) as (module, upstream, _state):
            self.assertEqual(_health_report_summary(module.SiteScopedRQWorker.get_list({})), (0, []))
            self.assertEqual(_health_report_summary(upstream.get_list({}))[0], len(ALL_JOBS))  # control


class FailClosedTests(unittest.TestCase):
    def test_unreadable_site_refuses_before_upstream_runs(self):
        """No site, an empty or non-string one, or one with `:` refuses on all three paths, busy or idle."""
        for site in UNREADABLE_SITES:
            for jobs in ((None,), (OWN, *TWINS)):
                with self.subTest(site=site, jobs=jobs), _controller(site=site, jobs=jobs) as (module, _, state):
                    frappe = sys.modules["frappe"]
                    with self.assertRaises(frappe.PermissionError):
                        module.SiteScopedRQWorker.get_list({})
                    with self.assertRaises(frappe.PermissionError):
                        module.SiteScopedRQWorker.get_count({})
                    with self.assertRaises(frappe.PermissionError):
                        module.SiteScopedRQWorker("w0")
                    self.assertEqual(state["upstream_reads"], 0)


class GuardOnTests(unittest.TestCase):
    """Guard-on pair of the live guard-off routes: the real ERP-020 request hook, offline (no engine serves it here)."""

    TOKEN = "t" * 48

    def _through_the_guard(self, path, token):
        """None when the guard lets the GET through, else its (status, body)."""
        request = Request(EnvironBuilder(path=path, headers={route_guard.TOKEN_HEADER: token} if token else {}).get_environ())
        frappe = mock.Mock(local=types.SimpleNamespace(request=request), form_dict=request.args.to_dict())
        env = {route_guard.TOKEN_ENV: self.TOKEN}
        with mock.patch.object(route_guard, "frappe", frappe), mock.patch.dict("os.environ", env):
            try:
                route_guard.enforce_internal_only()
            except NotFound as refusal:
                return refusal.response.status_code, refusal.response.get_data()
        return None

    def test_every_worker_route_gets_the_guards_plain_404(self):
        self.assertIsNone(self._through_the_guard("/api/resource/Customer", self.TOKEN))  # control: guard lets it through
        routes = sec021_worker_list_routes() + sec021_worker_count_routes() + sec021_worker_by_id_routes("w0")
        for label, path in routes:
            for token in (self.TOKEN, None):
                with self.subTest(route=label, gateway_token=bool(token)):
                    self.assertEqual(self._through_the_guard(path, token), (404, b"Not Found"))


class ServedGuardOnTests(unittest.TestCase):
    """The live class `GuardOnIsolation` passes against the real WSGI guard and fails when the guard is off.

    The engine behind the guard is a stub, so this proves the live checks, not the bench: only the CI run of
    sec-004-live-isolation.yml proves the served routes."""

    TOKEN = "t" * 48
    TENANTS = {key: {"site": f"{key}.localhost", "admin_password": "synthetic"} for key in ("a", "b", "t")}

    @classmethod
    def _engine(cls, env, start_response):
        """An unguarded engine: a site's own API token reads its policies, every other request is answered."""
        request = Request(env)
        status, body = 200, "{}"
        if "Authorization" in request.headers:
            key = request.host.partition(".")[0]
            own = request.headers["Authorization"] == f"token {key}"
            status, body = (200, "MARK-B" if key == "b" else "{}") if own else (401, "{}")
        return Response(body, status=status, mimetype="application/json")(env, start_response)

    def _serve(self, app):
        class Quiet(WSGIRequestHandler):
            def log(self, *args):
                pass

        server = make_server("127.0.0.1", 0, app, threaded=True, request_handler=Quiet)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_port

    def _run_live(self, guarded_app):
        """Each live check's name and whether it passed, with `guarded_app` on the guarded port."""
        ctx = {"engine_port": self._serve(self._engine), "guarded_port": self._serve(guarded_app),
               "internal_token": self.TOKEN}
        attrs = {"ctx": ctx, "A": self.TENANTS["a"], "B": self.TENANTS["b"], "T": self.TENANTS["t"],
                 "token_a": "a", "token_b": "b", "token_t": "t", "mark_b": "MARK-B",
                 "sid_a": "a", "sid_b": "b", "sid_t": "t"}
        case = type("Offline", (live.GuardOnIsolation,), attrs)("test_login_is_not_served")
        passed = {}
        for name, check in (("workers", lambda: case.check_worker_routes("a.localhost", "sid", "w0")),
                            ("jobs", case.test_no_background_job_route_is_served_on_any_site),
                            ("allowed", case.test_the_guard_serves_each_site_its_own_data_only),
                            ("login", case.test_login_is_not_served)):
            try:
                check()
                passed[name] = True
            except AssertionError:
                passed[name] = False
        return passed

    def test_live_checks_pass_with_the_guard_on_and_fail_with_it_off(self):
        with mock.patch.dict("os.environ", {route_guard.TOKEN_ENV: self.TOKEN}):
            on = self._run_live(wsgi.guard(self._engine))
            off = self._run_live(self._engine)
            blanket = self._run_live(lambda env, start: wsgi._not_found(start))
        self.assertEqual(on, dict.fromkeys(("workers", "jobs", "allowed", "login"), True))
        self.assertEqual(off, dict.fromkeys(("workers", "jobs", "allowed", "login"), False))
        self.assertFalse(blanket["allowed"], "a server that refuses everything must not pass as guarded")

    def test_a_context_without_a_separate_guarded_server_fails_closed(self):
        good = {"engine_port": 1, "guarded_port": 2, "internal_token": self.TOKEN}
        for ctx in ({**good, "guarded_port": 1}, {**good, "internal_token": ""}, {"engine_port": 1}):
            with self.subTest(ctx=ctx), mock.patch.object(live.LiveBench, "setUpClass"), \
                    mock.patch.object(live.GuardOnIsolation, "ctx", ctx, create=True), \
                    self.assertRaises(RuntimeError):
                live.GuardOnIsolation.setUpClass()


class HookTests(unittest.TestCase):
    def test_hooks_route_rq_worker_through_the_override(self):
        hooks = {}
        for node in ast.parse((ENGINE_PKG / "hooks.py").read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                with contextlib.suppress(ValueError):
                    hooks[node.targets[0].id] = ast.literal_eval(node.value)
        target = hooks["override_doctype_class"]["RQ Worker"]
        self.assertEqual(target, f"{CONTROLLER}.SiteScopedRQWorker")
        with _controller() as (module, upstream, _state):
            self.assertTrue(issubclass(getattr(module, target.rsplit(".", 1)[1]), upstream))

    def test_override_replaces_all_three_upstream_read_paths(self):
        """By id, list and count (upstream lines 39-66) are each replaced; none calls back into upstream."""
        tree = ast.parse((ENGINE_PKG / "rq_worker_controller.py").read_text(encoding="utf-8"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "SiteScopedRQWorker")
        methods = [n for n in cls.body if isinstance(n, ast.FunctionDef)]
        self.assertEqual({n.name for n in methods}, {"load_from_db", "get_list", "get_count"})
        names = {node.id for m in methods for node in ast.walk(m) if isinstance(node, ast.Name)}
        self.assertFalse(names & {"super", "RQWorker", "get_workers", "serialize_worker"}, names)


if __name__ == "__main__":
    unittest.main()
