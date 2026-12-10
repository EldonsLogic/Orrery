"""SEC-021 / R-032: which background job ids belong to a site. Standard library only.

The engine names every job it enqueues `<site>::<id>`. The pinned upstream list filter keeps ids
that merely start with the site name, so site `acme` also matched `acme2::...` and `acme.sa::...`.
This predicate needs the exact `<site>::` prefix and fails closed (ADR-0099 2.2): no site, an empty
or non-string site, a site containing any `:`, a non-string id, or an id without the separator
matches nothing. A site name never contains `:` (ADR-0099 2.3), so a malformed current site such as
`acme:` is refused rather than allowed to share matches with `acme`.

`bypasses_override` (SEC-021 round 1) spots a request that would reach an overridden upstream
function by a route that skips the override, such as the upload callback or a re-exported alias.
`job_bypasses_override` (round 5) applies the same rule to a background job before it runs.
`scheduled_methods` (round 7) lists the methods a Scheduled Job Type may run: those registered in hooks.
"""

SEPARATOR = "::"
FORBIDDEN_IN_SITE = ":"
LOG_LIMIT = 200
# Job kwargs that name a function the job will resolve: a Scheduled Job Type's method (`job_type`, upstream
# scheduled_job_type.py run_scheduled_job) and `frappe.enqueue` from a template or script (`function`,
# upstream safe_exec.py safe_enqueue).
JOB_NAME_KWARGS = ("job_type", "function")


def site_job_ids(job_ids, site):
    """The ids in `job_ids` that belong to `site` exactly, in their original order."""
    if not isinstance(site, str) or not site or FORBIDDEN_IN_SITE in site:
        return []
    prefix = site + SEPARATOR
    return [job_id for job_id in job_ids if isinstance(job_id, str) and job_id.startswith(prefix)]


def bypasses_override(path, cmd, method, overrides):
    """True when a request could call an overridden upstream function without its override.

    `overrides` maps each upstream dotted path to its replacement (a string or a list, as in hooks.py).
    The engine applies an override by exact string, and only on its RPC dispatch: the `/method/` path
    and the `cmd` form value. The upload callbacks call the `method` form value without resolving
    overrides, and any module that imports the upstream function by name (upstream test modules do)
    reaches it under another path. So every dispatch name whose last part is an overridden function's
    name is refused unless it is the replacement, or the exact upstream path on RPC dispatch.
    Non-string values are ignored: the engine cannot resolve them to a function.
    """
    protected = {key.rsplit(".", 1)[-1] for key in overrides}
    replacements = set()
    for value in overrides.values():
        replacements.update([value] if isinstance(value, str) else value)
    parts = path.split("/") if isinstance(path, str) else []
    rpc = parts[parts.index("method") + 1 :] if "method" in parts else []
    candidates = [(name, True) for name in rpc + [cmd]] + [(method, False)]
    for name, is_rpc in candidates:
        if not isinstance(name, str):
            continue
        if name.strip().rsplit(".", 1)[-1] not in protected or name in replacements:
            continue
        if not (is_rpc and name in overrides):
            return True
    return False


def job_bypasses_override(method, kwargs, overrides):
    """True when a background job would run an overridden upstream function without its override.

    The worker resolves the job's method with no override (upstream background_jobs.py execute_job), and a
    Scheduled Job Type runs its method the same way (scheduled_job_type.py execute). So the job's method and
    the names in `JOB_NAME_KWARGS` are checked as non-RPC names: refused when the last part is an overridden
    function's name, unless the name is the replacement. That also refuses the exact upstream path.
    """
    names = [method]
    if isinstance(kwargs, dict):
        names += [kwargs.get(key) for key in JOB_NAME_KWARGS]
    return any(bypasses_override(None, None, name, overrides) for name in names)


def scheduled_methods(scheduler_events):
    """The method names an app registers in `scheduler_events`, the only ones a Scheduled Job Type may run.

    Same shape as upstream `insert_events`: each event type maps to a list of methods, and `cron` maps each
    cron format to a list. Anything else (a non-string method, a malformed entry) adds nothing.
    """
    methods = set()
    for events in (scheduler_events or {}).values():
        groups = events.values() if isinstance(events, dict) else [events]
        for group in groups:
            if isinstance(group, (list, tuple)):
                methods.update(name for name in group if isinstance(name, str))
    return methods


def log_value(value, limit=LOG_LIMIT):
    """`repr(value)` cut to `limit` characters, for logging a caller-supplied value (never raises)."""
    try:
        return repr(value[: limit + 1] if isinstance(value, str) else value)[:limit]
    except Exception:
        return "<unprintable>"
