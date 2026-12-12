"""The one tenant id rule for provisioning and the event emitter (ERP-039, Q-311, ADR-0099 item 1).

Standard library only and free of engine imports: `scripts/provision_tenant_site.py` loads this file by path on the
host, and the record event emitter imports it inside the site. Both therefore accept and refuse exactly the same ids.
Input is never normalised (no lower-casing, trimming or Unicode folding): anything that does not match is refused.
"""

from __future__ import annotations

import re

# ADR-0099 1.1: `t_`, then a lowercase letter or digit, lowercase letters, digits and `_`, no trailing `_`; 5-63
# characters. Same grammar as the runtime backend (adapter/frappe_backend.py `_SAFE_TENANT_RE`).
TENANT_ID_PATTERN = r"t_[a-z0-9][a-z0-9_]{1,59}[a-z0-9]"
_TENANT_ID_RE = re.compile(TENANT_ID_PATTERN)
# ADR-0016 / ADR-0099 1.5: an id that names the engine is refused on both sides, whatever its case.
_ENGINE_MARKER_RE = re.compile(r"frappe|erpnext", re.IGNORECASE)


def is_valid_tenant_id(value: object) -> bool:
    """True only for a str that matches the whole strict grammar and contains no engine marker."""
    return (type(value) is str and _TENANT_ID_RE.fullmatch(value) is not None
            and _ENGINE_MARKER_RE.search(value) is None)


def site_label(tenant_id: object) -> str:
    """The site host label for a valid tenant id (`_` -> `-`, ADR-0099 1.2); compared only, never parsed back."""
    if not is_valid_tenant_id(tenant_id):
        raise ValueError("invalid tenant id")
    return tenant_id.replace("_", "-")  # type: ignore[union-attr]
