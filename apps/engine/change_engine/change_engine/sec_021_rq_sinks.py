"""SEC-021 / R-032 round 7: scope the upstream functions that act on background jobs at the sink.

Earlier rounds refused each route to the upstream failed-job cleanup by name (aliases, upload callback, jobs,
Scheduled Job Types). Every route still ended in the same upstream code, so this module fixes that code once,
for every caller, in every web and worker process:

- `filter_current_site_jobs` (upstream rq_job.py) keeps ids that start with the site name without `::`, so
  `acme` matched `acme2::` and `x` matched `x.sa::`. The upstream cleanup, its re-exports in upstream test
  modules and the upstream job list all read this module global when they run, so rebinding it to the exact
  predicate scopes all of them, whatever route reaches them (RPC alias, upload callback, a job, a template, a
  virtual field, a Scheduled Job Type).
- `truncate_failed_registry` (upstream background_jobs.py), the default failure callback of every job, trims
  every site's failed-job registry to one bench-wide limit. Rebound so a failing job trims only its own site.
  RQ resolves the callback by dotted name when the job fails, so already-enqueued jobs use this version too.
- The sandboxes (RestrictedPython for safe_eval and safe_exec, the Jinja sandbox) refuse every attribute read
  on an RQ job, queue, registry or worker, or a Redis client. A sandboxed expression can otherwise reach one
  (`frappe.enqueue(...)` and `doc.queue_action(..., enqueue_after_commit=False)` return the RQ job) and use
  its `connection` to delete any site's jobs. The refusal is by type, never by the expression's text.
- `Callback` (rq, used by upstream `enqueue` for `on_success` and `on_failure`) also takes a dotted name, which the
  worker imports and calls with the job and the raw Redis client when the job ends. Upstream only ever passes a
  function, but a sandbox can pass a name through `frappe.enqueue(..., on_failure="...")`, which runs any importable
  function in the worker. Rebound to a version that refuses a name: a refusal by type, not by the name's text.

`install()` runs when this module is imported. Round 10: every engine entry imports it at start-up, before the process
serves a request or takes a job (installing from the hooks was too late: a job's process resolves the failure callback,
and a web request handles its login, before the first hook runs, and hooks come from a cache):
- web (dev `start`, the hosted `change_engine.wsgi` and the SEC-004 raw WSGI): `infra/dev/docker/entrypoint.sh` exports
  `GUNICORN_CMD_ARGS=--config=python:change_engine.sec_021_rq_sinks` to every command it runs, so the gunicorn master
  loads this module as its configuration, which installs, before it forks a worker. Gunicorn reads only names that
  match its settings, and this module defines none, so no gunicorn setting changes;
- worker: the entrypoint's `worker` runs `run_bench_command`, which installs before the worker starts; every job runs
  in a process forked from it.
`rq_job_controller` still imports it (idempotent), so a process started any other way (a bench console, `bench execute`,
a migrate) installs when a request or job hook first runs (ADR-0099 3.7 "Known limit").
"""

import warnings

import frappe
import frappe.core.doctype.rq_job.rq_job as upstream_rq_job
import frappe.utils.background_jobs as upstream_jobs
import frappe.utils.safe_exec as upstream_safe_exec
from frappe.utils import create_batch
from jinja2.sandbox import SandboxedEnvironment
from redis import Redis
from rq import Callback
from rq.job import Job
from rq.queue import Queue
from rq.registry import BaseRegistry
from rq.worker import Worker

from change_engine.rq_job_scope import site_job_ids

# Objects a sandbox must never read: each one leads to the shared Redis queue server, which holds every site's jobs.
QUEUE_OBJECT_TYPES = (Job, Queue, BaseRegistry, Worker, Redis)


def filter_current_site_jobs(job_ids):
    """Upstream name and signature; keeps only this site's exact `<site>::` ids."""
    return site_job_ids(job_ids, getattr(frappe.local, "site", None))


def truncate_failed_registry(job, connection, type, value, traceback):
    """Upstream failure callback, limited to the failing job's own site (upstream trims every site's jobs)."""
    site = upstream_jobs.get_queue_args(job).get("site")
    conf = frappe.conf if frappe.conf else frappe.get_conf(site=site)
    limit = (conf.get("rq_failed_jobs_limit") or upstream_jobs.RQ_FAILED_JOBS_LIMIT) - 1
    for queue in upstream_jobs.get_queues(connection=connection):
        registry = queue.failed_job_registry
        for batch in create_batch(site_job_ids(registry.get_job_ids(), site)[limit:], 100):
            for job_obj in Job.fetch_many(job_ids=batch, connection=connection):
                if job_obj:
                    registry.remove(job_obj, delete_job=True)


class FunctionCallback(Callback):
    """Upstream `enqueue` builds its job callbacks through this name; only a function is accepted, never a name."""

    def __init__(self, func, timeout=None):
        if isinstance(func, str):
            raise frappe.PermissionError("A background job callback must be a function, not a name")
        super().__init__(func, timeout)


def _refuse_queue_objects(read):
    def validate_attribute_read(object, name):
        if isinstance(object, QUEUE_OBJECT_TYPES):
            raise SyntaxError(f"Reading {type(object).__name__} attributes is not allowed")
        return read(object, name)

    validate_attribute_read.sec_021 = True
    return validate_attribute_read


def _refuse_queue_objects_in_jinja(is_safe):
    def is_safe_attribute(self, obj, attr, value):
        if isinstance(obj, QUEUE_OBJECT_TYPES):
            return False
        return is_safe(self, obj, attr, value)

    is_safe_attribute.sec_021 = True
    return is_safe_attribute


def install():
    """Rebind the upstream sinks in this process. Idempotent."""
    upstream_rq_job.filter_current_site_jobs = filter_current_site_jobs
    upstream_jobs.truncate_failed_registry = truncate_failed_registry
    upstream_jobs.Callback = FunctionCallback
    if not getattr(upstream_safe_exec._validate_attribute_read, "sec_021", False):
        upstream_safe_exec._validate_attribute_read = _refuse_queue_objects(upstream_safe_exec._validate_attribute_read)
    if not getattr(SandboxedEnvironment.is_safe_attribute, "sec_021", False):
        SandboxedEnvironment.is_safe_attribute = _refuse_queue_objects_in_jinja(SandboxedEnvironment.is_safe_attribute)


def run_bench_command():
    """Run a bench command (`frappe worker ...` from argv) as `bench` does, with the sinks already installed.

    `bench worker` runs `python -m frappe.utils.bench_helper frappe worker ...` in `sites/`; the entrypoint runs
    `python -c 'from change_engine.sec_021_rq_sinks import run_bench_command; run_bench_command()' frappe worker ...`
    there instead, so importing this module (which installs) comes first."""
    from frappe.utils import bench_helper

    if not frappe._dev_server:  # what bench_helper does when run as a script
        warnings.simplefilter("ignore")
    bench_helper.main()


install()
