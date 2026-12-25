"""Where a company's first country pack version comes from (CMP-047, Tier 3 compliance; ADR-0152, Proposed).

A signed first version is the one the market's accountant approved in a schedule, never a caller's choice and never the
newest one; without one the call is refused. A repo pin names one draft pack that ships with the code, for sandbox and
test companies only. Both are written by the pin registry (`pinregistry.py`), with its audit entry and its one atomic
write. Callers: the scheduler service or a founder for a signed version, a founder alone for a draft."""
from __future__ import annotations

from packpublish.canon import canonical, digest

from .approval import accountant_boundary, boundary_refusal, gives_first_version
from .pinregistry import (COUNTRIES, PACK_ID_RE, REF_RE, SEMVER_RE, TENANT_RE, PinRegistry, _full, _need, _read,
                          _Refused, _refusal)


# refusals that say something was changed, or tried, that never should be: written to the audit stream
RECORDED = {"approval_missing", "approval_not_bound", "pack_content_mismatch", "unsigned_repo_pack"}
# the only final refusals of a first pin; every other one can pass later, with another schedule
FINAL = {"input_invalid", "actor_not_allowed", "request_reused", "already_pinned"}


class FirstPins:
    def __init__(self, registry: PinRegistry, *, repo_packs):
        self.reg, self.repo_packs = registry, repo_packs

    def first_pin(self, request_id, *, tenant_id, country, actor) -> dict:
        """A company's first signed version. The caller names no version: it is the one that the market's
        accountant approved for the company's cohort (`_first_version`), and without one the call is refused
        (`no_approved_version`). Also for a sandbox or test company that leaves its repo pin. There is no earlier
        signed version, so no `compatibilityRange` to check; the company's settings are."""
        try:
            _need(_full(REF_RE, request_id) and _full(TENANT_RE, tenant_id) and country in COUNTRIES, "input_invalid")
            changed_by = self.reg._actor(actor)
            fp = digest(canonical({"op": "first_pin", "tenantId": tenant_id, "countryCode": country}))
            replay = self.reg._replay(request_id, fp)
            if replay is not None:
                return replay
            row = self.reg._row(tenant_id, country)
            pin = self.reg._pin(row)
            _need(pin is None or pin["source"] == "repo", "already_pinned")
            idx, s, (pack, published) = self._first_version(
                row, lambda code, ref: self._record(request_id, changed_by, row, code, ref))

            def again():
                newest, now, _ = self._first_version(row)
                _need(now["id"] == s["id"], "no_approved_version")  # another schedule took its place meanwhile
                return newest

            content = self.reg._signed(pack, s["contentDigest"], s["publishId"], idx)
            return self.reg._commit(request_id, fp, row, pin, "initial", changed_by, content, accountant_boundary(s),
                                    "first_pin", published=published, schedule_ref=s["id"], recheck=again)
        except _Refused as e:
            return {**_refusal(e.code), "permanent": e.code in FINAL}

    def _first_version(self, row, record=lambda code, ref: None) -> tuple:
        """(newest index, schedule, what `_checked` returns) of the company's first version, from the first schedule that
        passes every check: the market's last completed one that names the company's cohort, else the open one that waits
        for this company. So a completed schedule that gives nothing any more (its approval no longer counts, or the
        company's settings do not fit its version) never keeps a new schedule from serving the company. When neither does, the
        first reason is the answer."""
        idx, codes = self.reg._index(row["countryCode"]), []
        for s in self._schedules(row):
            try:
                return idx, s, self._checked(idx, row, s)
            except _Refused as e:
                codes.append(e.code)
                if e.code in RECORDED:
                    record(e.code, s.get("id"))
        raise _Refused(next((c for c in codes if c != "no_approved_version"), "no_approved_version"))

    def _schedules(self, row):
        country, schedules = row["countryCode"], self.reg.schedules
        done = _read(schedules.last_completed, country, row["cohort"])
        if done is not None:
            yield done
        open_id = _read(schedules.open_schedule, country)
        if open_id is not None:
            yield _read(schedules.get_schedule, open_id)

    def _checked(self, idx, row, s) -> tuple:
        """The pack of schedule `s` and what its publish record says, when `s` may give this company its first
        version (`gives_first_version`): the version is still allowed, its accountant's approval is still the stored one,
        nobody stopped the same content later, and the company's settings fit."""
        tenant_id, country = row["tenantId"], row["countryCode"]
        _need(_read(lambda: self.reg._allowed(idx, s["targetVersion"]) is not None and gives_first_version(
            s, tenant_id=tenant_id, country=country, cohort=row["cohort"], now=self.reg._now())), "no_approved_version")
        code = _read(lambda: boundary_refusal(s, s["id"], stepups=self.reg.stepups, trusted=self.reg.trusted))
        _need(code is None, code)
        _need(_read(self.reg.schedules.stopped_after, s["id"]) is False, "content_stopped")
        self.reg._target(idx, row, s["targetVersion"], s["contentDigest"], s["publishId"])
        pack = self.reg._pack(country, s["targetVersion"], s["contentDigest"])
        self.reg._accepts(tenant_id, country, pack)
        return pack, self.reg._published(pack, s["contentDigest"], s["publishId"], idx)

    def _record(self, request_id, changed_by, row, code, schedule_ref=None):
        """One audit entry for a refusal in `RECORDED`; the same request again keeps the same id. Best effort: the
        refusal stands without it."""
        tenant_id, country = row["tenantId"], row["countryCode"]
        try:
            self.reg.audit.write(self.reg._audit_id("refused", request_id, tenant_id, country, code, schedule_ref), {
                "action": "country_pack.pin.refused", "phase": "refused", "code": code, "tenantId": tenant_id,
                "countryCode": country, "requestId": request_id, "scheduleRef": schedule_ref, "actor": changed_by,
                "at": self.reg._now()})
        except Exception:
            pass

    def repo_pin(self, request_id, *, tenant_id, country, version, approval, actor) -> dict:
        """Pin a sandbox or test company to one named draft pack that ships with the code (contract assumption 8):
        approval exactly `repoDraft`, no accountant and no signed-store checks. Founders only, never a service. The
        version is never picked here, and one that the code does not hold is refused. A company with a production row in
        any market, or already on a signed pin here, never gets one. A company on the list of the market's open schedule
        is refused too: it would vanish from that rollout and hold the whole market. Both are read again just before the
        write."""
        row = None
        try:
            _need(_full(REF_RE, request_id) and _full(TENANT_RE, tenant_id) and country in COUNTRIES
                  and _full(SEMVER_RE, version), "input_invalid")
            changed_by = self.reg._actor(actor)
            _need(changed_by["actorKind"] == "staff", "actor_not_allowed")
            _need(isinstance(approval, dict) and set(approval) == {"kind", "ref"} and approval["kind"] == "repo_draft"
                  and _full(REF_RE, approval["ref"]), "approval_invalid")
            fp = digest(canonical({"op": "repo_pin", "tenantId": tenant_id, "countryCode": country,
                                   "version": version, "approval": approval}))
            replay = self.reg._replay(request_id, fp)
            if replay is not None:
                return replay
            row = self.reg._row(tenant_id, country)
            self._no_production(row)
            pin = self.reg._pin(row)
            _need(pin is None or pin["source"] == "repo", "pin_not_repo")
            pack = _read(self.repo_packs.pack, country, version)
            _need(isinstance(pack, dict) and (pack.get("countryCode"), pack.get("version")) == (country, version)
                  and _full(PACK_ID_RE, pack.get("packId")), "repo_pack_missing")
            if pin is not None and pin["version"] == version:
                return {"status": "current", "fromVersion": version, "pinSeq": pin["pinSeq"], "auditId": pin["auditId"]}

            def checked():
                self._no_production(row)
                _need(tenant_id not in _read(self._open_roster, row), "in_open_schedule")

            checked()
            return self.reg._commit(request_id, fp, row, pin, "initial" if pin is None else "upgrade", changed_by,
                                    {"source": "repo", "packId": pack["packId"], "version": version}, approval,
                                    "repo_pin", recheck=checked)
        except _Refused as e:
            if row is not None and e.code in RECORDED:
                self._record(request_id, changed_by, row, e.code)
            return _refusal(e.code)

    def remove_draft(self, request_id, *, tenant_id, country, version, reason_ref, actor) -> dict:
        """Take a sandbox or test company off the draft `version`: a founder, with a written reason, audited. It then has
        no pack in this market and loads none (`pin_missing`), until a first pin or another draft. This is the way out
        for a company that goes live elsewhere while this market has no approved version yet. Never a signed pin and
        never a production row. Only the row changes: it no longer names the pin, and the next pin's number goes on.
        Without a pin there is nothing to do (`current`), so a retry is safe."""
        try:
            _need(_full(REF_RE, request_id) and _full(TENANT_RE, tenant_id) and country in COUNTRIES
                  and _full(SEMVER_RE, version) and _full(REF_RE, reason_ref), "input_invalid")
            changed_by = self.reg._actor(actor)
            _need(changed_by["actorKind"] == "staff", "actor_not_allowed")
            row = self.reg._row(tenant_id, country)
            pin = self.reg._pin(row)
            if pin is None:
                return {"status": "current", "rowSeq": row["rowSeq"], "auditId": row["auditId"]}
            _need(pin["source"] == "repo" and row["siteClass"] != "production", "pin_not_repo")
            _need(pin["version"] == version, "pin_changed")
            seq = row["rowSeq"] + 1
            audit_id = self.reg._audit_id("remove_draft", request_id, tenant_id, country, seq)
            new = {**{k: v for k, v in row.items() if k not in ("pinSeq", "scheduleRef")}, "rowSeq": seq,
                   "changedBy": changed_by, "changedAt": self.reg._now(), "auditId": audit_id}
            body = {"action": "country_pack.pin.removed", "tenantId": tenant_id, "countryCode": country,
                    "source": "repo", "fromVersion": version, "toVersion": None, "pinSeq": pin["pinSeq"],
                    "rowSeq": seq, "requestId": request_id, "reasonRef": reason_ref, "actor": changed_by}
            event = self.reg._event(row, {**pin, "version": None, "changeKind": "removed", "auditId": audit_id,
                                          "changedAt": new["changedAt"]}, version)
            store = self.reg.store
            return self.reg._put(store.put_row, lambda: store.get_row(tenant_id, country), tenant_id, country,
                                 row["rowSeq"], new, event, audit_id=audit_id, body=body, conflict="row_changed",
                                 written={"status": "removed", "fromVersion": version, "rowSeq": seq,
                                          "auditId": audit_id})
        except _Refused as e:
            return _refusal(e.code)

    def _no_production(self, row):
        """Unsigned tax rules never reach a company with real books, in whichever market those are (Q-835)."""
        rows = [row, *self.reg._other_rows(row["tenantId"], row["countryCode"])]
        _need(all(r["siteClass"] in ("sandbox", "test") for r in rows), "unsigned_repo_pack")

    def _open_roster(self, row) -> list:
        open_id = self.reg.schedules.open_schedule(row["countryCode"])
        s = {"rosters": {}} if open_id is None else self.reg.schedules.get_schedule(open_id)
        return s["rosters"].get(row["cohort"], {}).get("tenants", [])
