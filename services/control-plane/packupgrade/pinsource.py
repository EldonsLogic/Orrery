"""What the country pack loader reads of the pin side (CMP-047, contract country-pack-store.md assumption 14, Q-755).

`{siteClass, pin, minIndexSeq, indexDigest, cohort}` of one company in one market, live from the registry's records and
never cached. The control plane writes them and the loader only reads. Read only; the caller takes the company from the
signed-in context (ADR-0071 item 2 step 1). It never fills in a value. It raises, with a `code`: `row_missing` (no
registry row), `unsigned_repo_pack` (a draft for a production company) and `registry_unavailable` (a record is missing,
not valid or does not belong to the others). The loader (CMP-044) keeps `unsigned_repo_pack` and answers
`registry_unavailable` for everything else. The pin is the whole record, with the ids of staff (`changedBy`,
`approval`): the loader never copies them into anything the company can read."""
from __future__ import annotations

import re

from .approval import FOUNDER_ROLLBACK
from .pinregistry import (DIGEST_RE, PACK_ID_RE, PUBLISH_RE, REF_RE, SUBJECT_RE, PinRegistry, _full, _int, _need, _read)

TIME_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z")
SIGNED = {"contentDigest": DIGEST_RE, "publishId": PUBLISH_RE}
FIELDS = {"v", "typ", "tenantId", "source", "countryCode", "packId", "version", "pinSeq", "changeKind", "changedBy",
          "approval", "changedAt", "auditId"}
APPROVALS = {"accountant_boundary": {"kind", "ref", "scheduleRef"}, "founder_rollback": set(FOUNDER_ROLLBACK),
             "repo_draft": {"kind", "ref"}}


def _whole(pin) -> bool:
    """Is every field there that `country-pack-pin.schema.json` asks for, and no other one? The registry's own check
    (`_pin`) looks at what names the pin; a pin with a damaged content digest or approval would pass it."""
    signed, by, approval = pin["source"] == "store", pin.get("changedBy"), pin.get("approval")
    kind = pin.get("changeKind")
    needs = "repo_draft" if not signed else "founder_rollback" if kind == "rollback" else "accountant_boundary"
    return (set(pin) == FIELDS | ({*SIGNED, "indexSeqAtPin"} if signed else set())
            and _int(pin["v"]) and pin["v"] == 1 and pin["typ"] == "country_pack_pin"
            and _full(PACK_ID_RE, pin["packId"]) and _full(TIME_RE, pin["changedAt"])
            and (not signed or _int(pin["indexSeqAtPin"]) and all(_full(rx, pin[k]) for k, rx in SIGNED.items()))
            and kind in (("initial", "upgrade", "republish", "rollback") if signed else ("initial", "upgrade"))
            and isinstance(by, dict) and set(by) == {"actorKind", "subject", "tokenId"}
            and by["actorKind"] in ("staff", "service")
            and _full(SUBJECT_RE, by["subject"]) and _full(REF_RE, by["tokenId"])
            and isinstance(approval, dict) and set(approval) == APPROVALS[needs] and approval["kind"] == needs
            and all(_full(SUBJECT_RE if k == "approvedBy" else REF_RE, approval[k]) for k in approval))


class PinSource:
    def __init__(self, registry: PinRegistry):
        self.reg = registry

    def read(self, tenant_id, country) -> dict:
        """`pin` is None when the company has none (the loader refuses `pin_missing`): none yet, or its draft was
        removed, although the store keeps that record. Both floor values are None only when the market has no floor row
        and the company no signed pin: a draft also loads in a market that has no signed index yet."""
        reg = self.reg
        row = reg._row(tenant_id, country)
        pin = reg._pin(row)
        _need(pin is None or _read(_whole, pin), "registry_unavailable")
        _need(pin is None or pin["source"] == "store" or row["siteClass"] != "production", "unsigned_repo_pack")
        floor = _read(reg.store.get_floor, country, reg.key_env)
        none_yet = floor is None and (pin is None or pin["source"] == "repo")
        _need(none_yet or reg._floor_ok(floor, country), "registry_unavailable")
        return {"siteClass": row["siteClass"], "cohort": row["cohort"], "pin": pin,
                "minIndexSeq": None if none_yet else floor["minIndexSeq"],
                "indexDigest": None if none_yet else floor["indexDigest"]}
