"""SEC-021 / R-032 slice 2a (ADR-0099 section 4): RQ Worker data is withheld from tenants, not scoped.

Workers are shared by every site on the bench and no tenant owns them. Upstream (frappe v15.131.0,
frappe/core/doctype/rq_worker/rq_worker.py) gives every site's System Manager bench-wide worker data on three paths:
by id (`load_from_db`, lines 39-46) and list (`get_list`, lines 49-62) return per-worker fields (name, queues, state,
PID, heartbeat, birth date, job counts, working time, utilisation, and `current_job_id`, which line 90 keeps when it
starts with the site name without `::`, so site `x` saw the running jobs of its prefix twin `x.sa`); count
(`get_count`, lines 65-66) returns the bench-wide number of workers. An exact `<site>::` check could scope only the
running job, and a row with that blanked would still show a busy worker, its name and its PID. So this class
withholds all three:
- list: no rows;
- count: 0;
- by id: every worker name answers exactly as a missing worker (`frappe.DoesNotExistError`), without reading Redis.

Every read of the virtual doctype resolves this class: the desk and REST list and count (`DatabaseQuery.execute`'s
virtual branch, reportview, `frappe.client.get_list` and `get_count`, API v2), `frappe.client.get_value` (through
`get_list`), the single read (`get_doc` then `load_from_db`), and the System Health Report's `frappe.get_all`, which
then reports no workers (it loops over the rows, so no division by zero). Tenants see their own jobs through the
site-scoped RQ Job doctype instead. Operators read workers on the bench itself (for example `bench doctor`).

Fails closed (ADR-0099 2.2): when the current site cannot be read (none, empty, not a string, or containing `:`),
all three paths refuse with `frappe.PermissionError` before anything else runs.

Registered from hooks.py (`override_doctype_class`); upstream code is not edited.
"""

import frappe
from frappe.core.doctype.rq_worker.rq_worker import RQWorker

from change_engine.rq_job_scope import FORBIDDEN_IN_SITE


def _require_readable_site():
    """Refuse when the current site cannot be read: a read never runs without a site."""
    site = getattr(frappe.local, "site", None)
    if not isinstance(site, str) or not site or FORBIDDEN_IN_SITE in site:
        raise frappe.PermissionError


class SiteScopedRQWorker(RQWorker):
    def load_from_db(self):
        _require_readable_site()
        raise frappe.DoesNotExistError  # upstream's answer for a missing worker, so a real one is not told apart

    @staticmethod
    def get_list(args):
        _require_readable_site()
        return []

    @staticmethod
    def get_count(args):
        _require_readable_site()
        return 0
