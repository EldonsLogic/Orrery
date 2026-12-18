"""SEC-021 / R-032 slice 2a: the RQ Worker list and single read show a running job only by its exact `<site>::` id.

Offline. The engine runtime is not installed here, so each test loads `change_engine.rq_worker_controller` against a
stub upstream module that repeats the pinned upstream RQ Worker read path (frappe v15.131.0,
frappe/core/doctype/rq_worker/rq_worker.py lines 39-66 and 83-91, commit 60bcacf2d515f87b31365c9c236740c1d9d938bb,
https://raw.githubusercontent.com/frappe/frappe/60bcacf2d515f87b31365c9c236740c1d9d938bb/frappe/core/doctype/rq_worker/rq_worker.py,
accessed 2026-12-18), its line-90 prefix check included, so the tests prove the override defeats that check.
The stubs live only inside each test (`patch.dict(sys.modules)`), so no other test file in the same run sees them.

Workers are shared by every site on the bench: the list and the count are not per site. Only `current_job_id` is.
Synthetic data only.
"""
from __future__ import annotations

import ast
import contextlib
import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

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
        return frappe._dict(name=worker.name, worker_name=worker.name, pid=worker.pid, current_job_id=current_job)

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
EXPECTED = {OWN: OWN, OWN_ODD: OWN_ODD, None: None, **dict.fromkeys(TWINS)}


class WorkerListScopeTests(unittest.TestCase):
    def test_upstream_shows_the_prefix_twins_running_jobs(self):
        """Control: the stub repeats the pinned leak, so the tests below would catch its return."""
        with _controller(jobs=ALL_JOBS) as (_, upstream, _state):
            shown = {row.current_job_id for row in upstream.get_list({})}
        self.assertLessEqual(set(TWINS), shown)

    def test_list_shows_only_this_sites_running_jobs(self):
        with _controller(jobs=ALL_JOBS) as (module, _, _state):
            rows = module.SiteScopedRQWorker.get_list({})
        self.assertEqual([row.current_job_id for row in rows], [EXPECTED[job] for job in ALL_JOBS])

    def test_list_keeps_every_worker_and_upstream_paging(self):
        """Workers are shared by every site: none is dropped, only the foreign running job id is blanked."""
        with _controller(jobs=ALL_JOBS) as (module, upstream, _state):
            ours = module.SiteScopedRQWorker.get_list({"start": 1, "page_length": 3})
            theirs = upstream.get_list({"start": 1, "page_length": 3})
            self.assertEqual([row.name for row in ours], [row.name for row in theirs])
            self.assertEqual(module.SiteScopedRQWorker.get_count({}), upstream.get_count({}))

    def test_single_read_shows_only_this_sites_running_job(self):
        with _controller(jobs=ALL_JOBS) as (module, _, _state):
            for i, job in enumerate(ALL_JOBS):
                with self.subTest(job=job):
                    self.assertEqual(module.SiteScopedRQWorker(f"w{i}").current_job_id, EXPECTED[job])

    def test_single_read_of_a_missing_worker_stays_not_found(self):
        with _controller(jobs=(OWN,)) as (module, _, _state):
            frappe = sys.modules["frappe"]
            with self.assertRaises(frappe.DoesNotExistError):
                module.SiteScopedRQWorker("no-such-worker")

    def test_shorter_site_never_sees_the_longer_twins_job(self):
        """Both directions of the `x` / `x.sa` pair: site `a` must not see `a.sa::`, and `a.sa` still sees it."""
        with _controller(site="a", jobs=(OWN,)) as (module, _, _state):
            self.assertIsNone(module.SiteScopedRQWorker.get_list({})[0].current_job_id)
            self.assertIsNone(module.SiteScopedRQWorker("w0").current_job_id)


class FailClosedTests(unittest.TestCase):
    def test_unreadable_site_refuses_before_upstream_runs(self):
        """No site, an empty or non-string one, or one with `:` refuses, with the worker busy or idle."""
        for site in UNREADABLE_SITES:
            for jobs in ((None,), (OWN, *TWINS)):
                with self.subTest(site=site, jobs=jobs), _controller(site=site, jobs=jobs) as (module, _, state):
                    frappe = sys.modules["frappe"]
                    with self.assertRaises(frappe.PermissionError):
                        module.SiteScopedRQWorker.get_list({})
                    with self.assertRaises(frappe.PermissionError):
                        module.SiteScopedRQWorker("w0")
                    self.assertEqual(state["upstream_reads"], 0)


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

    def test_override_wraps_both_upstream_read_paths(self):
        """Upstream list and single read both call `serialize_worker`; both must be overridden."""
        tree = ast.parse((ENGINE_PKG / "rq_worker_controller.py").read_text(encoding="utf-8"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "SiteScopedRQWorker")
        self.assertEqual({n.name for n in cls.body if isinstance(n, ast.FunctionDef)}, {"load_from_db", "get_list"})


if __name__ == "__main__":
    unittest.main()
