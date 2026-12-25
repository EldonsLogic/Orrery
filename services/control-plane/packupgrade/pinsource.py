"""What the country pack loader reads of the pin side (CMP-047, contract country-pack-store.md assumption 14, Q-755).

`{siteClass, pin, minIndexSeq, indexDigest, cohort}` of one company in one market, live from the registry's records and
never cached. The control plane writes them and the loader only reads. Read only; the caller takes the company from the
signed-in context (ADR-0071 item 2 step 1). It raises when a record is missing, not valid or does not belong to the
others: the loader then refuses `registry_unavailable`. It never fills in a value."""
from __future__ import annotations

from .pinregistry import PinRegistry, _need, _read


class PinSource:
    def __init__(self, registry: PinRegistry):
        self.reg = registry

    def read(self, tenant_id, country) -> dict:
        """`pin` is None when the company has none (the loader refuses `pin_missing`): none yet, or its draft was
        removed, although the store keeps that record. The floor is needed for a signed pin only. Without one, and only
        then, both values may be None: a draft also loads in a market that has no signed index yet."""
        reg = self.reg
        row = reg._row(tenant_id, country)
        pin = reg._pin(row)
        _need(pin is None or pin["source"] == "store" or row["siteClass"] != "production", "unsigned_repo_pack")
        floor = _read(reg.store.get_floor, country, reg.key_env)
        valid = reg._floor_ok(floor, country)
        _need(valid or pin is None or pin["source"] == "repo", "registry_unavailable")
        return {"siteClass": row["siteClass"], "cohort": row["cohort"], "pin": pin,
                "minIndexSeq": floor["minIndexSeq"] if valid else None,
                "indexDigest": floor["indexDigest"] if valid else None}
