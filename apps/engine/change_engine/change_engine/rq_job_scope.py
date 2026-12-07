"""SEC-021 / R-032: which background job ids belong to a site. Standard library only.

The engine names every job it enqueues `<site>::<id>`. The pinned upstream list filter keeps ids
that merely start with the site name, so site `acme` also matched `acme2::...` and `acme.sa::...`.
This predicate needs the exact `<site>::` prefix and fails closed (ADR-0099 2.2): no site, an empty
or non-string site, a site containing any `:`, a non-string id, or an id without the separator
matches nothing. A site name never contains `:` (ADR-0099 2.3), so a malformed current site such as
`acme:` is refused rather than allowed to share matches with `acme`.

`bypasses_override` (SEC-021 round 1) spots a request that would reach an overridden upstream
function by a route that skips the override, such as the upload callback or a re-exported alias.
"""

SEPARATOR = "::"
FORBIDDEN_IN_SITE = ":"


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
