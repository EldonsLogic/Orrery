"""SEC-021 / R-032: exact `<site>::` scoping for the RQ Job list, count, single read and failed-job cleanup.

The pinned upstream `filter_current_site_jobs` keeps job ids that start with the site name without
the `::` separator, so site `acme` could list (with kwargs and tracebacks) and delete the jobs of
`acme2` or `acme.sa`. Single-job actions already check the exact prefix upstream
(`for_current_site`), but the upstream single-job load fetches the job first and then answers a
foreign id differently from a missing one, so the load is overridden too.

Registered from hooks.py (`override_doctype_class`, `override_whitelisted_methods`, `before_request`);
upstream code is not edited. Upstream `get_list` and `get_count` call `RQJob.get_matching_job_ids` by
the upstream class name, so this class overrides all three.
"""

import frappe
from frappe.core.doctype.rq_job.rq_job import RQJob, serialize_job
from frappe.utils import cint, create_batch
from frappe.utils.background_jobs import get_queues, get_redis_conn
from rq.exceptions import NoSuchJobError
from rq.job import Job
from werkzeug.exceptions import NotFound
from werkzeug.wrappers import Response

from change_engine.rq_job_scope import bypasses_override, site_job_ids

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
        try:
            frappe.logger("rq_job_scope").warning(
                "refused override bypass: path=%r cmd=%r method=%r", path, form.get("cmd"), form.get("method")
            )
        except Exception:
            pass
        raise NotFound(response=Response("Not Found", status=404, mimetype="text/plain"))
