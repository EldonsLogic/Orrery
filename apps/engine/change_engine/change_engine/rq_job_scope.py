"""SEC-021 / R-032: which background job ids belong to a site. Standard library only.

The engine names every job it enqueues `<site>::<id>`. The pinned upstream list filter keeps ids
that merely start with the site name, so site `acme` also matched `acme2::...` and `acme.sa::...`.
This predicate needs the exact `<site>::` prefix and fails closed: no site, a non-string site or
id, or an id without the separator matches nothing.
"""

SEPARATOR = "::"


def site_job_ids(job_ids, site):
    """The ids in `job_ids` that belong to `site` exactly, in their original order."""
    if not isinstance(site, str) or not site or SEPARATOR in site:
        return []
    prefix = site + SEPARATOR
    return [job_id for job_id in job_ids if isinstance(job_id, str) and job_id.startswith(prefix)]
