"""SEC-021 / R-032: exact `<site>::` scoping for the RQ Job list, count and failed-job cleanup.

The pinned upstream `filter_current_site_jobs` keeps job ids that start with the site name without
the `::` separator, so site `acme` could list (with kwargs and tracebacks) and delete the jobs of
`acme2` or `acme.sa`. Single-job reads and actions already check the exact prefix upstream
(`for_current_site`), so only the list, the count and `remove_failed_jobs` change.

Registered from hooks.py (`override_doctype_class`, `override_whitelisted_methods`); upstream code
is not edited. Upstream `get_list` and `get_count` call `RQJob.get_matching_job_ids` by the upstream
class name, so this class overrides all three.
"""

import frappe
from frappe.core.doctype.rq_job.rq_job import RQJob, serialize_job
from frappe.utils import cint, create_batch
from frappe.utils.background_jobs import get_queues, get_redis_conn
from rq.job import Job

from change_engine.rq_job_scope import site_job_ids

UPSTREAM_REMOVE_FAILED_JOBS = "frappe.core.doctype.rq_job.rq_job.remove_failed_jobs"


def _current_site():
    return getattr(frappe.local, "site", None)


class SiteScopedRQJob(RQJob):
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
