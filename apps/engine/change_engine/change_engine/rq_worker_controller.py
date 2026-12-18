"""SEC-021 / R-032 slice 2a: an RQ Worker row shows only this site's running job, by the exact `<site>::` id.

Workers are shared by every site on the bench, so the worker list itself is not per site. The one per-site value
on a row is `current_job_id`, the job the worker is running now. The pinned upstream `serialize_worker`
(frappe/core/doctype/rq_worker/rq_worker.py line 90 at v15.131.0) keeps it when the id starts with the site name
without the `::` separator, so site `x` saw the running job ids of `x.sa` (the prefix twin). Its list and its
single read both call that function, so this class re-checks the value on both with the exact predicate the RQ Job
override uses (`site_job_ids`). Every desk and REST read of the virtual doctype (list, `get_value`, single read,
export, the System Health Report's `get_all`) goes through these two methods; the count has no job ids and stays
upstream.

Fails closed (ADR-0099 2.2): when the current site cannot be read (none, empty, not a string, or containing `:`),
the read is refused before upstream runs, whether a worker is busy or idle.

Registered from hooks.py (`override_doctype_class`); upstream code is not edited.
"""

import frappe
from frappe.core.doctype.rq_worker.rq_worker import RQWorker

from change_engine.rq_job_scope import FORBIDDEN_IN_SITE, site_job_ids


def _readable_site():
    """The current site, or a refusal when it cannot be read: a read never runs without a site to scope by."""
    site = getattr(frappe.local, "site", None)
    if not isinstance(site, str) or not site or FORBIDDEN_IN_SITE in site:
        raise frappe.PermissionError
    return site


def _own_job_id(job_id, site):
    """`job_id` when it is exactly this site's (`<site>::...`), else None (upstream's value for another site's job)."""
    return job_id if site_job_ids([job_id], site) else None


class SiteScopedRQWorker(RQWorker):
    def load_from_db(self):
        site = _readable_site()
        super().load_from_db()
        self.current_job_id = _own_job_id(self.current_job_id, site)

    @staticmethod
    def get_list(args):
        site = _readable_site()
        rows = RQWorker.get_list(args)
        for row in rows:
            row.current_job_id = _own_job_id(row.current_job_id, site)
        return rows
