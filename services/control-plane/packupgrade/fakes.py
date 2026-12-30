"""In-memory fakes for tests only. Never import from production code."""
from __future__ import annotations

import copy
import json
from collections import ChainMap

from packpublish.canon import canonical, semver
from packpublish.fakes import FakeTrustedSigners

from .approval import open_schedule_refusal
from .ports import StoreConflict


class FakeUpgradeSigners(FakeTrustedSigners):
    """With the two lists of ADR-0152, question B: `former` ({(market, id): end}) and `revoked` ({(market, id)})."""

    def __init__(self, accountants, founders):
        super().__init__(accountants, founders)
        self.former, self.revoked = {}, set()

    def former_accountant(self, market, signer_id):
        return None if (market, signer_id) in self.revoked else self.former.get((market, signer_id))


class FakeUpgradeStore:
    def __init__(self):
        self.completed = set()  # the markets that ever completed a schedule
        self.schedules, self.requests, self.fail_put, self.on_put, self.puts = {}, {}, False, None, 0
        self.fail_request_puts, self.fail_open = False, False

    def open_schedule(self, country):
        if self.fail_open:
            raise OSError("store down")
        return next((i for i, s in self.schedules.items()
                     if s["countryCode"] == country and s["state"] in ("scheduled", "held", "rolling_back")), None)

    def last_completed(self, country, cohort):
        done = [s for s in self.schedules.values() if s["countryCode"] == country and s["state"] == "completed"
                and any(c["cohort"] == cohort for c in s["cohorts"])]
        return copy.deepcopy(max(done, key=lambda s: s["createdAt"])) if done else None

    def stopped_after(self, schedule_id):
        first = self.schedules[schedule_id]
        return any((s.get("rollback") is not None or (s["state"], s.get("holdReason")) == ("held", "staff"))
                   and (s.get("stoppedAt") is None or s["stoppedAt"] >= first["createdAt"])
                   for i, s in self.schedules.items() if i != schedule_id
                   and (s["countryCode"], s["contentDigest"]) == (first["countryCode"], first["contentDigest"]))

    def ever_completed(self, country):
        return country in self.completed or any(
            (s["countryCode"], s["state"]) == (country, "completed") for s in self.schedules.values())

    def get_schedule(self, schedule_id):
        s = self.schedules.get(schedule_id)
        return None if s is None else copy.deepcopy(s)

    def get_request(self, request_id):
        r = self.requests.get(request_id)
        return None if r is None else (r[0], copy.deepcopy(r[1]))

    def put_schedule(self, schedule_id, expected_seq, schedule, request_id, fingerprint, result):
        if self.on_put:  # tests: something else commits just before this write
            hook, self.on_put = self.on_put, None
            hook()
        cur = self.schedules.get(schedule_id)
        if self.fail_put or (self.fail_request_puts and request_id is not None) or (cur["seq"] if cur else 0) != expected_seq or request_id in self.requests:
            raise RuntimeError("conflict")
        if schedule["state"] in ("scheduled", "held", "rolling_back") and any(
                i != schedule_id and s["countryCode"] == schedule["countryCode"]
                and s["state"] in ("scheduled", "held", "rolling_back") for i, s in self.schedules.items()):
            raise RuntimeError("another open schedule")  # one open schedule per market, inside the same write
        self.schedules[schedule_id] = copy.deepcopy(schedule)
        self.puts += 1
        self.completed |= {schedule["countryCode"]} if schedule["state"] == "completed" else set()
        if request_id is not None:
            self.requests[request_id] = (fingerprint, copy.deepcopy(result))


class FakeIndexSource:
    def __init__(self, indexes: dict):
        self.indexes, self.boom = indexes, False

    def latest_index(self, country):
        if self.boom:
            raise OSError("store down")
        i = self.indexes.get(country)
        return None if i is None else canonical(i)


class FakeRegistry:
    def __init__(self, rows: list):
        self.rows, self.lie = rows, {}  # lie: {tenantId: fields} returned over the stored row (tests only)
        self.mover = None  # the FakePinMover that holds the pins of these rows

    def cohort_rows(self, country, cohort):
        out = [copy.deepcopy(r) for r in self.rows if r["countryCode"] == country and r["cohort"] == cohort]
        return [{**r, **self.lie.get(r["tenantId"], {})} for r in out]

    def first_pins(self, country, version, content_digest, publish_id, approval):
        return None  # the companies of this fake all had an earlier version

    def companies_on(self, country, version, content_digest):
        return [r["tenantId"] for r in self.rows
                if r["countryCode"] == country and self.mover.pins.get(r["tenantId"]) == version]


class FakeStepUps:
    """Step-ups the identity service verified: ref -> (subject, authTime)."""

    def __init__(self):
        self.refs, self.boom, self.used, self.issued = {}, False, {}, {}
        self.left = set()  # people the identity service has removed: they spend nothing new, what they spent stays

    def add(self, ref, subject, auth_time, statement=None):
        """`statement`: the digest bound into the challenge when the step-up was issued (the real verifier always
        has one); None models the older first-use binding."""
        self.refs[ref] = (subject, auth_time)
        if statement is not None:
            self.issued[ref] = statement

    def verify(self, ref, subject):
        if self.boom:
            raise OSError("identity down")
        hit = self.refs.get(ref)
        return hit[1] if hit is not None and hit[0] == subject and subject not in self.left else None

    def consume(self, ref, subject, statement):
        """Single use: the first statement a verified step-up is used for is the only one it can ever approve
        (the same statement again, a retry, is fine)."""
        if self.boom:
            raise OSError("identity down")
        hit = self.refs.get(ref)
        if hit is None or hit[0] != subject:
            return False
        if ref in self.issued and self.issued[ref] != statement:
            return False  # the step-up approves only the statement it was issued for, and stays unspent
        if ref in self.used:
            return self.used[ref] == statement
        if subject in self.left:
            return False
        self.used[ref] = statement
        return True

    def spent_on(self, ref, subject):
        if self.boom:
            raise OSError("identity down")
        return self.used.get(ref) if self.refs.get(ref, (None,))[0] == subject else None


class FakePinMover:
    """Like the real mover: `check_upgrade` refuses a target below the current pin, `rollback` refuses a version in
    `disallowed` (withdrawn or below the floor) and a pin that is not on `expected_version`."""

    def __init__(self, pins: dict):
        self.pins, self.fail, self.boom, self.boom_after = dict(pins), set(), False, set()
        self.calls, self.done, self.moves_applied, self.seq, self.disallowed = [], {}, 0, {}, set()
        self.cancel_down = set()  # tenants for whom the registry cannot say what became of a forward request

    def current_version(self, tenant_id, country):
        return self.pins.get(tenant_id)

    def _run(self, request_id, tenant_id, op, version, expected=None, **extra):
        self.calls.append({"op": op, "requestId": request_id, "tenantId": tenant_id, "expected": expected, **extra})
        if self.boom:
            raise OSError("registry down")
        if request_id in self.done:
            return copy.deepcopy(self.done[request_id])
        if tenant_id in self.fail:
            return {"status": "refused"}
        prev = self.pins.get(tenant_id)
        if expected is not None and prev not in (expected, version):
            return {"status": "refused"}  # a newer move is never undone
        if op == "upgrade" and prev is not None and semver(prev) > semver(version):
            return {"status": "refused"}  # never a downgrade
        if op == "rollback" and version in self.disallowed:
            return {"status": "refused"}  # withdrawn or below the floor
        if prev == version:
            out = {"status": "current", "fromVersion": prev, "pinSeq": self.seq.get(tenant_id, 1), "auditId": "audit:x"}
        else:
            self.pins[tenant_id] = version
            self.seq[tenant_id] = self.seq.get(tenant_id, 1) + 1
            self.moves_applied += 1
            out = {"status": "moved", "fromVersion": prev, "pinSeq": self.seq[tenant_id],
                   "auditId": "audit:pin-" + request_id[-12:]}
        self.done[request_id] = out
        if tenant_id in self.boom_after:  # the pin moved but the answer is lost
            self.boom_after.discard(tenant_id)
            raise TimeoutError("lost answer")
        return copy.deepcopy(out)

    def check_upgrade(self, request_id, *, tenant_id, country, target_version, content_digest, publish_id,
                      schedule_ref, actor, approval, expected_version=None):
        return self._run(request_id, tenant_id, "upgrade", target_version, expected_version, scheduleRef=schedule_ref,
                         approval=copy.deepcopy(approval),
                         country=country, contentDigest=content_digest, publishId=publish_id, actor=actor)

    def cancel_upgrade(self, request_id, **call):
        self.calls.append({"op": "cancel", "requestId": request_id, "tenantId": call["tenant_id"]})
        if self.boom or call["tenant_id"] in self.cancel_down:
            raise OSError("registry down")
        if self.done.get(request_id, {}).get("status") == "moved":
            return {**self.done[request_id], "status": "landed"}
        self.done[request_id] = {"status": "refused", "code": "request_cancelled", "permanent": True}
        return {"status": "cancelled", "auditId": "audit:cancel"}

    def rollback(self, request_id, *, tenant_id, country, to_version, expected_version, schedule_ref, approval, actor):
        return self._run(request_id, tenant_id, "rollback", to_version, expected=expected_version,
                         scheduleRef=schedule_ref,
                         country=country, approval=copy.deepcopy(approval), actor=actor)


class FakeIndexHistory:
    """Verified country indexes by (country, indexSeq); `latest_index` is the highest seq (tests only)."""

    def __init__(self, indexes: dict):
        self.indexes, self.boom = dict(indexes), False

    def put(self, idx):
        self.indexes[(idx["countryCode"], idx["indexSeq"])] = idx

    def latest_index(self, country):
        if self.boom:
            raise OSError("store down")
        seqs = [s for (c, s) in self.indexes if c == country]
        return canonical(self.indexes[(country, max(seqs))]) if seqs else None

    def index_at(self, country, index_seq):
        if self.boom:
            raise OSError("store down")
        i = self.indexes.get((country, index_seq))
        return None if i is None else canonical(i)


class FakePackFiles:
    """`records` overrides the publish record that the newest index entry with that id gives: urgent only while its
    follow-up is open."""

    def __init__(self, packs: dict, index: FakeIndexHistory):
        self.packs, self.boom = ChainMap({}, packs), False  # {content digest: {path: bytes}}; writes stay in here
        self.index, self.records = index, {}

    def files(self, country, content_digest):
        if self.boom:
            raise OSError("store down")
        return copy.deepcopy(self.packs.get(content_digest))

    def get_record(self, publish_id):
        if self.boom:
            raise OSError("store down")
        if publish_id in self.records:
            return copy.deepcopy(self.records[publish_id])
        hit = next(((i, e) for _, i in sorted(self.index.indexes.items(), key=lambda x: -x[0][1])
                    for e in i["published"] if e["publishId"] == publish_id and e["contentDigest"] in self.packs), None)
        if hit is None:
            return None
        pack = json.loads(self.packs[hit[1]["contentDigest"]]["pack.json"])
        return {**{k: pack[k] for k in ("packId", "countryCode", "version")}, **hit[1], "kid": hit[0]["kid"],
                "changeKind": "urgent" if publish_id in hit[0]["followUpOpen"] else "scheduled"}


class FakeCompanySettings:
    def __init__(self):
        self.answers, self.boom, self.asked = {}, False, []  # answers: {tenantId: anything but True refuses}

    def accepted(self, tenant_id, country, pack):
        self.asked.append((tenant_id, country, pack["version"]))
        if self.boom:
            raise OSError("settings down")
        return self.answers.get(tenant_id, True)


class FakeRepoPacks:
    def __init__(self, *packs):
        self.packs = {(p["countryCode"], p["version"]): p for p in packs}

    def pack(self, country, version):
        return self.packs.get((country, version))


class FakePinStore:
    """Registry rows, current pins and floors with compare-and-set writes. `on_commit` / `on_put_row` run once just
    before a write (something else commits first); `lose_answer` applies a pin commit then raises. `schedules` is the
    schedule store that shares its transactions."""

    def __init__(self):
        self.rows, self.pins, self.floors, self.requests, self.commits = {}, {}, {}, {}, 0
        self.history, self.schedules = {}, None
        self.uses, self.schedule_moves = set(), {}  # approval uses and forward moves, stored with their pin move
        self.events, self.on_put_request, self.lose_request, self.fail_request = [], None, False, False
        self.on_commit = self.on_put_row = None
        self.lose_answer = self.fail_commit = self.fail_reads_after_commit = self.commit_tried = False
        self.lose_put = self.fail_put = self.fail_reads_after_put = self.put_tried = False

    def get_row(self, tenant_id, country):
        if self.fail_reads_after_put and self.put_tried:
            raise OSError("store down")
        return copy.deepcopy(self.rows.get((tenant_id, country)))

    def list_rows(self, country):
        return [copy.deepcopy(r) for (t, c), r in sorted(self.rows.items()) if c == country]

    def get_pin(self, tenant_id, country):
        return copy.deepcopy(self.pins.get((tenant_id, country)))

    def pin_history(self, tenant_id, country):
        return copy.deepcopy(self.history.get((tenant_id, country), []))

    def get_floor(self, country, key_env):
        if self.fail_reads_after_put and self.put_tried:
            raise OSError("store down")
        return copy.deepcopy(self.floors.get((country, key_env)))

    def get_request(self, request_id):
        if self.fail_reads_after_commit and self.commit_tried:
            raise OSError("store down")
        r = self.requests.get(request_id)
        return None if r is None else (r[0], copy.deepcopy(r[1]))

    def seed_pin(self, tenant_id, country, pack_id, version, content_digest, publish_id):
        """Tests only: put a current store pin directly (no audit, no checks)."""
        seq = self.pins.get((tenant_id, country), {}).get("pinSeq", 0) + 1
        self.pins[(tenant_id, country)] = {
            "v": 1, "typ": "country_pack_pin", "tenantId": tenant_id, "source": "store", "countryCode": country,
            "packId": pack_id, "version": version, "contentDigest": content_digest, "publishId": publish_id,
            "indexSeqAtPin": 1, "pinSeq": seq, "changeKind": "initial",
            "changedBy": {"actorKind": "service", "subject": "svc:seed", "tokenId": "tok:seed"},
            "approval": {"kind": "accountant_boundary", "ref": "appr:seed", "scheduleRef": "sched:seed"},
            "changedAt": "2030-01-01T00:00:00Z", "auditId": "audit:seed"}
        self._remember(tenant_id, country)
        self.rows[(tenant_id, country)]["pinSeq"] = seq

    def _remember(self, tenant_id, country):
        self.history.setdefault((tenant_id, country), []).append(copy.deepcopy(self.pins[(tenant_id, country)]))

    @staticmethod
    def _hook(owner, name):
        hook = getattr(owner, name)
        if hook:
            setattr(owner, name, None)
            hook()

    def approval_used(self, approval_use):
        return approval_use in self.uses

    def schedule_move(self, key):
        return copy.deepcopy(self.schedule_moves.get(key))

    def commit_pin(self, tenant_id, country, expected_row_seq, row, pin, request_id, fingerprint, result,
                   approval_use=None, schedule_move=None, event=None, leaves=None):
        self._hook(self, "on_commit")
        self.commit_tried = True
        if self.fail_commit:
            raise OSError("store down")
        cur = self.rows.get((tenant_id, country))
        if cur is None or cur["rowSeq"] != expected_row_seq or request_id in self.requests or approval_use in self.uses:
            raise StoreConflict("conflict")
        open_id = None if leaves is None else self.schedules.open_schedule(country)
        if open_id is not None and open_schedule_refusal(self.schedules.get_schedule(open_id), leaves):
            raise StoreConflict("conflict")
        self.uses |= {approval_use} - {None}
        if schedule_move is not None:
            self.schedule_moves[schedule_move[0]] = copy.deepcopy(schedule_move[1])
        self.rows[(tenant_id, country)], self.pins[(tenant_id, country)] = copy.deepcopy(row), copy.deepcopy(pin)
        self._remember(tenant_id, country)
        self.requests[request_id] = (fingerprint, copy.deepcopy(result))
        self.events += [copy.deepcopy(event)] if event else []
        self.commits += 1
        if self.lose_answer:
            self.lose_answer = False
            raise TimeoutError("lost answer")

    def put_request(self, request_id, fingerprint, result):
        self._hook(self, "on_put_request")
        if self.fail_request:
            raise OSError("store down")
        if request_id in self.requests:
            raise StoreConflict("conflict")
        self.requests[request_id] = (fingerprint, copy.deepcopy(result))
        if self.lose_request:
            self.lose_request = False
            raise TimeoutError("lost answer")

    def _lost(self):
        if self.lose_put:
            self.lose_put = False
            raise TimeoutError("lost answer")

    def put_row(self, tenant_id, country, expected_row_seq, row, event=None):
        self._hook(self, "on_put_row")
        if self.fail_put:
            self.put_tried = True  # reads fail from here on (fail_reads_after_put)
            raise OSError("store down")
        cur = self.rows.get((tenant_id, country))
        if (cur["rowSeq"] if cur else 0) != expected_row_seq:
            raise StoreConflict("conflict")
        self.rows[(tenant_id, country)] = copy.deepcopy(row)
        self.events += [copy.deepcopy(event)] if event else []
        self._lost()

    def put_floor(self, country, key_env, expected_floor_seq, floor):
        cur = self.floors.get((country, key_env))
        if (cur["floorSeq"] if cur else 0) != expected_floor_seq:
            raise StoreConflict("conflict")
        self.floors[(country, key_env)] = copy.deepcopy(floor)
        self._lost()
