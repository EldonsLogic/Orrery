"""Registry pin writer: the control plane's owner of the pin-side fields (CMP-047, Tier 3 compliance).

Contract: contracts/country-pack-store.md 0.5.0 assumption 14 (ADR-0094, Proposed) and the pin, registry row and
floor schemas. It is the `PinMover` and `Registry` the scheduler (CMP-053) calls, and the only writer of a tenant's
registry row, its store pin and the per-country floor. The loader reads them and writes none.

Rules: every write is audited first and refused when the audit write fails; every write is a compare-and-set on the
row's `rowSeq` (pins), `rowSeq` (rows) or `floorSeq` (floors), so a lost update is refused, never applied. A move
re-reads the row, the pin, the floor and the newest verified index live; a missing or malformed floor or an index
older than the floor refuses (`registry_unavailable`, fail closed). A refusal means nothing was written; when a
write's outcome cannot be known the call raises, so the caller records it as unknown, never as a refusal.
Refusals carry a fixed code and `permanent` (the same call can never pass: outside the published, allowed set, an
approval or actor that is not allowed, a target below the current pin) or transient (store, audit or a lost race).
What a version is comes from the signed pack only: `compatibilityRange` and `migrationRequired` are read from the pack
store's bytes, and those must be exactly the content that the signed index or the tenant's pin names (ADR-0071 3.2).
Callers: the scheduler service subjects named at construction or a founder (trusted signers); never a tenant member.
It never computes a tax value and carries no customer data beyond the tenant id.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import datetime, timezone

from packpublish.canon import canonical, content_digest as digest_of, digest, parse_files, semver

from .approval import (FOUNDER_ROLLBACK, TENANT_RE, approval_refusal, boundary_refusal, cancel_refusal, derive_id,
                       forward_refusal, move_refusal)
from .ports import StoreConflict

REF_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,255}")
SUBJECT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@-]{0,127}")
SEMVER_RE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")  # release only, as canon.semver
RANGE_RE = re.compile(rf">=({SEMVER_RE.pattern}) <({SEMVER_RE.pattern})")  # the one form a pack may use
PACK_ID_RE = re.compile(r"[a-z]{2}(_[a-z0-9]+)?")
DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")
PUBLISH_RE = re.compile(r"[0-9A-HJKMNP-TV-Z]{26}")
KID_RE = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
COUNTRIES = ("SA", "AE", "EG", "QA")
SITE_CLASSES = ("sandbox", "test", "production")
COHORTS = ("canary", "general")
# refusals that the same call can pass later: a store, audit or race problem, or something a person can still change
TRANSIENT = {"registry_unavailable", "audit_failed", "pin_changed", "row_changed", "floor_changed", "rollback_held",
             "schedule_held", "window_not_open", "pack_content_mismatch", "overrides_not_allowed", "follow_up_open", "row_missing",
             "pin_missing", "index_missing", "no_approved_version", "repo_pack_missing", "in_open_schedule",
             "content_stopped"}


class _Refused(Exception):
    def __init__(self, code, **more):
        super().__init__(code)
        self.code, self.more = code, more  # `more`: fields of the answer beside the code


def _need(cond, code):
    if not cond:
        raise _Refused(code)


def _full(rx, x) -> bool:
    return isinstance(x, str) and rx.fullmatch(x) is not None


def _read(fn, *a):
    """A failed read refuses (nothing has been written yet)."""
    try:
        return fn(*a)
    except Exception:
        raise _Refused("registry_unavailable") from None


def _int(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool) and x >= 1


def _row_ok(row, tenant_id, country) -> bool:
    return (isinstance(row, dict) and row.get("tenantId") == tenant_id and row.get("countryCode") == country
            and row.get("siteClass") in SITE_CLASSES and row.get("cohort") in COHORTS and _int(row.get("rowSeq"))
            and ("pinSeq" not in row or _int(row["pinSeq"])))


def _history(store, pin) -> list:
    """Every pin the company has had in this market, oldest first, up to `pin`, the current one. One that cannot be
    read, has a gap, holds a pin of another company, market or pack, or ends elsewhere refuses. A draft may be of
    another pack: it counts for nothing here."""
    pins = _read(store.pin_history, pin["tenantId"], pin["countryCode"])
    _need(isinstance(pins, list) and all(isinstance(p, dict) for p in pins)
          and [(p.get("tenantId"), p.get("countryCode"), p.get("pinSeq")) for p in pins] == [
              (pin["tenantId"], pin["countryCode"], n) for n in range(1, pin["pinSeq"] + 1)]
          and all(p.get("packId") == pin["packId"] for p in pins if p.get("source") != "repo")
          and pins[-1] == pin, "registry_unavailable")
    return pins


def schedule_move_key(schedule_ref, tenant_id, country) -> str:
    """The key of the registry's own record of the last forward move one schedule made for one tenant and market."""
    return digest(canonical({"op": "schedule_move", "schedule": schedule_ref, "tenantId": tenant_id,
                             "countryCode": country}))


def pin_origin_key(tenant_id, country) -> str:
    """The key of the record that says which forward move a pin put back by a roll-back stands on again."""
    return digest(canonical({"op": "pin_origin", "tenantId": tenant_id, "countryCode": country}))


def _policy_allows(pack, other) -> None:
    """The upgrade policy of a signed pack against the other version of the move: `migrationRequired` must be exactly
    false and `compatibilityRange`, the versions this release may be upgraded from (Q-677), must hold `other`. A
    policy that is missing or not in the one known form allows nothing."""
    policy = pack.get("upgradePolicy")
    policy = policy if isinstance(policy, dict) else {}
    _need(policy.get("migrationRequired") is False, "migration_required")
    allowed = policy.get("compatibilityRange")
    m = RANGE_RE.fullmatch(allowed) if isinstance(allowed, str) else None
    low, high = allowed[2:].split(" <") if m else (other, other)
    _need(semver(low) <= semver(other) < semver(high), "outside_compatibility_range")


def _refusal(code) -> dict:
    return {"status": "refused", "code": code, "permanent": code not in TRANSIENT}


class PinRegistry:
    def __init__(self, *, store, index, audit, trusted, key_env, scheduler_subjects, clock, schedules, stepups,
                 packs, settings):
        self.store, self.index, self.audit, self.trusted = store, index, audit, trusted
        self.key_env, self.services, self.clock = key_env, frozenset(scheduler_subjects), clock
        self.schedules, self.stepups = schedules, stepups  # read only here; `emergency.py` spends a founder's step-up
        self.packs, self.settings = packs, settings  # read only

    # --- reads (the scheduler's Registry and PinMover read side) ----------------------------------------------

    def cohort_rows(self, country, cohort):
        """Registry rows of one market and cohort, from the registry only (CMP39-T49). Store errors raise, and so does
        any row of the market that is not valid. A sandbox or test company on a repo pin is left out: the signed
        rollout cannot move it (`pin_not_store`) and it must not hold the market."""
        out = []
        for r in self.store.list_rows(country):
            if not (isinstance(r, dict) and _row_ok(r, r.get("tenantId"), country)):
                raise ValueError("registry row not valid")
            if r["cohort"] == cohort and not self._on_repo_pin(r):
                out.append(r)
        return out

    def _on_repo_pin(self, row) -> bool:
        pin = self.store.get_pin(row["tenantId"], row["countryCode"]) if row["siteClass"] != "production" else None
        return pin is not None and pin["source"] == "repo" and "pinSeq" in row  # without: the draft was removed

    def companies_on(self, country, version, content_digest) -> list:
        """Every company of the market whose pin is exactly this signed content now, whatever put it there. Store errors
        raise, and so does any row or pin that is not valid: a company must never be missed here."""
        out = []
        for r in self.store.list_rows(country):
            if not (isinstance(r, dict) and _row_ok(r, r.get("tenantId"), country)):
                raise ValueError("registry row not valid")
            pin = self._pin(r)
            if pin is not None and (pin["source"], pin["version"], pin.get("contentDigest")) == (
                    "store", version, content_digest):
                out.append(r["tenantId"])
        return out

    def first_pins(self, country, version, content_digest, publish_id, approval):
        """{company: `changedAt`} of the companies whose first signed pin was written here for exactly this version, content,
        publish and approval, and is still the current one; None when a company of the market ever had another signed
        version or content. The canary test of a market's first version rests on it (ADR-0152, question A), so the proof
        is the pin and its history, never the schedule record. What does not fit together raises."""
        out = {}
        for r in self.store.list_rows(country):
            if not (isinstance(r, dict) and _row_ok(r, r.get("tenantId"), country)):
                raise ValueError("registry row not valid")
            pin = self._pin(r)
            had = _history(self.store, pin) if pin else self.store.pin_history(r["tenantId"], country)
            signed = [p for p in had if p["source"] != "repo"]
            if any((p["version"], p["contentDigest"]) != (version, content_digest) for p in signed):
                return None
            if signed == [pin] and (pin["changeKind"], pin["publishId"], pin["approval"]) == (
                    "initial", publish_id, approval):
                out[r["tenantId"]] = pin["changedAt"]
        return out

    def current_version(self, tenant_id, country):
        row, pin = self.store.get_row(tenant_id, country), self.store.get_pin(tenant_id, country)
        return None if pin is None or "pinSeq" not in row else pin["version"]

    # --- helpers -------------------------------------------------------------------------------------------------

    def _actor(self, actor) -> dict:
        """`changedBy` for an allowed actor: a named scheduler service, or a founder (staff)."""
        _need(isinstance(actor, dict) and _full(SUBJECT_RE, actor.get("subject"))
              and _full(REF_RE, actor.get("tokenId")), "actor_not_allowed")
        kind, subject = actor.get("kind"), actor["subject"]
        if kind == "service":
            _need(subject in self.services, "actor_not_allowed")
        else:
            _need(kind == "staff" and _read(self.trusted.founder_login, subject) is not None, "actor_not_allowed")
        return {"actorKind": kind, "subject": subject, "tokenId": actor["tokenId"]}

    def _now(self) -> str:
        return datetime.fromtimestamp(self.clock(), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    @staticmethod
    def _audit_id(op, request_id, *scope) -> str:
        """Distinct per operation, request id, tenant or country and new seq, so one id never carries two bodies."""
        seed = canonical(["seshna.pinregistry", op, request_id, *scope])
        return "audit:pin-" + hashlib.sha256(seed).hexdigest()[:32]

    def _audit(self, audit_id, entry):
        try:
            self.audit.write(audit_id, {**entry, "at": self._now()})
        except Exception:
            raise _Refused("audit_failed") from None

    def _floor_ok(self, floor, country) -> bool:
        return (isinstance(floor, dict) and floor.get("countryCode") == country and floor.get("keyEnv") == self.key_env
                and _int(floor.get("minIndexSeq")) and _int(floor.get("floorSeq"))
                and _full(DIGEST_RE, floor.get("indexDigest")) and _full(REF_RE, floor.get("auditId")))

    def _index(self, country) -> dict:
        """The newest verified index and the floor, checked together (fail closed)."""
        floor = _read(self.store.get_floor, country, self.key_env)
        _need(self._floor_ok(floor, country), "registry_unavailable")
        raw = _read(self.index.latest_index, country)
        _need(isinstance(raw, bytes), "registry_unavailable")
        try:
            idx = json.loads(raw)
            ok = (idx["countryCode"] == country and idx["keyEnv"] == self.key_env
                  and isinstance(idx["indexSeq"], int) and idx["indexSeq"] >= floor["minIndexSeq"]
                  and (idx["indexSeq"] != floor["minIndexSeq"] or digest(raw) == floor["indexDigest"])
                  and all(isinstance(idx[k], list) for k in ("published", "withdrawn", "followUpOpen"))
                  and all(_full(SEMVER_RE, e["version"]) for e in idx["published"] + idx["withdrawn"])
                  and all(_full(DIGEST_RE, e["contentDigest"]) and _full(PUBLISH_RE, e["publishId"])
                          for e in idx["published"])
                  and _full(SEMVER_RE, idx["floor"]))
        except Exception:
            ok = False
        _need(ok, "registry_unavailable")
        return idx

    @staticmethod
    def _allowed(idx, version):
        """The published entry when the version is published, not withdrawn and at or above the index floor."""
        hit = next((e for e in idx["published"] if e["version"] == version), None)
        if hit is None or any(w["version"] == version for w in idx["withdrawn"]) or semver(version) < semver(idx["floor"]):
            return None
        return hit

    def _target(self, idx, row, version, content_digest, publish_id) -> dict:
        """The entry of a forward or first version, exactly the content and publish id that were approved. While its
        follow-up is open it goes to the canary cohort only."""
        entry = self._allowed(idx, version)
        _need(entry is not None and (entry["contentDigest"], entry["publishId"]) == (content_digest, publish_id),
              "target_not_allowed")
        _need(publish_id not in idx["followUpOpen"] or row["cohort"] == "canary", "follow_up_open")
        return entry

    def _pack(self, country, version, content_digest) -> dict:
        """The `pack.json` of one version from the pack store's own bytes, only when all its files are exactly the
        content that the signed index or the tenant's pin names."""
        files = _read(self.packs.files, country, content_digest)
        _need(files is not None, "registry_unavailable")
        try:
            pack = parse_files(files)["pack.json"]
            ok = (pack["countryCode"], pack["version"]) == (country, version) and _full(PACK_ID_RE, pack["packId"]) \
                and digest_of(country, pack["packId"], version, files) == content_digest
        except Exception:
            ok = False
        _need(ok, "pack_content_mismatch")
        return pack

    def _published(self, pack, content_digest, publish_id, idx) -> dict:
        """What the company's event says about the publish of this version (ADR-0071 sections 4 and 5): `kid`, the key
        that signed it, and `urgent`, published as an urgent change. Only its publish record says so. It must be the
        record of exactly this pack, version, content and publish, and only an urgent one has a follow-up."""
        record = _read(self.packs.get_record, publish_id)
        want = {**{k: pack[k] for k in ("countryCode", "packId", "version")}, "contentDigest": content_digest,
                "publishId": publish_id}
        _need(isinstance(record, dict) and {k: record.get(k) for k in want} == want
              and record.get("changeKind") in ("scheduled", "urgent") and _full(KID_RE, record.get("kid")),
              "pack_content_mismatch")
        urgent = record["changeKind"] == "urgent"
        _need(urgent or publish_id not in idx["followUpOpen"], "pack_content_mismatch")
        return {"kid": record["kid"], "urgent": urgent}

    def _accepts(self, tenant_id, country, pack) -> None:
        """The company's own settings of today must still be allowed by the pack (the loader's override rules). Only a
        plain False says that they are not; a roll-back ends for the company on that answer (Q-980), so any other one
        is an unreadable store."""
        fits = _read(self.settings.accepted, tenant_id, country, pack)
        _need(isinstance(fits, bool), "registry_unavailable")
        _need(fits, "overrides_not_allowed")

    def _replay(self, request_id, fingerprint):
        prior = _read(self.store.get_request, request_id)
        if prior is None:
            return None
        _need(prior[0] == fingerprint, "request_reused")
        _need(prior[1]["status"] != "cancelled", "request_cancelled")  # it never moves a pin any more
        return prior[1]

    def _row(self, tenant_id, country) -> dict:
        row = _read(self.store.get_row, tenant_id, country)
        _need(row is not None, "row_missing")
        _need(_row_ok(row, tenant_id, country), "registry_unavailable")
        return row

    def _other_rows(self, tenant_id, country) -> list:
        """The company's rows in the other markets, read now; one that is not valid refuses."""
        rows = [(c, _read(self.store.get_row, tenant_id, c)) for c in COUNTRIES if c != country]
        _need(all(r is None or _row_ok(r, tenant_id, c) for c, r in rows), "registry_unavailable")
        return [r for _, r in rows if r is not None]

    def _pin(self, row):
        """The current pin the row names, or None when the company has none: none yet, or its draft was removed
        (`firstpins.remove_draft`; the store keeps that pin, no row names it). Any other row and pin that do not name
        each other refuse."""
        pin = _read(self.store.get_pin, row["tenantId"], row["countryCode"])
        if "pinSeq" not in row and (pin is None or isinstance(pin, dict) and pin.get("source") == "repo"):
            return None
        _need(isinstance(pin, dict) and _int(pin.get("pinSeq")) and row.get("pinSeq") == pin["pinSeq"]
              and _full(SEMVER_RE, pin.get("version")) and isinstance(pin.get("packId"), str)
              and pin.get("tenantId") == row["tenantId"] and pin.get("countryCode") == row["countryCode"]
              and pin.get("source") in ("store", "repo") and _full(REF_RE, pin.get("auditId")), "registry_unavailable")
        return pin

    def _state(self, tenant_id, country):
        row = self._row(tenant_id, country)
        pin = self._pin(row)
        _need(pin is not None, "pin_missing")
        _need(pin["source"] == "store", "pin_not_store")  # a repo pin is outside upgrade and roll-back
        return row, pin

    def _origin(self, pin):
        """The `pinSeq` of the forward move this pin stands on: its own, or, when a roll-back put the tenant back, that
        of the pin which the undone move had replaced."""
        back = _read(self.store.schedule_move, pin_origin_key(pin["tenantId"], pin["countryCode"]))
        return back.get("origin") if isinstance(back, dict) and back.get("pinSeq") == pin["pinSeq"] else pin["pinSeq"]

    def _commit(self, request_id, fingerprint, row, pin, kind, changed_by, content, approval, op, *,
                published=None, schedule_ref=None, approval_use=None, schedule_move=None, recheck=None,
                leaves=None) -> dict:
        """The audited intent, then the pin's one atomic write. `content` holds the pin's source, pack and version
        fields; `pin` is the current one, None for a first. The numbers go on after a removed draft. `recheck` runs
        between the two: what it refuses is not written, and the intent gets its `aborted` entry; for a signed pin it
        returns the newest index, read again. `published` (`_published`) is for a signed pin. `leaves`: see
        `PinStore.commit_pin`."""
        tenant_id, country = row["tenantId"], row["countryCode"]
        last = pin or _read(self.store.get_pin, tenant_id, country)
        _need(last is None or _int(last.get("pinSeq")), "registry_unavailable")
        seq, from_version = last["pinSeq"] + 1 if last else 1, pin["version"] if pin else None
        audit_id = self._audit_id(op, request_id, tenant_id, country, seq, secrets.token_hex(16))
        new_pin = {"v": 1, "typ": "country_pack_pin", "tenantId": tenant_id, "countryCode": country, **content,
                   "pinSeq": seq, "changeKind": kind, "changedBy": changed_by,
                   "approval": dict(approval), "changedAt": self._now(), "auditId": audit_id}
        new_row = {k: v for k, v in row.items() if k != "scheduleRef"}  # scheduleRef belongs to a cohort change
        new_row.update(pinSeq=seq, rowSeq=row["rowSeq"] + 1, changedBy=changed_by, changedAt=new_pin["changedAt"],
                       auditId=audit_id)
        result = {"status": "moved", "fromVersion": from_version, "toVersion": content["version"], "pinSeq": seq,
                  "auditId": audit_id}
        body = {"action": f"country_pack.pin.{kind}", "tenantId": tenant_id, "countryCode": country,
                "source": content["source"], "fromVersion": from_version, "toVersion": content["version"],
                "pinSeq": seq, "requestId": request_id, "scheduleRef": schedule_ref, "approval": dict(approval),
                "actor": changed_by}
        self._audit(audit_id, {**body, "phase": "intent"})
        try:
            newest, follow_ups = recheck() if recheck is not None else None, []
            if newest is not None:
                new_pin["indexSeqAtPin"], follow_ups = newest["indexSeq"], newest["followUpOpen"]
                _need(published["urgent"] or new_pin["publishId"] not in follow_ups, "pack_content_mismatch")
            self.store.commit_pin(tenant_id, country, row["rowSeq"], new_row, new_pin, request_id, fingerprint, result,
                                  approval_use, schedule_move,
                                  self._event(row, new_pin, from_version, follow_ups, published, schedule_ref is None),
                                  leaves)
        except Exception as e:
            # the stored request decides: a racing try of this same request may have moved the pin, a cancel may have
            # ended it, or this write committed and only its answer was lost. With nothing stored, a refusal or a lost
            # compare-and-set wrote nothing; after any other error the outcome is unknown and this raises.
            prior = self.store.get_request(request_id)
            mine = prior is not None and prior[0] == fingerprint
            if mine and prior[1]["status"] != "cancelled":
                return prior[1]
            if prior is None and not isinstance(e, (StoreConflict, _Refused)):
                raise
            self._abort(audit_id, body)
            if isinstance(e, _Refused):
                raise
            raise _Refused("pin_changed" if prior is None else "request_cancelled" if mine else "request_reused") \
                from None
        return result

    @staticmethod
    def _event(row, pin, from_version, follow_ups=(), published=None, emergency=False) -> dict:
        """The company's own record of its pin change, `country_pack.pin_changed` (contracts/events.md, ADR-0166),
        written with the pin or not at all; when a draft is removed, with the row that loses it. It carries the change's
        one audit id and never a staff id, a reason or an approver. `emergency`: a roll-back without a schedule. The
        store that sends it adds the company's `sequence`."""
        data = {"country": pin["countryCode"], "pack_id": pin["packId"], "from_version": from_version,
                "to_version": pin["version"], "source": pin["source"], "change_kind": pin["changeKind"],
                "pin_seq": pin["pinSeq"], "site_class": row["siteClass"]}
        if pin["source"] == "store":
            data.update(content_digest=pin["contentDigest"], publish_id=pin["publishId"],
                        index_seq=pin["indexSeqAtPin"], **published, follow_up_open=pin["publishId"] in follow_ups)
        if pin["changeKind"] == "rollback":
            data.update(approval_ref=pin["approval"]["ref"], emergency=emergency)
        return {"event_id": derive_id(pin["auditId"], "pin_changed"), "type": "country_pack.pin_changed",
                "schema_version": 1, "occurred_at": pin["changedAt"], "tenant_id": pin["tenantId"],
                "actor": {"kind": "system", "id": "control-plane"}, "source": {"service": "control-plane"},
                "correlation_id": pin["auditId"], "data_class": "operational", "trace": {"audit_id": pin["auditId"]},
                "data": data}

    def _abort(self, audit_id, body):
        """The intent entry stays; a second entry records that nothing was written (a lost compare-and-set, a cancel,
        or a check that no longer holds). Best effort: a failed abort write leaves an intent with no outcome, which
        the store's state answers."""
        try:
            self.audit.write(audit_id.replace("audit:pin-", "audit:pin-abort-"),
                             {**body, "phase": "aborted", "at": self._now()})
        except Exception:
            pass

    def _put(self, put, read, *args, audit_id, body, written, conflict):
        """Audited intent, then a compare-and-set put. A conflict refuses; a lost answer is resolved by re-reading
        (the record carrying this audit id means it committed); an unreadable outcome raises."""
        self._audit(audit_id, {**body, "phase": "intent"})
        try:
            put(*args)
        except StoreConflict:
            self._abort(audit_id, body)
            raise _Refused(conflict) from None
        except Exception:
            now = read()
            if isinstance(now, dict) and now.get("auditId") == audit_id:
                return written
            raise
        return written

    # --- moves ---------------------------------------------------------------------------------------------------

    def check_upgrade(self, request_id, *, tenant_id, country, target_version, content_digest, publish_id,
                      schedule_ref, actor, approval, expected_version) -> dict:
        """Forward move to a published, allowed version, only from `expected_version` (compare-and-set in the same
        write). Approval: the pin's `accountantBoundary`, and it must be the one stored for `schedule_ref`, given for
        exactly this market, version and content, with the schedule running and naming this move, and the window of the
        company's cohort open now (`approval.py`); read here and, with the index, again just before the write. The target's `compatibilityRange` must hold the
        version the pin is on, it must need no migration, and the company's settings must be allowed by it. The move is
        recorded for that schedule in the pin's own write (from the pin's real version, never the caller's, with the
        `pinSeq` it writes): `rollback` undoes only what is recorded there, and only while the tenant stands on that
        pin."""
        try:
            changed_by, fp = self._forward_request(request_id, tenant_id, country, target_version, content_digest,
                                                   publish_id, schedule_ref, actor, approval, expected_version)
            replay = self._replay(request_id, fp)
            if replay is not None:
                return replay

            def checked(row):
                s = _read(self.schedules.get_schedule, schedule_ref)
                code = _read(lambda: boundary_refusal(s, schedule_ref, stepups=self.stepups, trusted=self.trusted)
                             or forward_refusal(s, approval, tenant_id=tenant_id, country=country,
                                                target_version=target_version, content_digest=content_digest,
                                                publish_id=publish_id, expected_version=expected_version,
                                                cohort=row["cohort"], now=self._now()))
                _need(code is None, code)
                idx = self._index(country)
                self._target(idx, row, target_version, content_digest, publish_id)
                return idx

            row, pin = self._state(tenant_id, country)
            idx, cur = checked(row), pin["version"]
            if cur == target_version and pin.get("contentDigest") == content_digest:
                return {"status": "current", "fromVersion": cur, "pinSeq": pin["pinSeq"], "auditId": pin["auditId"]}
            _need(cur == expected_version, "pin_changed")
            _need(semver(target_version) >= semver(cur), "target_below_pin")
            pack = self._pack(country, target_version, content_digest)
            _need(pack["packId"] == pin["packId"], "pack_content_mismatch")
            _policy_allows(pack, cur)
            self._accepts(tenant_id, country, pack)
            kind = "republish" if cur == target_version else "upgrade"
            return self._commit(request_id, fp, row, pin, kind, changed_by,
                                self._signed(pack, content_digest, publish_id, idx), approval, "upgrade",
                                published=self._published(pack, content_digest, publish_id, idx),
                                schedule_ref=schedule_ref, recheck=lambda: checked(row),
                                schedule_move=(schedule_move_key(schedule_ref, tenant_id, country),
                                               {"fromVersion": cur, "toVersion": target_version,
                                                "contentDigest": content_digest, "pinSeq": pin["pinSeq"] + 1,
                                                "fromSeq": self._origin(pin)}))
        except _Refused as e:
            return _refusal(e.code)

    def _forward_request(self, request_id, tenant_id, country, target_version, content_digest, publish_id,
                         schedule_ref, actor, approval, expected_version) -> tuple:
        """`changedBy` and the fingerprint of one forward request, for the move and for its cancel."""
        _need(_full(REF_RE, request_id) and _full(TENANT_RE, tenant_id) and country in COUNTRIES
              and _full(SEMVER_RE, target_version) and _full(DIGEST_RE, content_digest)
              and _full(PUBLISH_RE, publish_id) and _full(REF_RE, schedule_ref)
              and _full(SEMVER_RE, expected_version), "input_invalid")
        changed_by = self._actor(actor)
        _need(isinstance(approval, dict) and set(approval) == {"kind", "ref", "scheduleRef"}
              and approval["kind"] == "accountant_boundary" and _full(REF_RE, approval["ref"])
              and approval["scheduleRef"] == schedule_ref, "approval_invalid")
        return changed_by, digest(canonical({
            "op": "upgrade", "tenantId": tenant_id, "countryCode": country, "version": target_version,
            "contentDigest": content_digest, "publishId": publish_id, "approval": approval,
            "expected": expected_version}))

    def cancel_upgrade(self, request_id, *, tenant_id, country, target_version, content_digest, publish_id,
                       schedule_ref, actor, approval, expected_version) -> dict:
        """The final answer for one forward request, named by its id and exactly the arguments of its `check_upgrade`
        call: `landed`, with what it moved, or `cancelled`, and then that id never moves a pin. The store keeps one
        result per request id, so when the call and its cancel race, exactly one of them is stored. Before anything is
        stored, the stored schedule must have recorded exactly this request for this company (`cancel_refusal`,
        `move_not_recorded`). A refusal here decides nothing. When the answer cannot be known this raises, and the same
        call can be made again."""
        try:
            changed_by, fp = self._forward_request(request_id, tenant_id, country, target_version, content_digest,
                                                   publish_id, schedule_ref, actor, approval, expected_version)
            prior = _read(self.store.get_request, request_id)
            if prior is None:
                s = _read(self.schedules.get_schedule, schedule_ref)
                code = _read(lambda: cancel_refusal(
                    s, approval, request_id=request_id, schedule_ref=schedule_ref, tenant_id=tenant_id, country=country,
                    target_version=target_version, content_digest=content_digest, publish_id=publish_id,
                    expected_version=expected_version))
                _need(code is None, code)
                audit_id = self._audit_id("cancel", request_id, tenant_id, country, secrets.token_hex(16))
                body = {"action": "country_pack.pin.cancel", "tenantId": tenant_id, "countryCode": country,
                        "toVersion": target_version, "requestId": request_id, "scheduleRef": schedule_ref,
                        "actor": changed_by}
                self._audit(audit_id, {**body, "phase": "intent"})
                cancelled = {"status": "cancelled", "auditId": audit_id}
                try:
                    self.store.put_request(request_id, fp, cancelled)
                    return cancelled
                except Exception:
                    prior = self.store.get_request(request_id)  # the call landed first, or only the answer was lost
                    if prior is None:
                        raise
                    if prior[1] != cancelled:
                        self._abort(audit_id, body)
            _need(prior[0] == fp, "request_reused")
            return prior[1] if prior[1]["status"] == "cancelled" else {**prior[1], "status": "landed"}
        except _Refused as e:
            return _refusal(e.code)

    @staticmethod
    def _signed(pack, content_digest, publish_id, idx) -> dict:
        """The pin fields that name one signed version."""
        return {"source": "store", "packId": pack["packId"], "version": pack["version"],
                "contentDigest": content_digest, "publishId": publish_id, "indexSeqAtPin": idx["indexSeq"]}

    def _older_pack(self, pin, to_version, entry) -> dict:
        """The pack of `entry`, when the company may go back to it from `pin`: the policy of the version it leaves
        decides (ADR-0071 3.2), and its own settings must fit."""
        tenant_id, country = pin["tenantId"], pin["countryCode"]
        _policy_allows(self._pack(country, pin["version"], pin["contentDigest"]), to_version)
        pack = self._pack(country, to_version, entry["contentDigest"])
        _need(pack["packId"] == pin["packId"], "pack_content_mismatch")
        self._accepts(tenant_id, country, pack)
        return pack

    def rollback(self, request_id, *, tenant_id, country, to_version, expected_version, schedule_ref, approval,
                 actor) -> dict:
        """Move back to an older, still allowed version, only from `expected_version` (a newer move is never
        undone). Approval: exactly the pin's five `founderRollback` fields, `approvedBy` a founder, and the same as
        the approval stored for `schedule_ref`, read here and again just before the write: given for that schedule and
        unchanged since, its roll-back running, not yet used for this tenant. The schedule must name this tenant,
        market, pack content and both versions, and the registry's own record must say that it moved this tenant from
        `to_version` to `expected_version` for that schedule (the schedule store alone could be changed after the
        approval) and that the tenant still stands on that pin, not on a later move over the same versions. The use is
        stored in the pin's own write: never used without its move, nor a move made twice. The policy of the version
        the tenant leaves decides (ADR-0071 3.2): its range must hold `to_version` and it must need no migration.
        The step-up's age is judged by the scheduler before it spends it (ADR-0093 section 6), not here."""
        try:
            _need(_full(REF_RE, request_id) and _full(TENANT_RE, tenant_id) and country in COUNTRIES
                  and _full(SEMVER_RE, to_version) and _full(SEMVER_RE, expected_version)
                  and _full(REF_RE, schedule_ref) and semver(to_version) < semver(expected_version), "input_invalid")
            changed_by = self._actor(actor)
            _need(isinstance(approval, dict) and set(approval) == set(FOUNDER_ROLLBACK)
                  and approval["kind"] == "founder_rollback"
                  and all(_full(REF_RE, approval[k]) for k in ("ref", "stepUpRef", "reasonRef"))
                  and _full(SUBJECT_RE, approval["approvedBy"])
                  and _read(self.trusted.founder_login, approval["approvedBy"]) is not None, "approval_invalid")
            fp = digest(canonical({"op": "rollback", "tenantId": tenant_id, "countryCode": country,
                                   "version": to_version, "expected": expected_version, "scheduleRef": schedule_ref,
                                   "approval": approval}))
            replay = self._replay(request_id, fp)
            if replay is not None:
                # a stored answer is no longer true when the pin is on the bad version again
                _need(_read(self.current_version, tenant_id, country) != expected_version, "approval_used")
                return replay

            def approved():
                s = _read(self.schedules.get_schedule, schedule_ref)
                code = _read(lambda: approval_refusal(s, schedule_ref, stepups=self.stepups, trusted=self.trusted)
                             or move_refusal(s, approval, tenant_id=tenant_id, country=country, to_version=to_version,
                                             expected_version=expected_version))
                _need(code is None, code)
                return s

            def again():
                approved()
                newest = self._index(country)
                _need(self._allowed(newest, to_version) == entry, "target_not_allowed")
                return newest

            s = approved()
            row, pin = self._state(tenant_id, country)
            idx = self._index(country)
            entry = self._allowed(idx, to_version)
            _need(entry is not None, "target_not_allowed")
            cur = pin["version"]
            if cur == to_version:
                return {"status": "current", "fromVersion": cur, "pinSeq": pin["pinSeq"], "auditId": pin["auditId"]}
            _need(cur == expected_version, "pin_changed")
            _need(pin.get("contentDigest") == s.get("contentDigest"), "approval_not_bound")
            use = digest(canonical({"op": "rollback_use", "schedule": schedule_ref, "tenantId": tenant_id,
                                    "countryCode": country}))
            _need(not _read(self.store.approval_used, use), "approval_used")
            made = _read(self.store.schedule_move, schedule_move_key(schedule_ref, tenant_id, country))
            _need(isinstance(made, dict) and made == {
                "fromVersion": to_version, "toVersion": expected_version, "contentDigest": pin.get("contentDigest"),
                "pinSeq": self._origin(pin), "fromSeq": made.get("fromSeq")}, "approval_not_bound")
            pack = self._older_pack(pin, to_version, entry)
            return self._commit(request_id, fp, row, pin, "rollback", changed_by,
                                self._signed(pack, entry["contentDigest"], entry["publishId"], idx), approval,
                                "rollback",
                                published=self._published(pack, entry["contentDigest"], entry["publishId"], idx),
                                schedule_ref=schedule_ref, approval_use=use, recheck=again,
                                schedule_move=(pin_origin_key(tenant_id, country),
                                               {"pinSeq": pin["pinSeq"] + 1, "origin": made["fromSeq"]}))
        except _Refused as e:
            return _refusal(e.code)

    # --- registry rows and the floor --------------------------------------------------------------------------

    def set_row(self, request_id, *, tenant_id, country, site_class, cohort, actor, schedule_ref=None) -> dict:
        """Write a tenant's registry row (site class and cohort). A cohort change, or a first `canary` row, needs
        the CMP-038 schedule ref; only a founder makes a company a canary company, because its first pin can be the test
        of a market's first version (ADR-0152); a production row never leaves production; only staff change the site
        class; moving a row to production needs a current store pin, and a company never gets a production row while it
        is on a draft in another market. Those two refusals can pass later, so they name the market (`countryCodes`) and
        what helps there (`ways`). The pin itself is never set here."""
        try:
            _need(_full(REF_RE, request_id) and _full(TENANT_RE, tenant_id) and country in COUNTRIES
                  and site_class in SITE_CLASSES and cohort in COHORTS
                  and (schedule_ref is None or _full(REF_RE, schedule_ref)), "input_invalid")
            changed_by = self._actor(actor)
            prior = _read(self.store.get_row, tenant_id, country)
            if prior is None:
                _need(cohort != "canary" or schedule_ref is not None, "cohort_change_needs_schedule")
            else:
                _need(_row_ok(prior, tenant_id, country), "registry_unavailable")
                _need(prior["siteClass"] != "production" or site_class == "production", "production_site_class_locked")
                _need(cohort == prior["cohort"] or schedule_ref is not None, "cohort_change_needs_schedule")
                if site_class != prior["siteClass"]:
                    _need(changed_by["actorKind"] == "staff", "actor_not_allowed")
                    pin = self._pin(prior) if site_class == "production" else {"source": "store"}
                    if pin is None or pin["source"] != "store":
                        raise _Refused("unsigned_repo_pack", permanent=False, countryCodes=[country], ways=["first_pin"])
            if cohort == "canary" and (prior is None or prior["cohort"] != "canary"):
                _need(changed_by["actorKind"] == "staff", "actor_not_allowed")
            if site_class == "production" and (prior is None or prior["siteClass"] != "production"):
                drafts = [r["countryCode"] for r in self._other_rows(tenant_id, country) if _read(self._on_repo_pin, r)]
                if drafts:
                    raise _Refused("unsigned_repo_pack", permanent=False, countryCodes=drafts,
                                   ways=["first_pin", "remove_draft"])
            row_seq = (prior["rowSeq"] + 1) if prior else 1
            audit_id = self._audit_id("row", request_id, tenant_id, country, row_seq)
            row = {"v": 1, "typ": "country_pack_registry_row", "tenantId": tenant_id, "countryCode": country,
                   "siteClass": site_class, "cohort": cohort, "rowSeq": row_seq,
                   "changedBy": changed_by, "changedAt": self._now(), "auditId": audit_id}
            if prior and "pinSeq" in prior:
                row["pinSeq"] = prior["pinSeq"]
            if schedule_ref is not None:
                row["scheduleRef"] = schedule_ref
            body = {"action": "country_pack.registry_row", "tenantId": tenant_id, "countryCode": country,
                    "siteClass": site_class, "cohort": cohort, "rowSeq": row_seq, "requestId": request_id,
                    "actor": changed_by}
            return self._put(self.store.put_row, lambda: self.store.get_row(tenant_id, country), tenant_id, country,
                             prior["rowSeq"] if prior else 0, row, audit_id=audit_id, body=body,
                             written={"status": "written", "rowSeq": row_seq, "auditId": audit_id},
                             conflict="row_changed")
        except _Refused as e:
            return {**_refusal(e.code), **e.more}

    def raise_floor(self, request_id, *, country, min_index_seq, actor) -> dict:
        """Raise the floor to the verified index at `min_index_seq`; its `indexDigest` is computed here from that
        index's payload bytes, never taken from a caller. Founders only. Never lowers; the same seq is a no-op."""
        try:
            _need(_full(REF_RE, request_id) and country in COUNTRIES and isinstance(min_index_seq, int)
                  and not isinstance(min_index_seq, bool) and min_index_seq >= 1, "input_invalid")
            changed_by = self._actor(actor)
            _need(changed_by["actorKind"] == "staff", "actor_not_allowed")  # market-wide and one-way: founders only
            raw = _read(self.index.index_at, country, min_index_seq)
            try:
                idx = json.loads(raw) if isinstance(raw, bytes) else None
                ok = idx is not None and idx["countryCode"] == country and idx["keyEnv"] == self.key_env \
                    and idx["indexSeq"] == min_index_seq
            except Exception:
                ok = False
            _need(ok, "index_missing")
            index_digest = digest(raw)
            prior = _read(self.store.get_floor, country, self.key_env)
            if prior is not None:
                _need(self._floor_ok(prior, country), "registry_unavailable")
                _need(min_index_seq >= prior["minIndexSeq"], "floor_lowered")
                if min_index_seq == prior["minIndexSeq"]:
                    _need(index_digest == prior["indexDigest"], "floor_equivocation")
                    return {"status": "current", "floorSeq": prior["floorSeq"], "auditId": prior["auditId"]}
            floor_seq = (prior["floorSeq"] + 1) if prior else 1
            audit_id = self._audit_id("floor", request_id, country, self.key_env, floor_seq)
            floor = {"v": 1, "typ": "country_pack_floor", "countryCode": country, "keyEnv": self.key_env,
                     "minIndexSeq": min_index_seq, "indexDigest": index_digest,
                     "floorSeq": floor_seq, "changedBy": changed_by,
                     "changedAt": self._now(), "auditId": audit_id}
            body = {"action": "country_pack.floor", "countryCode": country, "keyEnv": self.key_env,
                    "minIndexSeq": min_index_seq, "indexDigest": index_digest, "floorSeq": floor_seq,
                    "requestId": request_id, "actor": changed_by}
            return self._put(self.store.put_floor, lambda: self.store.get_floor(country, self.key_env), country,
                             self.key_env, prior["floorSeq"] if prior else 0, floor, audit_id=audit_id, body=body,
                             written={"status": "written", "floorSeq": floor_seq, "auditId": audit_id},
                             conflict="floor_changed")
        except _Refused as e:
            return _refusal(e.code)
