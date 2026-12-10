"""SEC-021 / R-032: exact `<site>::` scoping for the RQ Job list, count, single read and failed-job cleanup.

The pinned upstream `filter_current_site_jobs` keeps job ids that start with the site name without
the `::` separator, so site `acme` could list (with kwargs and tracebacks) and delete the jobs of
`acme2` or `acme.sa`. Single-job actions already check the exact prefix upstream
(`for_current_site`), but the upstream single-job load fetches the job first and then answers a
foreign id differently from a missing one, so the load is overridden too.

Registered from hooks.py (`override_doctype_class`, `override_whitelisted_methods`, `before_request`);
upstream code is not edited. Upstream `get_list` and `get_count` call `RQJob.get_matching_job_ids` by
the upstream class name, so this class overrides all three.

Round 7: importing this module installs the upstream sinks (`sec_021_rq_sinks`), and a Scheduled Job Type runs
only a method an installed app registers in `scheduler_events` (`HookOnlyScheduledJobType`).
"""

import frappe
from frappe.core.doctype.rq_job.rq_job import RQJob, serialize_job
from frappe.core.doctype.scheduled_job_type.scheduled_job_type import ScheduledJobType
from frappe.utils import cint, create_batch
from frappe.utils.background_jobs import get_queues, get_redis_conn
from rq.exceptions import NoSuchJobError
from rq.job import Job
from werkzeug.exceptions import NotFound
from werkzeug.wrappers import Response

import change_engine.sec_021_rq_sinks  # noqa: F401  (installs the upstream sinks on import)
from change_engine.rq_job_scope import (
    bypasses_override,
    job_bypasses_override,
    log_value,
    scheduled_methods,
    site_job_ids,
)

UPSTREAM_REMOVE_FAILED_JOBS = "frappe.core.doctype.rq_job.rq_job.remove_failed_jobs"


def _current_site():
    return getattr(frappe.local, "site", None)


def _own_job(job_id):
    """This site's job, or None for a foreign id (checked before Redis is read) and for a missing one."""
    if not site_job_ids([job_id], _current_site()):
        return None
    try:
        return Job.fetch(job_id, connection=get_redis_conn())
    except NoSuchJobError:
        return None


class SiteScopedRQJob(RQJob):
    def load_from_db(self):
        # One refusal, raised from one place with no chained exception, for foreign and missing ids alike.
        job = _own_job(self.name)
        if job is None:
            raise frappe.DoesNotExistError
        self.init_from_dict(serialize_job(job))
        self._job_obj = job

    @staticmethod
    def get_matching_job_ids(args) -> list[str]:
        # Upstream returns a superset (site-name prefix without `::`); keep only this site's exact ids.
        return site_job_ids(RQJob.get_matching_job_ids(args), _current_site())

    @staticmethod
    def get_list(args):
        start = cint(args.get("start")) or 0
        page_length = cint(args.get("page_length")) or 20
        order_desc = "desc" in (args.get("order_by") or "")
        matched = SiteScopedRQJob.get_matching_job_ids(args)[start : start + page_length]
        jobs = Job.fetch_many(job_ids=matched, connection=get_redis_conn())
        # Recheck the fetched ids, so the page can never carry another site's job.
        rows = [serialize_job(job) for job in jobs if job and site_job_ids([job.id], _current_site())]
        return sorted(rows, key=lambda row: row.modified, reverse=order_desc)

    @staticmethod
    def get_count(args) -> int:
        return len(SiteScopedRQJob.get_matching_job_ids(args))


@frappe.whitelist()
def remove_failed_jobs():
    """Upstream behaviour (System Manager only, batches of 100), limited to this site's exact job ids."""
    frappe.only_for("System Manager")
    conn = get_redis_conn()
    for queue in get_queues():
        registry = queue.failed_job_registry
        for batch in create_batch(site_job_ids(registry.get_job_ids(), _current_site()), 100):
            for job in Job.fetch_many(job_ids=batch, connection=conn):
                if job:
                    registry.remove(job, delete_job=True)


def refuse_override_bypass():
    """before_request: refuse a request that would call an overridden upstream function without its override.

    The upload callbacks call the `method` form value directly, and upstream test modules re-export the
    upstream cleanup under other paths; neither resolves `override_whitelisted_methods`.

    The refusal is the route guard's fixed plain 404 (ADR-0016): an engine exception here could be
    rendered with its traceback, which names engine modules. The detail goes to the internal log only.
    """
    from change_engine.hooks import override_whitelisted_methods

    form = frappe.local.form_dict or {}
    path = getattr(getattr(frappe.local, "request", None), "path", "")
    if bypasses_override(path, form.get("cmd"), form.get("method"), override_whitelisted_methods):
        # This runs before auth: every logged value is caller-supplied, so each is cut to 200 characters.
        _log_refusal("override bypass", path=path, cmd=form.get("cmd"), method=form.get("method"))
        raise NotFound(response=Response("Not Found", status=404, mimetype="text/plain"))


def end_unanswered_request(response=None, request=None):
    """after_request: a request that has no response rolls back and closes its database session now.

    When building the response raises (a refused virtual-field read, or any failing `options` expression) and
    upstream's error handler raises again on the same document, the exception leaves upstream `application` before
    the wrapper that runs `frappe.destroy` exists; the finally block rolls back only unsafe methods, so a GET keeps
    its read transaction, and with it the metadata locks that stall DDL on the tables it read, until its thread's
    next request (SEC-021 round 10; frappe/app.py `application`). After-request hooks run in that finally block with
    `response=None`. A request that answered with an HTTP error (`return e`, also `response=None`) loses nothing:
    upstream commits only when the handler succeeded, and its own later `frappe.destroy` finds the session closed
    (a later query reconnects)."""
    if response is not None or not frappe.db:
        return
    try:
        frappe.db.rollback()
    finally:
        frappe.db.close()


def refuse_override_bypass_job(method=None, kwargs=None, **_ignored):
    """before_job: refuse a background job that would run an overridden upstream function without its override.

    The worker and a Scheduled Job Type's forced or scheduled run resolve the function by name with no override
    (SEC-021 round 5), so a job naming the upstream cleanup, or an alias of it, would bypass `remove_failed_jobs`
    above. The job fails before it runs; it is not an HTTP response, so no ADR-0016 shaping is needed.
    """
    from change_engine.hooks import override_whitelisted_methods

    if job_bypasses_override(method, kwargs, override_whitelisted_methods):
        job_kwargs = kwargs if isinstance(kwargs, dict) else {}
        _log_refusal("job", method=method, job_type=job_kwargs.get("job_type"), function=job_kwargs.get("function"))
        raise frappe.PermissionError


def refuse_overridden_scheduled_job(doc, method=None):
    """Scheduled Job Type validate: refuse a row whose method names an overridden upstream function.

    Its method runs with no override (upstream scheduled_job_type.py execute), on a schedule or through the
    whitelisted `execute_event`, and keeps running after the row is saved. With the ERP-020 guard off this
    refusal can be the HTTP answer to an insert or a save, so it is the route guard's fixed plain 404
    (ADR-0016) and nothing is committed. Rows saved before this check are refused by the before_job hook
    above when they run.
    """
    from change_engine.hooks import override_whitelisted_methods

    if bypasses_override(None, None, doc.get("method"), override_whitelisted_methods):
        _log_refusal("scheduled job type", method=doc.get("method"))
        raise NotFound(response=Response("Not Found", status=404, mimetype="text/plain"))


class HookOnlyScheduledJobType(ScheduledJobType):
    def execute(self):
        """Run only a method an installed app registers in `scheduler_events`; a Server Script row runs its script.

        Upstream runs `frappe.get_attr(self.method)()` with no whitelist check, on a schedule, on a forced run
        (`execute_event`) and in-process for any code holding the row, so a row naming any importable function,
        such as `purge_pending_jobs` (every queue of every site), would run it. Rows synced from hooks are the
        only ones upstream creates for a method.
        """
        if not self.server_script and self.method not in scheduled_methods(frappe.get_hooks("scheduler_events")):
            _log_refusal("scheduled job type run", method=self.method)
            raise frappe.PermissionError
        return super().execute()


def _log_refusal(what, **values):
    # Logging must never turn a refusal into a different answer, so a logging failure is ignored.
    # ERROR, not WARNING: the engine sets a module logger to ERROR unless DEV_SERVER is set, so a warning is dropped.
    try:
        detail = " ".join(f"{key}={log_value(value)}" for key, value in values.items())
        frappe.logger("rq_job_scope").error("refused %s: %s", what, detail)
    except Exception:
        pass
